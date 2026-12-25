"""ExecCondition preflight: skip the start with exit 78 when the configuration is unusable.

A missing API key is not a reason to stay off: Yamper starts, shows that it needs a key,
and the owner can add one on the settings page.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .power import EXIT_CONFIG


def main(env_file: str | Path | None = None) -> int:
    try:
        from . import config
    except Exception as exc:  # invalid provider/numeric values at import time
        print(f"ERROR: invalid configuration: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    target = config.ENV_FILE if env_file is None else Path(env_file)
    if not target.is_file():
        print(
            f"ERROR: {target} is missing. Copy software/.env.example to "
            f"{target}. Keys can also be added later on Yamper's settings page.",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    try:
        cfg = config.load_config()
    except Exception as exc:
        print(f"ERROR: invalid configuration: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    try:
        config.validate_api_keys(cfg)
    except config.ConfigError as exc:
        print(f"WARNING: {exc}", file=sys.stderr)

    from . import update

    update.guard_start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
