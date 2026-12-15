"""Migration tests.

These run Alembic against throwaway SQLite files in a **subprocess**, because
`alembic/env.py` imports the application engine at module scope — the DB URL has
to be set in the environment before `app.database` is ever imported. Running the
real startup path (rather than `Base.metadata.create_all`) is the whole point:
it is the only code path that touches real user data, and two migration
crash-loops have already shipped from it.
"""
import os
import sqlite3
import subprocess
import sys
import textwrap

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Revision immediately before the ON DELETE CASCADE batch rebuild.
PRE_CASCADE_REVISION = "0fe120ef4019"


def _alembic_config() -> Config:
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    return cfg


def _run(*blocks: str, db_path: str) -> str:
    """Run the given code blocks in a subprocess with DATABASE_URL pointed at
    db_path. Each block is dedented independently so they compose cleanly."""
    code = "\n".join(textwrap.dedent(b).strip("\n") for b in blocks)
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{db_path}",
        "RATE_LIMIT_ENABLED": "false",
        "CARD_TEMPLATES_DIR": os.path.join(os.path.dirname(BACKEND_DIR), "card_templates"),
    }
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        pytest.fail(
            f"subprocess failed (exit {result.returncode}):\n"
            f"--- code ---\n{code}\n"
            f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
        )
    return result.stdout.strip()


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "cards.db")


# Reusable code blocks for the subprocess.

MIGRATE = """
from app.main import _run_alembic_migrations
_run_alembic_migrations()
"""

CONNECT = """
from app.database import SessionLocal
from sqlalchemy import text
db = SessionLocal()
"""

# created_at / status / role are Python-side defaults, so raw SQL must supply them.
SEED = """
db.execute(text(
    "INSERT INTO users (username, role, is_active, created_at) "
    "VALUES ('u1', 'admin', 1, '2024-01-01 00:00:00')"
))
db.execute(text(
    "INSERT INTO profiles (user_id, name, created_at) "
    "VALUES (1, 'Primary', '2024-01-01 00:00:00')"
))
db.execute(text(
    "INSERT INTO cards (profile_id, card_name, issuer, card_type, status, open_date, "
    "annual_fee_user_modified, spend_reminder_enabled, signup_bonus_earned, created_at, updated_at) "
    "VALUES (1, 'Test Card', 'Chase', 'personal', 'active', '2024-01-01', "
    "0, 0, 0, '2024-01-01 00:00:00', '2024-01-01 00:00:00')"
))
db.execute(text(
    "INSERT INTO card_events (card_id, event_type, event_date, created_at) "
    "VALUES (1, 'opened', '2024-01-01', '2024-01-01 00:00:00')"
))
db.commit()
"""


# ── Chain integrity ────────────────────────────────────────────────────────


def test_single_head():
    """A branched chain silently skips migrations on upgrade."""
    heads = ScriptDirectory.from_config(_alembic_config()).get_heads()
    assert len(heads) == 1, f"expected exactly one head, got {heads}"


def test_revision_chain_is_linear():
    script = ScriptDirectory.from_config(_alembic_config())
    down_revisions = [r.down_revision for r in script.walk_revisions()]
    assert len(down_revisions) == len(set(down_revisions)), (
        "two migrations share a down_revision — the chain has branched"
    )


# ── Fresh install ──────────────────────────────────────────────────────────


def test_fresh_upgrade_leaves_foreign_keys_enabled(db_path):
    """Regression: the cascade migration runs `PRAGMA foreign_keys=OFF` on the
    app's own pooled connection. If it is not restored, that connection goes
    back into the pool with enforcement disabled and the `connect` listener
    never fires again — so ON DELETE CASCADE is a silent no-op for the whole
    process, on precisely the boot that applies the migration.
    """
    out = _run(
        MIGRATE,
        CONNECT,
        """
        print("foreign_keys=%s" % db.execute(text("PRAGMA foreign_keys")).scalar())
        try:
            db.execute(text(
                "INSERT INTO card_events (card_id, event_type, event_date) "
                "VALUES (999999, 'opened', '2026-01-01')"
            ))
            db.commit()
            print("orphan_rejected=False")
        except Exception:
            db.rollback()
            print("orphan_rejected=True")
        """,
        db_path=db_path,
    )
    assert "foreign_keys=1" in out, f"FK enforcement off after migrate:\n{out}"
    assert "orphan_rejected=True" in out, f"orphan FK row accepted:\n{out}"


