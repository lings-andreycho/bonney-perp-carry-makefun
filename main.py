"""Sandbox entrypoint: copy PREDICTED.json to /output, byte for byte."""

import shutil
from pathlib import Path


def main() -> None:
    source = Path(__file__).with_name("PREDICTED.json")
    target = Path("/output/PREDICTED.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


if __name__ == "__main__":
    main()
