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
import { PreferencesService } from './preferences.service';

export interface ApiErrorInfo {
  status: number;
  message: string;
  detail?: string;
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

  private handleError(error: HttpErrorResponse): Observable<never> {
    let info: ApiErrorInfo;
    if (error.status === 0) {
      info = {
        status: 0,
        message: 'تعذر الاتصال بخادم Backend المحلي. تأكد من تشغيل FastAPI على المنفذ المحدد.',
      };
    } else {
      const detail =
        typeof error.error === 'object' && error.error?.detail
          ? String(error.error.detail)
          : error.message;
      info = {
        status: error.status,
        message:
          error.status === 422
            ? 'رفض الخادم معاملات الطلب (422).'
            : error.status === 404
              ? 'العنصر المطلوب غير موجود (404).'
              : `خطأ من الخادم (${error.status}).`,
        detail,
      };
    }
    return throwError(() => info);
  }
}
