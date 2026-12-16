"""Explicit offline migration. Back up and review the original file first."""
import argparse
from pathlib import Path

from authorization import Verifier
from core import Workplace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--realm", choices=("demo", "oauth"), required=True)
    parser.add_argument("--reviewed", action="store_true", required=True)
    args = parser.parse_args()
    if not args.database.is_file() or not args.database.stat().st_size:
        parser.error("Expected an existing nonempty file")
    realm = Verifier().issuer if args.realm == "oauth" else "demo"
    Workplace(args.database, realm=realm, migrate=True)


if __name__ == "__main__":
    main()