def test_no_model_drift(db_path):
    """An alembic-migrated DB must match the models exactly, or a fresh
    container and an upgraded one end up with different schemas."""
    out = _run(
        MIGRATE,
        """
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext
        from app.database import Base, engine
        import app.models  # noqa: F401

        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        print("DIFF:", diff)
        """,
        db_path=db_path,
    )
    assert "DIFF: []" in out, f"models and migrations have drifted:\n{out}"


# ── Populated database ─────────────────────────────────────────────────────


def test_cascade_migration_preserves_data(db_path):
    """Upgrading a populated DB through the batch table-rebuild must not lose rows."""
    out = _run(
        f"""
        from alembic import command
        from app.main import _get_alembic_config
        cfg = _get_alembic_config()
        command.upgrade(cfg, "{PRE_CASCADE_REVISION}")
        """,
        CONNECT,
        SEED,
        """
        command.upgrade(cfg, "head")
        for table in ("users", "profiles", "cards", "card_events"):
            n = db.execute(text("SELECT COUNT(*) FROM " + table)).scalar()
            print("%s=%s" % (table, n))
        print("card=", db.execute(text("SELECT card_name, issuer FROM cards")).first())
        """,
        db_path=db_path,
    )
    for table in ("users", "profiles", "cards", "card_events"):
        assert f"{table}=1" in out, f"{table} lost rows through the migration:\n{out}"
    assert "Test Card" in out and "Chase" in out


def test_cascade_actually_deletes_children(db_path):
    """The migration exists to make ON DELETE CASCADE real at the DB level."""
    out = _run(
        MIGRATE,
        CONNECT,
        SEED,
        """
        db.execute(text("DELETE FROM profiles WHERE id = 1"))
        db.commit()
        print("cards=%s" % db.execute(text("SELECT COUNT(*) FROM cards")).scalar())
        print("events=%s" % db.execute(text("SELECT COUNT(*) FROM card_events")).scalar())
        """,
        db_path=db_path,
    )
    assert "cards=0" in out, f"cascade did not delete cards:\n{out}"
    assert "events=0" in out, f"cascade did not delete card_events:\n{out}"


def test_leftover_alembic_tmp_does_not_destroy_data(db_path):
    """Regression: if the container died between `DROP TABLE profiles` and the
    rename, `_alembic_tmp_profiles` holds the ONLY copy of the rows. Dropping it
    unconditionally deletes user data *and* still leaves the migration failing,
    so `restart: unless-stopped` crash-loops over an already-empty database.
    """
    _run(
        f"""
        from alembic import command
        from app.main import _get_alembic_config
        command.upgrade(_get_alembic_config(), "{PRE_CASCADE_REVISION}")
        """,
        CONNECT,
        SEED,
        db_path=db_path,
    )

    # Simulate a crash mid batch-rebuild of `profiles`: batch mode creates the
    # temp table with the FULL DDL (constraints included), copies rows, drops the
    # original, then renames. Reproduce that faithfully and die before the rename.
    conn = sqlite3.connect(db_path)
    ddl = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='profiles'"
    ).fetchone()[0]
    tmp_ddl = ddl.replace("profiles", "_alembic_tmp_profiles", 1)
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute(tmp_ddl)
    conn.execute("INSERT INTO _alembic_tmp_profiles SELECT * FROM profiles")
    conn.execute("DROP TABLE profiles")
    conn.commit()
    conn.close()

    out = _run(
        MIGRATE,
        CONNECT,
        """
        print("profiles=%s" % db.execute(text("SELECT COUNT(*) FROM profiles")).scalar())
        print("name=%s" % db.execute(text("SELECT name FROM profiles")).scalar())
        """,
        db_path=db_path,
    )
    assert "profiles=1" in out, f"profile rows destroyed by tmp-table cleanup:\n{out}"
    assert "name=Primary" in out


