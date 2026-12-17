export type FreshnessStatus =
  | 'FRESH'
  | 'STALE'
  | 'UNKNOWN_FRESHNESS_POLICY'
  | 'FUTURE_TIMESTAMP';

export type ComparisonStatus =
  | 'COMPARABLE'
  | 'CURRENCY_MISMATCH'
  | 'NO_REFERENCE_DATA'
  | 'CANDIDATE_STALE'
  | 'PARTIAL_ATTRIBUTES'
  | 'UNKNOWN_FRESHNESS_POLICY'
  | 'FUTURE_TIMESTAMP'
  | 'CANDIDATE_UNAVAILABLE';

export interface HealthStatus {
  status: string;
  service?: string;
  environment?: string;
  database?: string;
  redis?: string;
}

export interface ListingView {
  id: number;
  source_code: string;
  source_status: string;
  external_listing_id: string;
  gift_identity_id: number;
  collection: string;
  model: string | null;
  backdrop: string | null;
  symbol: string | null;
  gift_number: number | null;
  price: string;
  currency: string;
  fees: string | null;
  status: string;
  observed_at: string;
  expires_at: string | null;
  is_test_mock: boolean;
  freshness_status: FreshnessStatus;
  age_seconds: number;
}

export interface PaginatedListings {
  items: ListingView[];
  total: number;
  page: number;
  page_size: number;
}

export interface ListingsQueryParams {
  collection?: string;
  model?: string;
  backdrop?: string;
  symbol?: string;
  source_code?: string;
  currency?: string;
  min_price?: string;
  max_price?: string;
  status?: 'ACTIVE' | 'SOLD' | 'EXPIRED' | 'UNAVAILABLE';
  include_stale?: boolean;
  include_mock?: boolean;
  sort_by?: 'price' | 'observed_at';
  sort_order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export interface SourceCurrencyFloor {
  source_code: string;
  currency: string;
  floor_price: string;
  observed_at: string;
  listing_id: number;
  eligible_count: number;
  disclaimer: string;
}

export interface OverallCurrencyFloor {
  currency: string;
  floor_price: string;
  source_code: string;
  observed_at: string;
  listing_id: number;
  disclaimer: string;
}

export interface FloorPriceResponse {
  level: 'COLLECTION' | 'MODEL' | 'BACKDROP' | 'EXACT_IDENTITY';
  is_exploratory_indicator: boolean;
  collection: string;
  model: string | null;
  backdrop: string | null;
  symbol: string | null;
  floors_by_source_currency: SourceCurrencyFloor[];
  overall_min_by_currency: OverallCurrencyFloor[];
  excluded_stale_or_invalid_count: number;
}

export interface FloorsQueryParams {
  collection: string;
  model?: string;
  backdrop?: string;
  symbol?: string;
  currency?: string;
  source_code?: string;
  include_mock?: boolean;
}

export interface CrossMarketComparison {
  candidate_listing: ListingView;
  reference_listing: ListingView | null;
  reference_price: string | null;
  price_diff: string | null;
  discount_pct: string | null;
  currency: string;
  status: ComparisonStatus;
  warnings: string[];
}

export interface PricePoint {
  observation_id: number;
  listing_id: number | null;
  price: string;
  currency: string;
  source_type: string;
  observed_at: string;
  is_test_mock: boolean;
}

export interface SourceHistorySeries {
  source_code: string;
  source_status: string;
  listing_id: number | null;
  observation_count: number;
  change_count: number | null;
  change_count_status: 'AVAILABLE' | 'UNAVAILABLE_NO_LISTING_ID';
  min_price: string | null;
  max_price: string | null;
  latest_price: string | null;
  trend: 'UP' | 'DOWN' | 'FLAT' | 'INSUFFICIENT_DATA';
  trend_scope: 'LISTING' | 'IDENTITY_SERIES';
  points: PricePoint[];
}

export interface PriceHistoryResponse {
  gift_identity_id: number;
  currency: string;
  series_by_source: SourceHistorySeries[];
}

export interface PriceHistoryQueryParams {
  gift_identity_id: number;
  currency: string;
  source_code?: string;
  listing_id?: number | null;
  from_ts?: string;
  to_ts?: string;
  include_mock?: boolean;
  limit?: number;
}

export interface IngestionErrorSummary {
  run_id: number;
  source_code: string;
  status: string;
  started_at: string;
  error_message: string | null;
}

export interface MonitoringOverview {
  active_listings_total: number;
  active_by_source: Record<string, number>;
  comparable_listings_count: number;
  stale_excluded_count: number;
  mock_excluded_count: number;
  unknown_freshness_policy_sources: string[];
  future_timestamp_warnings_count: number;
  price_changes_last_24h: number;
  recent_rejected_records: number;
  recent_ingestion_errors: IngestionErrorSummary[];
}

export interface SourceStatusItem {
  code: string;
  name: string;
  status: string;
  is_read_only: boolean;
  freshness_policy_status: string;
  freshness_ttl_seconds: number | null;
  last_run_status: string | null;
  last_observed_at: string | null;
}

export interface IngestionRunItem {
  id: number;
  source_code: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  records_received: number;
  records_accepted: number;
  records_rejected: number;
  records_created: number;
  records_updated: number;
  observations_recorded: number;
  error_message: string | null;
  is_test_mock: boolean;
}

export interface PaginatedIngestionRuns {
  items: IngestionRunItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface UiPreferences {
  apiBaseUrl: string;
  includeMock: boolean;
  includeStale: boolean;
  defaultPageSize: number;
  compactTables: boolean;
  sidebarCollapsed: boolean;
}

export type OpportunityDecision =
  | 'APPROVED_FOR_DRY_RUN'
  | 'REJECTED_PRICE_LIMIT'
  | 'REJECTED_DISCOUNT'
  | 'REJECTED_PROFIT'
  | 'REJECTED_BUDGET'
  | 'REJECTED_CURRENCY'
  | 'REJECTED_STALE_DATA'
  | 'REJECTED_DUPLICATE'
  | 'INSUFFICIENT_DATA';

export interface SimulatedWalletItem {
  id: number;
  code: string;
  name: string;
  role: string;
  currency: string;
  max_budget: string;
  spent_dry_run: string;
  remaining_budget: string;
  is_active: boolean;
}

export interface BuyRuleItem {
  id: number;
  name: string;
  wallet_id: number;
  wallet_code: string;
  collection: string | null;
  model: string | null;
  backdrop: string | null;
  symbol: string | null;
  currency: string;
  max_buy_price: string;
  min_discount_pct: string;
  min_expected_profit: string;
  require_known_fees: boolean;
  allow_mock: boolean;
  is_active: boolean;
}

export interface DryRunOpportunityItem {
  id: number | null;
  rule_id: number;
  rule_name: string;
  listing_id: number;
  reference_listing_id: number | null;
  wallet_id: number;
  wallet_code: string;
  wallet_remaining_budget: string;
  decision: OpportunityDecision;
  currency: string;
  candidate_price: string;
  reference_price: string | null;
  price_diff: string | null;
  discount_pct: string | null;
  known_fees: string | null;
  expected_net_profit: string | null;
  expected_roi_pct: string | null;
  reasons: string[];
  is_test_mock: boolean;
  evaluated_at: string;
}

export interface PaginatedOpportunities {
  items: DryRunOpportunityItem[];
  total: number;
  page: number;
  page_size: number;
}
