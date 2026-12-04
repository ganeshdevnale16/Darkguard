"""Database bootstrap + migrations, runnable inside the container (no local tools or host shell needed).

    python -m app.bootstrap

Uses DG_DATABASE_ADMIN_URL (the provider's admin connection string, e.g. from Neon or Render) to create the
three DarkGuard roles with the passwords in the role URLs (derived automatically from DG_SECRETS_KEY unless
set explicitly), prepares the database, then runs Alembic migrations as the owner role.
Safe to run on every start: every step is idempotent.
"""
import logging
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg
from psycopg import sql

from app.core.config import get_settings

log = logging.getLogger("darkguard.bootstrap")


def _plain(url: str) -> str:
    """SQLAlchemy URL -> libpq URL."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1).replace("postgres://", "postgresql://", 1)


def _password(url: str) -> str:
    return unquote(urlsplit(url).password or "")


def bootstrap(admin_url: str) -> None:
    s = get_settings()
    roles = {
        "darkguard_owner": (_password(s.database_owner_url), ""),
        "darkguard_app": (_password(s.database_url), "NOSUPERUSER NOBYPASSRLS"),
        "darkguard_system": (_password(s.database_system_url), "NOSUPERUSER NOBYPASSRLS"),
    }
    db_name = urlsplit(_plain(s.database_url)).path.lstrip("/") or "darkguard"
    with psycopg.connect(_plain(admin_url), autocommit=True) as conn:
        for role, (pw, attrs) in roles.items():
            if not pw:
                raise SystemExit(f"no password in the connection URL for {role}")
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            if exists:  # only the password can be changed by a non-superuser admin
                stmt = "ALTER ROLE {} WITH LOGIN PASSWORD {}"
            else:
                stmt = "CREATE ROLE {} LOGIN PASSWORD {}" + (" " + attrs if attrs else "")
            try:
                conn.execute(sql.SQL(stmt).format(sql.Identifier(role), sql.Literal(pw)))
            except psycopg.errors.InsufficientPrivilege:
                # Role was created by another admin; keep its current password and carry on.
                log.warning("cannot update password of existing role %s; leaving it unchanged", role)
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone():
            try:
                conn.execute(sql.SQL("GRANT darkguard_owner TO CURRENT_USER"))
            except psycopg.Error:
                pass
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER darkguard_owner").format(sql.Identifier(db_name)))
    target = urlsplit(_plain(admin_url))._replace(path="/" + db_name).geturl()
    with psycopg.connect(target, autocommit=True) as conn:
        conn.execute(sql.SQL("GRANT CONNECT, CREATE ON DATABASE {} TO darkguard_owner").format(sql.Identifier(db_name)))
        conn.execute("GRANT USAGE, CREATE ON SCHEMA public TO darkguard_owner")
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO darkguard_app, darkguard_system")
                     .format(sql.Identifier(db_name)))
    log.info("roles and database %s ready", db_name)


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")
    log.info("migrations applied")


def check_logins() -> None:
    """Every DarkGuard role must be able to log in with the password the app will use."""
    s = get_settings()
    failed = []
    for name, url in (("darkguard_owner", s.database_owner_url), ("darkguard_app", s.database_url),
                      ("darkguard_system", s.database_system_url)):
        try:
            with psycopg.connect(_plain(url), connect_timeout=15) as c:
                c.execute("SELECT 1")
        except psycopg.OperationalError as e:
            if "password authentication failed" in str(e):
                failed.append(name)
            else:
                raise
    if failed:
        raise SystemExit(
            "DATABASE SETUP STOPPED: the database users " + ", ".join(failed) + " already exist with a different "
            "password (left over from an earlier setup or a changed DG_SECRETS_KEY), and the admin user is not "
            "allowed to change it. Fix: use a NEW, empty Neon project (or branch) and put its connection string in "
            "DG_DATABASE_ADMIN_URL, or delete those roles in Neon (Roles page), then redeploy.")
    log.info("database users can log in")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    admin = get_settings().database_admin_url
    if admin:
        bootstrap(admin)
    else:
        log.info("DG_DATABASE_ADMIN_URL not set; assuming roles already exist")
    check_logins()
    migrate()


if __name__ == "__main__":
    sys.exit(main())