def test_benefit_cents_migration_round_trip(db_path):
    """benefit_amount / amount_used moved from whole dollars to cents: upgrade
    multiplies every row by 100, downgrade divides it back."""
    out = _run(
        """
        from alembic import command
        from app.main import _get_alembic_config
        cfg = _get_alembic_config()
        command.upgrade(cfg, "d1a7c3e9f042")
        """,
        CONNECT,
        SEED,
        """
        # C: a legacy value at the old $99,999,999 cap is clamped to $999,999.
        for name, amount, used in (("A", 15, 10), ("B", 300, 0), ("C", 99_999_999, 50_000_000)):
            db.execute(text(
                "INSERT INTO card_benefits (card_id, benefit_name, benefit_amount, frequency, "
                "reset_type, from_template, retired, user_modified, amount_used, benefit_type, created_at) "
                "VALUES (1, :n, :a, 'monthly', 'calendar', 0, 0, 0, :u, 'credit', '2024-01-01 00:00:00')"
            ), {"n": name, "a": amount, "u": used})
        db.commit()
        rows = "SELECT benefit_name, benefit_amount, amount_used FROM card_benefits ORDER BY benefit_name"
        command.upgrade(cfg, "a4c9e2b7d153")
        print("up=%s" % db.execute(text(rows)).all())
        db.commit()
        command.downgrade(cfg, "d1a7c3e9f042")
        print("down=%s" % db.execute(text(rows)).all())
        """,
        db_path=db_path,
    )
    assert "up=[('A', 1500, 1000), ('B', 30000, 0), ('C', 99999900, 99999900)]" in out, out
    assert "down=[('A', 15, 10), ('B', 300, 0), ('C', 999999, 999999)]" in out, out


# Value: protects=the cents migration's SQL runs on Postgres (x100, /100, clamp under int32);
# fails_when=the UPDATE uses SQLite-only SQL or the clamp is dropped (int32 overflow);
# why_new=the subprocess harness above is SQLite-only, but hosted Postgres DBs run this
# upgrade on cold start; seam=none; no_claim=alembic env/stamping on Postgres (runs the
# revision's upgrade/downgrade on a TEMP card_benefits table that shadows the real one)
def test_benefit_cents_migration_on_postgres():
    import importlib.util

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    from tests.conftest import engine

    if engine.dialect.name != "postgresql":
        pytest.skip("needs TEST_DATABASE_URL pointing at Postgres")
    path = os.path.join(BACKEND_DIR, "alembic", "versions", "a4c9e2b7d153_benefit_amounts_to_cents.py")
    spec = importlib.util.spec_from_file_location("cents_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    rows = "SELECT benefit_amount, amount_used FROM card_benefits ORDER BY id"
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text(
                "CREATE TEMP TABLE card_benefits "
                "(id serial, benefit_amount integer NOT NULL, amount_used integer NOT NULL)"
            ))
            conn.execute(text(
                "INSERT INTO card_benefits (benefit_amount, amount_used) "
                "VALUES (15, 10), (300, 0), (99999999, 50000000)"
            ))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                assert conn.execute(text(rows)).all() == [(1500, 1000), (30000, 0), (99999900, 99999900)]
                migration.downgrade()
                assert conn.execute(text(rows)).all() == [(15, 10), (300, 0), (999999, 999999)]
        finally:
            trans.rollback()


