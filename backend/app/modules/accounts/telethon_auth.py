"""Secure Telethon interactive login (Phone -> OTP -> optional 2FA) for independent operational accounts.

STRICT ISOLATION:
- Never reads, writes, or shares `TELEGRAM_SESSION_FILE` used by `TelegramMonitoringManager` (`@ki_g_19`).
- Uses isolated in-memory `StringSession` per operational account, encrypted with PyNaCl SecretBox
  before persistence in `telegram_accounts.encrypted_session`.
- Never logs phone numbers, OTP codes, 2FA passwords, API hashes, or session strings.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import re
from typing import Literal, Protocol
from uuid import uuid4

from app.core.config import Settings


class TelegramAccountAuthError(RuntimeError):
    """Base error for operational Telegram account authentication."""


class TwoFactorPasswordRequiredError(TelegramAccountAuthError):
    """Raised when Telegram requires Two-Step Verification (2FA) password."""


class InvalidVerificationCodeError(TelegramAccountAuthError):
    """Raised when the OTP code is invalid or expired."""


class InvalidTwoFactorPasswordError(TelegramAccountAuthError):
    """Raised when the 2FA password is invalid."""


class TelegramAuthRateLimitError(TelegramAccountAuthError):
    """Raised when Telegram returns FloodWaitError."""

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(0, int(retry_after_seconds))
        super().__init__(f"Telegram rate limit: retry after {self.retry_after_seconds}s")


@dataclass(frozen=True, slots=True)
class TelegramBalanceSnapshot:
    """Verified per-currency balance snapshot returned by Telethon (STARS / TON)."""

    currency: Literal["STARS", "TON"]
    amount: Decimal | None
    verified_at: datetime | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class TelegramAuthIdentity:
    """Verified Telegram account identity returned after successful sign-in or reconnect."""

    telegram_user_id: int
    username: str | None
    display_name: str
    session_string: str


class TelethonClientDriverProtocol(Protocol):
    """Abstract Telethon driver for testability and strict session isolation."""

    async def send_code(self, *, api_id: int, api_hash: str, phone: str) -> tuple[str, str]: ...

    async def verify_code(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
        phone: str,
        code: str,
        phone_code_hash: str,
        password: str | None = None,
    ) -> TelegramAuthIdentity: ...

    async def check_session(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
    ) -> tuple[bool, str, str | None]: ...


class RealTelethonClientDriver:
    """Real Telethon StringSession driver (strictly isolated from monitoring session files)."""

    async def send_code(self, *, api_id: int, api_hash: str, phone: str) -> tuple[str, str]:
        from telethon import TelegramClient
        from telethon.errors import FloodWaitError
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(), api_id, api_hash, timeout=20)
        try:
            await client.connect()
            sent = await client.send_code_request(phone)
            return str(sent.phone_code_hash), str(client.session.save())
        except FloodWaitError as exc:
            raise TelegramAuthRateLimitError(exc.seconds) from exc
        except Exception as exc:
            raise TelegramAccountAuthError(f"Failed to send verification code: {type(exc).__name__}") from exc
        finally:
            await client.disconnect()

    async def verify_code(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
        phone: str,
        code: str,
        phone_code_hash: str,
        password: str | None = None,
    ) -> TelegramAuthIdentity:
        from telethon import TelegramClient
        from telethon.errors import (
            FloodWaitError,
            PasswordHashInvalidError,
            PhoneCodeExpiredError,
            PhoneCodeInvalidError,
            SessionPasswordNeededError,
        )
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(session_string), api_id, api_hash, timeout=20)
        try:
            await client.connect()
            try:
                await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
            except SessionPasswordNeededError as exc:
                if not password:
                    raise TwoFactorPasswordRequiredError(
                        "Two-Step Verification password is required."
                    ) from exc
                await client.sign_in(password=password)
            me = await client.get_me()
            if me is None or getattr(me, "id", None) is None:
                raise TelegramAccountAuthError("Telegram sign-in succeeded but user identity unavailable.")
            username = getattr(me, "username", None)
            first_name = getattr(me, "first_name", None) or ""
            last_name = getattr(me, "last_name", None) or ""
            full_name = f"{first_name} {last_name}".strip() or (f"@{username}" if username else f"TG-{me.id}")
            return TelegramAuthIdentity(
                telegram_user_id=int(me.id),
                username=f"@{username}" if username and not str(username).startswith("@") else username,
                display_name=full_name,
                session_string=str(client.session.save()),
            )
        except TwoFactorPasswordRequiredError:
            raise
        except (PhoneCodeInvalidError, PhoneCodeExpiredError) as exc:
            raise InvalidVerificationCodeError("Verification code is invalid or expired.") from exc
        except PasswordHashInvalidError as exc:
            raise InvalidTwoFactorPasswordError("Two-Step Verification password is incorrect.") from exc
        except FloodWaitError as exc:
            raise TelegramAuthRateLimitError(exc.seconds) from exc
        except TelegramAccountAuthError:
            raise
        except Exception as exc:
            raise TelegramAccountAuthError(f"Telegram sign-in failed: {type(exc).__name__}") from exc
        finally:
            await client.disconnect()

    async def check_session(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
    ) -> tuple[bool, str, str | None]:
        from telethon import TelegramClient
        from telethon.errors import AuthKeyUnregisteredError, FloodWaitError, SessionRevokedError
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(session_string), api_id, api_hash, timeout=15)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                return False, "SESSION_EXPIRED", None
            me = await client.get_me()
            username = getattr(me, "username", None) if me is not None else None
            label = f"@{username}" if username and not str(username).startswith("@") else username
            return True, "CONNECTED", label
        except (AuthKeyUnregisteredError, SessionRevokedError):
            return False, "SESSION_EXPIRED", None
        except FloodWaitError:
            return False, "RATE_LIMITED", None
        except Exception:
            return False, "AUTH_ERROR", None
        finally:
            await client.disconnect()

    async def fetch_account_balances(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
    ) -> dict[str, TelegramBalanceSnapshot]:
        """Fetch real STARS and TON balances independently via Telegram GetStarsStatusRequest."""
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from telethon.tl.functions.payments import GetStarsStatusRequest
        from telethon.tl.types import InputPeerSelf

        client = TelegramClient(StringSession(session_string), api_id, api_hash, timeout=15)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                return {
                    "STARS": TelegramBalanceSnapshot("STARS", None, None, "SESSION_EXPIRED"),
                    "TON": TelegramBalanceSnapshot("TON", None, None, "SESSION_EXPIRED"),
                }

            results: dict[str, TelegramBalanceSnapshot] = {}

            # 1. Fetch STARS balance independently
            try:
                stars_res = await client(GetStarsStatusRequest(peer=InputPeerSelf(), ton=False))
                bal = getattr(stars_res, "balance", None)
                if bal is None:
                    results["STARS"] = TelegramBalanceSnapshot("STARS", None, None, "EMPTY_BALANCE_RESPONSE")
                else:
                    whole = Decimal(str(getattr(bal, "amount", 0) or 0))
                    nanos = Decimal(str(getattr(bal, "nanos", 0) or 0))
                    stars_amount = (whole + (nanos / Decimal("1000000000"))).quantize(Decimal("0.000000001"))
                    results["STARS"] = TelegramBalanceSnapshot(
                        "STARS", stars_amount, datetime.now(timezone.utc), None
                    )
            except Exception as exc:
                results["STARS"] = TelegramBalanceSnapshot("STARS", None, None, type(exc).__name__)

            # 2. Fetch TON balance independently (amount is in nanotons)
            try:
                ton_res = await client(GetStarsStatusRequest(peer=InputPeerSelf(), ton=True))
                bal = getattr(ton_res, "balance", None)
                if bal is None:
                    results["TON"] = TelegramBalanceSnapshot("TON", None, None, "EMPTY_BALANCE_RESPONSE")
                else:
                    nanotons = Decimal(str(getattr(bal, "amount", 0) or 0))
                    ton_amount = (nanotons / Decimal("1000000000")).quantize(Decimal("0.000000001"))
                    results["TON"] = TelegramBalanceSnapshot(
                        "TON", ton_amount, datetime.now(timezone.utc), None
                    )
            except Exception as exc:
                results["TON"] = TelegramBalanceSnapshot("TON", None, None, type(exc).__name__)

            return results
        except Exception as exc:
            err = type(exc).__name__
            return {
                "STARS": TelegramBalanceSnapshot("STARS", None, None, err),
                "TON": TelegramBalanceSnapshot("TON", None, None, err),
            }
        finally:
            await client.disconnect()


async def fetch_account_balances(
    *,
    api_id: int,
    api_hash: str,
    session_string: str,
) -> dict[str, TelegramBalanceSnapshot]:
    """Module-level helper delegating to the active TelethonClientDriver."""
    return await get_telethon_client_driver().fetch_account_balances(
        api_id=api_id,
        api_hash=api_hash,
        session_string=session_string,
    )


def normalize_phone_number(raw_phone: str) -> str:
    cleaned = re.sub(r"[\s\-()]+", "", raw_phone.strip())
    if not re.fullmatch(r"\+\d{7,16}", cleaned):
        raise ValueError("Phone number must be in international format starting with '+' (e.g. +9665XXXXXXXX).")
    return cleaned


def mask_phone_number(normalized_phone: str) -> str:
    if len(normalized_phone) <= 6:
        return normalized_phone[:2] + "****"
    return normalized_phone[:4] + ("*" * (len(normalized_phone) - 6)) + normalized_phone[-2:]


def hash_phone_number(normalized_phone: str) -> str:
    return hashlib.sha256(f"mrkt_tg_phone:{normalized_phone}".encode("utf-8")).hexdigest()


@dataclass(slots=True)
class PendingTelegramLogin:
    login_token: str
    owner_user_id: int
    phone: str
    masked_phone: str
    phone_hash: str
    phone_code_hash: str
    pending_session_string: str
    account_code: str | None
    display_name: str | None
    expires_at: datetime


class TelegramAccountLoginStore:
    """In-memory short-TTL store for pending OTP/2FA login challenges."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._items: dict[str, PendingTelegramLogin] = {}

    def _purge_expired(self, now: datetime) -> None:
        expired = [k for k, v in self._items.items() if v.expires_at <= now]
        for k in expired:
            del self._items[k]

    async def create(
        self,
        *,
        owner_user_id: int,
        phone: str,
        masked_phone: str,
        phone_hash: str,
        phone_code_hash: str,
        pending_session_string: str,
        account_code: str | None,
        display_name: str | None,
        ttl_seconds: int = 600,
    ) -> PendingTelegramLogin:
        now = datetime.now(timezone.utc)
        async with self._lock:
            self._purge_expired(now)
            token = uuid4().hex
            entry = PendingTelegramLogin(
                login_token=token,
                owner_user_id=owner_user_id,
                phone=phone,
                masked_phone=masked_phone,
                phone_hash=phone_hash,
                phone_code_hash=phone_code_hash,
                pending_session_string=pending_session_string,
                account_code=account_code,
                display_name=display_name,
                expires_at=now + timedelta(seconds=ttl_seconds),
            )
            self._items[token] = entry
            return entry

    async def get_for_user(self, login_token: str, owner_user_id: int) -> PendingTelegramLogin | None:
        now = datetime.now(timezone.utc)
        async with self._lock:
            self._purge_expired(now)
            item = self._items.get(login_token)
            if item is None or item.owner_user_id != owner_user_id:
                return None
            return item

    async def consume(self, login_token: str) -> None:
        async with self._lock:
            self._items.pop(login_token, None)


_LOGIN_STORE = TelegramAccountLoginStore()
_DRIVER: TelethonClientDriverProtocol = RealTelethonClientDriver()


def get_telegram_login_store() -> TelegramAccountLoginStore:
    return _LOGIN_STORE


def get_telethon_client_driver() -> TelethonClientDriverProtocol:
    return _DRIVER


def set_telethon_client_driver(driver: TelethonClientDriverProtocol) -> None:
    global _DRIVER
    _DRIVER = driver


def require_telethon_api_credentials(settings: Settings) -> tuple[int, str, str]:
    if not settings.telegram_api_id or not settings.telegram_api_hash or not settings.telegram_api_hash.strip():
        raise TelegramAccountAuthError("TELEGRAM_API_ID and TELEGRAM_API_HASH must be configured.")
    if not settings.telegram_session_encryption_key or not settings.telegram_session_encryption_key.strip():
        raise TelegramAccountAuthError("TELEGRAM_SESSION_ENCRYPTION_KEY must be configured.")
    return (
        int(settings.telegram_api_id),
        settings.telegram_api_hash.strip(),
        settings.telegram_session_encryption_key.strip(),
    )
