import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';
import { IngestionRunItem, SourceStatusItem } from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';

@Component({
  selector: 'app-monitoring',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent, StatusBadgeComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">مراقبة المصادر وعمليات الاستقبال (Monitoring)</h1>
        <p class="page-subtitle">حالة كل مصدر، سياسة TTL، وسجل Ingestion Runs الكامل</p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث الحالة
      </button>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل بيانات المراقبة"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else {
      <section class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <h2 class="card-title">حالة مصادر البيانات (Market Data Sources)</h2>
        </div>

        @if (sources().length === 0) {
          <app-state-panel mode="empty" title="لا توجد مصادر مسجلة" />
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>الكود</th>
                  <th>الاسم</th>
                  <th>حالة المصدر</th>
                  <th>صلاحية القراءة</th>
                  <th>سياسة الحداثة (TTL)</th>
                  <th>آخر تشغيل</th>
                  <th>آخر وقت استقبال</th>
                </tr>
              </thead>
              <tbody>
                @for (src of sources(); track src.code) {
                  <tr>
                    <td class="mono" style="font-weight: 600;">{{ src.code }}</td>
                    <td>{{ src.name }}</td>
                    <td><app-status-badge [value]="src.status" /></td>
                    <td>
                      <span class="badge badge-neutral">
                        {{ src.is_read_only ? 'قراءة فقط' : 'كتابة' }}
                      </span>
                    </td>
                    <td>
                      <div style="display: flex; gap: 0.4rem; align-items: center;">
                        <app-status-badge [value]="src.freshness_policy_status" />
                        @if (src.freshness_ttl_seconds !== null) {
                          <span class="mono" style="font-size: 0.8rem;">{{ src.freshness_ttl_seconds }}s</span>
                        }
                      </div>
                    </td>
                    <td>
                      @if (src.last_run_status) {
                        <app-status-badge [value]="src.last_run_status" />
                      } @else {
                        <span style="color: var(--text-muted);">—</span>
                      }
                    </td>
                    <td class="mono" style="font-size: 0.8rem;">
                      {{ src.last_observed_at ? (src.last_observed_at | date: 'yyyy-MM-dd HH:mm') : '—' }}
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">سجل عمليات الاستقبال (Ingestion Runs)</h2>
        </div>

        <form class="filters-bar" (ngSubmit)="applyRunFilters()">
          <div class="field">
            <label>المصدر</label>
            <input class="input" [(ngModel)]="filterSource" name="filterSource" placeholder="الكل" />
          </div>
          <div class="field">
            <label>الحالة</label>
            <select class="select" [(ngModel)]="filterStatus" name="filterStatus">
              <option value="">الكل</option>
              <option value="SUCCEEDED">SUCCEEDED</option>
              <option value="PARTIAL">PARTIAL</option>
              <option value="FAILED">FAILED</option>
              <option value="RUNNING">RUNNING</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary">تصفية السجل</button>
        </form>

        @if (runs().length === 0) {
          <app-state-panel mode="empty" title="لا توجد عمليات استقبال مطابقة" />
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>#</th>
                  <th>المصدر</th>
                  <th>الحالة</th>
                  <th>Accepted</th>
                  <th>Rejected</th>
                  <th>Created</th>
                  <th>Updated</th>
                  <th>Obs</th>
                  <th>وقت البدء</th>
                  <th>الخطأ</th>
                </tr>
              </thead>
              <tbody>
                @for (r of runs(); track r.id) {
                  <tr>
                    <td class="mono">{{ r.id }}</td>
                    <td class="mono">{{ r.source_code }}</td>
                    <td><app-status-badge [value]="r.status" /></td>
                    <td class="mono" style="color: var(--status-success);">{{ r.records_accepted }}</td>
                    <td class="mono" style="color: var(--status-danger);">{{ r.records_rejected }}</td>
                    <td class="mono">{{ r.records_created }}</td>
                    <td class="mono">{{ r.records_updated }}</td>
                    <td class="mono">{{ r.observations_recorded }}</td>
                    <td class="mono" style="font-size: 0.78rem;">
                      {{ r.started_at | date: 'yyyy-MM-dd HH:mm' }}
                    </td>
                    <td style="max-width: 240px; font-size: 0.8rem; color: var(--status-danger);">
                      {{ r.error_message || '—' }}
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>

          <div class="pagination">
            <span>الإجمالي: <strong class="mono">{{ runsTotal() }}</strong> — صفحة <strong class="mono">{{ runsPage() }}</strong> من <strong class="mono">{{ totalPages() }}</strong></span>
            <div style="display: flex; gap: 0.5rem;">
              <button type="button" class="btn btn-sm" [disabled]="runsPage() <= 1" (click)="goPage(runsPage() - 1)">
                السابق
              </button>
              <button type="button" class="btn btn-sm" [disabled]="runsPage() >= totalPages()" (click)="goPage(runsPage() + 1)">
                التالي
              </button>
            </div>
          </div>
        }
      </section>
    }
  `,
})
export class MonitoringComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);

  readonly prefs = this.prefsService.prefs;
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly sources = signal<SourceStatusItem[]>([]);
  readonly runs = signal<IngestionRunItem[]>([]);
  readonly runsTotal = signal(0);
  readonly runsPage = signal(1);
  readonly pageSize = 15;

  filterSource = '';
  filterStatus = '';

  readonly totalPages = computed(() => Math.max(1, Math.ceil(this.runsTotal() / this.pageSize)));

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    forkJoin({
      sources: this.api.getMonitoringSources(),
      runs: this.api.getIngestionRuns({
        source_code: this.filterSource.trim() || undefined,
        status: this.filterStatus || undefined,
        page: this.runsPage(),
        page_size: this.pageSize,
      }),
    }).subscribe({
      next: (res) => {
        this.sources.set(res.sources);
        this.runs.set(res.runs.items);
        this.runsTotal.set(res.runs.total);
        this.loading.set(false);
      },
      error: (err: ApiErrorInfo) => {
        this.error.set(err);
        this.loading.set(false);
      },
    });
  }

  applyRunFilters(): void {
    this.runsPage.set(1);
    this.load();
  }

  goPage(nextPage: number): void {
    this.runsPage.set(nextPage);
    this.load();
  }
}
