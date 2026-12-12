"""Seed or clear LogiConnect static DEMO logistics service providers safely.

Usage (from backend/):
  .venv/Scripts/python.exe scripts/seed_demo_providers.py         # Insert missing 27 DEMO providers idempotently
  .venv/Scripts/python.exe scripts/seed_demo_providers.py --clear # Remove ONLY demo providers, keep real accounts
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.data_loader import LogisticsDataLoader  # noqa: E402
from app.ecosystem.ecosystem_service import EcosystemService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed or clear static DEMO providers for LogiConnect.")
    parser.add_argument("--clear", action="store_true", help="Remove only DEMO providers while preserving real accounts.")
    args = parser.parse_args()

    settings = get_settings()
    app_env = os.getenv("APP_ENV", settings.APP_ENV or "development").strip().lower()
    if app_env == "production" and not args.clear:
        print("Refusing to seed DEMO providers when APP_ENV=production.")
        return 1

    loader = LogisticsDataLoader()
    service = EcosystemService(data_loader=loader)

    if args.clear:
        result = service.clear_demo_providers()
        print(f"Cleared demo providers (backend={loader.backend}): {result}")
    else:
        result = service.seed_demo_providers()
        print(f"Seeded demo providers (backend={loader.backend}): {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
