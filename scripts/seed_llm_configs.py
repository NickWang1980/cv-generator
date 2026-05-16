"""Seed default LLM provider rows with API keys blank — tenant admins must fill them in UI."""
import asyncio
from datetime import datetime, UTC
from ulid import ULID
from sqlalchemy import text
from packages.db.session import SessionLocal
from packages.llm.base import PROVIDER_MODEL_DEFAULTS, PROVIDER_DEFAULT_BASE_URLS


async def main():
    async with SessionLocal() as db:
        r = await db.execute(text("SELECT id FROM tenants WHERE slug='system'"))
        tenant_id = r.scalar_one()
        now = datetime.now(UTC).isoformat()
        first = True
        for provider, models in PROVIDER_MODEL_DEFAULTS.items():
            await db.execute(text("""
                INSERT OR IGNORE INTO llm_configs
                  (id, tenant_id, provider, display_name, api_base_url,
                   api_key_enc, model_name, temperature, max_tokens,
                   is_default, extra_json, created_at, updated_at)
                VALUES
                  (:id, :t, :p, :dn, :b, :k, :m, 0.3, 4096, :d, NULL, :n, :n)
            """), {
                "id": str(ULID()), "t": tenant_id, "p": provider,
                "dn": f"{provider.title()} — {models[0]}",
                "b": PROVIDER_DEFAULT_BASE_URLS[provider],
                "k": b"",                 # blank; UI must update
                "m": models[0],
                "d": 1 if first else 0,
                "n": now,
            })
            first = False
        await db.commit()
        print("[seed] LLM configs seeded (API keys blank — fill via Settings UI).")


if __name__ == "__main__":
    asyncio.run(main())
