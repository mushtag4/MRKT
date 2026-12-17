import { Component, OnInit, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';
import {
  FloorPriceResponse,
  HealthStatus,
  IngestionRunItem,
  MonitoringOverview,
  SourceStatusItem,
} from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [DatePipe, RouterLink, StatePanelComponent, StatusBadgeComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">لوحة القيادة — نظرة عامة على السوق</h1>
        <p class="page-subtitle">مراقبة الإدراجات المؤهلة، مصادر البيانات، وعمليات الاستقبال في الوقت الفعلي (للمراقبة والتحليل فقط)</p>
      </div>
      <div style="display: flex; gap: 0.6rem; align-items: center;">
        <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
          تحديث البيانات
        </button>
      </div>
    </div>

    @if (prefs().includeMock) {
      <div class="notice notice-warning">
        <strong>تنبيه: وضع بيانات الاختبار (Mock) مفعّل</strong>
        <span>البيانات المعروضة حالياً قد تشمل سجلات اختبارية وليست بيانات سوق حقيقية.</span>
      </div>
    }

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل ملخص لوحة القيادة"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else if (overview(); as ov) {
      <div class="kpi-grid">
        <div class="kpi-card">
          <span class="kpi-label">إجمالي الإدراجات النشطة المؤهلة</span>
          <span class="kpi-value">{{ ov.active_listings_total }}</span>
          <span class="kpi-meta">مستبعد بسبب التقادم: {{ ov.stale_excluded_count }}</span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">مصادر السوق المسجلة</span>
          <span class="kpi-value">{{ sources().length }}</span>
          <span class="kpi-meta">
            بدون سياسة TTL: {{ ov.unknown_freshness_policy_sources.length }}
          </span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">عروض قابلة للمقارنة العابرة</span>
          <span class="kpi-value">{{ ov.comparable_listings_count }}</span>
          <span class="kpi-meta">مكتملة السمات ومتطابقة العملة بين مصدرين+</span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">حالة تحديث البيانات (آخر 24 ساعة)</span>
          <span class="kpi-value">{{ ov.price_changes_last_24h }}</span>
          <span class="kpi-meta">
            حالة الخدمة:
            <span class="mono" style="color: var(--status-success);">{{ health()?.status || 'OK' }}</span>
          </span>
        </div>
      </div>

      @if (ov.unknown_freshness_policy_sources.length > 0) {
        <div class="notice notice-info">
          <strong>سياسة TTL غير مضبوطة لبعض المصادر:</strong>
          <span class="mono">{{ ov.unknown_freshness_policy_sources.join(', ') }}</span>
          <span>— تُستبعد هذه المصادر من Floor والمقارنة حتى تُضبط سياسة الحداثة.</span>
        </div>
      }

      <div class="grid-2">
        <!-- Floor Prices Quick Summary -->
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">ملخص Floor Prices (تجميعي)</h2>
            <a routerLink="/floors" class="btn btn-sm">عرض التفاصيل</a>
          </div>

          <div class="filters-bar" style="margin-bottom: 0.9rem;">
            <div class="field">
              <label for="dashFloorCol">المجموعة (Collection)</label>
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
              فحص Floor
            </button>
          </div>

          @if (floorLoading()) {
            <app-state-panel mode="loading" />
          } @else if (floorError()) {
            <app-state-panel
              mode="error"
              title="تعذر جلب ملخص Floor"
              [message]="floorError()!.message"
              [detail]="floorError()!.detail || ''"
              (retry)="loadFloorSummary()"
            />
          } @else if (floorSummary(); as fl) {
            @if (fl.floors_by_source_currency.length === 0) {
              <app-state-panel
                mode="empty"
                title="لا توجد عروض مؤهلة لهذه المجموعة"
                message="تحقق من اسم المجموعة أو إعدادات TTL وMock."
              />
            } @else {
              <div class="table-wrap">
                <table class="data-table compact">
                  <thead>
                    <tr>
                      <th>المصدر</th>
                      <th>العملة</th>
                      <th>أقل سعر عرض</th>
                      <th>عدد العروض</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (row of fl.floors_by_source_currency; track row.source_code + row.currency) {
                      <tr>
                        <td class="mono">{{ row.source_code }}</td>
                        <td class="mono">{{ row.currency }}</td>
                        <td class="mono" style="font-weight: 700; color: var(--accent-primary);">
                          {{ row.floor_price }}
                        </td>
                        <td class="mono">{{ row.eligible_count }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
              <p style="margin: 0.65rem 0 0; font-size: 0.78rem; color: var(--text-muted);">
                تنبيه: أقل سعر عرض نشط ({{ fl.level }}) وليس سعر بيع محقق.
              </p>
            }
          } @else {
            <app-state-panel
              mode="empty"
              title="اختر مجموعة لعرض ملخص Floor"
              message="أدخل اسم Collection واضغط فحص Floor، أو انتقل لصفحة Floor Prices."
            />
          }
        </section>

        <!-- Recent Ingestion Runs -->
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">آخر عمليات الاستقبال (Ingestion Runs)</h2>
            <a routerLink="/monitoring" class="btn btn-sm">سجل المراقبة</a>
          </div>

          @if (recentRuns().length === 0) {
            <app-state-panel
              mode="empty"
              title="لا توجد عمليات استقبال مسجلة"
              message="لم تُنفذ أي عمليات استقبال بيانات بعد."
            />
          } @else {
            <div class="table-wrap">
              <table class="data-table compact">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>المصدر</th>
                    <th>الحالة</th>
                    <th>مقبول / مرفوض</th>
                    <th>التوقيت</th>
                  </tr>
                </thead>
                <tbody>
                  @for (run of recentRuns(); track run.id) {
                    <tr>
                      <td class="mono">{{ run.id }}</td>
                      <td class="mono">{{ run.source_code }}</td>
                      <td><app-status-badge [value]="run.status" /></td>
                      <td class="mono">
                        <span style="color: var(--status-success);">{{ run.records_accepted }}</span>
                        /
                        <span style="color: var(--status-danger);">{{ run.records_rejected }}</span>
                      </td>
                      <td class="mono" style="font-size: 0.78rem;">
                        {{ run.started_at | date: 'yyyy-MM-dd HH:mm' }}
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </section>
      </div>
    }
  `,
})
export class DashboardComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);

  readonly prefs = this.prefsService.prefs;
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);

  readonly health = signal<HealthStatus | null>(null);
  readonly overview = signal<MonitoringOverview | null>(null);
  readonly sources = signal<SourceStatusItem[]>([]);
  readonly recentRuns = signal<IngestionRunItem[]>([]);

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

    forkJoin({
      health: this.api.getHealth(),
      overview: this.api.getMonitoringOverview(includeMock),
      sources: this.api.getMonitoringSources(),
      runs: this.api.getIngestionRuns({ page: 1, page_size: 6 }),
    }).subscribe({
      next: (res) => {
        this.health.set(res.health);
        this.overview.set(res.overview);
        this.sources.set(res.sources);
        this.recentRuns.set(res.runs.items);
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
