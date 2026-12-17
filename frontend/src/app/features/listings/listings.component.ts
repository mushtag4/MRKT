import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ListingView } from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';

@Component({
  selector: 'app-listings',
  standalone: true,
  imports: [DatePipe, FormsModule, RouterLink, StatePanelComponent, StatusBadgeComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">إدراجات السوق (Market Listings)</h1>
        <p class="page-subtitle">استعراض العروض النشطة والتاريخية مع فلاتر السمات الدقيقة وحداثة البيانات</p>
      </div>
      <button type="button" class="btn btn-primary" (click)="search()" [disabled]="loading()">
        بحث وتحديث
      </button>
    </div>

    <form class="card" (ngSubmit)="applyFilters()" style="margin-bottom: 1.25rem;">
      <div class="filters-bar">
        <div class="field">
          <label>Collection</label>
          <input class="input" [(ngModel)]="collection" name="collection" placeholder="مثال: Plush Pepe" />
        </div>
        <div class="field">
          <label>Model</label>
          <input class="input" [(ngModel)]="model" name="model" placeholder="مثال: Gold" />
        </div>
        <div class="field">
          <label>Backdrop</label>
          <input class="input" [(ngModel)]="backdrop" name="backdrop" placeholder="مثال: Midnight" />
        </div>
        <div class="field">
          <label>Symbol</label>
          <input class="input" [(ngModel)]="symbol" name="symbol" placeholder="مثال: Crown" />
        </div>
        <div class="field">
          <label>المصدر (Source)</label>
          <input class="input" [(ngModel)]="sourceCode" name="sourceCode" placeholder="mrkt / giftsniper" />
        </div>
        <div class="field">
          <label>العملة (Currency)</label>
          <select class="select" [(ngModel)]="currency" name="currency">
            <option value="">الكل</option>
            <option value="TON">TON</option>
            <option value="STARS">STARS</option>
            <option value="GRAM">GRAM</option>
          </select>
        </div>
        <div class="field">
          <label>الحالة (Status)</label>
          <select class="select" [(ngModel)]="status" name="status">
            <option value="ACTIVE">ACTIVE</option>
            <option value="SOLD">SOLD</option>
            <option value="EXPIRED">EXPIRED</option>
            <option value="UNAVAILABLE">UNAVAILABLE</option>
          </select>
        </div>
        <div class="field">
          <label>الترتيب</label>
          <select class="select" [(ngModel)]="sortBy" name="sortBy">
            <option value="price">السعر</option>
            <option value="observed_at">وقت الرصد</option>
          </select>
        </div>
        <div class="field">
          <label>الاتجاه</label>
          <select class="select" [(ngModel)]="sortOrder" name="sortOrder">
            <option value="asc">تصاعدي</option>
            <option value="desc">تنازلي</option>
          </select>
        </div>
      </div>

      <div style="display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; justify-content: space-between;">
        <label style="display: inline-flex; align-items: center; gap: 0.45rem; color: var(--text-secondary); cursor: pointer;">
          <input type="checkbox" [(ngModel)]="includeStale" name="includeStale" />
          <span>تضمين العروض القديمة (Include Stale)</span>
        </label>
        <div style="display: flex; gap: 0.5rem;">
          <button type="button" class="btn" (click)="resetFilters()">إعادة ضبط</button>
          <button type="submit" class="btn btn-primary">تطبيق الفلاتر</button>
        </div>
      </div>
    </form>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل الإدراجات"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="search()"
      />
    } @else if (items().length === 0) {
      <app-state-panel
        mode="empty"
        title="لا توجد إدراجات مطابقة"
        message="جرّب تخفيف الفلاتر أو التحقق من إعدادات الحداثة وMock في صفحة الإعدادات."
      />
    } @else {
      <div class="table-wrap">
        <table class="data-table" [class.compact]="prefs().compactTables">
          <thead>
            <tr>
              <th>#</th>
              <th>Collection</th>
              <th>Model</th>
              <th>Backdrop</th>
              <th>Symbol</th>
              <th>السعر</th>
              <th>المصدر</th>
              <th>الحالة / الحداثة</th>
              <th>وقت الرصد</th>
              <th>تحليل</th>
            </tr>
          </thead>
          <tbody>
            @for (item of items(); track item.id) {
              <tr>
                <td class="mono">{{ item.id }}</td>
                <td style="font-weight: 600;">
                  {{ item.collection }}
                  @if (item.is_test_mock) {
                    <span class="badge badge-warning" style="margin-right: 0.35rem;">MOCK</span>
                  }
                </td>
                <td>{{ item.model || '—' }}</td>
                <td>{{ item.backdrop || '—' }}</td>
                <td>{{ item.symbol || '—' }}</td>
                <td class="mono" style="font-weight: 700; color: var(--accent-primary);">
                  {{ item.price }} {{ item.currency }}
                </td>
                <td class="mono">{{ item.source_code }}</td>
                <td>
                  <div style="display: flex; gap: 0.35rem; flex-wrap: wrap;">
                    <app-status-badge [value]="item.status" />
                    <app-status-badge [value]="item.freshness_status" />
                  </div>
                </td>
                <td class="mono" style="font-size: 0.8rem;">
                  {{ item.observed_at | date: 'yyyy-MM-dd HH:mm' }}
                </td>
                <td>
                  <div style="display: flex; gap: 0.35rem;">
                    <a
                      [routerLink]="['/comparison']"
                      [queryParams]="{ listing_id: item.id }"
                      class="btn btn-sm"
                    >
                      مقارنة
                    </a>
                    <a
                      [routerLink]="['/history']"
                      [queryParams]="{
                        gift_identity_id: item.gift_identity_id,
                        listing_id: item.id,
                        currency: item.currency
                      }"
                      class="btn btn-sm"
                    >
                      السجل
                    </a>
                  </div>
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>

      <div class="pagination">
        <span>إجمالي النتائج: <strong class="mono">{{ total() }}</strong> — صفحة <strong class="mono">{{ page() }}</strong> من <strong class="mono">{{ totalPages() }}</strong></span>
        <div style="display: flex; gap: 0.5rem;">
          <button type="button" class="btn btn-sm" [disabled]="page() <= 1" (click)="goToPage(page() - 1)">
            السابق
          </button>
          <button type="button" class="btn btn-sm" [disabled]="page() >= totalPages()" (click)="goToPage(page() + 1)">
            التالي
          </button>
        </div>
      </div>
    }
  `,
})
export class ListingsComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);

  readonly prefs = this.prefsService.prefs;
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly items = signal<ListingView[]>([]);
  readonly total = signal(0);
  readonly page = signal(1);
  readonly pageSize = signal(this.prefs().defaultPageSize);

  collection = '';
  model = '';
  backdrop = '';
  symbol = '';
  sourceCode = '';
  currency = '';
  status: 'ACTIVE' | 'SOLD' | 'EXPIRED' | 'UNAVAILABLE' = 'ACTIVE';
  sortBy: 'price' | 'observed_at' = 'price';
  sortOrder: 'asc' | 'desc' = 'asc';
  includeStale = this.prefs().includeStale;

  readonly totalPages = computed(() => Math.max(1, Math.ceil(this.total() / this.pageSize())));

  ngOnInit(): void {
    this.search();
  }

  applyFilters(): void {
    this.page.set(1);
    this.search();
  }

  resetFilters(): void {
    this.collection = '';
    this.model = '';
    this.backdrop = '';
    this.symbol = '';
    this.sourceCode = '';
    this.currency = '';
    this.status = 'ACTIVE';
    this.sortBy = 'price';
    this.sortOrder = 'asc';
    this.includeStale = this.prefs().includeStale;
    this.page.set(1);
    this.search();
  }

  goToPage(nextPage: number): void {
    this.page.set(nextPage);
    this.search();
  }

  search(): void {
    this.loading.set(true);
    this.error.set(null);
    this.api
      .getListings({
        collection: this.collection.trim() || undefined,
        model: this.model.trim() || undefined,
        backdrop: this.backdrop.trim() || undefined,
        symbol: this.symbol.trim() || undefined,
        source_code: this.sourceCode.trim() || undefined,
        currency: this.currency || undefined,
        status: this.status,
        include_stale: this.includeStale,
        include_mock: this.prefs().includeMock,
        sort_by: this.sortBy,
        sort_order: this.sortOrder,
        page: this.page(),
        page_size: this.pageSize(),
      })
      .subscribe({
        next: (res) => {
          this.items.set(res.items);
          this.total.set(res.total);
          this.page.set(res.page);
          this.loading.set(false);
        },
        error: (err: ApiErrorInfo) => {
          this.error.set(err);
          this.loading.set(false);
        },
      });
  }
}
