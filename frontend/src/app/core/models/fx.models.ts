export type FxRateType = 'OFFICIAL_RATE' | 'MARKET_RATE';
export type FxRegion = 'SANA_A' | 'ADEN';
export type FxCurrencyVariant = 'OLD_NOTES' | 'NEW_NOTES';
export type FxSnapshotStatus =
  | 'PENDING'
  | 'APPROVED'
  | 'ACTIVE'
  | 'REJECTED'
  | 'EXPIRED'
  | 'SUPERSEDED';
export type FxProviderStatus = 'HEALTHY' | 'DEGRADED' | 'UNAVAILABLE' | 'DISABLED';
export type FxTransactionType = 'DRY_RUN' | 'PURCHASE' | 'TRANSFER' | 'LEDGER';
export type FxLinkPurpose = 'COMPARISON' | 'COST' | 'ROI' | 'SETTLEMENT';

export interface SubmitMarketRateRequest {
  base_currency: string;
  quote_currency: string;
  rate_value: string;
  region: FxRegion | null;
  currency_variant: FxCurrencyVariant | null;
  source_reference: string;
  effective_from: string;
  expires_at?: string | null;
  quoted_at?: string | null;
  supersedes_snapshot_id?: number | null;
}

export interface RejectMarketRateRequest {
  reason: string;
}

export interface FxSnapshotItem {
  snapshot_id: number;
  rate_type: FxRateType;
  base_currency: string;
  quote_currency: string;
  rate_value: string;
  region: FxRegion | null;
  currency_variant: FxCurrencyVariant | null;
  provider: string;
  source_reference: string | null;
  quoted_at: string;
  fetched_at: string;
  effective_from: string;
  expires_at: string | null;
  status: FxSnapshotStatus;
  supersedes_snapshot_id: number | null;
  created_by: number | null;
  approved_by: number | null;
  rejection_reason: string | null;
  cache_ttl_seconds: number;
}

export interface FxSnapshotListResponse {
  items: FxSnapshotItem[];
}

export interface FxActiveRateQuery {
  rate_type: FxRateType;
  base: string;
  quote: string;
  region?: FxRegion | null;
  currency_variant?: FxCurrencyVariant | null;
  max_age_seconds?: number | null;
}

export interface FxSnapshotsFilter {
  rate_type?: FxRateType | null;
  base?: string | null;
  quote?: string | null;
  region?: FxRegion | null;
  currency_variant?: FxCurrencyVariant | null;
  status?: FxSnapshotStatus | null;
  limit?: number;
}

export interface FxTransactionLinkItem {
  link_id: number;
  transaction_type: FxTransactionType;
  transaction_id: number;
  purpose: FxLinkPurpose;
  linked_at: string;
  snapshot: FxSnapshotItem;
}

export interface FxTransactionLinkListResponse {
  items: FxTransactionLinkItem[];
}

export interface FxProviderHealthItem {
  provider_code: string;
  rate_type: FxRateType;
  status: FxProviderStatus;
  region: FxRegion | null;
  currency_variant: FxCurrencyVariant | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_latency_ms: number | null;
  consecutive_failures: number;
  total_requests: number;
  total_errors: number;
  timeout_count: number;
  stale_rate_count: number;
  last_error_code: string | null;
}

export interface FxProviderHealthListResponse {
  items: FxProviderHealthItem[];
}

export const FX_SUPPORTED_CURRENCIES: readonly string[] = [
  'USD',
  'SAR',
  'YER',
  'TON',
  'STARS',
  'GRAM',
];
