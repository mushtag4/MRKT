import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { vi } from 'vitest';
import {
  PaginatedTelegramActivity,
  PaginatedTelegramListings,
  TelegramMonitorStatus,
} from './core/models/telegram-monitoring.models';
import { AuthService } from './core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from './core/services/mrkt-api.service';
import { TelegramMonitoringComponent } from './features/telegram-monitoring/telegram-monitoring.component';

const STOPPED_STATUS: TelegramMonitorStatus = {
  source_code: 'telegram_native',
  desired_state: 'STOPPED',
  worker_status: 'STOPPED',
  worker_running: false,
  connection_state: 'DISCONNECTED',
  is_connected: false,
  account_label: null,
  collection_target: 'Plush Pepe',
  poll_interval_seconds: 15,
  page_limit: 20,
  max_pages_per_poll: 10,
  freshness_ttl_seconds: 120,
  freshness_policy_status: 'CONFIGURED',
  last_connected_at: null,
  last_poll_started_at: null,
  last_poll_finished_at: null,
  last_poll_duration_ms: null,
  last_response_latency_ms: null,
  last_listing_observed_at: null,
  last_pages_processed: 0,
  last_total_available_count: null,
  last_error_code: null,
  last_error_message: null,
  retry_after_seconds: null,
  total_polls_completed: 0,
  total_errors: 0,
  total_live_listings: 1,
  fresh_live_listings: 1,
  stale_live_listings: 0,
  total_observations: 1,
  latest_cycle_id: 1,
  latest_cycle_status: 'SUCCEEDED',
  latest_cycle_received: 1,
  latest_cycle_created: 1,
  latest_cycle_updated: 0,
  latest_cycle_duplicates_skipped: 0,
};

const RUNNING_STATUS: TelegramMonitorStatus = {
  ...STOPPED_STATUS,
  desired_state: 'RUNNING',
  worker_status: 'RUNNING',
  worker_running: true,
  connection_state: 'CONNECTED',
  is_connected: true,
  account_label: '@mrkt_poc_test',
};

const SAMPLE_LISTINGS: PaginatedTelegramListings = {
  items: [
    {
      id: 240,
      source_code: 'telegram_native',
      external_listing_id: 'PlushPepe-1885',
      gift_identity_id: 65,
      collection: 'Plush Pepe',
      model: 'Poison Dart',
      backdrop: 'Rosewood',
      symbol: 'Coconut',
      gift_number: 1885,
      price: '14000.000000000',
      currency: 'TON',
      status: 'ACTIVE',
      observed_at: '2026-12-20T00:00:00Z',
      is_test_mock: false,
      freshness_status: 'FRESH',
      origin_status: 'LIVE',
      age_seconds: 12,
    },
  ],
  total: 1,
  page: 1,
  page_size: 15,
  fresh_count: 1,
  stale_count: 0,
};

const SAMPLE_ACTIVITY: PaginatedTelegramActivity = {
  items: [
    {
      id: 10,
      source_code: 'telegram_native',
      collection_target: 'Plush Pepe',
      status: 'SUCCEEDED',
      connection_state: 'CONNECTED',
      started_at: '2026-12-20T00:00:00Z',
      finished_at: '2026-12-20T00:00:01Z',
      duration_ms: 820,
      avg_latency_ms: 410,
      pages_processed: 2,
      total_available_count: 106,
      exhausted: false,
      truncated_by_safety_cap: true,
      records_received: 10,
      records_accepted: 10,
      records_rejected: 0,
      records_created: 10,
      records_updated: 0,
      duplicates_skipped: 0,
      observations_recorded: 10,
      error_code: null,
      error_message: null,
      pages: [],
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
};

describe('TelegramMonitoringComponent (Phase 1.3)', () => {
  function setup(roles: string[], initialStatus: TelegramMonitorStatus = STOPPED_STATUS) {
    const apiMock = {
      getTelegramMonitorStatus: vi.fn().mockReturnValue(of(initialStatus)),
      getTelegramLiveListings: vi.fn().mockReturnValue(of(SAMPLE_LISTINGS)),
      getTelegramActivity: vi.fn().mockReturnValue(of(SAMPLE_ACTIVITY)),
      getTelegramCollections: vi.fn().mockReturnValue(of(['Plush Pepe'])),
      startTelegramMonitor: vi.fn().mockReturnValue(of(RUNNING_STATUS)),
      stopTelegramMonitor: vi.fn().mockReturnValue(of(STOPPED_STATUS)),
      reconnectTelegramMonitor: vi.fn().mockReturnValue(of(RUNNING_STATUS)),
      getTelegramListingDetail: vi.fn(),
    };
    const authMock = {
      hasAnyRole: vi.fn((allowed: readonly string[]) => allowed.some((r) => roles.includes(r))),
    };

    TestBed.configureTestingModule({
      imports: [TelegramMonitoringComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: authMock },
      ],
    });

    const fixture = TestBed.createComponent(TelegramMonitoringComponent);
    fixture.detectChanges();
    return { fixture, component: fixture.componentInstance, apiMock };
  }

  it('loads real monitoring overview, listings, and activity from backend', () => {
    const { fixture, component, apiMock } = setup(['ADMIN']);
    expect(apiMock.getTelegramMonitorStatus).toHaveBeenCalledTimes(1);
    expect(apiMock.getTelegramLiveListings).toHaveBeenCalledTimes(1);
    expect(apiMock.getTelegramActivity).toHaveBeenCalledTimes(1);
    expect(component.listings().length).toBe(1);
    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('PlushPepe-1885');
    expect(text).toContain('Poison Dart');
  });

  it('starts monitoring via backend and updates state only after backend confirmation', () => {
    const { component, apiMock } = setup(['OPERATOR'], STOPPED_STATUS);
    apiMock.getTelegramMonitorStatus.mockReturnValue(of(RUNNING_STATUS));
    component.onStartMonitoring();
    expect(apiMock.startTelegramMonitor).toHaveBeenCalledTimes(1);
    expect(component.status()?.worker_running).toBe(true);
    expect(component.actionFeedback()?.kind).toBe('success');
  });

  it('shows error banner when backend rejects start and never fakes RUNNING state', () => {
    const { component, apiMock } = setup(['ADMIN'], STOPPED_STATUS);
    apiMock.startTelegramMonitor.mockReturnValueOnce(
      throwError(() => ({ status: 502, message: 'Auth failed', detail: 'Session expired' }) as ApiErrorInfo),
    );
    component.onStartMonitoring();
    expect(component.status()?.worker_running).toBe(false);
    expect(component.actionFeedback()?.kind).toBe('error');
    expect(component.actionFeedback()?.message).toContain('Session expired');
  });

  it('hides worker control buttons for ANALYST role', () => {
    const { fixture } = setup(['ANALYST'], STOPPED_STATUS);
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[data-testid="tg-start-btn"]')).toBeNull();
    expect(el.textContent).toContain('صلاحياتك الحالية للقراءة فقط');
  });
});
