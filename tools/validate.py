#!/usr/bin/env python3
"""Check one or more Loopy manifests before running any stage."""

import argparse
import sys

from loopylib import load_manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", metavar="manifest", nargs="+")
    failed = False
    for path in parser.parse_args(argv).paths:
        try:
            load_manifest(path)
        except (OSError, ValueError) as exc:
            print(f"✗ {path}: {exc}")
            failed = True
        else:
            print(f"✓ {path}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
