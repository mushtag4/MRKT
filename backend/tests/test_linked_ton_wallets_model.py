"""PostgreSQL model and constraint tests for LinkedTonWallet (P8-T1.4-B Step 1)."""

from collections.abc import Generator
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import engine
from app.modules.users.models import User
from app.modules.wallets.models import LinkedTonWallet


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


def _create_user(db: Session, username: str) -> User:
    user = User(
        username=username,
        email=f"{username}@mrkt.local",
        password_hash="argon2id$test_hash_placeholder",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _make_wallet(
    user_id: int,
    *,
    public_address: str = "0:" + ("ab" * 32),
    workchain: int = 0,
    chain_id: int = -239,
    wallet_version: str = "wallet_v4r2",
    is_active: bool = True,
    unlinked_at: datetime | None = None,
) -> LinkedTonWallet:
    now = datetime.now(timezone.utc)
    return LinkedTonWallet(
        user_id=user_id,
        public_address=public_address,
        workchain=workchain,
        chain_id=chain_id,
        wallet_version=wallet_version,
        wallet_app="tonkeeper",
        public_key="cd" * 32,
        state_init_hash="ef" * 32,
        ton_proof_verified_at=now,
        is_active=is_active,
        unlinked_at=unlinked_at,
    )


def test_linked_ton_wallet_schema_has_no_custodial_secret_columns() -> None:
    cols = set(LinkedTonWallet.__table__.columns.keys())
    forbidden = {"private_key", "seed_phrase", "mnemonic", "secret_key"}
    assert cols.isdisjoint(forbidden)


def test_user_can_link_multiple_distinct_active_wallets_and_networks(db_session: Session) -> None:
    user = _create_user(db_session, "multi_wallet_user")
    w1 = _make_wallet(user.id, public_address="0:" + ("11" * 32), chain_id=-239, wallet_version="wallet_v3r2")
    w2 = _make_wallet(user.id, public_address="0:" + ("22" * 32), chain_id=-239, wallet_version="wallet_v4r2")
    w3 = _make_wallet(user.id, public_address="0:" + ("11" * 32), chain_id=-3, wallet_version="wallet_v5r1")
    db_session.add_all([w1, w2, w3])
    db_session.flush()

    rows = db_session.scalars(
        select(LinkedTonWallet).where(LinkedTonWallet.user_id == user.id)
    ).all()
    assert len(rows) == 3


def test_active_wallet_cannot_be_linked_to_multiple_users_on_same_network(db_session: Session) -> None:
    user_a = _create_user(db_session, "ton_user_a")
    user_b = _create_user(db_session, "ton_user_b")
    addr = "0:" + ("33" * 32)

    db_session.add(_make_wallet(user_a.id, public_address=addr, chain_id=-239))
    db_session.flush()

    with db_session.begin_nested():
        db_session.add(_make_wallet(user_b.id, public_address=addr, chain_id=-239))
        with pytest.raises(IntegrityError):
            db_session.flush()


def test_wallet_can_be_relinked_after_unlink_preserving_history(db_session: Session) -> None:
    user_a = _create_user(db_session, "relink_user_a")
    user_b = _create_user(db_session, "relink_user_b")
    addr = "0:" + ("44" * 32)

    wallet_a = _make_wallet(user_a.id, public_address=addr, chain_id=-239)
    db_session.add(wallet_a)
    db_session.flush()

    # Unlink from User A
    wallet_a.is_active = False
    wallet_a.unlinked_at = datetime.now(timezone.utc)
    db_session.flush()

    # Re-link same (public_address, chain_id) to User B
    wallet_b = _make_wallet(user_b.id, public_address=addr, chain_id=-239)
    db_session.add(wallet_b)
    db_session.flush()

    all_rows = db_session.scalars(
        select(LinkedTonWallet).where(LinkedTonWallet.public_address == addr)
    ).all()
    assert len(all_rows) == 2
    assert sum(1 for r in all_rows if r.is_active) == 1


def test_postgresql_check_constraints_and_fk_restrict(db_session: Session) -> None:
    user = _create_user(db_session, "constraint_user")
    now = datetime.now(timezone.utc)

    # Invalid chain_id
    with db_session.begin_nested():
        db_session.add(_make_wallet(user.id, chain_id=999))
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Invalid workchain
    with db_session.begin_nested():
        db_session.add(_make_wallet(user.id, workchain=1))
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Invalid wallet_version
    with db_session.begin_nested():
        db_session.add(_make_wallet(user.id, wallet_version="wallet_tg"))
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Active wallet with unlinked_at set -> rejected
    with db_session.begin_nested():
        db_session.add(_make_wallet(user.id, is_active=True, unlinked_at=now))
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Inactive wallet without unlinked_at -> rejected
    with db_session.begin_nested():
        db_session.add(_make_wallet(user.id, is_active=False, unlinked_at=None))
        with pytest.raises(IntegrityError):
            db_session.flush()

    # Valid wallet + ON DELETE RESTRICT on users.id
    db_session.add(_make_wallet(user.id, public_address="0:" + ("55" * 32)))
    db_session.flush()
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(delete(User).where(User.id == user.id))
            db_session.flush()
