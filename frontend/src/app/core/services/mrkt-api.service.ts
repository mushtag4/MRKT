import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, throwError } from 'rxjs';
import {
  BuyRuleItem,
  CrossMarketComparison,
  DryRunOpportunityItem,
  FloorPriceResponse,
  FloorsQueryParams,
  HealthStatus,
  ListingView,
  ListingsQueryParams,
  MonitoringOverview,
  PaginatedIngestionRuns,
  PaginatedListings,
  PaginatedOpportunities,
  PriceHistoryQueryParams,
  PriceHistoryResponse,
  SimulatedWalletItem,
  SourceStatusItem,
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
import {
  FxActiveRateQuery,
  FxProviderHealthListResponse,
  FxSnapshotItem,
  FxSnapshotListResponse,
  FxSnapshotsFilter,
  FxTransactionLinkListResponse,
  FxTransactionType,
  RejectMarketRateRequest,
  SubmitMarketRateRequest,
} from '../models/fx.models';
import {
  LinkedTonWalletItem,
  LinkedTonWalletListResponse,
  TonChallengeRequest,
  TonChallengeResponse,
  TonVerifyRequest,
  TonWalletBalanceResponse,
} from '../models/ton-wallet.models';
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

  getWallets(): Observable<SimulatedWalletItem[]> {
    return this.http
      .get<SimulatedWalletItem[]>(`${this.baseUrl}/opportunities/wallets`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  createWallet(payload: {
    code: string;
    name: string;
    role: string;
    currency: string;
    max_budget: string;
  }): Observable<SimulatedWalletItem> {
    return this.http
      .post<SimulatedWalletItem>(`${this.baseUrl}/opportunities/wallets`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getBuyRules(): Observable<BuyRuleItem[]> {
    return this.http
      .get<BuyRuleItem[]>(`${this.baseUrl}/opportunities/rules`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  createBuyRule(payload: {
    name: string;
    wallet_id: number;
    currency: string;
    max_buy_price: string;
    min_discount_pct: string;
    min_expected_profit: string;
    collection?: string | null;
    require_known_fees: boolean;
    allow_mock: boolean;
  }): Observable<BuyRuleItem> {
    return this.http
      .post<BuyRuleItem>(`${this.baseUrl}/opportunities/rules`, payload)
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

  createTonChallenge(payload: TonChallengeRequest): Observable<TonChallengeResponse> {
    return this.http
      .post<TonChallengeResponse>(`${this.baseUrl}/wallets/ton/challenge`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  verifyTonWallet(payload: TonVerifyRequest): Observable<LinkedTonWalletItem> {
    return this.http
      .post<LinkedTonWalletItem>(`${this.baseUrl}/wallets/ton/verify`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  listTonWallets(options?: {
    include_inactive?: boolean;
    user_id?: number;
  }): Observable<LinkedTonWalletListResponse> {
    let params = new HttpParams();
    if (options?.include_inactive !== undefined) {
      params = params.set('include_inactive', String(options.include_inactive));
    }
    if (options?.user_id !== undefined) {
      params = params.set('user_id', String(options.user_id));
    }
    return this.http
      .get<LinkedTonWalletListResponse>(`${this.baseUrl}/wallets/ton/`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  unlinkTonWallet(walletId: number): Observable<LinkedTonWalletItem> {
    return this.http
      .delete<LinkedTonWalletItem>(`${this.baseUrl}/wallets/ton/${walletId}`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getTonWalletBalance(walletId: number): Observable<TonWalletBalanceResponse> {
    return this.http
      .get<TonWalletBalanceResponse>(`${this.baseUrl}/wallets/ton/${walletId}/balance`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  submitFxMarketRate(payload: SubmitMarketRateRequest): Observable<FxSnapshotItem> {
    return this.http
      .post<FxSnapshotItem>(`${this.baseUrl}/fx/market-rates`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  approveFxMarketRate(snapshotId: number): Observable<FxSnapshotItem> {
    return this.http
      .post<FxSnapshotItem>(`${this.baseUrl}/fx/market-rates/${snapshotId}/approve`, {})
      .pipe(catchError((err) => this.handleError(err)));
  }

  rejectFxMarketRate(
    snapshotId: number,
    payload: RejectMarketRateRequest,
  ): Observable<FxSnapshotItem> {
    return this.http
      .post<FxSnapshotItem>(`${this.baseUrl}/fx/market-rates/${snapshotId}/reject`, payload)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getActiveFxRate(query: FxActiveRateQuery): Observable<FxSnapshotItem> {
    let params = new HttpParams()
      .set('rate_type', query.rate_type)
      .set('base', query.base.trim().toUpperCase())
      .set('quote', query.quote.trim().toUpperCase());
    if (query.region) {
      params = params.set('region', query.region);
    }
    if (query.currency_variant) {
      params = params.set('currency_variant', query.currency_variant);
    }
    if (query.max_age_seconds !== undefined && query.max_age_seconds !== null) {
      params = params.set('max_age_seconds', String(query.max_age_seconds));
    }
    return this.http
      .get<FxSnapshotItem>(`${this.baseUrl}/fx/rates/active`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getFxSnapshots(filter: FxSnapshotsFilter = {}): Observable<FxSnapshotListResponse> {
    let params = new HttpParams();
    if (filter.rate_type) params = params.set('rate_type', filter.rate_type);
    if (filter.base) params = params.set('base', filter.base.trim().toUpperCase());
    if (filter.quote) params = params.set('quote', filter.quote.trim().toUpperCase());
    if (filter.region) params = params.set('region', filter.region);
    if (filter.currency_variant) params = params.set('currency_variant', filter.currency_variant);
    if (filter.status) params = params.set('status', filter.status);
    if (filter.limit !== undefined) params = params.set('limit', String(filter.limit));
    return this.http
      .get<FxSnapshotListResponse>(`${this.baseUrl}/fx/snapshots`, { params })
      .pipe(catchError((err) => this.handleError(err)));
  }

  getFxTransactionLinks(
    txType: FxTransactionType,
    txRef: number,
  ): Observable<FxTransactionLinkListResponse> {
    return this.http
      .get<FxTransactionLinkListResponse>(`${this.baseUrl}/fx/transactions/${txType}/${txRef}`)
      .pipe(catchError((err) => this.handleError(err)));
  }

  getFxProvidersHealth(): Observable<FxProviderHealthListResponse> {
    return this.http
      .get<FxProviderHealthListResponse>(`${this.baseUrl}/fx/providers/health`)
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
