#!/usr/bin/env python3
"""Build and package the Chrome MV3 extension into a Chrome Web Store upload zip."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXT_DIR = REPO_ROOT / "extension"
DIST_DIR = EXT_DIR / "dist" / "chrome"
RELEASE_DIR = REPO_ROOT / "release"


def run_build() -> None:
    env = os.environ.copy()
    env.update(
        {
            "BUILD_VARIANT": "production",
            "BROWSER_TARGET": "chrome",
            "ENABLE_USER_INPUT_IMAGE_EXPORT": "true",
        }
    )
    subprocess.run(["npm", "run", "type-check"], cwd=EXT_DIR, env=env, check=True)
    subprocess.run(["npm", "run", "build:bundle"], cwd=EXT_DIR, env=env, check=True)


def create_zip() -> Path:
    manifest_path = DIST_DIR / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Built manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = str(manifest.get("version", "0.0.0")).strip() or "0.0.0"

    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RELEASE_DIR / f"chatferry-chrome-v{version}.zip"
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(DIST_DIR.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(DIST_DIR)
            if any(part.startswith(".") for part in rel.parts):
                continue
            if rel.suffix.lower() == ".svg":
                continue
            zf.write(file_path, rel.as_posix())

    return zip_path


def main() -> int:
    run_build()
    zip_path = create_zip()
    print(f"Packaged Chrome Web Store zip: {zip_path} ({zip_path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
