import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';
import { authInterceptor } from './core/interceptors/auth.interceptor';
import { AuthService } from './core/services/auth.service';
import { MrktApiService } from './core/services/mrkt-api.service';
import { PreferencesService } from './core/services/preferences.service';
import { ComparisonComponent } from './features/comparison/comparison.component';
import { DashboardComponent } from './features/dashboard/dashboard.component';
import { FloorsComponent } from './features/floors/floors.component';
import { HistoryComponent } from './features/history/history.component';
import { ListingsComponent } from './features/listings/listings.component';
import { MonitoringComponent } from './features/monitoring/monitoring.component';
import { OpportunitiesComponent } from './features/opportunities/opportunities.component';
import { SettingsComponent } from './features/settings/settings.component';
import { PriceChartComponent } from './shared/components/price-chart.component';

describe('MRKT Phase 04 Frontend', () => {
  beforeEach(async () => {
    localStorage.clear();
    await TestBed.configureTestingModule({
      imports: [
        App,
        DashboardComponent,
        ListingsComponent,
        FloorsComponent,
        ComparisonComponent,
        HistoryComponent,
        MonitoringComponent,
        OpportunitiesComponent,
        SettingsComponent,
        PriceChartComponent,
      ],
      providers: [
        provideRouter(routes),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    }).compileComponents();
  });

  afterEach(() => {
    TestBed.inject(HttpTestingController).verify();
  });

  it('creates App shell when authenticated and checks backend health', () => {
    const httpMock = TestBed.inject(HttpTestingController);
    const auth = TestBed.inject(AuthService);

    auth.login({ identifier: 'mrkt_admin', password: 'Password!2026' }).subscribe();
    httpMock.expectOne('/api/v1/auth/login').flush({
      access_token: 'tok-1',
      token_type: 'bearer',
      expires_in: 900,
      csrf_token: 'csrf-1',
      user: {
        id: 1,
        email: 'admin@example.com',
        username: 'mrkt_admin',
        is_active: true,
        roles: ['ADMIN'],
      },
    });

    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();

    const req = httpMock.expectOne('/api/v1/health');
    expect(req.request.method).toBe('GET');
    req.flush({ status: 'ok' });

    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('MRKT');
    expect(compiled.textContent).toContain('متصل بالنظام');
    expect(compiled.textContent).toContain('mrkt_admin');
    expect(compiled.textContent).not.toContain('محافظ TON');
    expect(compiled.textContent).not.toContain('أسعار الصرف (FX)');
  });

  it('MrktApiService calls all Phase 03.3 endpoints with expected parameters', () => {
    const api = TestBed.inject(MrktApiService);
    const httpMock = TestBed.inject(HttpTestingController);

    api.getListings({ collection: 'Pepe', page: 2, include_mock: false }).subscribe();
    const listingsReq = httpMock.expectOne((r) => r.url === '/api/v1/listings');
    expect(listingsReq.request.params.get('collection')).toBe('Pepe');
    expect(listingsReq.request.params.get('page')).toBe('2');
    listingsReq.flush({ items: [], total: 0, page: 2, page_size: 20 });

    api.getFloors({ collection: 'Pepe', model: 'Gold' }).subscribe();
    const floorsReq = httpMock.expectOne((r) => r.url === '/api/v1/pricing/floors');
    expect(floorsReq.request.params.get('collection')).toBe('Pepe');
    expect(floorsReq.request.params.get('model')).toBe('Gold');
    floorsReq.flush({
      level: 'MODEL',
      is_exploratory_indicator: true,
      collection: 'Pepe',
      model: 'Gold',
      backdrop: null,
      symbol: null,
      floors_by_source_currency: [],
      overall_min_by_currency: [],
      excluded_stale_or_invalid_count: 0,
    });

    api.compareListing(42, false).subscribe();
    const cmpReq = httpMock.expectOne((r) => r.url === '/api/v1/pricing/compare');
    expect(cmpReq.request.params.get('listing_id')).toBe('42');
    cmpReq.flush({});

    api.getPriceHistory({ gift_identity_id: 7, currency: 'TON' }).subscribe();
    const histReq = httpMock.expectOne((r) => r.url === '/api/v1/pricing/history');
    expect(histReq.request.params.get('gift_identity_id')).toBe('7');
    expect(histReq.request.params.get('currency')).toBe('TON');
    histReq.flush({ gift_identity_id: 7, currency: 'TON', series_by_source: [] });

    api.getMonitoringOverview(false).subscribe();
    httpMock.expectOne((r) => r.url === '/api/v1/monitoring/overview').flush({});

    api.getMonitoringSources().subscribe();
    httpMock.expectOne('/api/v1/monitoring/sources').flush([]);

    api.getIngestionRuns({ source_code: 'mrkt', page: 1 }).subscribe();
    const runsReq = httpMock.expectOne(
      (r) => r.url === '/api/v1/monitoring/ingestion-runs',
    );
    expect(runsReq.request.params.get('source_code')).toBe('mrkt');
    runsReq.flush({ items: [], total: 0, page: 1, page_size: 20 });
  });

  it('renders all seven feature components without errors', () => {
    const httpMock = TestBed.inject(HttpTestingController);

    // Dashboard
    const dash = TestBed.createComponent(DashboardComponent);
    dash.detectChanges();
    httpMock.expectOne('/api/v1/health').flush({ status: 'ok' });
    httpMock
      .expectOne((r) => r.url.endsWith('/monitoring/overview'))
      .flush({
        active_listings_total: 12,
        active_by_source: { mrkt: 12 },
        comparable_listings_count: 4,
        stale_excluded_count: 1,
        mock_excluded_count: 0,
        unknown_freshness_policy_sources: [],
        future_timestamp_warnings_count: 0,
        price_changes_last_24h: 8,
        recent_rejected_records: 0,
        recent_ingestion_errors: [],
      });
    httpMock
      .expectOne((r) => r.url.endsWith('/pricing/floors'))
      .flush({
        level: 'COLLECTION',
        is_exploratory_indicator: true,
        collection: 'Plush Pepe',
        model: null,
        backdrop: null,
        symbol: null,
        floors_by_source_currency: [],
        overall_min_by_currency: [],
        excluded_stale_or_invalid_count: 0,
      });

    // Listings
    const listings = TestBed.createComponent(ListingsComponent);
    listings.detectChanges();
    httpMock
      .expectOne((r) => r.url.endsWith('/listings'))
      .flush({ items: [], total: 0, page: 1, page_size: 20 });

    // Floors
    const floors = TestBed.createComponent(FloorsComponent);
    floors.detectChanges();
    httpMock
      .expectOne((r) => r.url.endsWith('/pricing/floors'))
      .flush({
        level: 'COLLECTION',
        is_exploratory_indicator: true,
        collection: 'Plush Pepe',
        model: null,
        backdrop: null,
        symbol: null,
        floors_by_source_currency: [],
        overall_min_by_currency: [],
        excluded_stale_or_invalid_count: 0,
      });

    // Comparison
    const cmp = TestBed.createComponent(ComparisonComponent);
    cmp.detectChanges();
    httpMock
      .expectOne((r) => r.url.endsWith('/listings'))
      .flush({ items: [], total: 0, page: 1, page_size: 50 });

    // History
    const hist = TestBed.createComponent(HistoryComponent);
    hist.detectChanges();
    httpMock
      .expectOne((r) => r.url.endsWith('/listings'))
      .flush({ items: [], total: 0, page: 1, page_size: 50 });

    // Monitoring
    const mon = TestBed.createComponent(MonitoringComponent);
    mon.detectChanges();
    httpMock.expectOne((r) => r.url.endsWith('/monitoring/sources')).flush([]);
    httpMock.expectOne((r) => r.url.endsWith('/monitoring/portals/status')).flush({
      api_key_configured: false,
      base_url: 'https://portal-market.com/partners',
      read_only: true,
      connected: false,
      error_code: 'PARTNER_KEY_MISSING',
      error_message: 'not configured',
      commission: null,
      withdrawal_fee: null,
      usd_course: null,
    });
    httpMock
      .expectOne((r) => r.url.endsWith('/monitoring/ingestion-runs'))
      .flush({ items: [], total: 0, page: 1, page_size: 15 });

    // Opportunities
    const opp = TestBed.createComponent(OpportunitiesComponent);
    opp.detectChanges();
    httpMock.expectOne((r) => r.url.endsWith('/telegram-accounts')).flush([]);
    httpMock.expectOne((r) => r.url.endsWith('/opportunities/rules')).flush([]);
    httpMock
      .expectOne((r) => r.url.endsWith('/opportunities/gift-catalog'))
      .flush({
        source_code: 'telegram_native',
        resolved_collection_id: null,
        resolved_collection_name: null,
        collections: [],
        models: [],
        backdrops: [],
        symbols: [],
        gift_numbers: [],
        summary: {
          matching_count: 0,
          fresh_count: 0,
          floor_price: null,
          floor_currency: null,
          price_source: null,
          last_observed_at: null,
          freshness_status: null,
          missing_fields: [],
        },
      });
    httpMock
      .expectOne((r) => r.url.endsWith('/opportunities'))
      .flush({ items: [], total: 0, page: 1, page_size: 50 });

    // Settings
    const settings = TestBed.createComponent(SettingsComponent);
    settings.detectChanges();
    settings.componentInstance.compactTables = true;
    settings.componentInstance.save();
    expect(TestBed.inject(PreferencesService).prefs().compactTables).toBe(true);
  });

  it('PriceChartComponent renders SVG polyline/path for points', () => {
    const chart = TestBed.createComponent(PriceChartComponent);
    chart.componentRef.setInput('currency', 'TON');
    chart.componentRef.setInput('points', [
      {
        observation_id: 1,
        listing_id: 10,
        price: '100.00',
        currency: 'TON',
        source_type: 'resale_listing',
        observed_at: '2026-12-17T10:00:00Z',
        is_test_mock: false,
      },
      {
        observation_id: 2,
        listing_id: 10,
        price: '125.00',
        currency: 'TON',
        source_type: 'resale_listing',
        observed_at: '2026-12-17T11:00:00Z',
        is_test_mock: false,
      },
    ]);
    chart.detectChanges();
    const svg = (chart.nativeElement as HTMLElement).querySelector('svg');
    expect(svg).toBeTruthy();
    expect(chart.componentInstance.nodes().length).toBe(2);
  });
});
