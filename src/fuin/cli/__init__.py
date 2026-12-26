"""fuin packer — CLI entry point.

fuin-pack pack <input.apk> <output.apk> [options]
fuin-pack analyze <input.apk|input.aab>
fuin-pack check <input.apk|input.aab> [--baseline <previous>] [--strict]
fuin-pack size <input.apk|input.aab> [--baseline <previous>]
fuin-pack sbom <input.apk|input.aab>
fuin-pack smoke-test <input.apk> [--serial DEVICE]
"""

import logging

from fuin.cli.parser import build_parser

__all__ = ["build_parser", "main"]


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args.run(args, parser)
