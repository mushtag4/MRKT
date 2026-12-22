import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ListingView, PriceHistoryResponse } from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { PriceChartComponent } from '../../shared/components/price-chart.component';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe } from '../../shared/pipes/format-decimal.pipe';

@Component({
  selector: 'app-history',
  standalone: true,
  imports: [DatePipe, FormsModule, RouterLink, PriceChartComponent, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">سجل الأسعار</h1>
        <p class="page-subtitle">متابعة تغيّر سعر هدية عبر الزمن مفصولاً حسب المصدر والعملة</p>
      </div>
      <div style="display: flex; gap: 0.45rem; flex-wrap: wrap;">
        <a routerLink="/listings" class="btn btn-sm">عروض السوق</a>
        <a routerLink="/floors" class="btn btn-sm">أقل الأسعار</a>
        <a routerLink="/comparison" class="btn btn-sm">مقارنة الأسعار</a>
      </div>
    </div>

    <form class="card" (ngSubmit)="load()" style="margin-bottom: 1.25rem;">
      <div class="filters-bar">
        <div class="field">
          <label>اختيار سريع من الإدراجات</label>
          <select
            class="select"
            [ngModel]="selectedQuickListing()"
            (ngModelChange)="onQuickSelect($event)"
            name="quickListing"
          >
            <option value="">-- اختر هدية / إدراجاً --</option>
            @for (item of availableListings(); track item.id) {
              <option [value]="item.id">
                #{{ item.id }} (Identity {{ item.gift_identity_id }}) — {{ item.collection }} [{{ item.currency }}]
              </option>
            }
          </select>
        </div>

        <div class="field">
          <label>Gift Identity ID *</label>
          <input class="input mono" type="number" min="1" [(ngModel)]="giftIdentityId" name="giftIdentityId" required />
        </div>

        <div class="field">
          <label>Listing ID (اختياري)</label>
          <input class="input mono" type="number" min="1" [(ngModel)]="listingId" name="listingId" placeholder="اتركه فارغاً لسلسلة الهوية" />
        </div>

        <div class="field">
          <label>العملة *</label>
          <select class="select" [(ngModel)]="currency" name="currency">
            <option value="TON">TON</option>
            <option value="STARS">STARS</option>
            <option value="GRAM">GRAM</option>
          </select>
        </div>

        <div class="field">
          <label>المصدر (اختياري)</label>
          <input class="input" [(ngModel)]="sourceCode" name="sourceCode" placeholder="mrkt / giftsniper" />
        </div>

        <button type="submit" class="btn btn-primary" [disabled]="loading() || !giftIdentityId">
          عرض السجل
        </button>
      </div>
    </form>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل سجل الأسعار"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else if (!result()) {
      <app-state-panel
        mode="empty"
        title="اختر هدية لعرض سجل أسعارها"
        message="أدخل Gift Identity ID والعملة، أو اختر إدراجاً من القائمة أعلاه."
      />
    } @else if (result(); as res) {
      @if (res.series_by_source.length === 0) {
        <app-state-panel
          mode="empty"
          title="لا توجد ملاحظات سعرية مسجلة"
          message="لا توجد سجلات PriceObservation مطابقة لهذه الهوية والعملة."
        />
      } @else {
        <div style="display: grid; gap: 1.25rem;">
          @for (series of res.series_by_source; track series.source_code) {
            <section class="card">
              <div class="card-header">
                <div style="display: flex; flex-wrap: wrap; gap: 0.65rem; align-items: center;">
                  <h2 class="card-title mono">{{ series.source_code }}</h2>
                  <app-status-badge [value]="series.source_status" />
                  <app-status-badge [value]="series.trend" />
                  <app-status-badge [value]="series.change_count_status" />
                </div>
                <span class="mono" style="color: var(--text-secondary); font-size: 0.82rem;">
                  نطاق الاتجاه: {{ series.trend_scope }}
                </span>
              </div>

              <div class="kpi-grid">
                <div class="kpi-card">
                  <span class="kpi-label">عدد الملاحظات</span>
                  <span class="kpi-value">{{ series.observation_count }}</span>
                </div>
                <div class="kpi-card">
                  <span class="kpi-label">عدد تغيرات السعر</span>
                  <span class="kpi-value">{{ series.change_count ?? '—' }}</span>
                  <span class="kpi-meta">{{ series.change_count_status }}</span>
                </div>
                <div class="kpi-card">
                  <span class="kpi-label">أدنى / أعلى سعر</span>
                  <span class="kpi-value" style="font-size: 1.15rem;">
                    {{ series.min_price | formatDecimal:'—' }} / {{ series.max_price | formatDecimal:'—' }}
                  </span>
                  <span class="kpi-meta mono">{{ res.currency }}</span>
                </div>
                <div class="kpi-card">
                  <span class="kpi-label">آخر سعر مرصود</span>
                  <span class="kpi-value" style="color: var(--accent-primary);">
                    {{ series.latest_price | formatDecimal:'—' }} {{ res.currency }}
                  </span>
                </div>
              </div>

              <app-price-chart [points]="series.points" [currency]="res.currency" />

              <div class="table-wrap" style="margin-top: 1rem;">
                <table class="data-table compact">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Listing ID</th>
                      <th>السعر</th>
                      <th>النوع</th>
                      <th>التوقيت (UTC)</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (pt of series.points; track pt.observation_id) {
                      <tr>
                        <td class="mono">{{ pt.observation_id }}</td>
                        <td class="mono">{{ pt.listing_id ?? '—' }}</td>
                        <td class="mono" style="font-weight: 700;">{{ pt.price | formatDecimal }} {{ pt.currency }}</td>
                        <td class="mono">{{ pt.source_type }}</td>
                        <td class="mono" style="font-size: 0.78rem;">
                          {{ pt.observed_at | date: 'yyyy-MM-dd HH:mm:ss' }}
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            </section>
          }
        </div>
      }
    }
  `,
})
export class HistoryComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);
  private readonly route = inject(ActivatedRoute);

  readonly prefs = this.prefsService.prefs;
  readonly availableListings = signal<ListingView[]>([]);
  readonly selectedQuickListing = signal<string>('');
  readonly loading = signal(false);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly result = signal<PriceHistoryResponse | null>(null);

  giftIdentityId: number | null = null;
  listingId: number | null = null;
  currency = 'TON';
  sourceCode = '';

  ngOnInit(): void {
    this.api
      .getListings({
        page: 1,
        page_size: 50,
        include_mock: this.prefs().includeMock,
        include_stale: this.prefs().includeStale,
      })
      .subscribe({
        next: (res) => this.availableListings.set(res.items),
        error: () => {},
      });

    this.route.queryParamMap.subscribe((params) => {
      const gid = params.get('gift_identity_id');
      const lid = params.get('listing_id');
      const cur = params.get('currency');
      if (gid && Number(gid) > 0) {
        this.giftIdentityId = Number(gid);
        this.listingId = lid && Number(lid) > 0 ? Number(lid) : null;
        if (cur) this.currency = cur;
        this.load();
      }
    });
  }

  onQuickSelect(listingIdStr: string): void {
    this.selectedQuickListing.set(listingIdStr);
    const found = this.availableListings().find((x) => String(x.id) === String(listingIdStr));
    if (found) {
      this.giftIdentityId = found.gift_identity_id;
      this.listingId = found.id;
      this.currency = found.currency;
      this.load();
    }
  }

  load(): void {
    if (!this.giftIdentityId || this.giftIdentityId < 1) return;
    this.loading.set(true);
    this.error.set(null);
    this.api
      .getPriceHistory({
        gift_identity_id: this.giftIdentityId,
        currency: this.currency,
        source_code: this.sourceCode.trim() || undefined,
        listing_id: this.listingId || undefined,
        include_mock: this.prefs().includeMock,
      })
      .subscribe({
        next: (res) => {
          this.result.set(res);
          this.loading.set(false);
        },
        error: (err: ApiErrorInfo) => {
          this.error.set(err);
          this.loading.set(false);
        },
      });
  }
}
