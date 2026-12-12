"""Explicit development seed script (never invoked automatically on app startup).

Run manually only when populating local development fixtures:
    python scripts/seed_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_loader import LogisticsDataLoader
from app.ecosystem import EcosystemService


def main() -> int:
    loader = LogisticsDataLoader()
    svc = EcosystemService(data_loader=loader)
    state = svc.seed_demo_state(overwrite=False)
    print(
        f"Seeded dev ecosystem state in {loader.state_dir}: "
        f"{len(state.providers)} providers, {len(state.shipments)} shipments."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
