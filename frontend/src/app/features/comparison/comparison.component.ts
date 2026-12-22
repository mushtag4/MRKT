import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { CrossMarketComparison, ListingView } from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe } from '../../shared/pipes/format-decimal.pipe';
import { formatOperationalReason } from '../../shared/pipes/format-reason.pipe';

@Component({
  selector: 'app-comparison',
  standalone: true,
  imports: [DatePipe, FormsModule, RouterLink, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">مقارنة الأسعار</h1>
        <p class="page-subtitle">مقارنة سعر عرض محدد مع المصادر الأخرى المطابقة في السمات والعملة</p>
      </div>
      <div style="display: flex; gap: 0.45rem; flex-wrap: wrap;">
        <a routerLink="/listings" class="btn btn-sm">عروض السوق</a>
        <a routerLink="/floors" class="btn btn-sm">أقل الأسعار</a>
        <a routerLink="/history" class="btn btn-sm">سجل الأسعار</a>
      </div>
    </div>

    <form class="card" (ngSubmit)="compare()" style="margin-bottom: 1.25rem;">
      <div class="filters-bar">
        <div class="field">
          <label>اختر من الإدراجات المتاحة</label>
          <select
            class="select"
            [ngModel]="listingId ?? ''"
            (ngModelChange)="onSelectListing($event)"
            name="selectedListing"
          >
            <option value="">-- اختر إدراجاً أو أدخل المعرف --</option>
            @for (item of availableListings(); track item.id) {
              <option [value]="item.id">
                #{{ item.id }} — {{ item.collection }} ({{ item.source_code }}: {{ item.price }} {{ item.currency }})
              </option>
            }
          </select>
        </div>

        <div class="field">
          <label>أو أدخل Listing ID مباشرة *</label>
          <input
            class="input mono"
            type="number"
            min="1"
            [(ngModel)]="listingId"
            name="listingId"
            placeholder="مثال: 1"
          />
        </div>

        <div class="field">
          <label>مصادر مرجعية محددة (اختياري، مفصولة بفاصلة)</label>
          <input
            class="input"
            [(ngModel)]="referenceSourcesRaw"
            name="referenceSourcesRaw"
            placeholder="مثال: giftsniper, telegram_native"
          />
        </div>

        <button type="submit" class="btn btn-primary" [disabled]="loading() || !listingId">
          تنفيذ المقارنة
        </button>
      </div>
    </form>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تنفيذ المقارنة"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="compare()"
      />
    } @else if (!result()) {
      <app-state-panel
        mode="empty"
        title="اختر إدراجاً للمقارنة"
        message="حدد إدراجاً من القائمة أعلاه أو أدخل Listing ID لعرض المقارنة بين الأسواق."
      />
    } @else if (result(); as res) {
      <div class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <div style="display: flex; align-items: center; gap: 0.75rem; flex-wrap: wrap;">
            <h2 class="card-title">نتيجة المقارنة</h2>
            <app-status-badge [value]="res.status" />
          </div>
          <span class="mono" style="color: var(--text-secondary);">العملة: {{ res.currency }}</span>
        </div>

        @if (res.status !== 'COMPARABLE') {
          <div class="notice notice-warning" style="margin-bottom: 1rem;">
            <div>
              <strong>سبب عدم قابلية المقارنة:</strong>
              <span>{{ reasonDescription(res.status) }}</span>
              @if (res.warnings.length > 0) {
                <div style="margin-top: 0.35rem; font-size: 0.84rem;">
                  {{ formatWarnings(res.warnings) }}
                </div>
              }
            </div>
          </div>
        }

        <div class="kpi-grid" style="margin-bottom: 0;">
          <div class="kpi-card">
            <span class="kpi-label">سعر العرض المرشح</span>
            <span class="kpi-value">{{ res.candidate_listing.price | formatDecimal }} {{ res.currency }}</span>
            <span class="kpi-meta mono">{{ res.candidate_listing.source_code }} — #{{ res.candidate_listing.id }}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">السعر المرجعي (مصدر مختلف)</span>
            <span class="kpi-value">{{ res.reference_price !== null ? ((res.reference_price | formatDecimal) + ' ' + res.currency) : 'غير متوفر' }}</span>
            <span class="kpi-meta mono">
              {{ res.reference_listing ? res.reference_listing.source_code + ' — #' + res.reference_listing.id : 'غير متوفر' }}
            </span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">فرق السعر</span>
            <span class="kpi-value">{{ res.price_diff !== null ? ((res.price_diff | formatDecimal) + ' ' + res.currency) : 'غير متوفر' }}</span>
            <span class="kpi-meta">المرجعي − المرشح</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">نسبة الخصم</span>
            <span class="kpi-value" [style.color]="res.discount_pct ? 'var(--status-success)' : 'var(--text-muted)'">
              {{ res.discount_pct !== null ? (res.discount_pct | formatDecimal) + '%' : 'غير متوفر' }}
            </span>
          </div>
        </div>
      </div>

      <div class="grid-2">
        <section class="card">
          <h3 class="card-title" style="margin-bottom: 0.85rem;">تفاصيل الإدراج المرشح</h3>
          <div style="display: grid; gap: 0.45rem; font-size: 0.88rem;">
            <div><strong>المجموعة:</strong> {{ res.candidate_listing.collection }}</div>
            <div><strong>النموذج:</strong> {{ res.candidate_listing.model || 'غير متوفر' }}</div>
            <div><strong>الخلفية:</strong> {{ res.candidate_listing.backdrop || 'غير متوفر' }}</div>
            <div><strong>الرمز:</strong> {{ res.candidate_listing.symbol || 'غير متوفر' }}</div>
            <div><strong>المصدر:</strong> <span class="mono">{{ res.candidate_listing.source_code }}</span></div>
            <div><strong>الحداثة:</strong> <app-status-badge [value]="res.candidate_listing.freshness_status" /></div>
            <div><strong>وقت الرصد:</strong> <span class="mono">{{ res.candidate_listing.observed_at | date: 'yyyy-MM-dd HH:mm' }}</span></div>
          </div>
        </section>

        <section class="card">
          <h3 class="card-title" style="margin-bottom: 0.85rem;">تفاصيل الإدراج المرجعي</h3>
          @if (res.reference_listing; as ref) {
            <div style="display: grid; gap: 0.45rem; font-size: 0.88rem;">
              <div><strong>Collection:</strong> {{ ref.collection }}</div>
              <div><strong>Model:</strong> {{ ref.model || 'NULL' }}</div>
              <div><strong>Backdrop:</strong> {{ ref.backdrop || 'NULL' }}</div>
              <div><strong>Symbol:</strong> {{ ref.symbol || 'NULL' }}</div>
              <div><strong>المصدر:</strong> <span class="mono">{{ ref.source_code }}</span></div>
              <div><strong>الحداثة:</strong> <app-status-badge [value]="ref.freshness_status" /></div>
              <div><strong>وقت الرصد:</strong> <span class="mono">{{ ref.observed_at | date: 'yyyy-MM-dd HH:mm' }}</span></div>
            </div>
          } @else {
            <div style="color: var(--text-secondary);">لا يوجد إدراج مرجعي مؤهل لهذه المقارنة.</div>
          }
        </section>
      </div>
    }
  `,
})
export class ComparisonComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly prefsService = inject(PreferencesService);
  private readonly route = inject(ActivatedRoute);

  readonly prefs = this.prefsService.prefs;
  readonly availableListings = signal<ListingView[]>([]);
  readonly loading = signal(false);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly result = signal<CrossMarketComparison | null>(null);

  listingId: number | null = null;
  referenceSourcesRaw = '';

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
        error: () => {
          // Non-blocking: user can still enter listing_id manually
        },
      });

    this.route.queryParamMap.subscribe((params) => {
      const idParam = params.get('listing_id');
      if (idParam && Number(idParam) > 0) {
        this.listingId = Number(idParam);
        this.compare();
      }
    });
  }

  onSelectListing(val: string | number): void {
    this.listingId = val ? Number(val) : null;
    if (this.listingId) {
      this.compare();
    }
  }

  formatWarnings(warnings: readonly string[]): string {
    return warnings.map((w) => formatOperationalReason(w)).join(' · ');
  }

  compare(): void {
    if (!this.listingId || this.listingId < 1) return;
    this.loading.set(true);
    this.error.set(null);

    const refs = this.referenceSourcesRaw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    this.api
      .compareListing(this.listingId, this.prefs().includeMock, refs.length ? refs : undefined)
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

  reasonDescription(status: string): string {
    switch (status) {
      case 'PARTIAL_ATTRIBUTES':
        return 'السمات الأربع (Collection + Model + Backdrop + Symbol) غير مكتملة، لذا تُمنع المقارنة.';
      case 'CURRENCY_MISMATCH':
        return 'توجد عروض مطابقة بعملة مختلفة فقط، ولا يتم التحويل بين العملات بدون مصدر FX معتمد.';
      case 'CANDIDATE_STALE':
        return 'العرض المرشح تجاوز مدة الحداثة (TTL) المحددة لمصدره.';
      case 'UNKNOWN_FRESHNESS_POLICY':
        return 'سياسة TTL غير مضبوطة لمصدر العرض المرشح.';
      case 'FUTURE_TIMESTAMP':
        return 'توقيت الرصد في المستقبل (CLOCK_SKEW_TOLERANCE_SECONDS = 0).';
      case 'CANDIDATE_UNAVAILABLE':
        return 'العرض المرشح غير نشط أو منتهي الصلاحية أو من مصدر معطل.';
      case 'NO_REFERENCE_DATA':
        return 'لا توجد عروض نشطة وحديثة مطابقة في مصادر أخرى بنفس العملة.';
      default:
        return status;
    }
  }
}
