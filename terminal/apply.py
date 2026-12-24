#!/usr/bin/env python3
"""Apply the shared Catppuccin Mocha profile to Terminal.app."""

from __future__ import annotations

import pathlib
import plistlib
import subprocess
import sys
import tempfile

DOMAIN = "com.apple.Terminal"
PROFILE_NAME = "Kitty Catppuccin Mocha"


def fail(message: str) -> int:
    print(f"  ERROR {message}", file=sys.stderr)
    return 1


def load_preferences() -> dict:
    result = subprocess.run(
        ["defaults", "export", DOMAIN, "-"],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return {}
    return plistlib.loads(result.stdout)


def save_preferences(data: dict) -> None:
    with tempfile.NamedTemporaryFile("wb", suffix=".plist") as handle:
        handle.write(plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=True))
        handle.flush()
        subprocess.run(["defaults", "import", DOMAIN, handle.name], check=True)


def main() -> int:
    root = pathlib.Path(__file__).resolve().parent
    profile_path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else root / f"{PROFILE_NAME}.terminal"

    if subprocess.run(["pgrep", "-x", "Terminal"], stdout=subprocess.DEVNULL).returncode == 0:
        print("  WARN Quit Terminal before applying its profile; skipped")
        return 0

    if not profile_path.is_file():
        return fail(f"Terminal profile not found: {profile_path}")

    profile = plistlib.loads(profile_path.read_bytes())
    preferences = load_preferences()
    updated = plistlib.loads(plistlib.dumps(preferences))
    updated.setdefault("Window Settings", {})[PROFILE_NAME] = profile
    updated["Default Window Settings"] = PROFILE_NAME
    updated["Startup Window Settings"] = PROFILE_NAME

    if updated == preferences:
        print("  - Terminal.app profile is up to date")
        return 0

    save_preferences(updated)
    print(f"  - Updated Terminal.app profile {PROFILE_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
