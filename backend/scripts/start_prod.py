import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import func, select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.db.seed import seed_database
from app.db.session import SessionLocal
from app.models import Dish, Restaurant


def main() -> int:
    settings = get_settings()
    # Validate database URL (enforces PRODUCTION_DATABASE_URL when APP_ENV=production)
    _ = settings.active_database_url
    _ = settings.migration_database_url

    print("Running Alembic migrations...")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        check=True,
    )

    with SessionLocal() as session:
        r_count = session.scalar(select(func.count()).select_from(Restaurant)) or 0
        d_count = session.scalar(select(func.count()).select_from(Dish)) or 0

    if (r_count, d_count) != (120, 3000):
        print(
            f"Catalog counts ({r_count}, {d_count}) != (120, 3000); running idempotent seed..."
        )
        r_count, d_count = seed_database()

    if (r_count, d_count) != (120, 3000):
        raise RuntimeError(
            f"Expected 120 restaurants and 3000 dishes after seed, got ({r_count}, {d_count})."
        )

    port = settings.effective_port
    print(f"Verified catalog ({r_count} restaurants, {d_count} dishes). Starting Uvicorn on 0.0.0.0:{port}...")
    os.execvp(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            str(port),
            "--workers",
            "1",
        ],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
