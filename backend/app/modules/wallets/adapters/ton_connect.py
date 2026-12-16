"""TON Connect / Keeper non-custodial wallet adapter."""

from decimal import Decimal

import httpx

from app.modules.wallets.contracts import (
    TransactionSignRequestDTO,
    WalletAdapter,
)

NANOTON_PER_TON = Decimal("1000000000")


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
    ) -> None:
        self._rpc_base_url = rpc_base_url.rstrip("/")
        self._client = http_client

    def get_public_balance_ton(self, public_address: str) -> Decimal:
        if self._client is None:
            raise RuntimeError("http_client must be provided to query TON RPC.")
        response = self._client.get(
            f"{self._rpc_base_url}/getAddressBalance",
            params={"address": public_address},
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(f"TON RPC error: {data}")
        nanotons = Decimal(str(data["result"]))
        return nanotons / NANOTON_PER_TON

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
