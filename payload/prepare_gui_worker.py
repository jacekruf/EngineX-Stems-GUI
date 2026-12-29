#!/usr/bin/env python3
"""Prepare a GUI-only copy of the official EngineX worker launcher."""

from __future__ import annotations

import argparse
from pathlib import Path

NEEDLE = 'set -- "$py" "$here/drive_stems.py" --drive "$drive"'

REPLACEMENT = (
    'set -- "$py" '
    '"$here/${ENGINEX_GUI_DRIVE_SCRIPT_NAME:-drive_stems.py}" '
    '--drive "$drive"'
)


def prepare_wrapper(source_path: Path, output_path: Path) -> None:
    source = source_path.read_text(encoding="utf-8")

    count = source.count(NEEDLE)

    if count != 1:
        raise RuntimeError(
            "Cannot safely prepare GUI launcher. "
            f"Expected one worker entry point, found {count}. "
            "The original worker has not been modified."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_text(
        source.replace(NEEDLE, REPLACEMENT),
        encoding="utf-8",
    )

    output_path.chmod(
        source_path.stat().st_mode | 0o111
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    try:
        prepare_wrapper(args.source, args.output)
    except (OSError, RuntimeError) as exc:
        print(f"Launcher preparation failed: {exc}")
        return 1

    print(f"GUI launcher created: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
