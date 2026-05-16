"""Idempotent: creates the 'system' tenant, default permissions, system roles,
and the admin/admin123 user (forced to rotate on first login)."""
import asyncio
import os
import base64
import json
from datetime import datetime, UTC
from ulid import ULID
from sqlalchemy import select, text
from packages.db.session import SessionLocal, engine
from packages.security.passwords import hash_password
from packages.common.config import get_settings


PERMISSIONS = [
    ("tenant.manage", "Manage tenants"),
    ("user.manage", "Manage users"),
    ("role.manage", "Manage roles"),
    ("profile.read", "Read profiles"),
    ("profile.write", "Create/update profiles"),
    ("profile.delete", "Delete profiles"),
    ("profile.import", "Import profile from external source"),
    ("search.run", "Run job searches"),
    ("search.read", "Read job search results"),
    ("cv.generate", "Generate CVs"),
    ("cv.read", "Read CVs"),
    ("application.write", "Create/update applications"),
    ("application.apply", "Trigger one-click apply"),
    ("application.read", "Read applications"),
    ("settings.read", "Read settings"),
    ("settings.write", "Update settings"),
    ("audit.read", "Read audit log"),
]

ROLES = {
    "platform_admin": [p[0] for p in PERMISSIONS],
    "tenant_admin": [p[0] for p in PERMISSIONS if not p[0].startswith("tenant.")],
    "member": [
        "profile.read", "profile.write", "profile.delete", "profile.import",
        "search.run", "search.read", "cv.generate", "cv.read",
        "application.write", "application.apply", "application.read",
        "settings.read",
    ],
    "viewer": [
        "profile.read", "search.read", "cv.read", "application.read", "settings.read",
    ],
}


def now() -> str:
    return datetime.now(UTC).isoformat()


def uid() -> str:
    return str(ULID())


async def main():
    s = get_settings()
    if not s.master_kek_base64:
        # Auto-generate for dev; print so the user can put it in .env
        kek = base64.b64encode(os.urandom(32)).decode()
        print(f"[bootstrap] Generated MASTER_KEK_BASE64={kek} — save to .env!")

    async with engine.begin() as conn:
        # Create tables via Alembic instead; this script only seeds.
        pass

    async with SessionLocal() as db:
        # Tenants
        r = await db.execute(text("SELECT id FROM tenants WHERE slug='system'"))
        row = r.first()
        if row:
            tenant_id = row[0]
        else:
            tenant_id = uid()
            await db.execute(text(
                "INSERT INTO tenants(id,name,slug,status,created_at,updated_at) "
                "VALUES(:id,'System','system','active',:t,:t)"
            ), {"id": tenant_id, "t": now()})

        # Permissions
        for code, desc in PERMISSIONS:
            await db.execute(text(
                "INSERT OR IGNORE INTO permissions(id,code,description) VALUES(:id,:c,:d)"
            ), {"id": uid(), "c": code, "d": desc})

        # System roles (tenant_id NULL = system)
        for role_name, perm_codes in ROLES.items():
            r = await db.execute(text(
                "SELECT id FROM roles WHERE tenant_id IS NULL AND name=:n"
            ), {"n": role_name})
            row = r.first()
            if row:
                role_id = row[0]
            else:
                role_id = uid()
                await db.execute(text(
                    "INSERT INTO roles(id,tenant_id,name,is_system,description) "
                    "VALUES(:id,NULL,:n,1,:d)"
                ), {"id": role_id, "n": role_name, "d": f"System role: {role_name}"})
            for pc in perm_codes:
                await db.execute(text(
                    "INSERT OR IGNORE INTO role_permissions(role_id,permission_id) "
                    "SELECT :r, id FROM permissions WHERE code=:c"
                ), {"r": role_id, "c": pc})

        # Admin user
        r = await db.execute(text(
            "SELECT id FROM users WHERE tenant_id=:t AND username=:u"
        ), {"t": tenant_id, "u": s.bootstrap_admin_username})
        if not r.first():
            user_id = uid()
            await db.execute(text("""
                INSERT INTO users(id, tenant_id, email, username, password_hash,
                                  display_name, is_platform_admin,
                                  preferences_json, created_at, updated_at)
                VALUES (:id, :t, :e, :u, :p, 'Administrator', 1,
                        :pref, :now, :now)
            """), {
                "id": user_id, "t": tenant_id,
                "e": s.bootstrap_admin_email, "u": s.bootstrap_admin_username,
                "p": hash_password(s.bootstrap_admin_password),
                "pref": json.dumps({
                    "theme": "system",
                    "must_change_password": s.bootstrap_force_password_reset,
                    "locale": "en-US",
                }),
                "now": now(),
            })
            # Grant platform_admin role
            await db.execute(text("""
                INSERT INTO user_roles(user_id, role_id)
                SELECT :u, id FROM roles WHERE tenant_id IS NULL AND name='platform_admin'
            """), {"u": user_id})
            print(f"[bootstrap] Admin user created: {s.bootstrap_admin_username} / "
                  f"{s.bootstrap_admin_password} (rotate on first login)")
        else:
            print("[bootstrap] Admin user already exists; skipping.")

        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
