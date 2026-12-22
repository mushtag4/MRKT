import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { catchError, forkJoin, of } from 'rxjs';
import { KillSwitchState } from '../../core/models/kill-switch.models';
import {
  BuyRuleItem,
  DryRunOpportunityItem,
  FloorPriceResponse,
  GiftOwnershipItem,
  HealthStatus,
  MonitoringOverview,
  PurchaseRecordItem,
  SourceStatusItem,
  TelegramAccountItem,
} from '../../core/models/market.models';
import { TelegramMonitorStatus } from '../../core/models/telegram-monitoring.models';
import { AuthService } from '../../core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe } from '../../shared/pipes/format-decimal.pipe';
import { FormatReasonPipe } from '../../shared/pipes/format-reason.pipe';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [RouterLink, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe, FormatReasonPipe],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">لوحة القيادة</h1>
        <p class="page-subtitle">ملخص تشغيلي لحالة النظام، بيانات السوق، القواعد، الحسابات، والفرص</p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث
      </button>
    </div>

    @if (prefs().includeMock) {
      <div class="notice notice-warning">
        <strong>تنبيه: وضع بيانات الاختبار مفعّل</strong>
        <span>النتائج المعروضة قد تشمل بيانات اختبارية وليست بيانات سوق حقيقية.</span>
      </div>
    }

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل لوحة القيادة"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else if (overview(); as ov) {
      <!-- 6 Operational Answers Grid -->
      <div class="kpi-grid">
        <!-- 1. System Operational Status -->
        <div class="kpi-card">
          <span class="kpi-label">1. حالة النظام والاتصال</span>
          <span class="kpi-value" style="font-size: 1.25rem;" [style.color]="health()?.status === 'ok' ? 'var(--status-success)' : 'var(--status-danger)'">
            {{ health()?.status === 'ok' ? 'متصل ويعمل' : 'غير متصل' }}
          </span>
          <span class="kpi-meta">
            @if (killSwitch(); as ks) {
              إيقاف الطوارئ:
              <strong [style.color]="ks.kill_switch_enabled ? 'var(--status-danger)' : 'var(--status-success)'">
                {{ ks.kill_switch_enabled ? 'مفعّل' : 'غير مفعّل' }}
              </strong>
            } @else {
              حالة الخدمة: مستقرة
            }
          </span>
        </div>

        <!-- 2. Market Data Freshness -->
        <div class="kpi-card">
          <span class="kpi-label">2. بيانات السوق وحداثتها</span>
          <span class="kpi-value">{{ ov.active_listings_total | formatDecimal }}</span>
          <span class="kpi-meta">
            @if (tgMonitor(); as tm) {
              مراقبة Telegram:
              <app-status-badge [value]="tm.worker_running ? 'RUNNING' : 'STOPPED'" />
              · حديث: {{ tm.fresh_live_listings | formatDecimal }}
            } @else {
              عروض قديمة مستبعدة: {{ ov.stale_excluded_count | formatDecimal }}
            }
          </span>
        </div>

        @if (canViewOps()) {
          <!-- 3. Active Buy Rules -->
          <div class="kpi-card">
            <span class="kpi-label">3. قواعد الشراء النشطة</span>
            <span class="kpi-value">{{ activeRulesCount() }} <small style="font-size: 0.9rem; color: var(--text-muted);">/ {{ rules().length }}</small></span>
            <span class="kpi-meta">
              <a routerLink="/opportunities" style="color: var(--accent-primary);">إدارة القواعد</a>
            </span>
          </div>

          <!-- 4. Telegram Operational Accounts -->
          <div class="kpi-card">
            <span class="kpi-label">4. حسابات Telegram</span>
            <span class="kpi-value">{{ connectedAccountsCount() }} <small style="font-size: 0.9rem; color: var(--text-muted);">/ {{ accounts().length }}</small></span>
            <span class="kpi-meta">
              @if (accounts().length === 0) {
                لا توجد حسابات مضافة
              } @else {
                <a routerLink="/telegram-accounts" style="color: var(--accent-primary);">عرض الحسابات والأرصدة</a>
              }
            </span>
          </div>

          <!-- 5. Matched Opportunities -->
          <div class="kpi-card">
            <span class="kpi-label">5. الفرص المطابقة</span>
            @if (approvedOpportunitiesCount() === null) {
              <span class="kpi-value" style="font-size: 1.25rem; color: var(--text-muted);">
                غير متاح
              </span>
            } @else {
              <span class="kpi-value" [style.color]="approvedOpportunitiesCount()! > 0 ? 'var(--status-success)' : 'var(--text-primary)'">
                {{ approvedOpportunitiesCount() }}
              </span>
            }
            <span class="kpi-meta">
              مطابقة لشروط القاعدة (دون شراء تلقائي) ·
              <a routerLink="/opportunities" style="color: var(--accent-primary);">
                @if (opportunitiesTotal() !== null) {
                  مراجعة ({{ opportunitiesTotal() }})
                } @else {
                  مراجعة
                }
              </a>
            </span>
          </div>

          <!-- 6. Purchases & Ownership -->
          <div class="kpi-card">
            <span class="kpi-label">6. المشتريات والملكية</span>
            <span class="kpi-value">{{ ownerships().length }} <small style="font-size: 0.9rem; color: var(--text-muted);">مملوكة</small></span>
            <span class="kpi-meta">
              سجلات الشراء: {{ purchases().length }} ·
              <a routerLink="/purchases" style="color: var(--accent-primary);">فتح السجل</a>
            </span>
          </div>
        }
      </div>

      <div class="grid-2">
        <!-- Quick Floor Check -->
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">أقل أسعار السوق الحالية</h2>
            <a routerLink="/floors" class="btn btn-sm">تفاصيل الأسعار</a>
          </div>

          <div class="filters-bar" style="margin-bottom: 0.9rem;">
            <div class="field">
              <label for="dashFloorCol">المجموعة</label>
              <input
                id="dashFloorCol"
                class="input"
                type="text"
                [value]="floorCollection()"
                (input)="floorCollection.set($any($event.target).value)"
                placeholder="مثال: Plush Pepe"
              />
            </div>
            <button type="button" class="btn" (click)="loadFloorSummary()" [disabled]="floorLoading()">
              فحص السعر
            </button>
          </div>

          @if (floorLoading()) {
            <app-state-panel mode="loading" />
          } @else if (floorError()) {
            <app-state-panel
              mode="error"
              title="تعذر جلب أقل الأسعار"
              [message]="floorError()!.message"
              [detail]="floorError()!.detail || ''"
              (retry)="loadFloorSummary()"
            />
          } @else if (floorSummary(); as fl) {
            @if (fl.floors_by_source_currency.length === 0) {
              <app-state-panel
                mode="empty"
                title="لا توجد عروض حديثة لهذه المجموعة"
                message="تحقق من تشغيل مراقبة السوق أو جرّب مجموعة أخرى."
              />
            } @else {
              <div class="table-wrap">
                <table class="data-table compact">
                  <thead>
                    <tr>
                      <th>المصدر</th>
                      <th>العملة</th>
                      <th>أقل سعر عرض</th>
                      <th>العروض المتاحة</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (row of fl.floors_by_source_currency; track row.source_code + row.currency) {
                      <tr>
                        <td class="mono">{{ row.source_code }}</td>
                        <td class="mono">{{ row.currency }}</td>
                        <td class="mono" style="font-weight: 700; color: var(--accent-primary);">
                          {{ row.floor_price | formatDecimal }}
                        </td>
                        <td class="mono">{{ row.eligible_count }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
              <p style="margin: 0.65rem 0 0; font-size: 0.78rem; color: var(--text-muted);">
                أقل سعر عرض متاح حالياً وليس سعر بيع محققاً.
              </p>
            }
          }
        </section>

        <!-- Actionable Opportunities / Accounts Summary -->
        @if (canViewOps()) {
          <section class="card">
            <div class="card-header">
              <h2 class="card-title">حالة الحسابات وآخر الفرص</h2>
              <a routerLink="/opportunities" class="btn btn-sm">فتح الفرص</a>
            </div>

            @if (accounts().length > 0) {
              <div style="display: grid; gap: 0.5rem; margin-bottom: 1rem;">
                @for (acc of accounts(); track acc.id) {
                  <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; padding: 0.55rem 0.75rem; border-radius: var(--radius-sm); background: var(--bg-surface-elevated); border: 1px solid var(--border-subtle);">
                    <div>
                      <strong>{{ acc.display_name }}</strong>
                      <span class="mono" style="font-size: 0.78rem; color: var(--text-secondary); margin-inline-start: 0.4rem;">
                        {{ acc.account_label || acc.account_code }}
                      </span>
                    </div>
                    <div style="display: flex; gap: 0.4rem; align-items: center; flex-wrap: wrap;">
                      @if ((acc.balances || []).length > 0) {
                        @for (b of (acc.balances || []); track b.currency) {
                          <span class="mono" style="font-size: 0.78rem;">{{ b.balance_amount | formatDecimal }} {{ b.currency }}</span>
                        }
                      } @else {
                        <span style="font-size: 0.78rem; color: var(--text-muted);">الرصيد: غير متاح</span>
                      }
                      <app-status-badge [value]="acc.connection_state" />
                    </div>
                  </div>
                }
              </div>
            }

            @if (recentOpportunities().length === 0) {
              <app-state-panel
                mode="empty"
                title="لا توجد فرص مسجلة بعد"
                message="فعّل قاعدة شراء أو شغّل المطابقة من صفحة الاقتناص والفرص."
              />
            } @else {
              <div style="display: grid; gap: 0.45rem;">
                @for (op of recentOpportunities(); track op.id) {
                  <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; font-size: 0.84rem; padding: 0.45rem 0; border-bottom: 1px solid var(--border-subtle);">
                    <div>
                      <strong>{{ op.collection || ('#' + op.listing_id) }}</strong>
                      <span class="mono" style="margin-inline-start: 0.35rem; color: var(--accent-primary);">
                        {{ op.candidate_price | formatDecimal }} {{ op.currency }}
                      </span>
                      <div style="font-size: 0.76rem; color: var(--text-secondary);">
                        {{ (op.reasons[0] || '') | formatReason }}
                      </div>
                    </div>
                    <app-status-badge [value]="op.decision" />
                  </div>
                }
              </div>
            }
          </section>
        }
      </div>

      <!-- Admin-only diagnostic summary -->
      @if (isAdmin() && sources().length > 0) {
        <details class="card" style="margin-top: 1.25rem;">
          <summary style="cursor: pointer; font-weight: 600; color: var(--text-secondary);">
            ملخص تشخيصي للمشرف ({{ sources().length }} مصادر مسجلة)
          </summary>
          <div style="margin-top: 0.85rem; display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; justify-content: space-between;">
            <div style="display: flex; flex-wrap: wrap; gap: 0.5rem;">
              @for (src of sources(); track src.code) {
                <span class="badge badge-neutral mono">
                  {{ src.name }}: {{ src.status }}
                </span>
              }
            </div>
            <a routerLink="/monitoring" class="btn btn-sm">فتح مراقبة المصادر</a>
          </div>
        </details>
      }
    }
  `,
})
export class DashboardComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);
  private readonly auth = inject(AuthService);

  readonly prefs = this.prefsService.prefs;
  readonly canViewOps = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR', 'ANALYST']));
  readonly isAdmin = computed(() => this.auth.hasAnyRole(['ADMIN']));

  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);

  readonly health = signal<HealthStatus | null>(null);
  readonly overview = signal<MonitoringOverview | null>(null);
  readonly sources = signal<SourceStatusItem[]>([]);
  readonly tgMonitor = signal<TelegramMonitorStatus | null>(null);
  readonly killSwitch = signal<KillSwitchState | null>(null);
  readonly rules = signal<BuyRuleItem[]>([]);
  readonly accounts = signal<TelegramAccountItem[]>([]);
  readonly recentOpportunities = signal<DryRunOpportunityItem[]>([]);
  readonly opportunitiesTotal = signal<number | null>(null);
  readonly approvedOpportunitiesCount = signal<number | null>(null);
  readonly purchases = signal<PurchaseRecordItem[]>([]);
  readonly ownerships = signal<GiftOwnershipItem[]>([]);

  readonly activeRulesCount = computed(() => this.rules().filter((r) => r.is_active).length);
  readonly connectedAccountsCount = computed(
    () => this.accounts().filter((a) => a.connection_state === 'CONNECTED' && a.is_active).length,
  );

  readonly floorCollection = signal('Plush Pepe');
  readonly floorLoading = signal(false);
  readonly floorError = signal<ApiErrorInfo | null>(null);
  readonly floorSummary = signal<FloorPriceResponse | null>(null);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    const includeMock = this.prefs().includeMock;
    const opsEnabled = this.canViewOps();

    forkJoin({
      health: this.api.getHealth(),
      overview: this.api.getMonitoringOverview(includeMock),
      sources: opsEnabled ? this.api.getMonitoringSources().pipe(catchError(() => of([]))) : of([]),
      tgMonitor: opsEnabled ? this.api.getTelegramMonitorStatus().pipe(catchError(() => of(null))) : of(null),
      killSwitch: opsEnabled ? this.api.getKillSwitchState().pipe(catchError(() => of(null))) : of(null),
      rules: opsEnabled ? this.api.getBuyRules().pipe(catchError(() => of([]))) : of([]),
      accounts: opsEnabled ? this.api.getTelegramAccounts().pipe(catchError(() => of([]))) : of([]),
      opps: opsEnabled
        ? this.api
            .getOpportunities({ include_mock: includeMock, page: 1, page_size: 5 })
            .pipe(catchError(() => of(null)))
        : of(null),
      approvedOpps: opsEnabled
        ? this.api
            .getOpportunities({
              decision: 'APPROVED_FOR_DRY_RUN',
              include_mock: includeMock,
              page: 1,
              page_size: 1,
            })
            .pipe(catchError(() => of(null)))
        : of(null),
      purchases: opsEnabled ? this.api.getPurchases().pipe(catchError(() => of([]))) : of([]),
      ownerships: opsEnabled ? this.api.getOwnerships().pipe(catchError(() => of([]))) : of([]),
    }).subscribe({
      next: (res) => {
        this.health.set(res.health);
        this.overview.set(res.overview);
        this.sources.set(res.sources);
        this.tgMonitor.set(res.tgMonitor);
        this.killSwitch.set(res.killSwitch);
        this.rules.set(res.rules);
        this.accounts.set(res.accounts);
        this.recentOpportunities.set(res.opps ? res.opps.items : []);
        this.opportunitiesTotal.set(res.opps ? res.opps.total : null);
        this.approvedOpportunitiesCount.set(res.approvedOpps ? res.approvedOpps.total : null);
        this.purchases.set(res.purchases);
        this.ownerships.set(res.ownerships);
        this.loading.set(false);
        if (this.floorCollection().trim()) {
          this.loadFloorSummary();
        }
      },
      error: (err: ApiErrorInfo) => {
        this.error.set(err);
        this.loading.set(false);
      },
    });
  }

  loadFloorSummary(): void {
    const col = this.floorCollection().trim();
    if (!col) return;
    this.floorLoading.set(true);
    this.floorError.set(null);
    this.api
      .getFloors({
        collection: col,
        include_mock: this.prefs().includeMock,
      })
      .subscribe({
        next: (res) => {
          this.floorSummary.set(res);
          this.floorLoading.set(false);
        },
        error: (err: ApiErrorInfo) => {
          this.floorError.set(err);
          this.floorLoading.set(false);
        },
      });
  }
}
