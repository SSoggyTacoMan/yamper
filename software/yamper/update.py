"""Safe software updates from the git checkout Yamper runs from.

An update is a fast-forward of the current branch. If the new code cannot be
imported afterwards, the checkout is put back exactly where it was. Nothing is ever
written outside the repository, and local changes stop an update before it starts.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import __version__
from .state import JsonFile, state_dir

REPO_ROOT = Path(__file__).resolve().parents[2]
TIMEOUT = 45.0
PIP_TIMEOUT = 1200.0
MAX_STARTS = 2  # a new version may crash this often before the old one comes back
HEALTHY_SECONDS = 60.0
NEWS = 5  # how many changes the website shows
CODE = "software"  # the rest of the repository does not run on Yamper
REQUIREMENTS = ("software/requirements.txt", "software/requirements-hw.txt")


class UpdateError(RuntimeError):
    """The update could not be done; the message is safe to show the owner."""


def _default_runner(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"  # never hang waiting for a password
    return subprocess.run(command, capture_output=True, text=True, env=env, **kwargs)


class UpdateManager:
    def __init__(
        self,
        repo: Path | str = REPO_ROOT,
        *,
        remote: str = "",
        runner: Callable[..., Any] | None = None,
        python: str | None = None,
        verifier: Callable[[], bool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.repo = Path(repo)
        self.remote = remote
        self._runner = runner or _default_runner
        self._python = python or sys.executable
        self._verifier = verifier or self._import_new_code
        self._clock = clock
        self._lock = threading.Lock()
        self._updating = False
        self._message = ""
        self._failed = False
        self._last_check: dict[str, Any] | None = None
        self._updated_at = 0.0
        self.news: list[str] = []  # what a newer version changes, newest first

    # --- git helpers ---

    def _git(self, *args: str) -> tuple[int, str, str]:
        try:
            result = self._runner(["git", *args], cwd=self.repo, timeout=TIMEOUT)
        except Exception as exc:
            return 1, "", type(exc).__name__
        return (
            int(getattr(result, "returncode", 1)),
            str(getattr(result, "stdout", "") or "").strip(),
            str(getattr(result, "stderr", "") or "").strip(),
        )

    def _remote(self) -> str:
        if self.remote:
            return self.remote
        from . import config

        return config.UPDATE_REMOTE

    def _is_repo(self) -> bool:
        return (self.repo / ".git").exists() or self._git("rev-parse", "--git-dir")[0] == 0

    def _branch(self) -> str:
        code, out, _ = self._git("rev-parse", "--abbrev-ref", "HEAD")
        if code != 0 or not out or out == "HEAD":
            raise UpdateError("Yamper is not on a branch, so it cannot update itself.")
        return out

    def _commit(self, ref: str) -> str:
        code, out, _ = self._git("rev-parse", "--short", ref)
        return out if code == 0 else ""

    def summary(self) -> dict[str, Any]:
        """Cheap information for the support file, no network."""
        if not self._is_repo():
            return {
                "version": __version__,
                "commit": "",
                "branch": "",
                "updating": self._updating,
                "message": self._message,
                "undone": undone_update(),
            }
        try:
            branch = self._branch()
        except UpdateError:
            branch = ""
        return {
            "version": __version__,
            "commit": self._commit("HEAD"),
            "branch": branch,
            "updating": self._updating,
            "message": self._message,
            "last_check": self._last_check,
            "undone": undone_update(),
        }

    # --- check and install ---

    def check(self) -> dict[str, Any]:
        """Ask the remote for new commits. Returns what was found."""
        result: dict[str, Any] = {
            "checked": False,
            "available": False,
            "current": "",
            "latest": "",
            "branch": "",
            "behind": 0,
            "changes": [],
            "error": "",
            "version": __version__,
        }
        if not self._is_repo():
            result["error"] = "This copy does not have git history, so it cannot check for updates."
            self._last_check = result
            return result
        try:
            branch = self._branch()
            result["branch"] = branch
            result["current"] = self._commit("HEAD")
            remote = self._remote()
            code, _, _ = self._git("fetch", "--quiet", remote)
            if code != 0:
                result["error"] = "Could not reach the update server. Check WiFi and try again."
                return result
            target = f"{remote}/{branch}"
            code, latest, _ = self._git("rev-parse", "--short", target)
            if code != 0 or not latest:
                result["error"] = "The update server does not have this branch."
                return result
            result["latest"] = latest
            code, count, _ = self._git("rev-list", "--count", f"HEAD..{target}")
            behind = int(count) if code == 0 and count.isdigit() else 0
            result["behind"] = behind
            result["available"] = behind > 0
            code, log, _ = self._git("log", "--format=%h %s", "-n", "20", f"HEAD..{target}")
            if code == 0 and log:
                result["changes"] = log.splitlines()
            result["checked"] = True
        except Exception as exc:
            result["error"] = f"Update check failed: {type(exc).__name__}"
        finally:
            self._last_check = result
        return result

    @property
    def updating(self) -> bool:
        return self._updating

    @property
    def state(self) -> str:
        """For the website: "installing", "undone", "failed", "ready" or "ok"."""
        if self._updating:
            return "installing"
        if self._failed:
            return "failed"
        return "ready" if self.news else "ok"

    def look(self) -> str:
        """Is there something newer? Fills ``news``, and returns what went wrong, if anything."""
        if not self._lock.acquire(blocking=False):
            return "An update check or installation is already running."
        try:
            found = self.check()
            if not found["checked"]:
                return str(found["error"])
            self.news = []
            if found["available"] and undone_update() != found["latest"]:
                target = f"{self._remote()}/{found['branch']}"
                status, log, _ = self._git(
                    "log", "--format=%s", "-n", str(NEWS), f"HEAD..{target}", "--", CODE
                )
                if status:
                    return "Could not read the changes. Try again."
                self.news = [line[:100] for line in log.splitlines()]
            return ""
        finally:
            self._lock.release()

    def look_soon(self) -> None:
        threading.Thread(target=self.look, name="update-look", daemon=True).start()

    def install(self) -> tuple[bool, str]:
        """Fetch and fast-forward. Returns (ok, message safe to show the owner)."""
        if not self._lock.acquire(blocking=False):
            return False, "An update is already running."
        self._updating = True
        self._failed = False
        self._message = "Updating..."
        old = ""
        try:
            if not self._is_repo():
                return self._fail("This copy does not have git history, so it cannot update.")
            code, status, _ = self._git("status", "--porcelain")
            if code != 0:
                return self._fail("Could not read the git status.")
            if status:
                return self._fail("The code folder has local changes, so the update was skipped.")
            try:
                branch = self._branch()
            except UpdateError as exc:
                return self._fail(str(exc))
            code, old, _ = self._git("rev-parse", "HEAD")
            if code != 0:
                return self._fail("Could not find the current version.")
            remote = self._remote()
            code, _, _ = self._git("fetch", "--quiet", remote)
            if code != 0:
                return self._fail("Could not reach the update server.")
            target = f"{remote}/{branch}"
            code, count, _ = self._git("rev-list", "--count", f"HEAD..{target}")
            if code != 0:
                return self._fail("Could not compare versions.")
            if count == "0":
                self._message = "Yamper is already up to date."
                return True, self._message
            if undone_update() and undone_update() == self._commit(target):
                self._message = "The newest version did not work here, so I wait for the next one."
                return True, self._message
            code, _, _ = self._git("merge", "--ff-only", target)
            if code != 0:
                self._git("reset", "--hard", old)
                return self._fail("The update could not be applied cleanly. Nothing was changed.")
            if not self._install_requirements(old):
                self._git("reset", "--hard", old)
                return self._fail("A new package could not be installed, so nothing was changed.")
            if not self._verifier():
                self._git("reset", "--hard", old)
                return self._fail("The new version did not start, so the update was undone.")
            short = self._commit("HEAD")
            self._updated_at = self._clock()
            _pending_file().save({"old": old, "new": short, "starts": 0})
            self.news = []
            self._message = f"Updated to {short}. Restarting..."
            return True, self._message
        except Exception as exc:
            if old:
                self._git("reset", "--hard", old)
            return self._fail(f"Update failed: {type(exc).__name__}")
        finally:
            self._updating = False
            self._lock.release()

    def _install_requirements(self, old: str) -> bool:
        """Install packages only when the lists changed; that takes minutes on the Pi."""
        _, changed, _ = self._git("diff", "--name-only", old, "HEAD", "--", *REQUIREMENTS)
        files = [name for name in changed.splitlines() if (self.repo / name).is_file()]
        if sys.platform != "linux":
            files = [name for name in files if "-hw" not in name]
        if not files:
            return True
        self._message = "Installing packages. This can take ten minutes..."
        arguments = [word for name in files for word in ("-r", name)]
        try:
            result = self._runner(
                [self._python, "-m", "pip", "install", "--quiet", *arguments],
                cwd=self.repo,
                timeout=PIP_TIMEOUT,
            )
        except Exception:
            return False
        return int(getattr(result, "returncode", 1)) == 0

    def restore(self, commit: str) -> bool:
        return self._git("reset", "--hard", commit)[0] == 0

    def _fail(self, message: str) -> tuple[bool, str]:
        self._message = message
        self._failed = True
        print("update:", message)
        return False, message

    def _import_new_code(self) -> bool:
        """Make sure the pulled code at least imports before the robot restarts."""
        try:
            result = self._runner(
                [
                    self._python,
                    "-c",
                    "import yamper.preflight, yamper.main, yamper.providers, yamper.voice",
                ],
                cwd=self.repo / "software",
                timeout=TIMEOUT,
            )
        except Exception:
            return False
        return int(getattr(result, "returncode", 1)) == 0

    def install_and_restart(self, restart: Callable[[], Any]) -> None:
        """Run an update in the background and call ``restart`` when it succeeded."""

        def work() -> None:
            ok, _ = self.install()
            if ok and self._updated_at:
                try:
                    restart()
                except Exception as exc:
                    print(f"restart after update failed: {type(exc).__name__}")

        threading.Thread(target=work, name="update", daemon=True).start()


# --- Going back when a new version keeps crashing ---


def _pending_file() -> JsonFile:
    return JsonFile(state_dir() / "update.json")


def guard_start(manager: UpdateManager | None = None) -> bool:
    """Called before every start. Returns True when the previous version was put back.

    Importing the new code is not proof that it runs. So after an update the starts are
    counted, and a version that never stays up for a minute is undone.
    """
    pending = _pending_file().load()
    old = pending.get("old")
    if not isinstance(old, str) or not old:
        return False
    starts = int(pending.get("starts") or 0) + 1
    if starts <= MAX_STARTS:
        _pending_file().save({**pending, "starts": starts})
        return False
    _pending_file().save({"undone": pending.get("new", "")})
    print(f"update {pending.get('new')} kept crashing, going back to {old[:7]}")
    return (manager or UpdateManager()).restore(old)


def confirm_start() -> None:
    """The robot has been running for a while, so this version is fine."""
    if _pending_file().load().get("old"):
        _pending_file().delete()


def undone_update() -> str:
    """The version that was undone after crashing, for the website."""
    return str(_pending_file().load().get("undone") or "")
