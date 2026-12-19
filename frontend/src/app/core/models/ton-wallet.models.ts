/** TypeScript contracts for TON Connect wallet linking & balance reading (P8-T1 Step 1). */

export type TonChainId = -239 | -3;

export type SupportedTonWalletVersion = 'wallet_v3r2' | 'wallet_v4r2' | 'wallet_v5r1';

export interface TonChallengeRequest {
  chain_id: TonChainId;
}

export interface TonChallengeResponse {
  nonce: string;
  chain_id: TonChainId;
  ttl_seconds: number;
  expires_at: string;
}

export interface TonVerifyRequest {
  address: string;
  chain_id: TonChainId;
  account_chain_id: TonChainId;
  account_public_key?: string | null;
  wallet_state_init: string;
  timestamp: number;
  domain_value: string;
  domain_length_bytes: number;
  payload: string;
  signature: string;
  wallet_app?: string | null;
}

export interface LinkedTonWalletItem {
  id: number;
  public_address: string;
  workchain: 0 | -1;
  chain_id: TonChainId;
  wallet_version: SupportedTonWalletVersion;
  wallet_app: string | null;
  ton_proof_verified_at: string;
  is_active: boolean;
  created_at: string;
  unlinked_at: string | null;
}

export interface LinkedTonWalletListResponse {
  items: LinkedTonWalletItem[];
}

export interface TonWalletBalanceResponse {
  wallet_id: number;
  public_address: string;
  chain_id: TonChainId;
  balance_ton: string;
  balance_nanotons: string;
  fetched_at: string;
  cached: boolean;
  source: string;
}

/**
 * Non-executable, synthetic-only UI preview model aligned with backend
 * TransactionSignRequestDTO (never signed or broadcast).
 */
export interface UnsignedTransactionPreview {
  valid_until: number;
  destination_address: string;
  amount_ton: string;
  payload_boc: string | null;
  is_synthetic_preview: true;
}
