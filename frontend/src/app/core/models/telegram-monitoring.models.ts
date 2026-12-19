import { FreshnessStatus } from './market.models';

export type TelegramOriginStatus = 'LIVE' | 'MOCK' | 'STALE' | 'FAILED';

export interface TelegramMonitorStartRequest {
  collection: string;
  poll_interval_seconds?: number;
  page_limit?: number;
  max_pages_per_poll?: number;
}

export interface TelegramMonitorStatus {
  source_code: string;
  desired_state: 'RUNNING' | 'STOPPED';
  worker_status: 'STOPPED' | 'STARTING' | 'RUNNING' | 'STOPPING' | 'ERROR' | 'RATE_LIMITED';
  worker_running: boolean;
  connection_state: string;
  is_connected: boolean;
  account_label: string | null;
  collection_target: string;
  poll_interval_seconds: number;
  page_limit: number;
  max_pages_per_poll: number;
  freshness_ttl_seconds: number | null;
  freshness_policy_status: 'CONFIGURED' | 'UNKNOWN_FRESHNESS_POLICY';
  last_connected_at: string | null;
  last_poll_started_at: string | null;
  last_poll_finished_at: string | null;
  last_poll_duration_ms: number | null;
  last_response_latency_ms: number | null;
  last_listing_observed_at: string | null;
  last_pages_processed: number;
  last_total_available_count: number | null;
  last_error_code: string | null;
  last_error_message: string | null;
  retry_after_seconds: number | null;
  total_polls_completed: number;
  total_errors: number;
  total_live_listings: number;
  fresh_live_listings: number;
  stale_live_listings: number;
  total_observations: number;
  latest_cycle_id: number | null;
  latest_cycle_status: string | null;
  latest_cycle_received: number;
  latest_cycle_created: number;
  latest_cycle_updated: number;
  latest_cycle_duplicates_skipped: number;
}

export interface TelegramPollPageItem {
  id: number;
  ingestion_run_id: number | null;
  page_index: number;
  offset_used: string;
  next_offset_present: boolean;
  status: string;
  records_received: number;
  records_accepted: number;
  records_rejected: number;
  records_created: number;
  records_updated: number;
  duplicates_skipped: number;
  observations_recorded: number;
  latency_ms: number;
  error_message: string | null;
  created_at: string;
}

export interface TelegramPollCycleItem {
  id: number;
  source_code: string;
  collection_target: string;
  status: string;
  connection_state: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  avg_latency_ms: number | null;
  pages_processed: number;
  total_available_count: number | null;
  exhausted: boolean;
  truncated_by_safety_cap: boolean;
  records_received: number;
  records_accepted: number;
  records_rejected: number;
  records_created: number;
  records_updated: number;
  duplicates_skipped: number;
  observations_recorded: number;
  error_code: string | null;
  error_message: string | null;
  pages: TelegramPollPageItem[];
}

export interface PaginatedTelegramActivity {
  items: TelegramPollCycleItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface TelegramLiveListingItem {
  id: number;
  source_code: string;
  external_listing_id: string;
  gift_identity_id: number;
  collection: string;
  model: string | null;
  backdrop: string | null;
  symbol: string | null;
  gift_number: number | null;
  price: string;
  currency: string;
  status: string;
  observed_at: string;
  is_test_mock: boolean;
  freshness_status: FreshnessStatus;
  origin_status: TelegramOriginStatus;
  age_seconds: number;
}

export interface PaginatedTelegramListings {
  items: TelegramLiveListingItem[];
  total: number;
  page: number;
  page_size: number;
  fresh_count: number;
  stale_count: number;
}

export interface TelegramListingsQueryParams {
  search?: string;
  collection?: string;
  model?: string;
  backdrop?: string;
  symbol?: string;
  currency?: string;
  freshness?: 'ALL' | 'LIVE' | 'STALE';
  sort_by?: 'observed_at' | 'price' | 'gift_number';
  sort_order?: 'asc' | 'desc';
  page?: number;
  page_size?: number;
}

export interface TelegramListingPricePoint {
  observation_id: number;
  price: string;
  currency: string;
  source_type: string;
  observed_at: string;
}

export interface TelegramListingDetail {
  listing: TelegramLiveListingItem;
  observation_count: number;
  change_count: number | null;
  min_price: string | null;
  max_price: string | null;
  latest_price: string | null;
  trend: string;
  points: TelegramListingPricePoint[];
}
