"""Dev-only reset utility.

Drops the SQLite DB file, wipes attachments, re-runs Alembic migrations,
then re-seeds the database (admin user, default sites, default LLM configs).

Refuses to run unless settings.app_env == "development".

Usage:
    python -m scripts.dev_reset
"""
import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

from packages.common.config import get_settings


REPO_ROOT = Path(__file__).resolve().parent.parent
SQLITE_DIR = REPO_ROOT / "data" / "sqlite"
ATTACHMENTS_DIR = REPO_ROOT / "data" / "attachments"


def _wipe_sqlite() -> None:
    """Remove every file under data/sqlite/ (keeps the directory itself)."""
    if not SQLITE_DIR.exists():
        SQLITE_DIR.mkdir(parents=True, exist_ok=True)
        print(f"[dev_reset] SQLite dir created: {SQLITE_DIR}")
        return
    removed = 0
    for child in SQLITE_DIR.iterdir():
        if child.is_file() or child.is_symlink():
            child.unlink()
            removed += 1
        elif child.is_dir():
            shutil.rmtree(child)
            removed += 1
    print(f"[dev_reset] Removed {removed} item(s) from {SQLITE_DIR}")


def _wipe_attachments() -> None:
    """Remove every file under data/attachments/ (keeps the directory itself)."""
    if not ATTACHMENTS_DIR.exists():
        ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
        print(f"[dev_reset] Attachments dir created: {ATTACHMENTS_DIR}")
        return
    removed = 0
    for child in ATTACHMENTS_DIR.iterdir():
        if child.is_file() or child.is_symlink():
            child.unlink()
            removed += 1
        elif child.is_dir():
            shutil.rmtree(child)
            removed += 1
    print(f"[dev_reset] Removed {removed} item(s) from {ATTACHMENTS_DIR}")


def _run_alembic_upgrade() -> None:
    """Invoke `alembic upgrade head` via subprocess from the repo root."""
    print("[dev_reset] Running: alembic upgrade head")
    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade head failed (exit code {result.returncode})"
        )
    print("[dev_reset] Alembic migrations applied.")


async def main() -> None:
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError(
            f"dev_reset refuses to run when APP_ENV={settings.app_env!r}. "
            "This script is destructive and only allowed in 'development'."
        )

    print(f"[dev_reset] APP_ENV={settings.app_env} — proceeding.")
    _wipe_sqlite()
    _wipe_attachments()
    _run_alembic_upgrade()

    # Import seed entrypoints lazily so the DB exists by the time their
    # module-level imports (engine, session) touch settings/URLs.
    from scripts.bootstrap_admin import main as bootstrap_admin_main
    from scripts.seed_sites import main as seed_sites_main
    from scripts.seed_llm_configs import main as seed_llm_configs_main

    print("[dev_reset] Running bootstrap_admin ...")
    await bootstrap_admin_main()
    print("[dev_reset] Running seed_sites ...")
    await seed_sites_main()
    print("[dev_reset] Running seed_llm_configs ...")
    await seed_llm_configs_main()

    print("[dev_reset] DONE — admin/admin123 ready at http://localhost:18000")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RuntimeError as exc:
        print(f"[dev_reset] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
