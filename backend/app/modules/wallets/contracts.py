"""Wallet adapter contracts (non-custodial; no private keys or seed phrases)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


class CustodialViolationError(ValueError):
    """Raised if private keys or seed phrases are ever passed to wallet contracts."""


@dataclass(frozen=True, slots=True)
class WalletSessionDTO:
    """Public wallet connection metadata."""

    wallet_app: str
    public_address: str
    chain: str
    connected: bool


@dataclass(frozen=True, slots=True)
class TransactionSignRequestDTO:
    """Unsigned transaction payload sent to user wallet via TON Connect."""

    valid_until: int
    destination_address: str
    amount_ton: Decimal
    payload_boc: str | None = None


class WalletAdapter(ABC):
    """Non-custodial wallet adapter contract."""

    @abstractmethod
    def get_public_balance_ton(self, public_address: str) -> Decimal:
        """Read public on-chain TON balance without private keys."""

    @abstractmethod
    def build_sign_request(
        self,
        destination_address: str,
        amount_ton: Decimal,
        valid_until: int,
        payload_boc: str | None = None,
    ) -> TransactionSignRequestDTO:
        """Construct an unsigned TON Connect request for user-side approval."""
