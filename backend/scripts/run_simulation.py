"""CLI runner for Phase 05 Controlled Market Simulation."""

from datetime import datetime, timezone
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal
from app.modules.marketplaces.simulation import run_controlled_simulation


def main() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        pass1 = run_controlled_simulation(db, price_round=1, now=now, commit=True)
        pass2 = run_controlled_simulation(db, price_round=1, now=now, commit=True)
        pass3 = run_controlled_simulation(db, price_round=2, now=now, commit=True)

    print("Pass 1 (Initial):", pass1.total_created, "created,", pass1.total_observations, "observations")
    print("Pass 2 (Idempotent):", pass2.total_created, "created,", pass2.total_updated, "updated,", pass2.total_observations, "observations")
    print("Pass 3 (Price Update):", pass3.total_updated, "updated,", pass3.total_observations, "observations")


if __name__ == "__main__":
    main()
