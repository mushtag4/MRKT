import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';
import {
  BuyRuleItem,
  CrossMarketComparison,
  DryRunOpportunityItem,
  FloorPriceResponse,
  FloorsQueryParams,
  GiftCatalogResponse,
  GiftOwnershipItem,
  HealthStatus,
  IngestionRunItem,
  ListingView,
  ListingsQueryParams,
  MatchRunSummary,
  MonitoringOverview,
  PaginatedIngestionRuns,
  PaginatedListings,
  PaginatedOpportunities,
  PriceHistoryQueryParams,
  PriceHistoryResponse,
  PurchaseRecordItem,
  SourceStatusItem,
  TelegramAccountItem,
} from '../models/market.models';
import {
  KillSwitchState,
  KillSwitchUpdateRequest,
} from '../models/kill-switch.models';
import {
  PaginatedTelegramActivity,
  PaginatedTelegramListings,
  TelegramListingDetail,
  TelegramListingsQueryParams,
  TelegramMonitorStartRequest,
  TelegramMonitorStatus,
} from '../models/telegram-monitoring.models';
import { PreferencesService } from './preferences.service';

export interface ApiErrorInfo {
  status: number;
  message: string;
  detail?: string;
  code?: string;
  retryAfterSeconds?: number;
}

@Injectable({ providedIn: 'root' })
export class MrktApiService {
  private readonly http = inject(HttpClient);
  private readonly prefsService = inject(PreferencesService);

  private get baseUrl(): string {
    return this.prefsService.prefs().apiBaseUrl;
  }