PLAID_SEED = """
db.execute(text(
    "INSERT INTO card_benefits (card_id, benefit_name, benefit_amount, frequency, "
    "reset_type, from_template, retired, user_modified, amount_used, benefit_type, created_at) "
    "VALUES (1, 'Uber', 1500, 'monthly', 'calendar', 0, 0, 0, 0, 'credit', '2024-01-01 00:00:00')"
))
db.execute(text(
    "INSERT INTO plaid_items (user_id, profile_id, item_id, access_token_enc, status, created_at) "
    "VALUES (1, 1, 'item-1', :tok, 'ok', '2024-01-01 00:00:00')"
), {"tok": b"ciphertext"})
db.execute(text(
    "INSERT INTO plaid_transactions (plaid_item_id, transaction_id, card_id, kind, name, amount, "
    "posted_date, applied_benefit_id, applied_amount, event_id, created_at) "
    "VALUES (1, 'tx-1', 1, 'credit', 'uber', 1500, '2024-02-01', 1, 1500, 1, '2024-02-02 00:00:00')"
))
db.execute(text(
    "INSERT INTO plaid_credit_rules (card_id, benefit_id, pattern, created_at) "
    "VALUES (1, 1, 'uber', '2024-02-02 00:00:00')"
))
db.commit()
"""


# Value: protects=the Plaid migration adds its column to `cards` without the SQLite batch
# rebuild that cascade-deletes child rows, and downgrade removes everything it added;
# fails_when=the column is added with batch_alter_table, or downgrade leaves a table behind;
# why_new=first migration since b62f8a03d1e5 to touch the cards table; seam=none
def test_plaid_migration_round_trip_keeps_card_data(db_path):
    out = _run(
        """
        from alembic import command
        from sqlalchemy import inspect
        from app.main import _get_alembic_config
        cfg = _get_alembic_config()
        command.upgrade(cfg, "a4c9e2b7d153")
        """,
        CONNECT,
        SEED,
        """
        db.close()
        command.upgrade(cfg, "b7e4f1c9a2d8")
        db = SessionLocal()
        count = "SELECT (SELECT count(*) FROM cards), (SELECT count(*) FROM card_events)"
        print("up=%s" % (db.execute(text(count)).one(),))
        print("link=%s" % db.execute(text("SELECT plaid_account_id FROM cards")).scalar())
        db.close()
        command.downgrade(cfg, "a4c9e2b7d153")
        db = SessionLocal()
        print("down=%s" % (db.execute(text(count)).one(),))
        insp = inspect(db.get_bind())
        print("tables=%s" % sorted(t for t in insp.get_table_names() if t.startswith("plaid")))
        print("column=%s" % ("plaid_account_id" in [c["name"] for c in insp.get_columns("cards")]))
        """,
        db_path=db_path,
    )
    assert "up=(1, 1)" in out, out
    assert "link=None" in out, out
    assert "down=(1, 1)" in out, out
    assert "tables=[]" in out, out
    assert "column=False" in out, out


# Value: protects=cards linked under 1.6.0 keep syncing after the upgrade;
# fails_when=c3d9a5e8f217 adds plaid_item_id without backfilling it;
# why_new=new backfill; seam=none
def test_plaid_item_id_migration_backfills_linked_cards(db_path):
    out = _run(
        """
        from alembic import command
        from app.main import _get_alembic_config
        cfg = _get_alembic_config()
        command.upgrade(cfg, "b7e4f1c9a2d8")
        """,
        CONNECT,
        SEED,
        PLAID_SEED,
        """
        db.execute(text("UPDATE cards SET plaid_account_id = 'acct-1'"))
        db.commit()
        db.close()
        command.upgrade(cfg, "head")
        db = SessionLocal()
        print("item=%s" % db.execute(text("SELECT plaid_item_id FROM cards")).scalar())
        """,
        db_path=db_path,
    )
    assert "item=1" in out, out


