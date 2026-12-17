import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';
import {
  BuyRuleItem,
  DryRunOpportunityItem,
  ListingView,
  SimulatedWalletItem,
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
        <h1 class="page-title">محرك الفرص ومحاكاة الشراء (Opportunity Engine — Dry-run)</h1>
        <p class="page-subtitle">تقييم فرص الشراء وفق القواعد والميزانيات المعزولة دون تنفيذ أي شراء فعلي</p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث البيانات
      </button>
    </div>

    <div class="notice notice-info">
      <strong>وضع المحاكاة فقط (Dry-run Only):</strong>
      <span>لا توجد عمليات شراء حقيقية أو توقيعات TON أو ربط محافظ حية في هذه المرحلة.</span>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل محرك الفرص"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else {
      <!-- Wallets / Budgets -->
      <section class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <h2 class="card-title">محافظ المحاكاة والميزانيات المعزولة</h2>
        </div>

        @if (wallets().length === 0) {
          <p style="color: var(--text-secondary); margin: 0 0 1rem;">لا توجد محافظ محاكاة مسجلة بعد.</p>
        } @else {
          <div class="kpi-grid" style="margin-bottom: 1rem;">
            @for (w of wallets(); track w.id) {
              <div class="kpi-card">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                  <span class="kpi-label mono">{{ w.code }}</span>
                  <app-status-badge [value]="w.role" />
                </div>
                <span class="kpi-value">{{ w.remaining_budget }} <small>{{ w.currency }}</small></span>
                <span class="kpi-meta mono">
                  الحد: {{ w.max_budget }} | المحجوز Dry-run: {{ w.spent_dry_run }}
                </span>
              </div>
            }
          </div>
        }

        @if (canWrite()) {
          <form class="filters-bar" (ngSubmit)="createWallet()" style="margin-bottom: 0;">
          <div class="field">
            <label>كود المحفظة</label>
            <input class="input mono" [(ngModel)]="newWalletCode" name="newWalletCode" placeholder="buy_ton_1" required />
          </div>
          <div class="field">
            <label>الاسم</label>
            <input class="input" [(ngModel)]="newWalletName" name="newWalletName" placeholder="محفظة شراء رئيسية" required />
          </div>
          <div class="field">
            <label>الدور</label>
            <select class="select" [(ngModel)]="newWalletRole" name="newWalletRole">
              <option value="BUY_WALLET">BUY_WALLET</option>
              <option value="TREASURY">TREASURY</option>
            </select>
          </div>
          <div class="field">
            <label>العملة</label>
            <select class="select" [(ngModel)]="newWalletCurrency" name="newWalletCurrency">
              <option value="TON">TON</option>
              <option value="STARS">STARS</option>
              <option value="GRAM">GRAM</option>
            </select>
          </div>
          <div class="field">
            <label>الحد الأقصى للميزانية</label>
            <input class="input mono" [(ngModel)]="newWalletBudget" name="newWalletBudget" placeholder="250.00" required />
          </div>
          <button type="submit" class="btn">إنشاء محفظة</button>
          </form>
        }
      </section>

      @if (canWrite()) {
        <div class="grid-2" style="margin-bottom: 1.25rem;">
        <!-- Create Buy Rule -->
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">إضافة قاعدة شراء (Buy Rule)</h2>
          </div>

          <form class="filters-bar" (ngSubmit)="createRule()" style="margin-bottom: 0;">
            <div class="field">
              <label>اسم القاعدة</label>
              <input class="input" [(ngModel)]="newRuleName" name="newRuleName" placeholder="Plush Pepe 15%" required />
            </div>
            <div class="field">
              <label>المحفظة</label>
              <select class="select" [(ngModel)]="newRuleWalletId" name="newRuleWalletId" required>
                @for (w of wallets(); track w.id) {
                  <option [ngValue]="w.id">{{ w.code }} ({{ w.currency }})</option>
                }
              </select>
            </div>
            <div class="field">
              <label>المجموعة (اختياري)</label>
              <input class="input" [(ngModel)]="newRuleCollection" name="newRuleCollection" placeholder="Plush Pepe" />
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
            <button type="submit" class="btn btn-primary" [disabled]="!newRuleWalletId">حفظ القاعدة</button>
          </form>
        </section>

        <!-- Evaluate Opportunity -->
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">تقييم فرصة (Dry-run Evaluation)</h2>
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
              تشغيل تقييم Dry-run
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

      <!-- Evaluated Opportunities Table -->
      <section class="card">
        <div class="card-header">
          <h2 class="card-title">نتائج تقييم الفرص (Dry-run Opportunities)</h2>
          <span class="mono" style="color: var(--text-secondary);">الإجمالي: {{ opportunities().length }}</span>
        </div>

        @if (opportunities().length === 0) {
          <app-state-panel
            mode="empty"
            title="لا توجد فرص مقيّمة بعد"
            message="أنشئ محفظة محاكاة وقاعدة شراء ثم شغّل تقييم Dry-run على أحد الإدراجات."
          />
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>#</th>
                  <th>القاعدة / المحفظة</th>
                  <th>سعر الإدراج</th>
                  <th>السعر المرجعي</th>
                  <th>الخصم %</th>
                  <th>الرسوم / صافي الربح</th>
                  <th>قرار المحرك</th>
                  <th>الأسباب</th>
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
                        {{ op.wallet_code }} (متبقي: {{ op.wallet_remaining_budget }})
                      </div>
                    </td>
                    <td class="mono">{{ op.candidate_price }} {{ op.currency }}</td>
                    <td class="mono">{{ op.reference_price ?? '—' }}</td>
                    <td class="mono">{{ op.discount_pct !== null ? op.discount_pct + '%' : '—' }}</td>
                    <td class="mono">
                      <div>رسوم: {{ op.known_fees ?? 'غير معروفة' }}</div>
                      <div style="color: var(--accent-primary);">ربح: {{ op.expected_net_profit ?? '—' }}</div>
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

  readonly wallets = signal<SimulatedWalletItem[]>([]);
  readonly rules = signal<BuyRuleItem[]>([]);
  readonly listings = signal<ListingView[]>([]);
  readonly opportunities = signal<DryRunOpportunityItem[]>([]);

  newWalletCode = '';
  newWalletName = '';
  newWalletRole = 'BUY_WALLET';
  newWalletCurrency = 'TON';
  newWalletBudget = '250.00';

  newRuleName = '';
  newRuleWalletId: number | null = null;
  newRuleCollection = 'Plush Pepe';
  newRuleCurrency = 'TON';
  newRuleMaxPrice = '90.00';
  newRuleMinDiscount = '10.00';
  newRuleMinProfit = '5.00';

  evalRuleId: number | null = null;
  evalListingId: number | null = null;

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    const includeMock = this.prefs().includeMock;

    forkJoin({
      wallets: this.api.getWallets(),
      rules: this.api.getBuyRules(),
      listings: this.api.getListings({ page: 1, page_size: 50, include_mock: includeMock }),
      opportunities: this.api.getOpportunities({ include_mock: includeMock, page: 1, page_size: 50 }),
    }).subscribe({
      next: (res) => {
        this.wallets.set(res.wallets);
        this.rules.set(res.rules);
        this.listings.set(res.listings.items);
        this.opportunities.set(res.opportunities.items);
        if (res.wallets.length > 0 && !this.newRuleWalletId) {
          this.newRuleWalletId = res.wallets[0].id;
        }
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

  createWallet(): void {
    if (!this.newWalletCode.trim() || !this.newWalletName.trim()) return;
    this.actionError.set(null);
    this.api
      .createWallet({
        code: this.newWalletCode.trim(),
        name: this.newWalletName.trim(),
        role: this.newWalletRole,
        currency: this.newWalletCurrency,
        max_budget: this.newWalletBudget,
      })
      .subscribe({
        next: () => {
          this.newWalletCode = '';
          this.newWalletName = '';
          this.load();
        },
        error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
      });
  }

  createRule(): void {
    if (!this.newRuleName.trim() || !this.newRuleWalletId) return;
    this.actionError.set(null);
    this.api
      .createBuyRule({
        name: this.newRuleName.trim(),
        wallet_id: this.newRuleWalletId,
        currency: this.newRuleCurrency,
        max_buy_price: this.newRuleMaxPrice,
        min_discount_pct: this.newRuleMinDiscount,
        min_expected_profit: this.newRuleMinProfit,
        collection: this.newRuleCollection.trim() || null,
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
