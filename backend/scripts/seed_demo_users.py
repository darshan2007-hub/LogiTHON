"""Seed one demo user per StakeholderRole for /auth/demo-login."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import load_database_settings
from app.demo_users import get_demo_users_store_path, seed_demo_users


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed demo user accounts for LogiTHON.")
    parser.add_argument(
        "--state-dir",
        type=str,
        default=None,
        help="Optional override for STATE_DIR where demo_users.json is written.",
    )
    args = parser.parse_args()

    settings = load_database_settings()
    if args.state_dir:
        state_dir = Path(args.state_dir)
    elif settings.state_dir:
        p = Path(settings.state_dir)
        state_dir = p if p.is_absolute() else BACKEND_DIR / p
    else:
        d = Path(settings.data_dir)
        data_path = d if d.is_absolute() else BACKEND_DIR / d
        state_dir = data_path / "state"

    records = seed_demo_users(state_dir=state_dir)
    store_path = get_demo_users_store_path(state_dir=state_dir)
    print(f"Seeded {len(records)} demo user(s) into {store_path}:")
    for rec in records:
        print(f"  - {rec.role.value}: {rec.email} ({rec.user_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