# Value: protects=the database itself enforces the design's delete rules (D4 unique link,
# D6 event SET NULL, D8 rule cascade, ledger SET NULL on benefit, item cascade on profile);
# fails_when=an ondelete clause or the unique index is missing from the migration;
# why_new=new tables; seam=none
def test_plaid_tables_enforce_unique_link_and_delete_rules(db_path):
    out = _run(
        MIGRATE,
        CONNECT,
        SEED,
        PLAID_SEED,
        """
        from sqlalchemy.exc import IntegrityError
        db.execute(text(
            "INSERT INTO cards (profile_id, card_name, issuer, card_type, status, "
            "annual_fee_user_modified, spend_reminder_enabled, signup_bonus_earned, created_at, updated_at) "
            "VALUES (1, 'Second', 'Amex', 'personal', 'active', 0, 0, 0, "
            "'2024-01-01 00:00:00', '2024-01-01 00:00:00')"
        ))
        db.commit()
        print("nulls_ok=%s" % db.execute(text("SELECT count(*) FROM cards WHERE plaid_account_id IS NULL")).scalar())
        try:
            db.execute(text("UPDATE cards SET plaid_account_id = 'acct-1'"))
            db.commit()
            print("dup=allowed")
        except IntegrityError:
            db.rollback()
            print("dup=rejected")

        tx = "SELECT applied_benefit_id, event_id FROM plaid_transactions"
        db.execute(text("DELETE FROM card_events WHERE id = 1"))
        db.execute(text("DELETE FROM card_benefits WHERE id = 1"))
        db.commit()
        print("tx=%s" % (db.execute(text(tx)).one(),))
        print("rules=%s" % db.execute(text("SELECT count(*) FROM plaid_credit_rules")).scalar())
        db.execute(text("DELETE FROM profiles WHERE id = 1"))
        db.commit()
        left = "SELECT (SELECT count(*) FROM plaid_items), (SELECT count(*) FROM plaid_transactions)"
        print("after_profile=%s" % (db.execute(text(left)).one(),))
        """,
        db_path=db_path,
    )
    assert "nulls_ok=2" in out, out
    assert "dup=rejected" in out, out
    assert "tx=(None, None)" in out, out
    assert "rules=0" in out, out
    assert "after_profile=(0, 0)" in out, out


