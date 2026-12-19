import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { vi } from 'vitest';
import { FxProviderHealthItem, FxSnapshotItem } from './core/models/fx.models';
import { AuthService } from './core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from './core/services/mrkt-api.service';
import { FxComponent } from './features/fx/fx.component';

const MOCK_OFFICIAL: FxSnapshotItem = {
  snapshot_id: 1,
  rate_type: 'OFFICIAL_RATE',
  base_currency: 'USD',
  quote_currency: 'SAR',
  rate_value: '3.75',
  region: null,
  currency_variant: null,
  provider: 'official_stub',
  source_reference: 'ref-1',
  quoted_at: '2026-12-19T10:00:00Z',
  fetched_at: '2026-12-19T10:01:00Z',
  effective_from: '2026-12-19T10:00:00Z',
  expires_at: '2026-12-19T18:00:00Z',
  status: 'ACTIVE',
  supersedes_snapshot_id: null,
  created_by: 1,
  approved_by: 1,
  rejection_reason: null,
  cache_ttl_seconds: 900,
};

const MOCK_MARKET_PENDING: FxSnapshotItem = {
  snapshot_id: 2,
  rate_type: 'MARKET_RATE',
  base_currency: 'USD',
  quote_currency: 'YER',
  rate_value: '535.50',
  region: 'SANA_A',
  currency_variant: null,
  provider: 'manual_audited',
  source_reference: 'bulletin-1',
  quoted_at: '2026-12-19T11:00:00Z',
  fetched_at: '2026-12-19T11:00:00Z',
  effective_from: '2026-12-19T11:00:00Z',
  expires_at: '2026-12-19T14:00:00Z',
  status: 'PENDING',
  supersedes_snapshot_id: null,
  created_by: 1,
  approved_by: null,
  rejection_reason: null,
  cache_ttl_seconds: 60,
};

const MOCK_EXPIRED: FxSnapshotItem = {
  ...MOCK_MARKET_PENDING,
  snapshot_id: 3,
  rate_value: '530.00',
  region: 'ADEN',
  currency_variant: 'NEW_NOTES',
  status: 'EXPIRED',
};

const MOCK_HEALTH: FxProviderHealthItem = {
  provider_code: 'manual_audited',
  rate_type: 'MARKET_RATE',
  status: 'UNAVAILABLE',
  region: null,
  currency_variant: null,
  last_success_at: null,
  last_failure_at: null,
  last_latency_ms: null,
  consecutive_failures: 0,
  total_requests: 0,
  total_errors: 0,
  timeout_count: 0,
  stale_rate_count: 0,
  last_error_code: 'FX_RATE_MISSING',
};

