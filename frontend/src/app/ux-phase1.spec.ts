import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { vi } from 'vitest';
import { provideRouter } from '@angular/router';
import { App } from './app';
import { AuthService } from './core/services/auth.service';
import { MrktApiService } from './core/services/mrkt-api.service';
import { SettingsComponent } from './features/settings/settings.component';
import { TelegramAccountsComponent } from './features/telegram-accounts/telegram-accounts.component';
import { StatusBadgeComponent } from './shared/components/status-badge.component';
import { formatDecimalValue } from './shared/pipes/format-decimal.pipe';
import { formatOperationalReason } from './shared/pipes/format-reason.pipe';

describe('MRKT V1 UX/UI Phase 1 Fixes', () => {
  it('formats scientific notation and trailing zeros cleanly without rounding', () => {
    expect(formatDecimalValue('0E-9')).toBe('0');
    expect(formatDecimalValue('0.000000000')).toBe('0');
    expect(formatDecimalValue('8999.000000000')).toBe('8,999');
    expect(formatDecimalValue('25.500000000')).toBe('25.5');
    expect(formatDecimalValue('0.000000005')).toBe('0.000000005');
    expect(formatDecimalValue(null)).toBe('غير متوفر');
  });

  it('maps backend statuses to consistent Arabic labels in StatusBadgeComponent', () => {
    const cases: Array<[string, string]> = [
      ['APPROVED_FOR_DRY_RUN', 'مطابقة لشروط القاعدة'],
      ['REJECTED_STALE_DATA', 'بيانات السعر قديمة'],
      ['REJECTED_INSUFFICIENT_BALANCE', 'الرصيد غير كافٍ'],
      ['REJECTED_ACCOUNT_DISCONNECTED', 'الحساب غير متصل'],
      ['INSUFFICIENT_DATA', 'بيانات غير كافية'],
      ['SUCCEEDED', 'اكتملت بنجاح'],
      ['PARTIAL_ATTRIBUTES', 'بعض السمات غير متوفرة'],
    ];
    for (const [raw, expected] of cases) {
      const fixture = TestBed.createComponent(StatusBadgeComponent);
      fixture.componentRef.setInput('value', raw);
      fixture.detectChanges();
      expect(fixture.nativeElement.textContent.trim()).toBe(expected);
      fixture.destroy();
    }
  });

  it('requires explicit confirmation before deleting a Telegram account', () => {
    const deleteSpy = vi.fn().mockReturnValue(of(void 0));
    const apiMock = {
      getTelegramAccounts: vi.fn().mockReturnValue(
        of([
          {
            id: 1,
            owner_user_id: 1,
            account_code: 'tg_123',
            display_name: 'Test Account',
            account_label: '@tester',
            has_encrypted_session: true,
            connection_state: 'CONNECTED',
            is_active: true,
            last_connected_at: null,
            last_balance_amount: '0E-9',
            last_balance_currency: 'TON',
            balance_verified_at: null,
            balances: [{ currency: 'TON', balance_amount: '0E-9', verified_at: null, last_error: null }],
            is_operation_locked: false,
            created_at: '2026-12-22T00:00:00Z',
          },
        ]),
      ),
      deleteTelegramAccount: deleteSpy,
    };

    TestBed.configureTestingModule({
      imports: [TelegramAccountsComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: { hasAnyRole: () => true } },
      ],
    });

    const fixture = TestBed.createComponent(TelegramAccountsComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('0');
    expect(el.textContent).not.toContain('0E-9');

    const removeBtn = Array.from(el.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('إزالة'),
    );
    expect(removeBtn).toBeDefined();
    removeBtn!.click();
    fixture.detectChanges();

    expect(deleteSpy).not.toHaveBeenCalled();
    expect(el.textContent).toContain('تأكيد إزالة حساب Telegram');

    const confirmBtn = Array.from(el.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('تأكيد الإزالة'),
    );
    expect(confirmBtn).toBeDefined();
    confirmBtn!.click();
    expect(deleteSpy).toHaveBeenCalledWith(1);
  });

  it('hides Base URL and Mock controls in Settings for non-ADMIN users', () => {
    TestBed.configureTestingModule({
      imports: [SettingsComponent],
      providers: [{ provide: AuthService, useValue: { hasAnyRole: () => false } }],
    });
    const fixture = TestBed.createComponent(SettingsComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.querySelector('#apiBaseUrl')).toBeNull();
    expect(el.textContent).not.toContain('خيارات المشرف المتقدمة');
  });

  it('translates raw backend eligibility and rejection messages into clear Arabic', () => {
    expect(formatOperationalReason('Insufficient TON balance (0E-9 < 98.000000000)')).toBe(
      'رصيد TON غير كافٍ. الرصيد الحالي 0 TON، والمطلوب 98 TON.',
    );
    expect(formatOperationalReason('STARS balance unavailable')).toBe(
      'رصيد STARS غير متاح (لم يتم التحقق منه بعد).',
    );
    expect(formatOperationalReason('connection_state=DISCONNECTED')).toBe(
      'الحساب غير متصل (غير متصل).',
    );
    expect(
      formatOperationalReason('Listing is not active/fresh (status=ACTIVE, freshness=STALE, source=ENABLED).'),
    ).toBe('بيانات العرض قديمة (تجاوزت مدة صلاحية التحديث).');
    expect(formatOperationalReason("Account 'tg_1': TON balance unverified (NULL).")).toBe(
      'الحساب tg_1: رصيد TON غير متحقق منه بعد.',
    );
    expect(formatOperationalReason('partner api subscription required')).toBe(
      'يلزم تفعيل اشتراك Partner API من حسابك في Portals.',
    );
  });

  it('groups navigation by workflow and hides admin/ops routes from VIEWER', () => {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        {
          provide: AuthService,
          useValue: {
            isAuthenticated: () => true,
            user: () => ({ id: 9, username: 'viewer_u', roles: ['VIEWER'] }),
            hasAnyRole: (allowed: readonly string[]) => allowed.includes('VIEWER'),
            logout: () => of(void 0),
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    const groups = fixture.componentInstance.visibleNavGroups();
    const allPaths = groups.flatMap((g) => g.items.map((i) => i.path));
    expect(allPaths).toContain('/dashboard');
    expect(allPaths).toContain('/listings');
    expect(allPaths).toContain('/settings');
    expect(allPaths).not.toContain('/opportunities');
    expect(allPaths).not.toContain('/monitoring');
    expect(allPaths).not.toContain('/kill-switch');
  });

  it('hides operational cards, accounts, opportunities, and admin diagnostics on Dashboard for VIEWER', async () => {
    const { DashboardComponent } = await import('./features/dashboard/dashboard.component');
    const apiMock = {
      getHealth: vi.fn().mockReturnValue(of({ status: 'ok', app: 'mrkt', env: 'dev' })),
      getMonitoringOverview: vi.fn().mockReturnValue(
        of({
          active_listings_total: 0,
          stale_excluded_count: 118,
          sources_summary: [],
          freshness_ttl_seconds: 120,
        }),
      ),
      getFloors: vi.fn().mockReturnValue(
        of({
          collection: 'Plush Pepe',
          floors_by_source_currency: [],
        }),
      ),
      getMonitoringSources: vi.fn(),
      getTelegramMonitorStatus: vi.fn(),
      getKillSwitchState: vi.fn(),
      getBuyRules: vi.fn(),
      getTelegramAccounts: vi.fn(),
      getOpportunities: vi.fn(),
      getPurchases: vi.fn(),
      getOwnerships: vi.fn(),
    };

    TestBed.configureTestingModule({
      imports: [DashboardComponent],
      providers: [
        provideRouter([]),
        { provide: MrktApiService, useValue: apiMock },
        {
          provide: AuthService,
          useValue: {
            hasAnyRole: (allowed: readonly string[]) => allowed.includes('VIEWER'),
          },
        },
      ],
    });

    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;

    expect(apiMock.getHealth).toHaveBeenCalledTimes(1);
    expect(apiMock.getMonitoringOverview).toHaveBeenCalledTimes(1);
    expect(apiMock.getMonitoringSources).not.toHaveBeenCalled();
    expect(apiMock.getTelegramMonitorStatus).not.toHaveBeenCalled();
    expect(apiMock.getKillSwitchState).not.toHaveBeenCalled();
    expect(apiMock.getBuyRules).not.toHaveBeenCalled();
    expect(apiMock.getTelegramAccounts).not.toHaveBeenCalled();
    expect(apiMock.getOpportunities).not.toHaveBeenCalled();
    expect(apiMock.getPurchases).not.toHaveBeenCalled();
    expect(apiMock.getOwnerships).not.toHaveBeenCalled();

    expect(el.textContent).toContain('1. حالة النظام والاتصال');
    expect(el.textContent).toContain('2. بيانات السوق وحداثتها');
    expect(el.textContent).not.toContain('3. قواعد الشراء النشطة');
    expect(el.textContent).not.toContain('4. حسابات Telegram');
    expect(el.textContent).not.toContain('5. الفرص المطابقة');
    expect(el.textContent).not.toContain('6. المشتريات والملكية');
    expect(el.textContent).not.toContain('حالة الحسابات وآخر الفرص');
    expect(el.textContent).not.toContain('ملخص تشخيصي للمشرف');
  });

  it('uses backend decision=APPROVED_FOR_DRY_RUN total even when approved items are outside first 5', async () => {
    const { DashboardComponent } = await import('./features/dashboard/dashboard.component');
    const rejectedFive = Array.from({ length: 5 }, (_, idx) => ({
      id: 900 + idx,
      buy_rule_id: 541,
      listing_id: 100 + idx,
      collection: 'Plush Pepe',
      decision: 'REJECTED_STALE_DATA',
      candidate_price: '50',
      currency: 'TON',
      reasons: [],
      created_at: '2026-12-22T00:00:00Z',
    }));

    const apiMock = {
      getHealth: vi.fn().mockReturnValue(of({ status: 'ok', app: 'mrkt', env: 'dev' })),
      getMonitoringOverview: vi.fn().mockReturnValue(
        of({
          active_listings_total: 10,
          stale_excluded_count: 0,
          sources_summary: [],
          freshness_ttl_seconds: 120,
        }),
      ),
      getFloors: vi.fn().mockReturnValue(of({ collection: 'Plush Pepe', floors_by_source_currency: [] })),
      getMonitoringSources: vi.fn().mockReturnValue(of([])),
      getTelegramMonitorStatus: vi.fn().mockReturnValue(of(null)),
      getKillSwitchState: vi.fn().mockReturnValue(of({ kill_switch_enabled: false })),
      getBuyRules: vi.fn().mockReturnValue(of([])),
      getTelegramAccounts: vi.fn().mockReturnValue(of([])),
      getOpportunities: vi.fn().mockImplementation((filters: { decision?: string }) => {
        if (filters.decision === 'APPROVED_FOR_DRY_RUN') {
          return of({ items: [], total: 7, page: 1, page_size: 1 });
        }
        return of({ items: rejectedFive, total: 106, page: 1, page_size: 5 });
      }),
      getPurchases: vi.fn().mockReturnValue(of([])),
      getOwnerships: vi.fn().mockReturnValue(of([])),
    };

    TestBed.configureTestingModule({
      imports: [DashboardComponent],
      providers: [
        provideRouter([]),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: { hasAnyRole: () => true } },
      ],
    });

    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;

    expect(apiMock.getOpportunities).toHaveBeenCalledWith({
      decision: 'APPROVED_FOR_DRY_RUN',
      include_mock: false,
      page: 1,
      page_size: 1,
    });
    expect(fixture.componentInstance.approvedOpportunitiesCount()).toBe(7);
    expect(el.textContent).toContain('5. الفرص المطابقة');
    expect(el.textContent).toContain('7');
    expect(el.textContent).toContain('مراجعة (106)');
  });

  it('shows غير متاح instead of 0 when approved opportunities count fails to load', async () => {
    const { DashboardComponent } = await import('./features/dashboard/dashboard.component');
    const apiMock = {
      getHealth: vi.fn().mockReturnValue(of({ status: 'ok', app: 'mrkt', env: 'dev' })),
      getMonitoringOverview: vi.fn().mockReturnValue(
        of({
          active_listings_total: 0,
          stale_excluded_count: 0,
          sources_summary: [],
          freshness_ttl_seconds: 120,
        }),
      ),
      getFloors: vi.fn().mockReturnValue(of({ collection: 'Plush Pepe', floors_by_source_currency: [] })),
      getMonitoringSources: vi.fn().mockReturnValue(of([])),
      getTelegramMonitorStatus: vi.fn().mockReturnValue(of(null)),
      getKillSwitchState: vi.fn().mockReturnValue(of({ kill_switch_enabled: false })),
      getBuyRules: vi.fn().mockReturnValue(of([])),
      getTelegramAccounts: vi.fn().mockReturnValue(of([])),
      getOpportunities: vi.fn().mockImplementation((filters: { decision?: string }) => {
        if (filters.decision === 'APPROVED_FOR_DRY_RUN') {
          return throwError(() => ({ status: 503, message: 'Service unavailable' }));
        }
        return throwError(() => ({ status: 503, message: 'Service unavailable' }));
      }),
      getPurchases: vi.fn().mockReturnValue(of([])),
      getOwnerships: vi.fn().mockReturnValue(of([])),
    };

    TestBed.configureTestingModule({
      imports: [DashboardComponent],
      providers: [
        provideRouter([]),
        { provide: MrktApiService, useValue: apiMock },
        { provide: AuthService, useValue: { hasAnyRole: () => true } },
      ],
    });

    const fixture = TestBed.createComponent(DashboardComponent);
    fixture.detectChanges();
    const el: HTMLElement = fixture.nativeElement;

    expect(fixture.componentInstance.approvedOpportunitiesCount()).toBeNull();
    expect(fixture.componentInstance.opportunitiesTotal()).toBeNull();
    const card5 = Array.from(el.querySelectorAll('.kpi-card')).find((c) =>
      c.textContent?.includes('5. الفرص المطابقة'),
    );
    expect(card5).toBeDefined();
    expect(card5!.textContent).toContain('غير متاح');
    expect(card5!.textContent).not.toContain('مراجعة (0)');
  });
});
