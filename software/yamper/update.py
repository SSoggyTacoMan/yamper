"""Safe software updates from the git checkout Yamper runs from.

An update fast-forwards the current branch when the software on the device changes.
If the new code cannot be imported afterwards, the checkout is restored. Local changes
stop an update before it starts.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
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
SOFTWARE_PATHS = ("software", ":(exclude,glob,icase)software/**/*.md")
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
    ):
        self.repo = Path(repo)
        self.remote = remote
        self._runner = runner or _default_runner
        self._python = python or sys.executable
        self._verifier = verifier or self._import_new_code
        self._lock = threading.Lock()
        self._updating = False
        self._message = ""
        self._failed = False
        self._last_check: dict[str, Any] | None = None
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

    def _fetch_target(self, branch: str) -> str:
        remote = self._remote()
        if self._git("fetch", "--quiet", remote)[0]:
            raise UpdateError("Could not reach the update server.")
        code, target, _ = self._git("rev-parse", "--verify", f"{remote}/{branch}^{{commit}}")
        if code or not target:
            raise UpdateError("The update server does not have this branch.")
        return target

    def _software_changed(self, current: str, target: str) -> bool:
        code, paths, _ = self._git("diff", "--name-only", current, target, "--", *SOFTWARE_PATHS)
        if code:
            raise UpdateError("Could not compare versions.")
        return bool(paths)

    def _software_behind(self, current: str, target: str) -> int:
        if not self._software_changed(current, target):
            return 0
        code, count, _ = self._git(
            "rev-list", "--count", f"{current}..{target}", "--", *SOFTWARE_PATHS
        )
        if code or not count.isdigit():
            raise UpdateError("Could not compare versions.")
        return int(count)

    def _was_undone(self, target: str) -> bool:
        saved = undone_update()
        previous = self._commit(saved) if saved else ""
        return bool(previous and not self._software_changed(previous, target))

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
            target = self._fetch_target(branch)
            result["latest"] = self._commit(target)
            behind = self._software_behind("HEAD", target)
            if behind and not self._was_undone(target):
                code, log, _ = self._git(
                    "log", "--format=%h %s", "-n", "20", f"HEAD..{target}", "--", *SOFTWARE_PATHS
                )
                if code:
                    raise UpdateError("Could not read the changes. Try again.")
                result.update(behind=behind, available=True, changes=log.splitlines())
            result["checked"] = True
        except UpdateError as exc:
            result["error"] = str(exc)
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
            self.news = [line.partition(" ")[2][:100] for line in found["changes"][:NEWS]]
            return ""
        finally:
            self._lock.release()

    def look_soon(self) -> None:
        threading.Thread(target=self.look, name="update-look", daemon=True).start()

    def install(self, *, restart: Callable[[], Any] | None = None) -> tuple[bool, str]:
        """Install changed software and request a restart only after a successful update."""
        if not self._lock.acquire(blocking=False):
            return False, "An update is already running."
        self._failed = False
        old = ""
        try:
            if not self._is_repo():
                return self._fail("This copy does not have git history, so it cannot update.")
            code, status, _ = self._git("status", "--porcelain")
            if code != 0:
                return self._fail("Could not read the git status.")
            if status:
                return self._fail("The code folder has local changes, so the update was skipped.")
            branch = self._branch()
            code, old, _ = self._git("rev-parse", "HEAD")
            if code != 0:
                return self._fail("Could not find the current version.")
            target = self._fetch_target(branch)
            if not self._software_behind(old, target):
                self.news = []
                self._message = "Yamper software is already up to date."
                return True, self._message
            if self._was_undone(target):
                self.news = []
                self._message = "The newest version did not work here, so I wait for the next one."
                return True, self._message
            self._updating = True
            self._message = "Updating..."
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
            _pending_file().save({"old": old, "new": short, "starts": 0})
            self.news = []
            message = f"Updated to {short}. Restarting..."
            self._message = message
        except UpdateError as exc:
            return self._fail(str(exc))
        except Exception as exc:
            if old:
                self._git("reset", "--hard", old)
            return self._fail(f"Update failed: {type(exc).__name__}")
        finally:
            self._updating = False
            self._lock.release()
        if restart is not None:
            try:
                restart()
            except Exception as exc:
                print(f"restart after update failed: {type(exc).__name__}")
        return True, message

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
        """Run the firmware check and any resulting installation in the background."""
        threading.Thread(
            target=self.install, kwargs={"restart": restart}, name="update", daemon=True
        ).start()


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
