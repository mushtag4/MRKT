import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { FloorPriceResponse } from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe } from '../../shared/pipes/format-decimal.pipe';

@Component({
  selector: 'app-floors',
  standalone: true,
  imports: [DatePipe, FormsModule, RouterLink, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">أقل الأسعار</h1>
        <p class="page-subtitle">معرفة أقل سعر عرض متاح حالياً لكل مجموعة أو سمة مفصولاً حسب المصدر والعملة</p>
      </div>
      <div style="display: flex; gap: 0.45rem; flex-wrap: wrap;">
        <a routerLink="/listings" class="btn btn-sm">عروض السوق</a>
        <a routerLink="/comparison" class="btn btn-sm">مقارنة الأسعار</a>
        <a routerLink="/history" class="btn btn-sm">سجل الأسعار</a>
      </div>
    </div>

    <form class="card" (ngSubmit)="load()" style="margin-bottom: 1.25rem;">
      <div class="filters-bar">
        <div class="field">
          <label>Collection (مطلوب) *</label>
          <input class="input" [(ngModel)]="collection" name="collection" required placeholder="مثال: Plush Pepe" />
        </div>
        <div class="field">
          <label>Model (اختياري)</label>
          <input class="input" [(ngModel)]="model" name="model" placeholder="مثال: Gold" />
        </div>
        <div class="field">
          <label>Backdrop (اختياري)</label>
          <input class="input" [(ngModel)]="backdrop" name="backdrop" placeholder="مثال: Midnight" />
        </div>
        <div class="field">
          <label>Symbol (اختياري)</label>
          <input class="input" [(ngModel)]="symbol" name="symbol" placeholder="مثال: Crown" />
        </div>
        <div class="field">
          <label>العملة (اختياري)</label>
          <select class="select" [(ngModel)]="currency" name="currency">
            <option value="">الكل (منفصلة)</option>
            <option value="TON">TON</option>
            <option value="STARS">STARS</option>
            <option value="GRAM">GRAM</option>
          </select>
        </div>
        <div class="field">
          <label>المصدر (اختياري)</label>
          <input class="input" [(ngModel)]="sourceCode" name="sourceCode" placeholder="mrkt / giftsniper" />
        </div>
      </div>

      <div style="display: flex; justify-content: flex-end; gap: 0.5rem;">
        <button type="submit" class="btn btn-primary" [disabled]="loading() || !collection.trim()">
          حساب Floor Prices
        </button>
      </div>
    </form>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر حساب Floor Prices"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else if (result(); as res) {
      <div class="card" style="margin-bottom: 1.15rem;">
        <div style="display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; justify-content: space-between;">
          <div style="display: flex; flex-wrap: wrap; gap: 0.65rem; align-items: center;">
            <span>مستوى التجميع:</span>
            <app-status-badge [value]="res.level" />
            @if (res.is_exploratory_indicator) {
              <span class="badge badge-warning">مؤشر استكشافي — لا يُعتمد للمقارنة الدقيقة</span>
            } @else {
              <span class="badge badge-success">مطابقة سمات كاملة</span>
            }
          </div>
          <span style="color: var(--text-secondary); font-size: 0.85rem;">
            مستبعد لعدم الحداثة أو النقص: <strong class="mono">{{ res.excluded_stale_or_invalid_count }}</strong>
          </span>
        </div>
      </div>

      @if (res.overall_min_by_currency.length > 0) {
        <div class="kpi-grid">
          @for (ov of res.overall_min_by_currency; track ov.currency) {
            <div class="kpi-card">
              <span class="kpi-label">أقل عرض إجمالي بعملة {{ ov.currency }}</span>
              <span class="kpi-value">{{ ov.floor_price | formatDecimal }} <small>{{ ov.currency }}</small></span>
              <span class="kpi-meta">المصدر: <span class="mono">{{ ov.source_code }}</span> — عرض #{{ ov.listing_id }}</span>
            </div>
          }
        </div>
      }

      @if (res.floors_by_source_currency.length === 0) {
        <app-state-panel
          mode="empty"
          title="لا توجد عروض مؤهلة"
          message="لم يتم العثور على عروض نشطة وحديثة تطابق المستوى والسمات المطلوبة."
        />
      } @else {
        <div class="table-wrap">
          <table class="data-table" [class.compact]="prefs().compactTables">
            <thead>
              <tr>
                <th>المصدر</th>
                <th>العملة</th>
                <th>Floor Price</th>
                <th>العروض المؤهلة</th>
                <th>معرف العرض</th>
                <th>وقت الرصد</th>
                <th>التنبيه</th>
              </tr>
            </thead>
            <tbody>
              @for (row of res.floors_by_source_currency; track row.source_code + row.currency) {
                <tr>
                  <td class="mono" style="font-weight: 600;">{{ row.source_code }}</td>
                  <td class="mono">{{ row.currency }}</td>
                  <td class="mono" style="font-weight: 700; color: var(--accent-primary);">
                    {{ row.floor_price | formatDecimal }} {{ row.currency }}
                  </td>
                  <td class="mono">{{ row.eligible_count }}</td>
                  <td class="mono">#{{ row.listing_id }}</td>
                  <td class="mono" style="font-size: 0.8rem;">
                    {{ row.observed_at | date: 'yyyy-MM-dd HH:mm' }}
                  </td>
                  <td style="font-size: 0.78rem; color: var(--text-muted);">
                    أقل عرض نشط (ليس بيعاً محققاً)
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    }
  `,
})
export class FloorsComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);

  readonly prefs = this.prefsService.prefs;
  readonly loading = signal(false);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly result = signal<FloorPriceResponse | null>(null);

  collection = 'Plush Pepe';
  model = '';
  backdrop = '';
  symbol = '';
  currency = '';
  sourceCode = '';

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    if (!this.collection.trim()) return;
    this.loading.set(true);
    this.error.set(null);
    this.api
      .getFloors({
        collection: this.collection.trim(),
        model: this.model.trim() || undefined,
        backdrop: this.backdrop.trim() || undefined,
        symbol: this.symbol.trim() || undefined,
        currency: this.currency || undefined,
        source_code: this.sourceCode.trim() || undefined,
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
