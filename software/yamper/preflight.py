"""ExecCondition preflight: fail fast with exit 78 if configuration is missing."""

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
            f"{target} and fill in real keys for the selected providers.",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    try:
        cfg = config.load_config()
        config.validate_api_keys(cfg)
    except Exception as exc:
        print(f"ERROR: invalid configuration: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