# Value: protects=the Plaid migration's DDL runs on Postgres, where hosted databases apply
# it on cold start; fails_when=a statement is SQLite-only or downgrade misses an object;
# why_new=the subprocess harness above is SQLite-only; seam=none; no_claim=alembic
# env/stamping on Postgres (runs the revision's downgrade then upgrade inside a
# rolled-back transaction on the model-built test database)
def test_plaid_migration_on_postgres():
    import importlib.util

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    from tests.conftest import engine

    if engine.dialect.name != "postgresql":
        pytest.skip("needs TEST_DATABASE_URL pointing at Postgres")
    path = os.path.join(BACKEND_DIR, "alembic", "versions", "b7e4f1c9a2d8_add_plaid_tables.py")
    spec = importlib.util.spec_from_file_location("plaid_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    def plaid_objects(conn):
        insp = inspect(conn)
        tables = sorted(t for t in insp.get_table_names() if t.startswith("plaid"))
        indexes = {i["name"]: i["unique"] for i in insp.get_indexes("cards")}
        return tables, indexes.get("ix_cards_plaid_account_id")

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            with Operations.context(MigrationContext.configure(conn)):
                migration.downgrade()
                assert plaid_objects(conn) == ([], None)
                migration.upgrade()
                assert plaid_objects(conn) == (
                    ["plaid_credit_rules", "plaid_items", "plaid_transactions"], True,
                )
        finally:
            trans.rollback()


def test_mcp_migration_on_postgres():
    import importlib.util

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    from tests.conftest import engine

    if engine.dialect.name != "postgresql":
        pytest.skip("needs TEST_DATABASE_URL pointing at Postgres")
    def load(name):
        path = os.path.join(BACKEND_DIR, "alembic", "versions", name)
        spec = importlib.util.spec_from_file_location(name[:-3], path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    migration = load("c6e2f8a4b913_add_mcp_grants.py")
    audit = load("a7d3e9c1f584_add_mcp_audit_log.py")  # references mcp_grants: down first, up last
    oauth = load("c8e2a5f1d794_add_mcp_oauth.py")  # adds columns to mcp_grants: down before both

    def mcp_objects(conn):
        insp = inspect(conn)
        if "mcp_grants" not in insp.get_table_names():
            return None
        return {i["name"]: i["unique"] for i in insp.get_indexes("mcp_grants")}

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            with Operations.context(MigrationContext.configure(conn)):
                oauth.downgrade()
                audit.downgrade()
                migration.downgrade()
                assert mcp_objects(conn) is None
                migration.upgrade()
                assert mcp_objects(conn) == {"ix_mcp_grants_token_hash": True, "ix_mcp_grants_user_id": False}
                audit.upgrade()
                insp = inspect(conn)
                # Postgres also lists the unique constraint's own index here.
                assert {i["name"] for i in insp.get_indexes("mcp_audit_log")} >= {
                    "ix_mcp_audit_log_grant_id", "ix_mcp_audit_log_user_id", "ix_mcp_audit_log_created_at"}
                assert [u["name"] for u in insp.get_unique_constraints("mcp_audit_log")] == ["uq_mcp_audit_log_grant_key"]
                oauth.upgrade()
                assert mcp_objects(conn)["ix_mcp_grants_refresh_hash"] is True
                insp = inspect(conn)
                assert {"client_id", "refresh_hash", "access_expires_at"} <= {c["name"] for c in insp.get_columns("mcp_grants")}
                assert [u["name"] for u in insp.get_unique_constraints("mcp_oauth_requests")] == ["uq_mcp_oauth_requests_code_hash"]
        finally:
            trans.rollback()


# ── Pre-Alembic (legacy) databases ─────────────────────────────────────────


def test_legacy_last_four_rename(db_path):
    """Regression: `_run_legacy_migrations` snapshots the column set once, then
    adds `last_digits` AND re-tests that stale snapshot for the rename — so it
    renames onto a column that now exists, SQLite raises `duplicate column
    name`, and the app can never start again.
    """
    # Build the schema as of the initial release, then strip Alembic's marker —
    # that is exactly what a pre-Alembic database looks like on first upgrade.
    _run(
        """
        from alembic import command
        from app.main import _get_alembic_config
        command.upgrade(_get_alembic_config(), "8abde7989620")
        """,
        db_path=db_path,
    )

    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        ALTER TABLE cards RENAME COLUMN last_digits TO last_four;
        DROP TABLE alembic_version;
        """
    )
    conn.execute(
        "INSERT INTO users (username, role, is_active, created_at) "
        "VALUES ('u1', 'admin', 1, '2024-01-01 00:00:00')"
    )
    conn.execute(
        "INSERT INTO profiles (user_id, name, created_at) "
        "VALUES (1, 'Primary', '2024-01-01 00:00:00')"
    )
    conn.execute(
        "INSERT INTO cards (profile_id, card_name, issuer, card_type, status, last_four, "
        "annual_fee_user_modified, spend_reminder_enabled, signup_bonus_earned, created_at, updated_at) "
        "VALUES (1, 'Legacy Card', 'Amex', 'personal', 'active', '1234', "
        "0, 0, 0, '2024-01-01 00:00:00', '2024-01-01 00:00:00')"
    )
    conn.commit()
    conn.close()

    out = _run(
        MIGRATE,
        CONNECT,
        """
        print("last_digits=%s" % db.execute(text("SELECT last_digits FROM cards")).scalar())
        """,
        db_path=db_path,
    )
    assert "last_digits=1234" in out, f"legacy last_four data was not migrated:\n{out}"


def test_newer_database_reports_actionable_error(db_path):
    """Rolling the image back with a newer DB must fail with an explanation,
    not an opaque `Can't locate revision` crash-loop."""
    _run(MIGRATE, db_path=db_path)

    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE alembic_version SET version_num = 'ffffffffffff'")
    conn.commit()
    conn.close()

    out = _run(
        """
        import logging
        logging.basicConfig(level=logging.ERROR)
        from app.main import _run_alembic_migrations
        try:
            _run_alembic_migrations()
            print("RESULT: no error raised")
        except Exception as e:
            print("RESULT:", type(e).__name__, e)
        """,
        db_path=db_path,
    )
    assert "newer version" in out.lower(), (
        "expected an actionable 'database was created by a newer version' message, got:\n" + out
    )


def test_migrations_do_not_silence_application_logging(db_path):
    """Regression: alembic's env.py called `fileConfig(...)` without
    `disable_existing_loggers=False`, whose default is True. Migrations run
    inside application startup, so every already-created `app.*` logger was
    switched OFF for the life of the process — silencing template load errors,
    OAuth failures, and the open-mode bootstrap token an operator has to read
    out of the container logs to use the app at all.
    """
    out = _run(
        """
        import logging
        logging.basicConfig(level=logging.INFO)
        probe = logging.getLogger("app.services.bootstrap_token")
        assert not probe.disabled, "probe logger already disabled before migrating"
        """,
        MIGRATE,
        """
        print("disabled_after_migrate=%s" % probe.disabled)
        """,
        db_path=db_path,
    )
    assert "disabled_after_migrate=False" in out, (
        "application loggers were disabled by the migration run:\n" + out
    )


# Value: protects=a8f3c1d6e925 creates benefit_usage_periods with its benefit_id index and downgrade drops both; fails_when=the index is skipped or downgrade leaves the table behind; why_new=new migration; seam=none; no_claim=Postgres run of this revision
def test_benefit_usage_periods_migration_round_trip(db_path):
    out = _run(
        """
        from alembic import command
        from sqlalchemy import inspect
        from app.main import _get_alembic_config
        from app.database import engine
        cfg = _get_alembic_config()
        command.upgrade(cfg, "a8f3c1d6e925")
        insp = inspect(engine)
        print("up_table=%s" % ("benefit_usage_periods" in insp.get_table_names()))
        print("up_index=%s" % [i["name"] for i in insp.get_indexes("benefit_usage_periods")])
        command.downgrade(cfg, "e4b7d2a9c610")
        print("down_table=%s" % ("benefit_usage_periods" in inspect(engine).get_table_names()))
        """,
        db_path=db_path,
    )
    assert "up_table=True" in out, out
    assert "ix_benefit_usage_periods_benefit_id" in out, out
    assert "down_table=False" in out, out


# Value: protects=the mcp_grants migration leaves card data alone on SQLite and its downgrade
# removes the table; fails_when=the migration rebuilds an existing table or downgrade leaves
# mcp_grants behind; why_new=only the Postgres run covered c6e2f8a4b913; seam=none
def test_mcp_migration_round_trip_keeps_card_data(db_path):
    out = _run(
        """
        from alembic import command
        from sqlalchemy import inspect
        from app.main import _get_alembic_config
        cfg = _get_alembic_config()
        command.upgrade(cfg, "b9d4f2e6a1c3")
        """,
        CONNECT,
        SEED,
        """
        db.close()
        count = "SELECT (SELECT count(*) FROM cards), (SELECT count(*) FROM card_events)"
        command.upgrade(cfg, "c6e2f8a4b913")
        db = SessionLocal()
        print("up=%s" % (db.execute(text(count)).one(),))
        print("has=%s" % ("mcp_grants" in inspect(db.get_bind()).get_table_names()))
        db.close()
        command.downgrade(cfg, "b9d4f2e6a1c3")
        db = SessionLocal()
        print("down=%s" % (db.execute(text(count)).one(),))
        print("gone=%s" % ("mcp_grants" not in inspect(db.get_bind()).get_table_names()))
        """,
        db_path=db_path,
    )
    assert "up=(1, 1)" in out, out
    assert "has=True" in out, out
    assert "down=(1, 1)" in out, out
    assert "gone=True" in out, out
