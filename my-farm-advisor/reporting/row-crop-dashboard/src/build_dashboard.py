#!/usr/bin/env python3
"""
Build Row Crop Intelligence Dashboard for a grower.

CLI entry point. Orchestrates data loading, scoring, and dashboard HTML generation.
"""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description="Build Row Crop Intelligence Dashboard for a grower",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  %(prog)s --grower ia-grower
  %(prog)s --grower il-grower --data-root /data
  %(prog)s --grower ne-grower --out dashboards/my-dashboard.html
        """,
    )
    parser.add_argument(
        "--grower",
        required=True,
        metavar="SLUG",
        help="Grower slug (required)",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        metavar="PATH",
        help="Data root (defaults to DATA_PIPELINE_DATA_ROOT env var or error)",
    )
    parser.add_argument(
        "--out",
        default=None,
        metavar="PATH",
        help="Output HTML path (defaults to derived/dashboards/row-crop-dashboard.html)",
    )

    args = parser.parse_args()

    if not args.data_root:
        import os

        args.data_root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
        if not args.data_root:
            parser.error(
                "No --data-root provided and DATA_PIPELINE_DATA_ROOT not set"
            )

    raise NotImplementedError("Dashboard build not yet implemented")


if __name__ == "__main__":
    main()
