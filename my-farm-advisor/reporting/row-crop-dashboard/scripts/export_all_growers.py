#!/usr/bin/env python3
"""
Batch export all growers' dashboards.

Useful for pre-generating reports for distribution, backup, or archival.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from export import bulk_export_growers

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Batch export dashboards for multiple growers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  # Export all growers
  %(prog)s --data-root /data/runtime/data-pipeline

  # Export specific growers only
  %(prog)s --data-root /data/runtime/data-pipeline --growers ia-grower il-grower ne-grower

  # Save to custom directory
  %(prog)s --data-root /data/runtime/data-pipeline --output /tmp/reports

  # Continue on errors (skip failed growers)
  %(prog)s --data-root /data/runtime/data-pipeline --skip-errors
        """,
    )
    parser.add_argument(
        "--data-root",
        required=True,
        metavar="PATH",
        help="Data pipeline root directory",
    )
    parser.add_argument(
        "--growers",
        nargs="+",
        default=None,
        metavar="SLUG",
        help="Grower slugs to export (default: all growers in data root)",
    )
    parser.add_argument(
        "--output",
        default=None,
        metavar="PATH",
        help="Output directory (default: within data tree)",
    )
    parser.add_argument(
        "--skip-errors",
        action="store_true",
        help="Continue on export errors instead of stopping",
    )
    parser.add_argument(
        "--layout",
        choices=["trends", "brief", "standard"],
        default="trends",
        help="Page layout (default: trends, the grower brief)",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )

    args = parser.parse_args()

    # Setup logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(levelname)s: %(message)s",
    )

    # Get data root
    data_root = Path(args.data_root)
    if not data_root.exists():
        parser.error(f"Data root does not exist: {data_root}")

    # Determine growers to export
    if args.growers:
        grower_slugs = args.growers
    else:
        # Discover all growers
        growers_dir = data_root / "growers"
        if not growers_dir.exists():
            parser.error(f"No growers directory found: {growers_dir}")
        
        grower_slugs = [
            d.name for d in growers_dir.iterdir()
            if d.is_dir() and (d / "grower.json").exists()
        ]
        
        if not grower_slugs:
            parser.error(f"No growers found in {growers_dir}")

    logger.info(f"Exporting {len(grower_slugs)} grower(s): {', '.join(grower_slugs)}")

    # Determine output directory
    if args.output:
        output_dir = Path(args.output)
    else:
        output_dir = Path("/tmp/opencode/exports")
    
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"Output directory: {output_dir}")

    # Export
    try:
        result = bulk_export_growers(
            data_root=data_root,
            grower_slugs=grower_slugs,
            output_base_dir=output_dir,
            skip_errors=args.skip_errors,
            layout=args.layout,
        )

        # Print summary
        print("\n" + "="*50)
        print("EXPORT SUMMARY")
        print("="*50)
        print(f"✓ Successful: {len(result['success'])} grower(s)")
        for slug in result['success']:
            print(f"  - {slug}")
        
        if result['failed']:
            print(f"\n✗ Failed: {len(result['failed'])} grower(s)")
            for slug, error in result['failed']:
                print(f"  - {slug}: {error}")
        
        print("="*50 + "\n")

        # Exit code
        exit_code = 0 if not result['failed'] else 1
        sys.exit(exit_code)

    except Exception as e:
        logger.error(f"Batch export failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