  getHealth(): Observable<HealthStatus> {
    return this.http
      .get<HealthStatus>(`${this.baseUrl}/health`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getListings(query: ListingsQueryParams): Observable<PaginatedListings> {
    let params = new HttpParams();
    for (const [key, val] of Object.entries(query)) {
      if (val !== undefined && val !== null && val !== '') {
        params = params.set(key, String(val));
      }
    }
    return this.http
      .get<PaginatedListings>(`${this.baseUrl}/listings`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getListingById(listingId: number, includeMock = false): Observable<ListingView> {
    const params = new HttpParams().set('include_mock', String(includeMock));
    return this.http
      .get<ListingView>(`${this.baseUrl}/listings/${listingId}`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getFloors(query: FloorsQueryParams): Observable<FloorPriceResponse> {
    let params = new HttpParams().set('collection', query.collection.trim());
    if (query.model) params = params.set('model', query.model.trim());
    if (query.backdrop) params = params.set('backdrop', query.backdrop.trim());
    if (query.symbol) params = params.set('symbol', query.symbol.trim());
    if (query.currency) params = params.set('currency', query.currency.trim());
    if (query.source_code) params = params.set('source_code', query.source_code.trim());
    if (query.include_mock !== undefined) {
      params = params.set('include_mock', String(query.include_mock));
    }
    return this.http
      .get<FloorPriceResponse>(`${this.baseUrl}/pricing/floors`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  compareListing(
    listingId: number,
    includeMock = false,
    referenceSources?: string[],
  ): Observable<CrossMarketComparison> {
    let params = new HttpParams()
      .set('listing_id', String(listingId))
      .set('include_mock', String(includeMock));
    if (referenceSources?.length) {
      for (const src of referenceSources) {
        params = params.append('reference_sources', src);
      }
    }
    return this.http
      .get<CrossMarketComparison>(`${this.baseUrl}/pricing/compare`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getPriceHistory(query: PriceHistoryQueryParams): Observable<PriceHistoryResponse> {
    let params = new HttpParams()
      .set('gift_identity_id', String(query.gift_identity_id))
      .set('currency', query.currency);
    if (query.source_code) params = params.set('source_code', query.source_code.trim());
    if (query.listing_id !== undefined && query.listing_id !== null) {
      params = params.set('listing_id', String(query.listing_id));
    }
    if (query.from_ts) params = params.set('from_ts', query.from_ts);
    if (query.to_ts) params = params.set('to_ts', query.to_ts);
    if (query.include_mock !== undefined) {
      params = params.set('include_mock', String(query.include_mock));
    }
    if (query.limit !== undefined) params = params.set('limit', String(query.limit));

    return this.http
      .get<PriceHistoryResponse>(`${this.baseUrl}/pricing/history`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getMonitoringOverview(includeMock = false): Observable<MonitoringOverview> {
    const params = new HttpParams().set('include_mock', String(includeMock));
    return this.http
      .get<MonitoringOverview>(`${this.baseUrl}/monitoring/overview`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getMonitoringSources(): Observable<SourceStatusItem[]> {
    return this.http
      .get<SourceStatusItem[]>(`${this.baseUrl}/monitoring/sources`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getPortalsStatus(): Observable<{
    api_key_configured: boolean;
    base_url: string;
    read_only: boolean;
    connected: boolean;
    error_code: string | null;
    error_message: string | null;
    commission: string | null;
    withdrawal_fee: string | null;
    usd_course: string | null;
  }> {
    return this.http
      .get<{
        api_key_configured: boolean;
        base_url: string;
        read_only: boolean;
        connected: boolean;
        error_code: string | null;
        error_message: string | null;
        commission: string | null;
        withdrawal_fee: string | null;
        usd_course: string | null;
      }>(`${this.baseUrl}/monitoring/portals/status`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  syncPortalsCollection(collection: string): Observable<IngestionRunItem> {
    return this.http
      .post<IngestionRunItem>(`${this.baseUrl}/monitoring/portals/sync`, { collection })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getIngestionRuns(filters: {
    source_code?: string;
    status?: string;
    page?: number;
    page_size?: number;
  }): Observable<PaginatedIngestionRuns> {
    let params = new HttpParams();
    if (filters.source_code) params = params.set('source_code', filters.source_code.trim());
    if (filters.status) params = params.set('status', filters.status.trim());
    if (filters.page) params = params.set('page', String(filters.page));
    if (filters.page_size) params = params.set('page_size', String(filters.page_size));
    return this.http
      .get<PaginatedIngestionRuns>(`${this.baseUrl}/monitoring/ingestion-runs`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTelegramAccounts(): Observable<TelegramAccountItem[]> {
    return this.http
      .get<TelegramAccountItem[]>(`${this.baseUrl}/telegram-accounts`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  createTelegramAccount(payload: {
    account_code: string;
    display_name: string;
    account_label?: string | null;
    connection_state?: string;
    last_balance_amount?: string | null;
    last_balance_currency?: string | null;
  }): Observable<TelegramAccountItem> {
    return this.http
      .post<TelegramAccountItem>(`${this.baseUrl}/telegram-accounts`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  updateTelegramAccount(
    accountId: number,
    payload: {
      connection_state?: string;
      is_active?: boolean;
      last_balance_amount?: string | null;
      last_balance_currency?: string | null;
    },
  ): Observable<TelegramAccountItem> {
    return this.http
      .patch<TelegramAccountItem>(`${this.baseUrl}/telegram-accounts/${accountId}`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  startTelegramAccountLogin(payload: {
    phone_number: string;
    account_code?: string | null;
    display_name?: string | null;
  }): Observable<{ login_token: string; masked_phone: string; status: 'CODE_SENT' }> {
    return this.http
      .post<{ login_token: string; masked_phone: string; status: 'CODE_SENT' }>(
        `${this.baseUrl}/telegram-accounts/auth/start`,
        payload,
      )
      .pipe(catchError((err) => this.handleError(err)));
  }

  verifyTelegramAccountLogin(payload: {
    login_token: string;
    code: string;
    password?: string | null;
    account_code?: string | null;
    display_name?: string | null;
  }): Observable<{
    status: 'CONNECTED' | 'PASSWORD_REQUIRED';
    login_token: string | null;
    account: TelegramAccountItem | null;
  }> {
    return this.http
      .post<{
        status: 'CONNECTED' | 'PASSWORD_REQUIRED';
        login_token: string | null;
        account: TelegramAccountItem | null;
      }>(`${this.baseUrl}/telegram-accounts/auth/verify`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  reconnectTelegramAccount(accountId: number): Observable<TelegramAccountItem> {
    return this.http
      .post<TelegramAccountItem>(`${this.baseUrl}/telegram-accounts/${accountId}/reconnect`, {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  refreshTelegramAccountBalance(accountId: number): Observable<TelegramAccountItem> {
    return this.http
      .post<TelegramAccountItem>(`${this.baseUrl}/telegram-accounts/${accountId}/refresh-balance`, {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  disconnectTelegramAccount(accountId: number): Observable<TelegramAccountItem> {
    return this.http
      .post<TelegramAccountItem>(`${this.baseUrl}/telegram-accounts/${accountId}/disconnect`, {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  deleteTelegramAccount(accountId: number): Observable<void> {
    return this.http
      .delete<void>(`${this.baseUrl}/telegram-accounts/${accountId}`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getGiftCatalog(query: {
    collection_id?: number | null;
    collection_ids?: number[];
    collection?: string | null;
    model?: string | null;
    backdrop?: string | null;
    symbol?: string | null;
    gift_number?: number | null;
    attribute_filters?: Record<string, string[]>;
    currency?: string | null;
    source_code?: string;
  }): Observable<GiftCatalogResponse> {
    let params = new HttpParams();
    if (query.collection_id !== undefined && query.collection_id !== null) {
      params = params.set('collection_id', String(query.collection_id));
    }
    if (query.collection_ids && query.collection_ids.length > 0) {
      params = params.set('collection_ids', query.collection_ids.join(','));
    }
    if (query.collection) params = params.set('collection', query.collection.trim());
    if (query.model) params = params.set('model', query.model.trim());
    if (query.backdrop) params = params.set('backdrop', query.backdrop.trim());
    if (query.symbol) params = params.set('symbol', query.symbol.trim());
    if (query.gift_number !== undefined && query.gift_number !== null) {
      params = params.set('gift_number', String(query.gift_number));
    }
    if (query.attribute_filters && Object.keys(query.attribute_filters).length > 0) {
      params = params.set('attribute_filters_json', JSON.stringify(query.attribute_filters));
    }
    if (query.currency) params = params.set('currency', query.currency.trim());
    if (query.source_code) params = params.set('source_code', query.source_code.trim());
    return this.http
      .get<GiftCatalogResponse>(`${this.baseUrl}/opportunities/gift-catalog`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getBuyRules(): Observable<BuyRuleItem[]> {
    return this.http
      .get<BuyRuleItem[]>(`${this.baseUrl}/opportunities/rules`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  createBuyRule(payload: {
    name: string;
    currency: string;
    max_buy_price: string;
    min_discount_pct: string;
    min_expected_profit: string;
    min_roi_pct?: string;
    transaction_cost?: string;
    collection?: string | null;
    collection_id?: number | null;
    collection_ids?: number[];
    model?: string | null;
    backdrop?: string | null;
    symbol?: string | null;
    gift_number?: number | null;
    attribute_filters?: Record<string, string[]>;
    allowed_account_ids: number[];
    require_known_fees: boolean;
    allow_mock: boolean;
  }): Observable<BuyRuleItem> {
    return this.http
      .post<BuyRuleItem>(`${this.baseUrl}/opportunities/rules`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  updateBuyRule(
    ruleId: number,
    payload: {
      name?: string;
      currency?: string;
      max_buy_price?: string;
      min_discount_pct?: string;
      min_expected_profit?: string;
      min_roi_pct?: string;
      collection_ids?: number[];
      attribute_filters?: Record<string, string[]>;
      allowed_account_ids?: number[];
      require_known_fees?: boolean;
      is_active?: boolean;
    },
  ): Observable<BuyRuleItem> {
    return this.http
      .patch<BuyRuleItem>(`${this.baseUrl}/opportunities/rules/${ruleId}`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  cloneBuyRule(ruleId: number, name?: string): Observable<BuyRuleItem> {
    return this.http
      .post<BuyRuleItem>(`${this.baseUrl}/opportunities/rules/${ruleId}/clone`, name ? { name } : {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  getPurchases(accountId?: number): Observable<PurchaseRecordItem[]> {
    let params = new HttpParams();
    if (accountId !== undefined) params = params.set('account_id', String(accountId));
    return this.http
      .get<PurchaseRecordItem[]>(`${this.baseUrl}/purchases`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getOwnerships(accountId?: number): Observable<GiftOwnershipItem[]> {
    let params = new HttpParams();
    if (accountId !== undefined) params = params.set('account_id', String(accountId));
    return this.http
      .get<GiftOwnershipItem[]>(`${this.baseUrl}/ownerships`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  updateManualSale(
    ownershipId: number,
    payload: {
      status: string;
      manual_sale_price?: string | null;
      manual_sale_currency?: string | null;
      notes?: string | null;
    },
  ): Observable<GiftOwnershipItem> {
    return this.http
      .patch<GiftOwnershipItem>(`${this.baseUrl}/ownerships/${ownershipId}`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  evaluateOpportunity(payload: {
    rule_id: number;
    listing_id: number;
    include_mock: boolean;
  }): Observable<DryRunOpportunityItem> {
    return this.http
      .post<DryRunOpportunityItem>(`${this.baseUrl}/opportunities/evaluate`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  runOpportunitiesMatch(payload?: {
    rule_id?: number | null;
    source_code?: string | null;
    include_mock?: boolean;
  }): Observable<MatchRunSummary> {
    return this.http
      .post<MatchRunSummary>(`${this.baseUrl}/opportunities/match`, payload ?? {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  getOpportunities(filters: {
    rule_id?: number;
    decision?: string;
    include_mock?: boolean;
    page?: number;
    page_size?: number;
  }): Observable<PaginatedOpportunities> {
    let params = new HttpParams();
    if (filters.rule_id !== undefined) params = params.set('rule_id', String(filters.rule_id));
    if (filters.decision) params = params.set('decision', filters.decision);
    if (filters.include_mock !== undefined) params = params.set('include_mock', String(filters.include_mock));
    if (filters.page) params = params.set('page', String(filters.page));
    if (filters.page_size) params = params.set('page_size', String(filters.page_size));
    return this.http
      .get<PaginatedOpportunities>(`${this.baseUrl}/opportunities`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getKillSwitchState(): Observable<KillSwitchState> {
    return this.http
      .get<KillSwitchState>(`${this.baseUrl}/opportunities/kill-switch`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  updateKillSwitch(payload: KillSwitchUpdateRequest): Observable<KillSwitchState> {
    return this.http
      .put<KillSwitchState>(`${this.baseUrl}/opportunities/kill-switch`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTelegramMonitorStatus(): Observable<TelegramMonitorStatus> {
    return this.http
      .get<TelegramMonitorStatus>(`${this.baseUrl}/monitoring/telegram/status`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  startTelegramMonitor(payload: TelegramMonitorStartRequest): Observable<TelegramMonitorStatus> {
    return this.http
      .post<TelegramMonitorStatus>(`${this.baseUrl}/monitoring/telegram/start`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  stopTelegramMonitor(): Observable<TelegramMonitorStatus> {
    return this.http
      .post<TelegramMonitorStatus>(`${this.baseUrl}/monitoring/telegram/stop`, {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  reconnectTelegramMonitor(): Observable<TelegramMonitorStatus> {
    return this.http
      .post<TelegramMonitorStatus>(`${this.baseUrl}/monitoring/telegram/reconnect`, {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTelegramCollections(): Observable<string[]> {
    return this.http
      .get<string[]>(`${this.baseUrl}/monitoring/telegram/collections`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTelegramActivity(filters: {
    status?: string;
    page?: number;
    page_size?: number;
  }): Observable<PaginatedTelegramActivity> {
    let params = new HttpParams();
    if (filters.status) params = params.set('status', filters.status.trim());
    if (filters.page) params = params.set('page', String(filters.page));
    if (filters.page_size) params = params.set('page_size', String(filters.page_size));
    return this.http
      .get<PaginatedTelegramActivity>(`${this.baseUrl}/monitoring/telegram/activity`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTelegramLiveListings(query: TelegramListingsQueryParams): Observable<PaginatedTelegramListings> {
    let params = new HttpParams();
    for (const [key, val] of Object.entries(query)) {
      if (val !== undefined && val !== null && val !== '') {
        params = params.set(key, String(val));
      }
    }
    return this.http
      .get<PaginatedTelegramListings>(`${this.baseUrl}/monitoring/telegram/listings`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTelegramListingDetail(listingId: number): Observable<TelegramListingDetail> {
    return this.http
      .get<TelegramListingDetail>(`${this.baseUrl}/monitoring/telegram/listings/${listingId}`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  private handleError(error: HttpErrorResponse): Observable<never> {
    let info: ApiErrorInfo;
    if (error.status === 0) {
      info = {
        status: 0,
        message: 'تعذر الاتصال بخادم Backend المحلي. تأكد من تشغيل FastAPI على المنفذ المحدد.',
      };
    } else {
      const rawDetail =
        typeof error.error === 'object' && error.error?.detail ? error.error.detail : undefined;
      let code: string | undefined;
      let detail: string | undefined;
      if (rawDetail && typeof rawDetail === 'object') {
        const detailObj = rawDetail as { code?: unknown; message?: unknown };
        if (typeof detailObj.code === 'string') {
          code = detailObj.code;
        }
        if (typeof detailObj.message === 'string') {
          detail = detailObj.message;
        }
      } else if (rawDetail !== undefined) {
        detail = String(rawDetail);
      } else {
        detail = error.message;
      }

      const retryHeader = error.headers?.get('Retry-After');
      const parsedRetry = retryHeader ? Number.parseInt(retryHeader, 10) : NaN;
      const retryAfterSeconds = Number.isFinite(parsedRetry) && parsedRetry > 0 ? parsedRetry : undefined;

      info = {
        status: error.status,
        message:
          error.status === 422
            ? 'رفض الخادم معاملات الطلب (422).'
            : error.status === 404
              ? 'العنصر المطلوب غير موجود (404).'
              : `خطأ من الخادم (${error.status}).`,
        detail,
        code,
        retryAfterSeconds,
      };
    }
    return throwError(() => info);
  }
}
