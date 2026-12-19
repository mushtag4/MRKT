import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import {
  FX_SUPPORTED_CURRENCIES,
  FxCurrencyVariant,
  FxProviderHealthItem,
  FxProviderStatus,
  FxRateType,
  FxRegion,
  FxSnapshotItem,
  FxSnapshotStatus,
} from '../../core/models/fx.models';
import { AuthService } from '../../core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';

type SortField = 'effective_from' | 'snapshot_id' | 'rate_value';

function toLocalDateTimeInput(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatApiError(err: unknown): string {
  const info = err as ApiErrorInfo | undefined;
  if (!info || typeof info.status !== 'number') {
    return 'حدث خطأ غير متوقع أثناء الاتصال بالخادم.';
  }
  if (info.status === 401) {
    return 'انتهت الجلسة أو يلزم تسجيل الدخول (401).';
  }
  if (info.status === 403) {
    return 'لا تملك الصلاحية الكافية لتنفيذ هذه العملية (403).';
  }
  const codePrefix = info.code ? `[${info.code}] ` : '';
  return `${codePrefix}${info.detail || info.message}`;
}

@Component({
  selector: 'app-fx',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent],
  template: `
    <div class="page-header" dir="rtl">
      <div>
        <h1 class="page-title">إدارة أسعار الصرف (FX Management)</h1>
        <p class="page-subtitle">
          فصل صارم بين السعر الرسمي (<code>OFFICIAL_RATE</code>) وسعر السوق (<code>MARKET_RATE</code>)
          دون أي استبدال تلقائي أو استنتاج لفئة الأوراق النقدية.
        </p>
      </div>
      <div class="fx-header-actions">
        <button type="button" class="btn" (click)="refreshAll()" [disabled]="loading()">
          {{ loading() ? 'جاري التحديث...' : 'تحديث البيانات' }}
        </button>
      </div>
    </div>

    <div class="notice notice-info" role="note" dir="rtl">
      <div class="notice-body">
        <strong>قواعد العزل المعتمدة (DEC-10-06 / DEC-11-01..03 / DEC-12-01..03)</strong>
        <div>
          لا يُستبدل السعر الرسمي بسعر السوق أو العكس، ولا تُدمج أسعار <strong>صنعاء</strong> و<strong>عدن</strong>.
          حقل الفئة النقدية (<code>OLD_NOTES</code> / <code>NEW_NOTES</code>) اختياري ولا يُستنتج تلقائيًا.
          الاعتماد متاح لـ <code>ADMIN</code> (بما في ذلك اعتماد نفس السعر الذي أدخله وفق <code>DEC-12-01</code>).
        </div>
      </div>
    </div>

    @if (feedback(); as msg) {
      <div
        class="notice"
        [class.notice-success]="msg.type === 'success'"
        [class.notice-danger]="msg.type === 'error'"
        role="status"
        dir="rtl"
      >
        <div class="notice-body">
          <span>{{ msg.text }}</span>
        </div>
        <button type="button" class="btn btn-sm" (click)="feedback.set(null)">إغلاق</button>
      </div>
    }

    <!-- Separated Active Rate Cards -->
    <section class="fx-grid-two" dir="rtl">
      <article class="card fx-card-official">
        <div class="card-header">
          <h2 class="card-title">السعر الرسمي (OFFICIAL_RATE)</h2>
          <span class="badge badge-info">Cache TTL: 900s</span>
        </div>
        <div class="fx-inline-form">
          <select class="select" [(ngModel)]="officialBase" aria-label="العملة الأساسية للسعر الرسمي">
            @for (c of currencies; track c) {
              <option [value]="c">{{ c }}</option>
            }
          </select>
          <select class="select" [(ngModel)]="officialQuote" aria-label="العملة المقابلة للسعر الرسمي">
            @for (c of currencies; track c) {
              <option [value]="c">{{ c }}</option>
            }
          </select>
          <button
            type="button"
            class="btn btn-primary"
            (click)="loadActiveOfficial()"
            [disabled]="officialLoading()"
          >
            جلب
          </button>
        </div>
        @if (officialError(); as err) {
          <div class="fx-error-box" role="alert">{{ err }}</div>
        } @else if (activeOfficial(); as rec) {
          <div class="fx-rate-readout">
            <div class="fx-rate-value">{{ rec.rate_value }} {{ rec.quote_currency }}</div>
            <div class="fx-rate-meta">1 {{ rec.base_currency }} | المزوّد: {{ rec.provider }}</div>
            <div class="fx-rate-meta">
              الحالة: <span class="badge" [class]="statusBadgeClass(rec.status)">{{ statusLabel(rec.status) }}</span>
              | يسري من: {{ rec.effective_from | date: 'short' }}
              | ينتهي: {{ rec.expires_at ? (rec.expires_at | date: 'short') : 'غير محدد' }}
            </div>
            <div class="fx-rate-meta">
              وقت المصدر: {{ rec.quoted_at | date: 'short' }} | وقت الجلب: {{ rec.fetched_at | date: 'short' }}
            </div>
          </div>
        } @else {
          <p class="fx-muted">لا يوجد سعر رسمي نشط محمّل بعد. اختر الزوج واضغط «جلب».</p>
        }
      </article>

      <article class="card fx-card-market">
        <div class="card-header">
          <h2 class="card-title">سعر السوق (MARKET_RATE)</h2>
          <span class="badge badge-warning">Cache TTL: 60s</span>
        </div>
        <div class="fx-inline-form">
          <select class="select" [(ngModel)]="marketBase" aria-label="العملة الأساسية لسعر السوق">
            @for (c of currencies; track c) {
              <option [value]="c">{{ c }}</option>
            }
          </select>
          <select class="select" [(ngModel)]="marketQuote" aria-label="العملة المقابلة لسعر السوق">
            @for (c of currencies; track c) {
              <option [value]="c">{{ c }}</option>
            }
          </select>
          <select class="select" [(ngModel)]="marketRegion" aria-label="المنطقة">
            <option value="SANA_A">صنعاء (SANA_A)</option>
            <option value="ADEN">عدن (ADEN)</option>
          </select>
          <select class="select" [(ngModel)]="marketVariant" aria-label="الفئة النقدية اختيارية">
            <option value="">دون فئة محددة</option>
            <option value="OLD_NOTES">طبعة قديمة (OLD_NOTES)</option>
            <option value="NEW_NOTES">طبعة جديدة (NEW_NOTES)</option>
          </select>
          <button
            type="button"
            class="btn btn-primary"
            (click)="loadActiveMarket()"
            [disabled]="marketLoading()"
          >
            جلب
          </button>
        </div>
        @if (marketError(); as err) {
          <div class="fx-error-box" role="alert">{{ err }}</div>
        } @else if (activeMarket(); as rec) {
          <div class="fx-rate-readout">
            <div class="fx-rate-value">{{ rec.rate_value }} {{ rec.quote_currency }}</div>
            <div class="fx-rate-meta">
              1 {{ rec.base_currency }} | المنطقة: {{ regionLabel(rec.region) }}
              | الفئة: {{ variantLabel(rec.currency_variant) }}
            </div>
            <div class="fx-rate-meta">
              الحالة: <span class="badge" [class]="statusBadgeClass(rec.status)">{{ statusLabel(rec.status) }}</span>
              | المزوّد: {{ rec.provider }}
              | المرجع: {{ rec.source_reference || '—' }}
            </div>
            <div class="fx-rate-meta">
              يسري من: {{ rec.effective_from | date: 'short' }}
              | ينتهي: {{ rec.expires_at ? (rec.expires_at | date: 'short') : 'غير محدد' }}
            </div>
          </div>
        } @else {
          <p class="fx-muted">لا يوجد سعر سوق نشط محمّل بعد. اختر الزوج والمنطقة واضغط «جلب».</p>
        }
      </article>
    </section>

    <!-- Manual Market Rate Entry (ADMIN / OPERATOR only) -->
    @if (canSubmit()) {
      <section class="card" dir="rtl">
        <div class="card-header">
          <h2 class="card-title">إدخال سعر سوق يدوي مراقب (Manual Audited Entry)</h2>
          <span class="badge">MARKET_RATE فقط</span>
        </div>
        <form class="fx-entry-grid" (ngSubmit)="submitMarketRate()">
          <label class="fx-field">
            <span>العملة الأساسية</span>
            <select class="select" name="formBase" [(ngModel)]="formBase">
              @for (c of currencies; track c) {
                <option [value]="c">{{ c }}</option>
              }
            </select>
          </label>

          <label class="fx-field">
            <span>العملة المقابلة</span>
            <select class="select" name="formQuote" [(ngModel)]="formQuote">
              @for (c of currencies; track c) {
                <option [value]="c">{{ c }}</option>
              }
            </select>
          </label>

          <label class="fx-field">
            <span>قيمة السعر (&gt; 0)</span>
            <input
              class="input"
              name="formRate"
              type="number"
              step="0.000001"
              min="0.000001"
              [(ngModel)]="formRate"
              placeholder="مثال: 535.50"
              required
            />
          </label>

          <label class="fx-field">
            <span>المنطقة (إلزامية لـ YER)</span>
            <select class="select" name="formRegion" [(ngModel)]="formRegion">
              <option value="SANA_A">صنعاء (SANA_A)</option>
              <option value="ADEN">عدن (ADEN)</option>
            </select>
          </label>

          <label class="fx-field">
            <span>الفئة النقدية (اختيارية)</span>
            <select class="select" name="formVariant" [(ngModel)]="formVariant">
              <option value="">غير محددة (NULL)</option>
              <option value="OLD_NOTES">طبعة قديمة (OLD_NOTES)</option>
              <option value="NEW_NOTES">طبعة جديدة (NEW_NOTES)</option>
            </select>
          </label>

          <label class="fx-field">
            <span>المرجع / الدليل المصدر</span>
            <input
              class="input"
              name="formSource"
              type="text"
              [(ngModel)]="formSource"
              placeholder="مثال: bulletin-2026-12-19"
              required
            />
          </label>

          <label class="fx-field">
            <span>بداية السريان</span>
            <input
              class="input"
              name="formEffectiveFrom"
              type="datetime-local"
              dir="ltr"
              [(ngModel)]="formEffectiveFrom"
              required
            />
          </label>

          <label class="fx-field">
            <span>انتهاء الصلاحية (اختياري)</span>
            <input
              class="input"
              name="formExpiresAt"
              type="datetime-local"
              dir="ltr"
              [(ngModel)]="formExpiresAt"
            />
          </label>

          <div class="fx-submit-row">
            <button type="submit" class="btn btn-primary" [disabled]="submitting()">
              {{ submitting() ? 'جاري الإرسال...' : 'إرسال للمراجعة (PENDING)' }}
            </button>
            @if (formError(); as ferr) {
              <span class="fx-error-text" role="alert">{{ ferr }}</span>
            }
          </div>
        </form>
      </section>
    }

    <!-- Historical Snapshots -->
    <section class="card" dir="rtl">
      <div class="card-header">
        <h2 class="card-title">سجل لقطات أسعار الصرف (Snapshots History)</h2>
        <div class="fx-inline-form">
          <select class="select" [(ngModel)]="filterRateType" (ngModelChange)="loadSnapshots()">
            <option value="">كل الأنواع</option>
            <option value="OFFICIAL_RATE">OFFICIAL_RATE</option>
            <option value="MARKET_RATE">MARKET_RATE</option>
          </select>
          <select class="select" [(ngModel)]="filterRegion" (ngModelChange)="loadSnapshots()">
            <option value="">كل المناطق</option>
            <option value="SANA_A">صنعاء</option>
            <option value="ADEN">عدن</option>
          </select>
          <select class="select" [(ngModel)]="filterVariant" (ngModelChange)="loadSnapshots()">
            <option value="">كل الفئات</option>
            <option value="OLD_NOTES">OLD_NOTES</option>
            <option value="NEW_NOTES">NEW_NOTES</option>
          </select>
          <select class="select" [(ngModel)]="filterStatus" (ngModelChange)="loadSnapshots()">
            <option value="">كل الحالات</option>
            <option value="PENDING">PENDING</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="REJECTED">REJECTED</option>
            <option value="EXPIRED">EXPIRED</option>
            <option value="SUPERSEDED">SUPERSEDED</option>
          </select>
          <select class="select" [ngModel]="sortBy()" (ngModelChange)="sortBy.set($event)">
            <option value="effective_from">ترتيب: الأحدث سريانًا</option>
            <option value="snapshot_id">ترتيب: المعرّف</option>
            <option value="rate_value">ترتيب: القيمة</option>
          </select>
        </div>
      </div>

      @if (snapshotsError(); as serr) {
        <app-state-panel mode="error" title="تعذر تحميل السجل" [message]="serr" />
      } @else if (snapshotsLoading()) {
        <app-state-panel mode="loading" title="جاري تحميل سجل أسعار الصرف..." />
      } @else if (sortedSnapshots().length === 0) {
        <app-state-panel mode="empty" title="لا توجد لقطات مسجلة" message="أدخل سعر سوق يدويًا أو عدّل الفلاتر." />
      } @else {
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>#</th>
                <th>النوع</th>
                <th>الزوج</th>
                <th>المنطقة / الفئة</th>
                <th>القيمة</th>
                <th>المزوّد / المرجع</th>
                <th>السريان / الانتهاء</th>
                <th>الحالة</th>
                @if (canApprove()) {
                  <th>إجراءات</th>
                }
              </tr>
            </thead>
            <tbody>
              @for (item of sortedSnapshots(); track item.snapshot_id) {
                <tr>
                  <td>{{ item.snapshot_id }}</td>
                  <td>
                    <span class="badge" [class.badge-info]="item.rate_type === 'OFFICIAL_RATE'" [class.badge-warning]="item.rate_type === 'MARKET_RATE'">
                      {{ item.rate_type }}
                    </span>
                  </td>
                  <td>{{ item.base_currency }}/{{ item.quote_currency }}</td>
                  <td>{{ regionLabel(item.region) }} / {{ variantLabel(item.currency_variant) }}</td>
                  <td><strong>{{ item.rate_value }}</strong></td>
                  <td>
                    <div>{{ item.provider }}</div>
                    <small class="fx-muted">{{ item.source_reference || '—' }}</small>
                  </td>
                  <td>
                    <div>{{ item.effective_from | date: 'short' }}</div>
                    <small class="fx-muted">{{ item.expires_at ? (item.expires_at | date: 'short') : 'بلا انتهاء' }}</small>
                  </td>
                  <td>
                    <span class="badge" [class]="statusBadgeClass(item.status)">{{ statusLabel(item.status) }}</span>
                    @if (item.rejection_reason) {
                      <div class="fx-muted">{{ item.rejection_reason }}</div>
                    }
                  </td>
                  @if (canApprove()) {
                    <td>
                      @if (item.status === 'PENDING') {
                        <div class="fx-actions-cell">
                          <button
                            type="button"
                            class="btn btn-primary btn-sm"
                            (click)="approveSnapshot(item.snapshot_id)"
                            [disabled]="actingId() === item.snapshot_id"
                          >
                            اعتماد
                          </button>
                          <button
                            type="button"
                            class="btn btn-danger btn-sm"
                            (click)="openReject(item.snapshot_id)"
                            [disabled]="actingId() === item.snapshot_id"
                          >
                            رفض
                          </button>
                        </div>
                      } @else {
                        <span class="fx-muted">—</span>
                      }
                    </td>
                  }
                </tr>
              }
            </tbody>
          </table>
        </div>
      }

      @if (rejectTargetId(); as rid) {
        <div class="fx-reject-box" role="dialog" aria-label="سبب الرفض">
          <strong>رفض اللقطة #{{ rid }}</strong>
          <input
            class="input"
            type="text"
            [(ngModel)]="rejectReason"
            placeholder="أدخل سبب الرفض (إلزامي)"
          />
          <div class="fx-actions-cell">
            <button type="button" class="btn btn-danger btn-sm" (click)="confirmReject(rid)" [disabled]="actingId() === rid">
              تأكيد الرفض
            </button>
            <button type="button" class="btn btn-sm" (click)="cancelReject()">إلغاء</button>
          </div>
        </div>
      }
    </section>

    <!-- FX Providers Health -->
    <section class="card" dir="rtl">
      <div class="card-header">
        <h2 class="card-title">حالة مزودي أسعار الصرف (Providers Health)</h2>
      </div>
      @if (healthError(); as herr) {
        <div class="fx-error-box" role="alert">{{ herr }}</div>
      } @else if (providersHealth().length === 0) {
        <p class="fx-muted">لا يوجد مزودون مسجلون حاليًا.</p>
      } @else {
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>المزوّد</th>
                <th>النوع</th>
                <th>الحالة</th>
                <th>الطلبات / الأخطاء</th>
                <th>آخر خطأ</th>
              </tr>
            </thead>
            <tbody>
              @for (p of providersHealth(); track p.provider_code) {
                <tr>
                  <td>{{ p.provider_code }}</td>
                  <td>{{ p.rate_type }}</td>
                  <td><span class="badge" [class]="providerBadgeClass(p.status)">{{ p.status }}</span></td>
                  <td>{{ p.total_requests }} / {{ p.total_errors }}</td>
                  <td>{{ p.last_error_code || '—' }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
  styles: `
    .fx-header-actions { display: flex; gap: 0.5rem; align-items: center; }
    .card-header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 0.75rem; }
    .table-wrap { width: 100%; max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }
    .fx-grid-two { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 1rem; margin-bottom: 1rem; }
    .fx-card-official { border-inline-start: 3px solid var(--accent, #38bdf8); }
    .fx-card-market { border-inline-start: 3px solid #f59e0b; }
    .fx-inline-form { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 0.75rem; align-items: center; }
    .fx-rate-readout { display: flex; flex-direction: column; gap: 0.35rem; }
    .fx-rate-value { font-size: 1.45rem; font-weight: 700; }
    .fx-rate-meta, .fx-muted { color: var(--text-muted, #94a3b8); font-size: 0.85rem; }
    .fx-entry-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 0.75rem; }
    .fx-field { display: flex; flex-direction: column; gap: 0.25rem; font-size: 0.85rem; }
    .fx-submit-row { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 0.75rem; align-items: center; }
    .fx-error-box { padding: 0.65rem; border-radius: 6px; background: rgba(239, 68, 68, 0.12); color: #fca5a5; font-size: 0.88rem; }
    .fx-error-text { color: #fca5a5; font-size: 0.85rem; }
    .fx-actions-cell { display: flex; gap: 0.4rem; align-items: center; }
    .fx-reject-box { margin-top: 0.75rem; padding: 0.75rem; border-radius: 8px; background: rgba(239, 68, 68, 0.08); display: flex; flex-direction: column; gap: 0.5rem; }
    .badge-info { background: rgba(56, 189, 248, 0.18); color: #7dd3fc; }
    .badge-warning { background: rgba(245, 158, 11, 0.18); color: #fcd34d; }
    .badge-success { background: rgba(34, 197, 94, 0.18); color: #86efac; }
    .badge-danger { background: rgba(239, 68, 68, 0.18); color: #fca5a5; }
    .btn-sm { padding: 0.3rem 0.65rem; font-size: 0.8rem; }
  `,
})
export class FxComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);

  readonly currencies = FX_SUPPORTED_CURRENCIES;

  readonly canSubmit = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR']));
  readonly canApprove = computed(() => this.auth.hasAnyRole(['ADMIN']));

  readonly loading = computed(
    () => this.snapshotsLoading() || this.officialLoading() || this.marketLoading(),
  );

  readonly feedback = signal<{ type: 'success' | 'error'; text: string } | null>(null);

  // Active OFFICIAL_RATE lookup
  officialBase = 'USD';
  officialQuote = 'SAR';
  readonly officialLoading = signal(false);
  readonly officialError = signal<string | null>(null);
  readonly activeOfficial = signal<FxSnapshotItem | null>(null);

  // Active MARKET_RATE lookup
  marketBase = 'USD';
  marketQuote = 'YER';
  marketRegion: FxRegion = 'SANA_A';
  marketVariant: FxCurrencyVariant | '' = '';
  readonly marketLoading = signal(false);
  readonly marketError = signal<string | null>(null);
  readonly activeMarket = signal<FxSnapshotItem | null>(null);

  // Manual entry form
  formBase = 'USD';
  formQuote = 'YER';
  formRate = '';
  formRegion: FxRegion = 'SANA_A';
  formVariant: FxCurrencyVariant | '' = '';
  formSource = '';
  formEffectiveFrom = toLocalDateTimeInput(new Date());
  formExpiresAt = '';
  readonly submitting = signal(false);
  readonly formError = signal<string | null>(null);

  // Snapshots history
  filterRateType: FxRateType | '' = '';
  filterRegion: FxRegion | '' = '';
  filterVariant: FxCurrencyVariant | '' = '';
  filterStatus: FxSnapshotStatus | '' = '';
  readonly sortBy = signal<SortField>('effective_from');
  readonly snapshotsLoading = signal(false);
  readonly snapshotsError = signal<string | null>(null);
  readonly snapshots = signal<FxSnapshotItem[]>([]);

  readonly sortedSnapshots = computed(() => {
    const items = [...this.snapshots()];
    const field = this.sortBy();
    if (field === 'snapshot_id') {
      return items.sort((a, b) => b.snapshot_id - a.snapshot_id);
    }
    if (field === 'rate_value') {
      return items.sort((a, b) => Number(b.rate_value) - Number(a.rate_value));
    }
    return items.sort(
      (a, b) => new Date(b.effective_from).getTime() - new Date(a.effective_from).getTime(),
    );
  });

  // Approve / Reject
  readonly actingId = signal<number | null>(null);
  readonly rejectTargetId = signal<number | null>(null);
  rejectReason = '';

  // Health
  readonly providersHealth = signal<FxProviderHealthItem[]>([]);
  readonly healthError = signal<string | null>(null);

  ngOnInit(): void {
    this.refreshAll();
  }

  refreshAll(): void {
    this.loadSnapshots();
    this.loadProvidersHealth();
  }

  loadActiveOfficial(): void {
    this.officialLoading.set(true);
    this.officialError.set(null);
    this.api
      .getActiveFxRate({
        rate_type: 'OFFICIAL_RATE',
        base: this.officialBase,
        quote: this.officialQuote,
      })
      .subscribe({
        next: (rec) => {
          this.activeOfficial.set(rec);
          this.officialLoading.set(false);
        },
        error: (err) => {
          this.activeOfficial.set(null);
          this.officialError.set(formatApiError(err));
          this.officialLoading.set(false);
        },
      });
  }

  loadActiveMarket(): void {
    this.marketLoading.set(true);
    this.marketError.set(null);
    this.api
      .getActiveFxRate({
        rate_type: 'MARKET_RATE',
        base: this.marketBase,
        quote: this.marketQuote,
        region: this.marketRegion,
        currency_variant: this.marketVariant || null,
      })
      .subscribe({
        next: (rec) => {
          this.activeMarket.set(rec);
          this.marketLoading.set(false);
        },
        error: (err) => {
          this.activeMarket.set(null);
          this.marketError.set(formatApiError(err));
          this.marketLoading.set(false);
        },
      });
  }

  loadSnapshots(): void {
    this.snapshotsLoading.set(true);
    this.snapshotsError.set(null);
    this.api
      .getFxSnapshots({
        rate_type: this.filterRateType || null,
        region: this.filterRegion || null,
        currency_variant: this.filterVariant || null,
        status: this.filterStatus || null,
        limit: 100,
      })
      .subscribe({
        next: (res) => {
          this.snapshots.set(res.items);
          this.snapshotsLoading.set(false);
        },
        error: (err) => {
          this.snapshots.set([]);
          this.snapshotsError.set(formatApiError(err));
          this.snapshotsLoading.set(false);
        },
      });
  }

  loadProvidersHealth(): void {
    this.healthError.set(null);
    this.api.getFxProvidersHealth().subscribe({
      next: (res) => this.providersHealth.set(res.items),
      error: (err) => {
        this.providersHealth.set([]);
        this.healthError.set(formatApiError(err));
      },
    });
  }

  submitMarketRate(): void {
    this.formError.set(null);
    this.feedback.set(null);

    if (this.formBase === this.formQuote) {
      this.formError.set('يجب أن تكون العملة الأساسية مختلفة عن العملة المقابلة.');
      return;
    }
    const parsedRate = Number(this.formRate);
    if (!Number.isFinite(parsedRate) || parsedRate <= 0) {
      this.formError.set('يجب إدخال قيمة سعر موجبة أكبر من الصفر.');
      return;
    }
    if (!this.formSource.trim()) {
      this.formError.set('حقل المرجع / الدليل المصدر إلزامي لإدخال سعر السوق اليدوي.');
      return;
    }
    const effDate = new Date(this.formEffectiveFrom);
    if (Number.isNaN(effDate.getTime())) {
      this.formError.set('تاريخ بداية السريان غير صالح.');
      return;
    }
    let expIso: string | null = null;
    if (this.formExpiresAt.trim()) {
      const expDate = new Date(this.formExpiresAt);
      if (Number.isNaN(expDate.getTime()) || expDate.getTime() <= effDate.getTime()) {
        this.formError.set('يجب أن يكون تاريخ الانتهاء بعد تاريخ بداية السريان.');
        return;
      }
      expIso = expDate.toISOString();
    }

    this.submitting.set(true);
    this.api
      .submitFxMarketRate({
        base_currency: this.formBase,
        quote_currency: this.formQuote,
        rate_value: String(this.formRate),
        region: this.formRegion,
        currency_variant: this.formVariant || null,
        source_reference: this.formSource.trim(),
        effective_from: effDate.toISOString(),
        expires_at: expIso,
      })
      .subscribe({
        next: (created) => {
          this.submitting.set(false);
          this.formRate = '';
          this.formSource = '';
          this.formVariant = '';
          this.feedback.set({
            type: 'success',
            text: `تم إرسال لقطة سعر السوق #${created.snapshot_id} بحالة PENDING بنجاح.`,
          });
          this.loadSnapshots();
        },
        error: (err) => {
          this.submitting.set(false);
          this.formError.set(formatApiError(err));
        },
      });
  }

  approveSnapshot(snapshotId: number): void {
    this.actingId.set(snapshotId);
    this.feedback.set(null);
    this.api.approveFxMarketRate(snapshotId).subscribe({
      next: () => {
        this.actingId.set(null);
        this.feedback.set({ type: 'success', text: `تم اعتماد اللقطة #${snapshotId} وتفعيلها بنجاح.` });
        this.refreshAll();
      },
      error: (err) => {
        this.actingId.set(null);
        this.feedback.set({ type: 'error', text: formatApiError(err) });
      },
    });
  }

  openReject(snapshotId: number): void {
    this.rejectTargetId.set(snapshotId);
    this.rejectReason = '';
  }

  cancelReject(): void {
    this.rejectTargetId.set(null);
    this.rejectReason = '';
  }

  confirmReject(snapshotId: number): void {
    if (!this.rejectReason.trim()) {
      this.feedback.set({ type: 'error', text: 'يرجى إدخال سبب الرفض.' });
      return;
    }
    this.actingId.set(snapshotId);
    this.feedback.set(null);
    this.api.rejectFxMarketRate(snapshotId, { reason: this.rejectReason.trim() }).subscribe({
      next: () => {
        this.actingId.set(null);
        this.rejectTargetId.set(null);
        this.rejectReason = '';
        this.feedback.set({ type: 'success', text: `تم رفض اللقطة #${snapshotId}.` });
        this.loadSnapshots();
      },
      error: (err) => {
        this.actingId.set(null);
        this.feedback.set({ type: 'error', text: formatApiError(err) });
      },
    });
  }

  regionLabel(region: FxRegion | null): string {
    if (region === 'SANA_A') return 'صنعاء';
    if (region === 'ADEN') return 'عدن';
    return '—';
  }

  variantLabel(variant: FxCurrencyVariant | null): string {
    if (variant === 'OLD_NOTES') return 'قديمة';
    if (variant === 'NEW_NOTES') return 'جديدة';
    return 'غير محددة';
  }

  statusLabel(status: FxSnapshotStatus): string {
    switch (status) {
      case 'ACTIVE':
        return 'نشط (ACTIVE)';
      case 'PENDING':
        return 'قيد المراجعة';
      case 'APPROVED':
        return 'معتمد';
      case 'REJECTED':
        return 'مرفوض';
      case 'EXPIRED':
        return 'منتهي';
      case 'SUPERSEDED':
        return 'مستبدل';
    }
  }

  statusBadgeClass(status: FxSnapshotStatus): string {
    switch (status) {
      case 'ACTIVE':
      case 'APPROVED':
        return 'badge badge-success';
      case 'PENDING':
        return 'badge badge-warning';
      case 'REJECTED':
      case 'EXPIRED':
        return 'badge badge-danger';
      default:
        return 'badge';
    }
  }

  providerBadgeClass(status: FxProviderStatus): string {
    if (status === 'HEALTHY') return 'badge badge-success';
    if (status === 'DEGRADED') return 'badge badge-warning';
    if (status === 'UNAVAILABLE') return 'badge badge-danger';
    return 'badge';
  }
}
