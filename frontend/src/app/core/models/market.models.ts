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
  | 'REJECTED_ROI'
  | 'REJECTED_NO_ELIGIBLE_ACCOUNT'
  | 'REJECTED_INSUFFICIENT_BALANCE'
  | 'REJECTED_ACCOUNT_CONFLICT'
  | 'REJECTED_ACCOUNT_DISCONNECTED'
  | 'REJECTED_CURRENCY'
  | 'REJECTED_STALE_DATA'
  | 'REJECTED_DUPLICATE'
  | 'REJECTED_KILL_SWITCH'
  | 'INSUFFICIENT_DATA';

export interface TelegramAccountBalanceItem {
  currency: string;
  balance_amount: string | null;
  verified_at: string | null;
  last_error: string | null;
}

export interface TelegramAccountItem {
  id: number;
  owner_user_id: number;
  account_code: string;
  display_name: string;
  account_label: string | null;
  telegram_user_id?: number | null;
  masked_phone?: string | null;
  has_encrypted_session: boolean;
  connection_state: string;
  is_active: boolean;
  last_connected_at: string | null;
  last_balance_amount: string | null;
  last_balance_currency: string | null;
  balance_verified_at: string | null;
  balances?: TelegramAccountBalanceItem[];
  is_operation_locked: boolean;
  created_at: string;
}

export interface BuyRuleAccountInfo {
  id: number;
  account_code: string;
  display_name: string;
  connection_state: string;
  is_active: boolean;
  last_balance_amount: string | null;
  last_balance_currency: string | null;
  is_operation_locked: boolean;
  is_eligible_now: boolean;
  ineligibility_reason: string | null;
}

export interface BuyRuleItem {
  id: number;
  name: string;
  collection: string | null;
  collection_ids?: number[];
  model: string | null;
  backdrop: string | null;
  symbol: string | null;
  gift_number: number | null;
  attribute_filters?: Record<string, string[]>;
  allowed_account_ids: number[];
  allowed_account_codes: string[];
  allowed_accounts?: BuyRuleAccountInfo[];
  currency: string;
  max_buy_price: string;
  min_discount_pct: string;
  min_expected_profit: string;
  min_roi_pct: string;
  transaction_cost: string;
  conversion_cost: string;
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
  selected_account_id: number | null;
  selected_account_code: string | null;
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
  collection?: string | null;
  model?: string | null;
  backdrop?: string | null;
  symbol?: string | null;
  gift_number?: number | null;
  source_code?: string | null;
  observed_at?: string | null;
  telegram_emoji?: string | null;
}

export interface MatchRunSummary {
  checked: number;
  created: number;
  updated: number;
  approved: number;
  rejected: number;
  insufficient_data: number;
  errors: number;
  error_details: string[];
}

export interface CatalogCollectionOption {
  id: number;
  slug: string;
  name: string;
  listing_count: number;
  fresh_count?: number;
  floor_price?: string | null;
  floor_currency?: string | null;
  last_observed_at?: string | null;
  freshness_status?: string | null;
  telegram_gift_id?: number | null;
  telegram_emoji?: string | null;
}

export interface CatalogAttributeOption {
  value: string;
  listing_count: number;
  floor_price?: string | null;
  floor_currency?: string | null;
  telegram_id?: number | null;
  emoji?: string | null;
  center_color?: string | null;
  edge_color?: string | null;
  pattern_color?: string | null;
  text_color?: string | null;
  rarity_permille?: number | null;
}

export interface CatalogAttributeGroup {
  key: string;
  tl_type: string;
  display_label: string;
  supports_multi_select: boolean;
  options: CatalogAttributeOption[];
}

export interface CatalogTraitOption {
  value: string;
  listing_count: number;
  floor_price?: string | null;
  floor_currency?: string | null;
}

export interface CatalogGiftNumberOption {
  gift_number: number;
  listing_id: number;
  price: string;
  currency: string;
  observed_at: string;
}

export interface CatalogSummary {
  matching_count: number;
  fresh_count: number;
  floor_price: string | null;
  floor_currency: string | null;
  price_source: string | null;
  last_observed_at: string | null;
  freshness_status: string | null;
  missing_fields: string[];
}

export interface GiftCatalogResponse {
  source_code: string;
  resolved_collection_id: number | null;
  resolved_collection_name: string | null;
  collections: CatalogCollectionOption[];
  attributes?: CatalogAttributeGroup[];
  models: CatalogTraitOption[];
  backdrops: CatalogTraitOption[];
  symbols: CatalogTraitOption[];
  gift_numbers: CatalogGiftNumberOption[];
  summary: CatalogSummary;
}

export interface PurchaseRecordItem {
  id: number;
  rule_id: number;
  rule_name: string;
  opportunity_id: number | null;
  account_id: number;
  account_code: string;
  listing_id: number;
  source_code: string;
  external_listing_id: string;
  purchase_price: string;
  fees_paid: string;
  total_cost: string;
  currency: string;
  status: string;
  failure_reason: string | null;
  reconciled_at: string | null;
  executed_at: string;
}

export interface GiftOwnershipItem {
  id: number;
  account_id: number;
  account_code: string;
  purchase_record_id: number;
  gift_identity_id: number;
  collection: string;
  model: string | null;
  backdrop: string | null;
  symbol: string | null;
  gift_number: number | null;
  acquisition_cost: string;
  currency: string;
  status: 'OWNED' | 'LISTED_MANUAL' | 'SOLD_MANUAL' | 'TRANSFERRED';
  manual_sale_price: string | null;
  manual_sale_currency: string | null;
  sold_at: string | null;
  acquired_at: string;
  notes: string | null;
}

export interface PaginatedOpportunities {
  items: DryRunOpportunityItem[];
  total: number;
  page: number;
  page_size: number;
}
