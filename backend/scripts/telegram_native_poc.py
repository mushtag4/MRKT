"""Phase 1 Recovery — Read-only Telegram Native MTProto POC CLI.

Usage:
  1) Preflight check (safe, no connection, never invents creds):
     python scripts/telegram_native_poc.py --check

  2) Generate a new SecretBox encryption key (for .env):
     python scripts/telegram_native_poc.py --generate-key

  3) One-time interactive authorized login (owner runs locally):
     python scripts/telegram_native_poc.py --login

  4) Real live fetch + PostgreSQL persistence + polling continuity test:
     python scripts/telegram_native_poc.py --fetch --collection "Plush Pepe" --polls 3 --interval 15

STRICT SAFETY:
- Read-only ONLY. Executes ZERO purchases, transfers, or account mutations.
- Never prints secrets, API hashes, login codes, or session strings.
- Returns exit code 2 (BLOCKED) when credentials or session files are absent.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import sys
import time
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.adapters.telegram_mtproto import (
    TelegramMtprotoConfig,
    TelethonMtprotoTransport,
    check_telegram_preflight_missing,
)
from app.modules.marketplaces.adapters.telegram_native import parse_tl_resale_result
from app.modules.marketplaces.adapters.telegram_session import (
    TelegramSessionError,
    generate_encryption_key,
    load_encrypted_session_file,
    save_encrypted_session_file,
)
from app.modules.marketplaces.contracts import IntegrationStatus
from app.modules.marketplaces.ingestion import MarketDataIngestionService
from app.modules.marketplaces.models import MarketDataSource, SourceStatus


def _run_check() -> int:
    settings = get_settings()
    missing = check_telegram_preflight_missing(settings)
    session_status = "MISSING"
    if settings.telegram_session_file:
        path = Path(settings.telegram_session_file).expanduser()
        if path.exists():
            try:
                load_encrypted_session_file(path, settings.telegram_session_encryption_key)
                session_status = "ENCRYPTED_FILE_VALID"
            except TelegramSessionError as exc:
                session_status = f"INVALID ({exc})"
        else:
            session_status = "FILE_NOT_FOUND"

    try:
        import telethon  # noqa: F401
        from telethon.tl.alltlobjects import LAYER

        telethon_status = f"INSTALLED (Telethon {telethon.__version__}, Layer {LAYER})"
    except ImportError:
        telethon_status = "NOT_INSTALLED"

    db_status = "UNAVAILABLE"
    try:
        eng = create_engine(settings.database_url, pool_pre_ping=True)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        db_status = f"OK (alembic={rev})"
        eng.dispose()
    except Exception as exc:
        db_status = f"UNAVAILABLE ({type(exc).__name__})"

    report = {
        "status": "READY_FOR_LIVE_PROBE" if not missing and session_status == "ENCRYPTED_FILE_VALID" else "BLOCKED",
        "telethon": telethon_status,
        "session_encryption": "PyNaCl SecretBox (xsalsa20poly1305)",
        "session_file_status": session_status,
        "database": db_status,
        "missing_requirements": missing,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["status"] == "READY_FOR_LIVE_PROBE" else 2


async def _interactive_login() -> int:
    settings = get_settings()
    missing_basic: list[str] = []
    if not settings.telegram_api_id:
        missing_basic.append("TELEGRAM_API_ID")
    if not settings.telegram_api_hash:
        missing_basic.append("TELEGRAM_API_HASH")
    if not settings.telegram_session_file:
        missing_basic.append("TELEGRAM_SESSION_FILE")
    if not settings.telegram_session_encryption_key:
        missing_basic.append("TELEGRAM_SESSION_ENCRYPTION_KEY")
    if missing_basic:
        print(
            json.dumps(
                {"status": "BLOCKED", "missing_for_login": missing_basic},
                indent=2,
            )
        )
        return 2

    from telethon import TelegramClient
    from telethon.errors import SessionPasswordNeededError
    from telethon.sessions import StringSession

    client = TelegramClient(
        StringSession(),
        int(settings.telegram_api_id),  # type: ignore[arg-type]
        str(settings.telegram_api_hash),
    )
    await client.connect()
    try:
        if not await client.is_user_authorized():
            phone = input("Authorized test account phone (+...): ").strip()
            await client.send_code_request(phone)
            code = input("Telegram login code: ").strip()
            try:
                await client.sign_in(phone=phone, code=code)
            except SessionPasswordNeededError:
                pw = getpass.getpass("2FA password (hidden): ")
                await client.sign_in(password=pw)
        session_str = client.session.save()
        saved = save_encrypted_session_file(
            str(settings.telegram_session_file),
            session_str,
            str(settings.telegram_session_encryption_key),
        )
        print(
            json.dumps(
                {"status": "OK", "encrypted_session_saved": str(saved.name)},
                indent=2,
            )
        )
        return 0
    finally:
        await client.disconnect()


async def _run_live_fetch(
    *,
    collection: str,
    polls: int,
    interval: float,
    limit: int,
    db_url: str,
    currency_preference: str | None,
) -> int:
    settings = get_settings()
    missing = check_telegram_preflight_missing(settings)
    if missing:
        print(json.dumps({"status": "BLOCKED", "missing_requirements": missing}, indent=2))
        return 2

    config = TelegramMtprotoConfig.from_settings(settings)
    transport = TelethonMtprotoTransport(config)
    engine = create_engine(db_url, pool_pre_ping=True, future=True)
    ingestion = MarketDataIngestionService()
    poll_results: list[dict[str, Any]] = []

    try:
        await transport.connect_async()
        catalog = await transport.get_star_gifts_async(hash_value=0)
        catalog_count = len(getattr(catalog, "gifts", None) or [])

        with Session(engine) as db:
            source = db.scalar(
                select(MarketDataSource).where(MarketDataSource.code == "telegram_native")
            )
            if source is None:
                source = MarketDataSource(
                    code="telegram_native",
                    name="Telegram Native Resale",
                    status=SourceStatus.ENABLED.value,
                    is_read_only=True,
                    is_enabled=True,
                )
                db.add(source)
                db.commit()
            elif source.status != SourceStatus.ENABLED.value:
                print(
                    json.dumps(
                        {
                            "status": "BLOCKED",
                            "reason": (
                                f"telegram_native source status is {source.status}; "
                                "refusing to overwrite automatically. Use an isolated DB or "
                                "explicitly enable telegram_native after owner approval."
                            ),
                        },
                        indent=2,
                    )
                )
                return 2

        for idx in range(1, polls + 1):
            started = datetime.now(timezone.utc)
            t0 = time.perf_counter()
            error_info: str | None = None
            raw_sample: list[dict[str, Any]] = []
            run_summary: dict[str, Any] = {}
            try:
                tl_result = await transport.get_resale_star_gifts_async(
                    collection=collection,
                    offset="",
                    limit=limit,
                )
                batch = parse_tl_resale_result(
                    tl_result,
                    currency_preference=currency_preference,
                    market_name="telegram_native",
                )
                raw_sample = batch.raw_records[:5]

                class _SingleBatchAdapter:
                    market_name = "telegram_native"
                    integration_status = IntegrationStatus.READY

                    def fetch_listings(self, _collection: str) -> list[Any]:
                        return batch.listings

                    def fetch_floor_prices(self, _collection: str) -> list[Any]:
                        return []

                with Session(engine) as db:
                    run = ingestion.ingest_from_adapter(
                        db=db,
                        source_code="telegram_native",
                        adapter=_SingleBatchAdapter(),  # type: ignore[arg-type]
                        collection=collection,
                        allow_mock=False,
                        commit=True,
                    )
                    stored_count = len(
                        db.scalars(
                            select(MarketListing.id).where(
                                MarketListing.is_test_mock.is_(False)
                            )
                        ).all()
                    )
                    run_summary = {
                        "run_id": run.id,
                        "status": run.status,
                        "total_available_count": batch.total_count,
                        "next_offset_present": bool(batch.next_offset),
                        "records_received": run.records_received,
                        "records_accepted": run.records_accepted,
                        "records_rejected": run.records_rejected,
                        "records_created": run.records_created,
                        "records_updated": run.records_updated,
                        "observations_recorded": run.observations_recorded,
                        "skipped_non_unique_or_unpriced": batch.skipped_count,
                        "live_listings_stored_total": stored_count,
                    }
            except Exception as exc:
                error_info = f"{type(exc).__name__}: {exc}"

            finished = datetime.now(timezone.utc)
            poll_results.append(
                {
                    "poll_index": idx,
                    "started_at": started.isoformat(),
                    "finished_at": finished.isoformat(),
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "connection_state": transport.connection_state.value,
                    "disconnect_count": transport.disconnect_count,
                    "run": run_summary,
                    "error": error_info,
                    "sample_fields": raw_sample,
                }
            )
            if idx < polls:
                await asyncio.sleep(max(5.0, interval))

        print(
            json.dumps(
                {
                    "status": "PASS" if all(p["error"] is None for p in poll_results) else "PARTIAL_OR_FAILED",
                    "catalog_gifts_count": catalog_count,
                    "collection_queried": collection,
                    "mode": "POLLING_READ_ONLY",
                    "polls": poll_results,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if all(p["error"] is None for p in poll_results) else 1
    finally:
        await transport.disconnect_async()
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="MRKT Telegram Native MTProto POC (read-only)")
    parser.add_argument("--check", action="store_true", help="Run preflight check (default).")
    parser.add_argument("--generate-key", action="store_true", help="Print a new base64 encryption key.")
    parser.add_argument("--login", action="store_true", help="Interactive local login saving encrypted session.")
    parser.add_argument("--fetch", action="store_true", help="Run live read-only fetch & polling POC.")
    parser.add_argument("--collection", default="", help="Collection title or numeric gift_id.")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--polls", type=int, default=3)
    parser.add_argument("--interval", type=float, default=15.0)
    parser.add_argument("--currency-preference", default=None, choices=["STARS", "TON"])
    parser.add_argument("--db-url", default=None, help="Optional isolated PostgreSQL URL.")
    args = parser.parse_args()

    if args.generate_key:
        print(generate_encryption_key())
        return 0
    if args.login:
        return asyncio.run(_interactive_login())
    if args.fetch:
        if not args.collection.strip():
            print(json.dumps({"status": "ERROR", "message": "--collection is required for --fetch"}))
            return 1
        settings = get_settings()
        return asyncio.run(
            _run_live_fetch(
                collection=args.collection.strip(),
                polls=max(1, args.polls),
                interval=max(5.0, args.interval),
                limit=max(1, min(args.limit, 100)),
                db_url=args.db_url or settings.database_url,
                currency_preference=args.currency_preference,
            )
        )
    return _run_check()


if __name__ == "__main__":
    raise SystemExit(main())
