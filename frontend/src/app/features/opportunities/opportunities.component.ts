import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';
import {
  BuyRuleItem,
  DryRunOpportunityItem,
  ListingView,
  TelegramAccountItem,
} from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { AuthService } from '../../core/services/auth.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';

@Component({
  selector: 'app-opportunities',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent, StatusBadgeComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">قواعد الاقتناص وتقييم الفرص (Buy Rules &amp; Allocation)</h1>
        <p class="page-subtitle">
          إعداد شروط الهدية، وربط الحسابات المؤهلة للتوزيع التلقائي، ومراجعة قرار التقييم دون محافظ افتراضية
        </p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث البيانات
      </button>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل قواعد الاقتناص"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else {
      @if (canWrite()) {
        <div class="grid-2" style="margin-bottom: 1.25rem;">
          <!-- Create Buy Rule -->
          <section class="card">
            <div class="card-header">
              <h2 class="card-title">إضافة قاعدة اقتناص (Buy Rule)</h2>
            </div>

            <form class="filters-bar" (ngSubmit)="createRule()" style="margin-bottom: 0;">
              <div class="field">
                <label>اسم القاعدة</label>
                <input class="input" [(ngModel)]="newRuleName" name="newRuleName" placeholder="Plush Pepe 15%" required />
              </div>
              <div class="field">
                <label>المجموعة (Collection)</label>
                <input class="input" [(ngModel)]="newRuleCollection" name="newRuleCollection" placeholder="Plush Pepe" />
              </div>
              <div class="field">
                <label>Model (اختياري)</label>
                <input class="input" [(ngModel)]="newRuleModel" name="newRuleModel" placeholder="Poison Dart" />
              </div>
              <div class="field">
                <label>Backdrop (اختياري)</label>
                <input class="input" [(ngModel)]="newRuleBackdrop" name="newRuleBackdrop" placeholder="Rosewood" />
              </div>
              <div class="field">
                <label>Symbol (اختياري)</label>
                <input class="input" [(ngModel)]="newRuleSymbol" name="newRuleSymbol" placeholder="Coconut" />
              </div>
              <div class="field">
                <label>Gift Number (اختياري)</label>
                <input class="input mono" type="number" min="1" [(ngModel)]="newRuleGiftNumber" name="newRuleGiftNumber" placeholder="1885" />
              </div>
              <div class="field">
                <label>العملة</label>
                <select class="select" [(ngModel)]="newRuleCurrency" name="newRuleCurrency">
                  <option value="TON">TON</option>
                  <option value="STARS">STARS</option>
                  <option value="GRAM">GRAM</option>
                </select>
              </div>
              <div class="field">
                <label>أقصى سعر شراء</label>
                <input class="input mono" [(ngModel)]="newRuleMaxPrice" name="newRuleMaxPrice" required />
              </div>
              <div class="field">
                <label>أدنى خصم %</label>
                <input class="input mono" [(ngModel)]="newRuleMinDiscount" name="newRuleMinDiscount" required />
              </div>
              <div class="field">
                <label>أدنى ربح متوقع</label>
                <input class="input mono" [(ngModel)]="newRuleMinProfit" name="newRuleMinProfit" required />
              </div>
              <div class="field">
                <label>أدنى عائد ROI %</label>
                <input class="input mono" [(ngModel)]="newRuleMinRoi" name="newRuleMinRoi" required />
              </div>
              <div class="field">
                <label>رسوم المعاملة المعروفة</label>
                <input class="input mono" [(ngModel)]="newRuleTxCost" name="newRuleTxCost" required />
              </div>
              <div class="field" style="grid-column: 1 / -1;">
                <label>حسابات Telegram المسموح لها بالتنفيذ (اختياري للتوزيع التلقائي)</label>
                <div style="display: flex; flex-wrap: wrap; gap: 0.65rem; margin-top: 0.25rem;">
                  @for (acc of accounts(); track acc.id) {
                    <label style="display: inline-flex; align-items: center; gap: 0.35rem; cursor: pointer;">
                      <input
                        type="checkbox"
                        [checked]="selectedAccountIds().includes(acc.id)"
                        (change)="toggleAccountSelection(acc.id)"
                      />
                      <span class="mono">{{ acc.account_code }}</span>
                    </label>
                  } @empty {
                    <span style="color: var(--text-muted); font-size: 0.85rem;">لا توجد حسابات Telegram مسجلة بعد.</span>
                  }
                </div>
              </div>
              <button type="submit" class="btn btn-primary" [disabled]="!newRuleName.trim()">حفظ القاعدة</button>
            </form>
          </section>

          <!-- Evaluate Opportunity -->
          <section class="card">
            <div class="card-header">
              <h2 class="card-title">تقييم عرض مقابل السعر المرجعي</h2>
            </div>

            <form class="filters-bar" (ngSubmit)="evaluate()" style="margin-bottom: 0;">
              <div class="field">
                <label>القاعدة</label>
                <select class="select" [(ngModel)]="evalRuleId" name="evalRuleId" required>
                  <option [ngValue]="null">-- اختر قاعدة --</option>
                  @for (r of rules(); track r.id) {
                    <option [ngValue]="r.id">#{{ r.id }} — {{ r.name }} ({{ r.currency }})</option>
                  }
                </select>
              </div>
              <div class="field">
                <label>الإدراج المرشح</label>
                <select class="select" [(ngModel)]="evalListingId" name="evalListingId" required>
                  <option [ngValue]="null">-- اختر إدراجاً --</option>
                  @for (l of listings(); track l.id) {
                    <option [ngValue]="l.id">#{{ l.id }} — {{ l.collection }} ({{ l.price }} {{ l.currency }})</option>
                  }
                </select>
              </div>
              <button type="submit" class="btn btn-primary" [disabled]="!evalRuleId || !evalListingId || evaluating()">
                تقييم الفرصة
              </button>
            </form>

            @if (actionError()) {
              <div class="notice notice-danger" style="margin-top: 0.85rem; margin-bottom: 0;">
                {{ actionError() }}
              </div>
            }
          </section>
        </div>
      }

      <!-- Active Buy Rules Summary -->
      <section class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <h2 class="card-title">القواعد المحفوظة ({{ rules().length }})</h2>
        </div>
        @if (rules().length === 0) {
          <p style="color: var(--text-secondary); margin: 0;">لا توجد قواعد اقتناص محفوظة بعد.</p>
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>#</th>
                  <th>القاعدة</th>
                  <th>الهدف (Collection / Model / Backdrop / Symbol / #)</th>
                  <th>الحسابات المؤهلة</th>
                  <th>أقصى سعر شراء</th>
                  <th>الربح / ROI %</th>
                  <th>الحالة</th>
                </tr>
              </thead>
              <tbody>
                @for (r of rules(); track r.id) {
                  <tr>
                    <td class="mono">{{ r.id }}</td>
                    <td style="font-weight: 600;">{{ r.name }}</td>
                    <td class="mono" style="font-size: 0.8rem;">
                      {{ r.collection || '*' }} / {{ r.model || '*' }} / {{ r.backdrop || '*' }} / {{ r.symbol || '*' }} / {{ r.gift_number ?? '*' }}
                    </td>
                    <td class="mono" style="font-size: 0.8rem;">
                      {{ r.allowed_account_codes.length ? r.allowed_account_codes.join(', ') : 'غير محدد' }}
                    </td>
                    <td class="mono">{{ r.max_buy_price }} {{ r.currency }}</td>
                    <td class="mono">{{ r.min_expected_profit }} {{ r.currency }} / {{ r.min_roi_pct }}%</td>
                    <td><app-status-badge [value]="r.is_active ? 'ACTIVE' : 'DISABLED'" /></td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <!-- Evaluated Opportunities Table -->
      <section class="card">
        <div class="card-header">
          <h2 class="card-title">سجل الفرص المقيّمة والتوزيع التلقائي للحساب</h2>
          <span class="mono" style="color: var(--text-secondary);">الإجمالي: {{ opportunities().length }}</span>
        </div>

        @if (opportunities().length === 0) {
          <app-state-panel
            mode="empty"
            title="لا توجد فرص مقيّمة بعد"
            message="أضف قاعدة اقتناص ثم قيّم أحد العروض المتاحة مقابل السعر المرجعي."
          />
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>#</th>
                  <th>القاعدة / الحساب المختار</th>
                  <th>سعر الإدراج</th>
                  <th>السعر المرجعي</th>
                  <th>الخصم %</th>
                  <th>الرسوم / صافي الربح / ROI</th>
                  <th>القرار</th>
                  <th>السبب</th>
                  <th>التوقيت</th>
                </tr>
              </thead>
              <tbody>
                @for (op of opportunities(); track op.id) {
                  <tr>
                    <td class="mono">{{ op.id }}</td>
                    <td>
                      <div style="font-weight: 600;">{{ op.rule_name }}</div>
                      <div class="mono" style="font-size: 0.78rem; color: var(--text-secondary);">
                        {{ op.selected_account_code || 'دون تخصيص حساب' }}
                      </div>
                    </td>
                    <td class="mono">{{ op.candidate_price }} {{ op.currency }}</td>
                    <td class="mono">{{ op.reference_price ?? '—' }}</td>
                    <td class="mono">{{ op.discount_pct !== null ? op.discount_pct + '%' : '—' }}</td>
                    <td class="mono">
                      <div>رسوم: {{ op.known_fees ?? 'غير معروفة' }}</div>
                      <div style="color: var(--accent-primary);">
                        ربح: {{ op.expected_net_profit ?? '—' }} ({{ op.expected_roi_pct ?? '—' }}%)
                      </div>
                    </td>
                    <td><app-status-badge [value]="op.decision" /></td>
                    <td style="max-width: 280px; font-size: 0.8rem; color: var(--text-secondary);">
                      {{ op.reasons.join(' | ') }}
                    </td>
                    <td class="mono" style="font-size: 0.78rem;">
                      {{ op.evaluated_at | date: 'yyyy-MM-dd HH:mm' }}
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    }
  `,
})
export class OpportunitiesComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);
  private readonly prefsService = inject(PreferencesService);

  readonly prefs = this.prefsService.prefs;
  readonly canWrite = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR']));
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly actionError = signal<string | null>(null);
  readonly evaluating = signal(false);

  readonly accounts = signal<TelegramAccountItem[]>([]);
  readonly rules = signal<BuyRuleItem[]>([]);
  readonly listings = signal<ListingView[]>([]);
  readonly opportunities = signal<DryRunOpportunityItem[]>([]);
  readonly selectedAccountIds = signal<number[]>([]);

  newRuleName = '';
  newRuleCollection = 'Plush Pepe';
  newRuleModel = '';
  newRuleBackdrop = '';
  newRuleSymbol = '';
  newRuleGiftNumber: number | null = null;
  newRuleCurrency = 'TON';
  newRuleMaxPrice = '90.00';
  newRuleMinDiscount = '10.00';
  newRuleMinProfit = '5.00';
  newRuleMinRoi = '0.00';
  newRuleTxCost = '0.00';

  evalRuleId: number | null = null;
  evalListingId: number | null = null;

  ngOnInit(): void {
    this.load();
  }

  toggleAccountSelection(id: number): void {
    const cur = this.selectedAccountIds();
    this.selectedAccountIds.set(
      cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id],
    );
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    const includeMock = this.prefs().includeMock;

    forkJoin({
      accounts: this.api.getTelegramAccounts(),
      rules: this.api.getBuyRules(),
      listings: this.api.getListings({ page: 1, page_size: 50, include_mock: includeMock }),
      opportunities: this.api.getOpportunities({ include_mock: includeMock, page: 1, page_size: 50 }),
    }).subscribe({
      next: (res) => {
        this.accounts.set(res.accounts);
        this.rules.set(res.rules);
        this.listings.set(res.listings.items);
        this.opportunities.set(res.opportunities.items);
        if (res.rules.length > 0 && !this.evalRuleId) {
          this.evalRuleId = res.rules[0].id;
        }
        this.loading.set(false);
      },
      error: (err: ApiErrorInfo) => {
        this.error.set(err);
        this.loading.set(false);
      },
    });
  }

  createRule(): void {
    if (!this.newRuleName.trim()) return;
    this.actionError.set(null);
    this.api
      .createBuyRule({
        name: this.newRuleName.trim(),
        currency: this.newRuleCurrency,
        max_buy_price: this.newRuleMaxPrice,
        min_discount_pct: this.newRuleMinDiscount,
        min_expected_profit: this.newRuleMinProfit,
        min_roi_pct: this.newRuleMinRoi,
        transaction_cost: this.newRuleTxCost,
        collection: this.newRuleCollection.trim() || null,
        model: this.newRuleModel.trim() || null,
        backdrop: this.newRuleBackdrop.trim() || null,
        symbol: this.newRuleSymbol.trim() || null,
        gift_number: this.newRuleGiftNumber ?? null,
        allowed_account_ids: this.selectedAccountIds(),
        require_known_fees: true,
        allow_mock: this.prefs().includeMock,
      })
      .subscribe({
        next: () => {
          this.newRuleName = '';
          this.load();
        },
        error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
      });
  }

  evaluate(): void {
    if (!this.evalRuleId || !this.evalListingId) return;
    this.evaluating.set(true);
    this.actionError.set(null);
    this.api
      .evaluateOpportunity({
        rule_id: this.evalRuleId,
        listing_id: this.evalListingId,
        include_mock: this.prefs().includeMock,
      })
      .subscribe({
        next: () => {
          this.evaluating.set(false);
          this.load();
        },
        error: (err: ApiErrorInfo) => {
          this.actionError.set(err.detail || err.message);
          this.evaluating.set(false);
        },
      });
  }
}