describe('FxComponent (P13-01)', () => {
  function setup(roles: string[]) {
    const apiMock = {
      getFxSnapshots: vi.fn().mockReturnValue(of({ items: [MOCK_OFFICIAL, MOCK_MARKET_PENDING, MOCK_EXPIRED] })),
      getFxProvidersHealth: vi.fn().mockReturnValue(of({ items: [MOCK_HEALTH] })),
      getActiveFxRate: vi.fn().mockReturnValue(of(MOCK_OFFICIAL)),
      submitFxMarketRate: vi.fn().mockReturnValue(of(MOCK_MARKET_PENDING)),
      approveFxMarketRate: vi.fn().mockReturnValue(of({ ...MOCK_MARKET_PENDING, status: 'ACTIVE' })),
      rejectFxMarketRate: vi.fn().mockReturnValue(of({ ...MOCK_MARKET_PENDING, status: 'REJECTED' })),
    };

    const authMock = {
      hasAnyRole: vi.fn((allowed: readonly string[]) => allowed.some((r) => roles.includes(r))),
    };

    TestBed.configureTestingModule({
      imports: [FxComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: authMock },
      ],
    });

    const fixture = TestBed.createComponent(FxComponent);
    fixture.detectChanges();
    return { fixture, component: fixture.componentInstance, apiMock, authMock };
  }

  it('loads snapshots and provider health on init with RTL direction', () => {
    const { fixture, component, apiMock } = setup(['ADMIN']);
    expect(apiMock.getFxSnapshots).toHaveBeenCalledTimes(1);
    expect(apiMock.getFxProvidersHealth).toHaveBeenCalledTimes(1);
    expect(component.snapshots().length).toBe(3);
    expect(component.providersHealth()[0].status).toBe('UNAVAILABLE');
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('[dir="rtl"]')).not.toBeNull();
  });

  it('keeps OFFICIAL_RATE and MARKET_RATE lookups strictly separate', () => {
    const { component, apiMock } = setup(['ANALYST']);
    apiMock.getActiveFxRate.mockReturnValueOnce(of(MOCK_OFFICIAL));
    component.loadActiveOfficial();
    expect(apiMock.getActiveFxRate).toHaveBeenCalledWith({
      rate_type: 'OFFICIAL_RATE',
      base: 'USD',
      quote: 'SAR',
    });

    apiMock.getActiveFxRate.mockReturnValueOnce(
      throwError(() => ({
        status: 404,
        code: 'FX_VARIANT_RATE_MISSING',
        detail: 'No active variant found',
        message: 'Not found',
      }) as ApiErrorInfo),
    );
    component.marketRegion = 'SANA_A';
    component.marketVariant = 'OLD_NOTES';
    component.loadActiveMarket();
    expect(component.activeMarket()).toBeNull();
    expect(component.marketError()).toContain('FX_VARIANT_RATE_MISSING');
  });

  it('validates positive rate, distinct pair, and source reference before submitting', () => {
    const { component, apiMock } = setup(['OPERATOR']);
    component.formRate = '0';
    component.formSource = 'src';
    component.submitMarketRate();
    expect(apiMock.submitFxMarketRate).not.toHaveBeenCalled();
    expect(component.formError()).toContain('موجبة');

    component.formBase = 'USD';
    component.formQuote = 'USD';
    component.formRate = '535';
    component.submitMarketRate();
    expect(apiMock.submitFxMarketRate).not.toHaveBeenCalled();
    expect(component.formError()).toContain('مختلفة');
  });

  it('submits manual rate with null currency_variant when omitted (DEC-12-02)', () => {
    const { component, apiMock } = setup(['OPERATOR']);
    component.formBase = 'USD';
    component.formQuote = 'YER';
    component.formRate = '535.50';
    component.formRegion = 'SANA_A';
    component.formVariant = '';
    component.formSource = 'bulletin-2026-12-19';
    component.submitMarketRate();

    expect(apiMock.submitFxMarketRate).toHaveBeenCalledWith(
      expect.objectContaining({
        base_currency: 'USD',
        quote_currency: 'YER',
        rate_value: '535.50',
        region: 'SANA_A',
        currency_variant: null,
        source_reference: 'bulletin-2026-12-19',
      }),
    );
    expect(component.feedback()?.type).toBe('success');
  });

  it('enforces RBAC flags for ANALYST, OPERATOR, and ADMIN (DEC-12-01)', () => {
    const analyst = setup(['ANALYST']);
    expect(analyst.component.canSubmit()).toBe(false);
    expect(analyst.component.canApprove()).toBe(false);

    TestBed.resetTestingModule();
    const operator = setup(['OPERATOR']);
    expect(operator.component.canSubmit()).toBe(true);
    expect(operator.component.canApprove()).toBe(false);

    TestBed.resetTestingModule();
    const admin = setup(['ADMIN']);
    expect(admin.component.canSubmit()).toBe(true);
    expect(admin.component.canApprove()).toBe(true);
  });

  it('supports approve and reject mutations and handles 401/403 errors', () => {
    const { component, apiMock } = setup(['ADMIN']);
    component.approveSnapshot(2);
    expect(apiMock.approveFxMarketRate).toHaveBeenCalledWith(2);
    expect(component.feedback()?.type).toBe('success');

    component.openReject(2);
    component.rejectReason = 'unverified';
    component.confirmReject(2);
    expect(apiMock.rejectFxMarketRate).toHaveBeenCalledWith(2, { reason: 'unverified' });

    apiMock.approveFxMarketRate.mockReturnValueOnce(
      throwError(() => ({ status: 403, message: 'Forbidden' }) as ApiErrorInfo),
    );
    component.approveSnapshot(2);
    expect(component.feedback()?.type).toBe('error');
    expect(component.feedback()?.text).toContain('403');
  });

  it('handles 401 error on snapshots load and displays stale/expired status labels', () => {
    const { component, apiMock } = setup(['ADMIN']);
    expect(component.statusLabel('EXPIRED')).toBe('منتهي');
    expect(component.statusLabel('ACTIVE')).toBe('نشط (ACTIVE)');
    expect(component.statusBadgeClass('EXPIRED')).toContain('badge-danger');

    apiMock.getFxSnapshots.mockReturnValueOnce(
      throwError(() => ({ status: 401, message: 'Unauthorized' }) as ApiErrorInfo),
    );
    component.loadSnapshots();
    expect(component.snapshots()).toEqual([]);
    expect(component.snapshotsError()).toContain('401');
  });

  it('sorts snapshots by rate_value and snapshot_id', () => {
    const { component } = setup(['ADMIN']);
    component.sortBy.set('rate_value');
    expect(component.sortedSnapshots()[0].snapshot_id).toBe(2);
    component.sortBy.set('snapshot_id');
    expect(component.sortedSnapshots()[0].snapshot_id).toBe(3);
  });

  it('calls backend FX HTTP endpoints accurately via MrktApiService', () => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const service = TestBed.inject(MrktApiService);
    const httpMock = TestBed.inject(HttpTestingController);

    service
      .getActiveFxRate({ rate_type: 'MARKET_RATE', base: 'USD', quote: 'YER', region: 'ADEN' })
      .subscribe();
    const req = httpMock.expectOne((r) => r.url.endsWith('/fx/rates/active'));
    expect(req.request.params.get('rate_type')).toBe('MARKET_RATE');
    expect(req.request.params.get('region')).toBe('ADEN');
    expect(req.request.params.has('currency_variant')).toBe(false);
    req.flush(MOCK_MARKET_PENDING);
    httpMock.verify();
  });
});
