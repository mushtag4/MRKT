"""TON Connect / Keeper non-custodial wallet adapter."""

from decimal import Decimal

import httpx

from app.modules.wallets.contracts import (
    TransactionSignRequestDTO,
    WalletAdapter,
)

NANOTON_PER_TON = Decimal("1000000000")
DEFAULT_RPC_TIMEOUT_SECONDS = 5.0


def parse_non_negative_nanotons(raw_result: object) -> int:
    """Strictly parse Toncenter balance result as a non-negative integer."""
    if isinstance(raw_result, bool):
        raise ValueError("Invalid boolean balance result from TON RPC.")
    if isinstance(raw_result, int):
        if raw_result < 0:
            raise ValueError("Negative balance result from TON RPC.")
        return raw_result
    if isinstance(raw_result, str):
        cleaned = raw_result.strip()
        if not cleaned.isdigit():
            raise ValueError("Non-integer balance result from TON RPC.")
        return int(cleaned)
    raise ValueError("Unsupported balance result type from TON RPC.")


class TonConnectWalletAdapter(WalletAdapter):
    """Non-custodial Keeper / TON Connect adapter.

    - Reads public on-chain balances via TON RPC (e.g., Toncenter).
    - Builds unsigned transaction payloads for client-side TON Connect signing.
    - Never performs unattended backend signing or handles private keys.
    """

    def __init__(
        self,
        rpc_base_url: str = "https://toncenter.com/api/v2",
        http_client: httpx.Client | None = None,
        timeout_seconds: float = DEFAULT_RPC_TIMEOUT_SECONDS,
    ) -> None:
        self._rpc_base_url = rpc_base_url.rstrip("/")
        self._client = http_client
        self._timeout_seconds = float(timeout_seconds)

    def get_public_balance_nanotons(
        self,
        public_address: str,
        *,
        timeout: float | None = None,
    ) -> int:
        """Query TON RPC getAddressBalance and return strictly validated nanotons."""
        if self._client is None:
            raise RuntimeError("http_client must be provided to query TON RPC.")
        effective_timeout = float(timeout if timeout is not None else self._timeout_seconds)
        response = self._client.get(
            f"{self._rpc_base_url}/getAddressBalance",
            params={"address": public_address},
            timeout=effective_timeout,
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise RuntimeError("TON RPC returned a non-ok payload.")
        return parse_non_negative_nanotons(data.get("result"))

    def get_public_balance_ton(
        self,
        public_address: str,
        *,
        timeout: float | None = None,
    ) -> Decimal:
        nanotons = self.get_public_balance_nanotons(public_address, timeout=timeout)
        return Decimal(nanotons) / NANOTON_PER_TON

    def build_sign_request(
        self,
        destination_address: str,
        amount_ton: Decimal,
        valid_until: int,
        payload_boc: str | None = None,
    ) -> TransactionSignRequestDTO:
        if amount_ton <= Decimal("0"):
            raise ValueError("amount_ton must be positive.")
        return TransactionSignRequestDTO(
            valid_until=valid_until,
            destination_address=destination_address,
            amount_ton=amount_ton,
            payload_boc=payload_boc,
        )
