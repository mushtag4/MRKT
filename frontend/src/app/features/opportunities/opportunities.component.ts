import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';
import {
  BuyRuleItem,
  CatalogAttributeGroup,
  CatalogAttributeOption,
  DryRunOpportunityItem,
  GiftCatalogResponse,
  MatchRunSummary,
  TelegramAccountItem,
} from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { AuthService } from '../../core/services/auth.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe, formatDecimalValue } from '../../shared/pipes/format-decimal.pipe';
import { FormatReasonPipe, formatOperationalReason } from '../../shared/pipes/format-reason.pipe';

const PRIMARY_ATTR_KEYS = new Set(['Model', 'Backdrop', 'Pattern']);
const FRIENDLY_ATTR_NAMES: Record<string, string> = {
  Model: 'Model · النموذج',
  Backdrop: 'Backdrop · الخلفية',
  Pattern: 'Pattern · الرمز',
  num: 'Gift # · الرقم',
  resale_ton_only: 'TON Only',
  crafted: 'Crafted',
  require_premium: 'Premium',
  theme_available: 'Theme',
  OriginalDetails: 'Original Details',
};

@Component({
  selector: 'app-opportunities',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe, FormatReasonPipe],
  styles: `
    .opp-tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 0.45rem;
      padding: 0.35rem;
      border-radius: var(--radius-md);
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      margin-bottom: 1rem;
    }
    .opp-tab-btn {
      flex: 1 1 auto;
      min-height: 40px;
      padding: 0.45rem 0.9rem;
      border-radius: var(--radius-sm);
      border: 1px solid transparent;
      background: transparent;
      color: var(--text-secondary);
      font-weight: 600;
      font-size: 0.86rem;
      cursor: pointer;
      transition: all 0.14s ease;
    }
    .opp-tab-btn.active {
      background: var(--accent-primary-dim);
      border-color: rgba(56, 189, 248, 0.35);
      color: var(--accent-primary);
    }
    .mkt-shell {
      display: grid;
      gap: 1rem;
      padding-bottom: 6.5rem;
    }
    @media (max-width: 639px) {
      .mkt-shell {
        padding-bottom: 8.5rem;
      }
    }
    .search-bar-row {
      display: flex;
      gap: 0.5rem;
      align-items: center;
      margin-bottom: 0.75rem;
    }
    .search-bar-row .input {
      flex: 1;
      min-height: 42px;
      border-radius: 999px;
      padding-inline: 1rem;
    }
    /* Dense Telegram-style gift grid: 3 columns on mobile, auto-fill on desktop */
    .tg-gift-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.55rem;
    }
    @media (min-width: 640px) {
      .tg-gift-grid {
        grid-template-columns: repeat(auto-fill, minmax(126px, 1fr));
        gap: 0.7rem;
      }
    }
    .tg-gift-tile {
      position: relative;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 0.3rem;
      padding: 0.7rem 0.45rem;
      min-height: 106px;
      border-radius: 14px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-surface-elevated);
      color: var(--text-primary);
      cursor: pointer;
      text-align: center;
      transition: transform 0.12s ease, border-color 0.12s ease, background 0.12s ease;
    }
    .tg-gift-tile:hover {
      border-color: var(--accent-primary);
      background: var(--bg-surface-hover);
    }
    .tg-gift-tile.selected {
      border-color: var(--accent-primary);
      background: linear-gradient(180deg, rgba(56, 189, 248, 0.16), var(--bg-surface-elevated));
      box-shadow: 0 0 0 2px var(--accent-primary-dim);
    }
    .tg-check {
      position: absolute;
      top: 6px;
      left: 6px;
      width: 20px;
      height: 20px;
      border-radius: 50%;
      display: grid;
      place-items: center;
      font-size: 0.72rem;
      font-weight: 700;
      border: 1px solid var(--border-strong);
      background: var(--bg-canvas);
      color: transparent;
    }
    .tg-gift-tile.selected .tg-check {
      background: var(--accent-primary);
      border-color: var(--accent-primary);
      color: #090c12;
    }
    .tg-emoji {
      font-size: 2.1rem;
      line-height: 1.1;
    }
    .tg-name {
      font-size: 0.82rem;
      font-weight: 600;
      line-height: 1.25;
      max-width: 100%;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .tg-price {
      font-size: 0.72rem;
      color: var(--accent-primary);
    }
    .selected-strip {
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
      align-items: center;
      margin-top: 0.75rem;
    }
    .selected-pill {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      padding: 0.25rem 0.65rem;
      border-radius: 999px;
      background: var(--accent-primary-dim);
      border: 1px solid var(--accent-primary);
      color: var(--accent-primary);
      font-size: 0.78rem;
      cursor: pointer;
    }
    .attr-block {
      margin-top: 0.85rem;
    }
    .attr-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      margin-bottom: 0.45rem;
      font-size: 0.86rem;
      font-weight: 600;
    }
    .chips-scroll {
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
      max-height: 150px;
      overflow-y: auto;
    }
    .chip-btn {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      min-height: 36px;
      padding: 0.3rem 0.65rem;
      border-radius: 999px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-surface-elevated);
      color: var(--text-primary);
      font-size: 0.78rem;
      cursor: pointer;
      transition: all 0.12s ease;
    }
    .chip-btn.selected {
      background: var(--accent-primary-dim);
      border-color: var(--accent-primary);
      color: var(--accent-primary);
      font-weight: 600;
    }
    .swatch {
      width: 11px;
      height: 11px;
      border-radius: 50%;
      border: 1px solid rgba(255, 255, 255, 0.35);
      display: inline-block;
    }
    .conditions-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 0.7rem;
    }
    .accounts-row {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      margin-top: 0.5rem;
    }
    /* Sticky Bottom Action Bar (Mobile-First) */
    .sticky-footer {
      position: fixed;
      bottom: 0;
      left: 0;
      right: 0;
      z-index: 40;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.65rem;
      padding: 0.7rem 1rem;
      background: rgba(17, 22, 34, 0.96);
      backdrop-filter: blur(10px);
      border-top: 1px solid var(--border-strong);
    }
    /* Bottom Sheet for More Filters */
    .sheet-backdrop {
      position: fixed;
      inset: 0;
      z-index: 60;
      background: rgba(0, 0, 0, 0.65);
      display: flex;
      align-items: flex-end;
      justify-content: center;
    }
    .bottom-sheet {
      width: 100%;
      max-width: 640px;
      max-height: 80vh;
      overflow-y: auto;
      border-radius: 20px 20px 0 0;
      background: var(--bg-surface);
      border: 1px solid var(--border-strong);
      padding: 1.1rem;
    }
    @media (min-width: 768px) {
      .sheet-backdrop {
        align-items: center;
      }
      .bottom-sheet {
        border-radius: 16px;
      }
    }
    .opp-cards-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
      gap: 0.85rem;
    }
    .opp-card {
      display: flex;
      flex-direction: column;
      gap: 0.6rem;
      padding: 0.9rem;
      border-radius: var(--radius-md);
      border: 1px solid var(--border-subtle);
      background: var(--bg-surface-elevated);
    }
    .metric-row {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 0.5rem;
      padding: 0.55rem;
      border-radius: var(--radius-sm);
      background: rgba(9, 12, 18, 0.55);
    }
    .metric-label {
      font-size: 0.7rem;
      color: var(--text-muted);
    }
    .metric-value {
      font-size: 0.84rem;
      font-weight: 600;
    }
  `,
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">اقتناص الهدايا والفرص</h1>
        <p class="page-subtitle">اختر الهدايا بالنقر، حدد شروطك، وتابع الفرص تلقائياً</p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث
      </button>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل سوق الهدايا"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else {
      <div class="opp-tabs" role="tablist" aria-label="أقسام الاقتناص والفرص">
        @if (canWrite()) {
          <button
            type="button"
            role="tab"
            class="opp-tab-btn"
            [class.active]="activeTab() === 'explorer'"
            [attr.aria-selected]="activeTab() === 'explorer'"
            (click)="activeTab.set('explorer')"
          >
            {{ editingRuleId() !== null ? 'تعديل القاعدة #' + editingRuleId() : 'استكشاف الهدايا وإنشاء قاعدة' }}
          </button>
        }
        <button
          type="button"
          role="tab"
          class="opp-tab-btn"
          [class.active]="activeTab() === 'rules'"
          [attr.aria-selected]="activeTab() === 'rules'"
          (click)="activeTab.set('rules')"
        >
          قواعد الشراء ({{ rules().length }})
        </button>
        <button
          type="button"
          role="tab"
          class="opp-tab-btn"
          [class.active]="activeTab() === 'opportunities'"
          [attr.aria-selected]="activeTab() === 'opportunities'"
          (click)="activeTab.set('opportunities')"
        >
          الفرص المطابقة ({{ opportunities().length }})
        </button>
      </div>

      <div class="mkt-shell">
        @if (canWrite() && activeTab() === 'explorer') {
          <!-- 1. Gift Picker Grid -->
          <section class="card">
            <div class="search-bar-row">
              <input
                class="input"
                [(ngModel)]="collectionSearch"
                name="collectionSearch"
                placeholder="🔍 ابحث عن هدية..."
              />
              @if (totalSelectedCount() > 0) {
                <button type="button" class="btn" (click)="clearAllSelections()">مسح</button>
              }
            </div>

            @if (filteredCollections().length === 0) {
              <div class="notice notice-warning">
                لا توجد هدايا متاحة من Telegram Native حالياً.
              </div>
            } @else {
              <div class="tg-gift-grid">
                @for (c of filteredCollections(); track c.id) {
                  <button
                    type="button"
                    class="tg-gift-tile"
                    [class.selected]="selectedCollectionIds().includes(c.id)"
                    (click)="toggleCollection(c.id)"
                  >
                    <span class="tg-check">✓</span>
                    <span class="tg-emoji">{{ c.telegram_emoji || '🎁' }}</span>
                    <span class="tg-name">{{ c.name }}</span>
                    <span class="tg-price mono">{{ c.floor_price | formatDecimal:'—' }} {{ c.floor_currency || '' }}</span>
                  </button>
                }
              </div>
            }

            <!-- Selected Gifts Strip -->
            @if (selectedCollectionsList().length > 0) {
              <div class="selected-strip">
                <span style="font-size: 0.8rem; color: var(--text-secondary);">المحدد:</span>
                @for (sc of selectedCollectionsList(); track sc.id) {
                  <button type="button" class="selected-pill" (click)="toggleCollection(sc.id)">
                    <span>{{ sc.telegram_emoji || '🎁' }} {{ sc.name }}</span>
                    <span>×</span>
                  </button>
                }
              </div>
            }

            <!-- 2. Simple Primary Attributes (Optional) -->
            @if (primaryAttributes().length > 0) {
              @for (attr of primaryAttributes(); track attr.key) {
                <div class="attr-block">
                  <div class="attr-head">
                    <span>{{ friendlyAttrName(attr.key) }}</span>
                    @if (selectedValuesFor(attr.key).length > 0) {
                      <button type="button" class="btn" style="padding: 0.2rem 0.55rem; font-size: 0.75rem;" (click)="clearAttr(attr.key)">
                        مسح ({{ selectedValuesFor(attr.key).length }})
                      </button>
                    }
                  </div>
                  @if (attr.options.length > 15) {
                    <input
                      class="input"
                      style="max-width: 220px; margin-bottom: 0.45rem;"
                      [ngModel]="attrSearchMap()[attr.key] || ''"
                      (ngModelChange)="setAttrSearch(attr.key, $event)"
                      [name]="'search_' + attr.key"
                      [placeholder]="'تصفية ' + attr.key + '...'"
                    />
                  }
                  <div class="chips-scroll">
                    @for (opt of filteredAttrOptions(attr); track opt.value) {
                      <button
                        type="button"
                        class="chip-btn"
                        [class.selected]="isAttrSelected(attr.key, opt.value)"
                        (click)="toggleAttrValue(attr.key, opt.value)"
                      >
                        @if (opt.center_color) {
                          <span
                            class="swatch"
                            [style.background]="'linear-gradient(135deg, ' + opt.center_color + ', ' + (opt.edge_color || opt.center_color) + ')'"
                          ></span>
                        }
                        @if (opt.emoji) {
                          <span>{{ opt.emoji }}</span>
                        }
                        <span>{{ opt.value }}</span>
                      </button>
                    }
                  </div>
                </div>
              }
            }

            <!-- More Filters Button (opens Bottom Sheet) -->
            @if (extraAttributes().length > 0) {
              <div style="margin-top: 0.9rem; display: flex; align-items: center; justify-content: space-between; gap: 0.5rem;">
                <button type="button" class="btn" (click)="showMoreFilters.set(true)">
                  تصفية إضافية (More Filters)
                  @if (extraSelectedCount() > 0) {
                    <span class="mono">({{ extraSelectedCount() }})</span>
                  }
                </button>
                @if (catalog(); as cat) {
                  <span class="mono" style="font-size: 0.8rem; color: var(--text-secondary);">
                    {{ cat.summary.matching_count }} عرض · أقل سعر {{ cat.summary.floor_price | formatDecimal:'—' }} {{ cat.summary.floor_currency || '' }}
                  </span>
                }
              </div>
            }
          </section>

          <!-- 3. Sniping Conditions (Simple & Separate) -->
          <section class="card" id="sniping-conditions">
            <div class="card-header">
              <h2 class="card-title">شروط الاقتناص</h2>
              @if (catalog()?.summary?.missing_fields?.length) {
                <span style="font-size: 0.78rem; color: var(--text-muted);">
                  حقول غير متوفرة من Telegram: <span class="mono">{{ catalog()!.summary.missing_fields.join(', ') }}</span>
                </span>
              }
            </div>

            <div class="conditions-grid">
              <div class="field">
                <label>اسم القاعدة</label>
                <input class="input" [(ngModel)]="newRuleName" name="newRuleName" placeholder="مثال: Plush Pepe Snipe" required />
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
                <label>أدنى عائد ROI %</label>
                <input class="input mono" [(ngModel)]="newRuleMinRoi" name="newRuleMinRoi" required />
              </div>
              <div class="field">
                <label>العملة</label>
                <select class="select" [(ngModel)]="newRuleCurrency" (ngModelChange)="refreshCatalog()" name="newRuleCurrency">
                  <option value="TON">TON</option>
                  <option value="STARS">STARS</option>
                  <option value="GRAM">GRAM</option>
                </select>
              </div>
            </div>

            <div style="margin-top: 0.85rem; display: flex; align-items: center; gap: 0.5rem;">
              <label style="display: inline-flex; align-items: center; gap: 0.4rem; font-size: 0.84rem; cursor: pointer;">
                <input type="checkbox" [(ngModel)]="newRuleRequireKnownFees" name="newRuleRequireKnownFees" />
                <span>اشتراط معرفة رسوم السوق قبل التقييم</span>
              </label>
            </div>

            <div style="margin-top: 0.85rem;">
              <label style="font-size: 0.84rem; color: var(--text-secondary);">حسابات Telegram المؤهلة (يمكن ربط غير المتصل مع إظهار حالته)</label>
              <div class="accounts-row">
                @for (acc of accounts(); track acc.id) {
                  <button
                    type="button"
                    class="chip-btn"
                    [class.selected]="selectedAccountIds().includes(acc.id)"
                    (click)="toggleAccountSelection(acc.id)"
                  >
                    <span class="mono">{{ acc.account_code }}</span>
                    <span style="opacity: 0.75;">({{ accountBalanceDisplay(acc) }})</span>
                    @if (accountIneligibilityReason(acc); as r) {
                      <span style="color: var(--status-warning);">{{ r }}</span>
                    } @else {
                      <span style="color: var(--status-success);">مؤهل</span>
                    }
                  </button>
                } @empty {
                  <span style="font-size: 0.82rem; color: var(--text-muted);">لا توجد حسابات مسجلة بعد (ستعمل القاعدة للمراقبة فقط).</span>
                }
              </div>
            </div>

            @if (editingRuleId() !== null) {
              <div class="notice" style="margin-top: 0.75rem; margin-bottom: 0; display: flex; justify-content: space-between; align-items: center;">
                <span>وضع تعديل القاعدة #{{ editingRuleId() }}</span>
                <button type="button" class="btn" style="padding: 0.2rem 0.6rem;" (click)="cancelEditRule()">إلغاء التعديل</button>
              </div>
            }

            @if (actionError()) {
              <div class="notice notice-danger" style="margin-top: 0.75rem; margin-bottom: 0;">{{ actionError() }}</div>
            }
            @if (saveSuccess()) {
              <div class="notice" style="margin-top: 0.75rem; margin-bottom: 0; border-color: var(--status-success); color: var(--status-success);">
                تم حفظ القاعدة بنجاح.
              </div>
            }
          </section>
        }

        <!-- Saved Rules -->
        @if (activeTab() === 'rules') {
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">القواعد النشطة ({{ rules().length }})</h2>
          </div>
          @if (rules().length === 0) {
            <p style="color: var(--text-secondary); margin: 0;">لا توجد قواعد محفوظة بعد.</p>
          } @else {
            <div class="opp-cards-grid">
              @for (r of rules(); track r.id) {
                <article class="opp-card">
                  <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.5rem;">
                    <strong>{{ r.name }}</strong>
                    <div style="display: flex; align-items: center; gap: 0.35rem;">
                      <app-status-badge [value]="r.is_active ? 'ACTIVE' : 'DISABLED'" />
                      @if (canWrite()) {
                        <button type="button" class="btn" style="padding: 0.2rem 0.5rem; font-size: 0.74rem;" (click)="startEditRule(r)">
                          تعديل
                        </button>
                        <button type="button" class="btn" style="padding: 0.2rem 0.5rem; font-size: 0.74rem;" (click)="cloneRule(r)">
                          استنساخ
                        </button>
                        <button type="button" class="btn" style="padding: 0.2rem 0.5rem; font-size: 0.74rem;" (click)="toggleRuleActive(r)">
                          {{ r.is_active ? 'تعطيل' : 'تفعيل' }}
                        </button>
                      }
                    </div>
                  </div>
                  <div class="mono" style="font-size: 0.78rem; color: var(--text-secondary);">{{ formatRuleCriteria(r) }}</div>
                  <div class="metric-row mono">
                    <div>
                      <div class="metric-label">أقصى سعر</div>
                      <div class="metric-value">{{ r.max_buy_price | formatDecimal }} {{ r.currency }}</div>
                    </div>
                    <div>
                      <div class="metric-label">الخصم</div>
                      <div class="metric-value">{{ r.min_discount_pct | formatDecimal }}%</div>
                    </div>
                    <div>
                      <div class="metric-label">العائد المطلوب</div>
                      <div class="metric-value">{{ r.min_roi_pct | formatDecimal }}%</div>
                    </div>
                  </div>
                  <div style="display: flex; flex-wrap: wrap; gap: 0.35rem; font-size: 0.74rem;">
                    @for (acc of (r.allowed_accounts || []); track acc.id) {
                      <span
                        class="mono"
                        style="padding: 0.15rem 0.45rem; border-radius: 999px; border: 1px solid var(--border-subtle);"
                        [style.color]="acc.is_eligible_now ? 'var(--status-success)' : 'var(--status-warning)'"
                      >
                        {{ acc.account_code }} · {{ acc.connection_state === 'CONNECTED' ? 'متصل' : 'غير متصل' }}
                        @if (acc.ineligibility_reason) {
                          ({{ acc.ineligibility_reason | formatReason }})
                        }
                      </span>
                    } @empty {
                      <span style="color: var(--text-muted);">بدون حسابات مرتبطة</span>
                    }
                  </div>
                </article>
              }
            </div>
          }
        </section>
        }

        <!-- Opportunities -->
        @if (activeTab() === 'opportunities') {
        <section class="card">
          <div class="card-header">
            <h2 class="card-title">الفرص المطابقة ({{ opportunities().length }})</h2>
            <div style="display: flex; gap: 0.4rem; flex-wrap: wrap;">
              @if (canWrite()) {
                <button type="button" class="btn btn-primary" (click)="runMatch()" [disabled]="matching()">
                  {{ matching() ? 'جاري المطابقة...' : 'تشغيل المطابقة الآن' }}
                </button>
              }
              <button type="button" class="btn" [class.btn-primary]="opportunitiesView() === 'cards'" (click)="opportunitiesView.set('cards')">
                بطاقات
              </button>
              <button type="button" class="btn" [class.btn-primary]="opportunitiesView() === 'table'" (click)="opportunitiesView.set('table')">
                جدول
              </button>
            </div>
          </div>

          @if (matchSummary(); as ms) {
            <div class="notice" style="margin-bottom: 0.75rem; border-color: var(--accent-primary);">
              نتيجة المطابقة: فحص <strong class="mono">{{ ms.checked }}</strong> · جديد <strong class="mono">{{ ms.created }}</strong> · محدّث <strong class="mono">{{ ms.updated }}</strong> · مقبول <strong class="mono">{{ ms.approved }}</strong> · مرفوض <strong class="mono">{{ ms.rejected }}</strong> · بيانات ناقصة <strong class="mono">{{ ms.insufficient_data }}</strong>
              @if (ms.errors > 0) {
                · أخطاء <strong class="mono" style="color: var(--status-danger);">{{ ms.errors }}</strong>
              }
            </div>
          }

          @if (opportunities().length === 0) {
            <app-state-panel
              mode="empty"
              title="لا توجد فرص مطابقة بعد"
              message="ستظهر الفرص هنا تلقائياً عند مطابقة عروض Telegram Native لقواعدك."
            />
          } @else if (opportunitiesView() === 'cards') {
            <div class="opp-cards-grid">
              @for (op of opportunities(); track op.id) {
                <article class="opp-card">
                  <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 0.5rem;">
                    <div style="display: flex; align-items: center; gap: 0.55rem;">
                      <span style="font-size: 1.85rem; line-height: 1;">{{ op.telegram_emoji || '🎁' }}</span>
                      <div>
                        <div style="font-weight: 700;">
                          {{ op.collection || ('#' + op.listing_id) }}
                          @if (op.gift_number) {
                            <span class="mono" style="color: var(--accent-gold);">#{{ op.gift_number }}</span>
                          }
                        </div>
                        <div class="mono" style="font-size: 0.75rem; color: var(--text-secondary);">
                          @if (op.model) { <span>Model: {{ op.model }}</span> }
                          @if (op.backdrop) { <span> · Backdrop: {{ op.backdrop }}</span> }
                          @if (op.symbol) { <span> · Pattern: {{ op.symbol }}</span> }
                        </div>
                      </div>
                    </div>
                    <app-status-badge [value]="op.decision" />
                  </div>

                  <div class="metric-row mono">
                    <div>
                      <div class="metric-label">سعر العرض</div>
                      <div class="metric-value">{{ op.candidate_price | formatDecimal }} {{ op.currency }}</div>
                    </div>
                    <div>
                      <div class="metric-label">السعر المرجعي</div>
                      <div class="metric-value">{{ op.reference_price !== null ? ((op.reference_price | formatDecimal) + ' ' + op.currency) : 'غير متوفر' }}</div>
                    </div>
                    <div>
                      <div class="metric-label">الحساب المؤهل</div>
                      <div class="metric-value" [style.color]="op.selected_account_code ? 'var(--status-success)' : 'var(--status-warning)'">
                        {{ op.selected_account_code || 'لا يوجد' }}
                      </div>
                    </div>
                  </div>

                  <div class="mono" style="font-size: 0.75rem; color: var(--text-muted);">
                    القاعدة: {{ op.rule_name }} · {{ op.source_code || '—' }} · {{ (op.observed_at || op.evaluated_at) | date: 'MM-dd HH:mm' }}
                  </div>

                  <div style="font-size: 0.78rem; color: var(--text-secondary);">
                    {{ formatReasonsList(op.reasons) }}
                  </div>

                  <details style="font-size: 0.76rem; color: var(--text-secondary);">
                    <summary style="cursor: pointer; color: var(--accent-primary);">تفاصيل الحساب والشروط</summary>
                    <div class="mono" style="margin-top: 0.4rem; display: grid; gap: 0.2rem;">
                      @if (op.discount_pct !== null) {
                        <div>الخصم المحسوب: {{ op.discount_pct | formatDecimal }}%</div>
                      }
                      @if (op.known_fees !== null) {
                        <div>الرسوم المعروفة: {{ op.known_fees | formatDecimal }} {{ op.currency }}</div>
                      } @else {
                        <div>الرسوم المعروفة: غير متوفر</div>
                      }
                      @if (op.expected_net_profit !== null) {
                        <div>صافي الربح المتوقع: {{ op.expected_net_profit | formatDecimal }} {{ op.currency }}</div>
                      }
                      @if (op.expected_roi_pct !== null) {
                        <div>العائد المتوقع: {{ op.expected_roi_pct | formatDecimal }}%</div>
                      }
                    </div>
                  </details>
                </article>
              }
            </div>
          } @else {
            <div class="table-wrap">
              <table class="data-table" [class.compact]="prefs().compactTables">
                <thead>
                  <tr>
                    <th>الهدية</th>
                    <th>القاعدة</th>
                    <th>السعر</th>
                    <th>القرار</th>
                    <th>السبب</th>
                    <th>الوقت</th>
                  </tr>
                </thead>
                <tbody>
                  @for (op of opportunities(); track op.id) {
                    <tr>
                      <td class="mono">{{ op.collection || op.listing_id }} {{ op.gift_number ? '#' + op.gift_number : '' }}</td>
                      <td>{{ op.rule_name }}</td>
                      <td class="mono">{{ op.candidate_price | formatDecimal }} {{ op.currency }}</td>
                      <td><app-status-badge [value]="op.decision" /></td>
                      <td style="font-size: 0.78rem;">{{ formatReasonsList(op.reasons) }}</td>
                      <td class="mono">{{ (op.observed_at || op.evaluated_at) | date: 'MM-dd HH:mm' }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </section>
        }
      </div>

      <!-- Sticky Bottom Bar (Mobile-First, Explorer Tab Only) -->
      @if (canWrite() && activeTab() === 'explorer') {
        <div class="sticky-footer">
          <div style="font-size: 0.84rem;">
            <strong>المحدد: {{ selectedCollectionIds().length }} هدية</strong>
            @if (catalog()?.summary?.floor_price) {
              <span class="mono" style="margin-inline-start: 0.5rem; color: var(--accent-primary);">
                · أقل سعر {{ catalog()!.summary.floor_price | formatDecimal }} {{ catalog()!.summary.floor_currency }}
              </span>
            }
          </div>
          <div style="display: flex; gap: 0.5rem;">
            @if (editingRuleId() !== null) {
              <button type="button" class="btn" (click)="cancelEditRule()">إلغاء</button>
            }
            <a class="btn" href="#sniping-conditions">الشروط</a>
            <button type="button" class="btn btn-primary" (click)="saveRule()" [disabled]="!newRuleName.trim()">
              {{ editingRuleId() !== null ? 'تحديث القاعدة' : 'حفظ القاعدة' }}
            </button>
          </div>
        </div>
      }

      <!-- Bottom Sheet for Extra Telegram Attributes (More Filters) -->
      @if (showMoreFilters()) {
        <div class="sheet-backdrop" (click)="showMoreFilters.set(false)">
          <div class="bottom-sheet" (click)="$event.stopPropagation()">
            <div class="card-header" style="margin-bottom: 0.75rem;">
              <h3 class="card-title">تصفية إضافية (More Filters)</h3>
              <button type="button" class="btn" (click)="showMoreFilters.set(false)">إغلاق</button>
            </div>
            @for (attr of extraAttributes(); track attr.key) {
              <div class="attr-block">
                <div class="attr-head">
                  <span>{{ friendlyAttrName(attr.key) }}</span>
                  @if (selectedValuesFor(attr.key).length > 0) {
                    <button type="button" class="btn" style="padding: 0.2rem 0.5rem; font-size: 0.75rem;" (click)="clearAttr(attr.key)">
                      مسح
                    </button>
                  }
                </div>
                @if (attr.options.length > 15) {
                  <input
                    class="input"
                    style="margin-bottom: 0.45rem;"
                    [ngModel]="attrSearchMap()[attr.key] || ''"
                    (ngModelChange)="setAttrSearch(attr.key, $event)"
                    [name]="'extra_search_' + attr.key"
                    [placeholder]="'بحث في ' + attr.key + '...'"
                  />
                }
                <div class="chips-scroll">
                  @for (opt of filteredAttrOptions(attr); track opt.value) {
                    <button
                      type="button"
                      class="chip-btn"
                      [class.selected]="isAttrSelected(attr.key, opt.value)"
                      (click)="toggleAttrValue(attr.key, opt.value)"
                    >
                      <span>{{ attr.key === 'num' ? '#' + opt.value : opt.value }}</span>
                      <span class="mono" style="opacity: 0.7;">({{ opt.listing_count }})</span>
                    </button>
                  }
                </div>
              </div>
            }
          </div>
        </div>
      }
    }
  `,
})
export class OpportunitiesComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);
  private readonly prefsService = inject(PreferencesService);

  readonly prefs = this.prefsService.prefs;
  readonly canWrite = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR']));
  readonly activeTab = signal<'explorer' | 'rules' | 'opportunities'>(
    this.auth.hasAnyRole(['ADMIN', 'OPERATOR']) ? 'explorer' : 'opportunities',
  );
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly actionError = signal<string | null>(null);
  readonly saveSuccess = signal(false);

  readonly showMoreFilters = signal(false);
  readonly opportunitiesView = signal<'cards' | 'table'>('cards');
  readonly editingRuleId = signal<number | null>(null);
  readonly matching = signal(false);
  readonly matchSummary = signal<MatchRunSummary | null>(null);

  readonly accounts = signal<TelegramAccountItem[]>([]);
  readonly rules = signal<BuyRuleItem[]>([]);
  readonly opportunities = signal<DryRunOpportunityItem[]>([]);
  readonly catalog = signal<GiftCatalogResponse | null>(null);
  readonly selectedAccountIds = signal<number[]>([]);

  readonly selectedCollectionIds = signal<number[]>([]);
  readonly selectedAttributes = signal<Record<string, string[]>>({});
  readonly attrSearchMap = signal<Record<string, string>>({});

  collectionSearch = '';

  readonly filteredCollections = computed(() => {
    const q = this.collectionSearch.trim().toLowerCase();
    const items = this.catalog()?.collections ?? [];
    return q ? items.filter((c) => c.name.toLowerCase().includes(q)) : items;
  });

  readonly selectedCollectionsList = computed(() => {
    const ids = new Set(this.selectedCollectionIds());
    return (this.catalog()?.collections ?? []).filter((c) => ids.has(c.id));
  });

  readonly primaryAttributes = computed(() =>
    (this.catalog()?.attributes ?? []).filter((a) => PRIMARY_ATTR_KEYS.has(a.key)),
  );

  readonly extraAttributes = computed(() =>
    (this.catalog()?.attributes ?? []).filter((a) => !PRIMARY_ATTR_KEYS.has(a.key)),
  );

  readonly extraSelectedCount = computed(() => {
    const extraKeys = new Set(this.extraAttributes().map((a) => a.key));
    return Object.entries(this.selectedAttributes())
      .filter(([k]) => extraKeys.has(k))
      .reduce((acc, [, v]) => acc + v.length, 0);
  });

  readonly totalSelectedCount = computed(() => {
    const colCnt = this.selectedCollectionIds().length;
    const attrCnt = Object.values(this.selectedAttributes()).reduce((acc, arr) => acc + arr.length, 0);
    return colCnt + attrCnt;
  });

  newRuleName = '';
  newRuleCurrency = 'TON';
  newRuleMaxPrice = '90.00';
  newRuleMinDiscount = '10.00';
  newRuleMinRoi = '0.00';
  newRuleRequireKnownFees = true;

  ngOnInit(): void {
    this.load();
  }

  friendlyAttrName(key: string): string {
    return FRIENDLY_ATTR_NAMES[key] || key;
  }

  formatReasonsList(reasons: readonly string[]): string {
    return reasons.map((r) => formatOperationalReason(r)).join(' · ');
  }

  selectedValuesFor(key: string): string[] {
    return this.selectedAttributes()[key] ?? [];
  }

  isAttrSelected(key: string, value: string): boolean {
    return this.selectedValuesFor(key).includes(value);
  }

  setAttrSearch(key: string, q: string): void {
    this.attrSearchMap.update((cur) => ({ ...cur, [key]: q }));
  }

  filteredAttrOptions(attr: CatalogAttributeGroup): CatalogAttributeOption[] {
    const q = (this.attrSearchMap()[attr.key] ?? '').trim().toLowerCase();
    return q ? attr.options.filter((o) => o.value.toLowerCase().includes(q)) : attr.options;
  }

  toggleCollection(colId: number): void {
    const cur = this.selectedCollectionIds();
    this.selectedCollectionIds.set(
      cur.includes(colId) ? cur.filter((id) => id !== colId) : [...cur, colId],
    );
    this.refreshCatalog();
  }

  clearAllSelections(): void {
    this.selectedCollectionIds.set([]);
    this.selectedAttributes.set({});
    this.attrSearchMap.set({});
    this.collectionSearch = '';
    this.refreshCatalog();
  }

  toggleAttrValue(key: string, value: string): void {
    this.selectedAttributes.update((cur) => {
      const existing = cur[key] ?? [];
      const next = existing.includes(value)
        ? existing.filter((v) => v !== value)
        : [...existing, value];
      const copy = { ...cur };
      if (next.length > 0) copy[key] = next;
      else delete copy[key];
      return copy;
    });
    this.refreshCatalog();
  }

  clearAttr(key: string): void {
    this.selectedAttributes.update((cur) => {
      const copy = { ...cur };
      delete copy[key];
      return copy;
    });
    this.refreshCatalog();
  }

  formatRuleCriteria(r: BuyRuleItem): string {
    const parts: string[] = [];
    if (r.collection) parts.push(r.collection);
    if (r.attribute_filters && Object.keys(r.attribute_filters).length > 0) {
      for (const [k, vals] of Object.entries(r.attribute_filters)) {
        if (vals.length > 0) parts.push(`${k}=[${vals.join(' | ')}]`);
      }
    } else {
      if (r.model) parts.push(`Model=${r.model}`);
      if (r.backdrop) parts.push(`Backdrop=${r.backdrop}`);
      if (r.symbol) parts.push(`Pattern=${r.symbol}`);
      if (r.gift_number !== null) parts.push(`#${r.gift_number}`);
    }
    return parts.join(' AND ') || 'كل الهدايا';
  }

  accountBalanceForRuleCurrency(acc: TelegramAccountItem): string | null {
    const row = (acc.balances ?? []).find((b) => b.currency === this.newRuleCurrency);
    if (row) return row.balance_amount;
    if (acc.last_balance_currency === this.newRuleCurrency) return acc.last_balance_amount;
    return null;
  }

  accountBalanceDisplay(acc: TelegramAccountItem): string {
    const bal = this.accountBalanceForRuleCurrency(acc);
    return bal !== null ? `${formatDecimalValue(bal)} ${this.newRuleCurrency}` : `${this.newRuleCurrency}: غير متوفر`;
  }

  accountIneligibilityReason(acc: TelegramAccountItem): string | null {
    if (!acc.is_active) return 'غير مفعل';
    if (acc.connection_state !== 'CONNECTED') return 'غير متصل';
    if (acc.is_operation_locked) return 'قيد تنفيذ';
    const bal = this.accountBalanceForRuleCurrency(acc);
    if (bal === null) return 'الرصيد غير معروف';
    const maxPrice = Number(this.newRuleMaxPrice);
    if (!Number.isNaN(maxPrice) && maxPrice > 0 && Number(bal) < maxPrice) {
      return 'الرصيد غير كافٍ';
    }
    return null;
  }

  toggleAccountSelection(id: number): void {
    const cur = this.selectedAccountIds();
    this.selectedAccountIds.set(
      cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id],
    );
  }

  refreshCatalog(): void {
    this.api
      .getGiftCatalog({
        collection_ids: this.selectedCollectionIds(),
        attribute_filters: this.selectedAttributes(),
        currency: this.newRuleCurrency,
        source_code: 'telegram_native',
      })
      .subscribe({
        next: (res) => {
          this.catalog.set(res);
          const validByKey = new Map(
            (res.attributes ?? []).map((g) => [g.key, new Set(g.options.map((o) => o.value))]),
          );
          this.selectedAttributes.update((cur) => {
            const next: Record<string, string[]> = {};
            for (const [k, vals] of Object.entries(cur)) {
              const validSet = validByKey.get(k);
              const kept = validSet ? vals.filter((v) => validSet.has(v)) : vals;
              if (kept.length > 0) next[k] = kept;
            }
            return next;
          });
        },
      });
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    const includeMock = this.prefs().includeMock;

    forkJoin({
      accounts: this.api.getTelegramAccounts(),
      rules: this.api.getBuyRules(),
      opportunities: this.api.getOpportunities({ include_mock: includeMock, page: 1, page_size: 50 }),
      catalog: this.api.getGiftCatalog({
        collection_ids: this.selectedCollectionIds(),
        attribute_filters: this.selectedAttributes(),
        currency: this.newRuleCurrency,
        source_code: 'telegram_native',
      }),
    }).subscribe({
      next: (res) => {
        this.accounts.set(res.accounts);
        this.rules.set(res.rules);
        this.opportunities.set(res.opportunities.items);
        this.catalog.set(res.catalog);
        this.loading.set(false);
      },
      error: (err: ApiErrorInfo) => {
        this.error.set(err);
        this.loading.set(false);
      },
    });
  }

  startEditRule(r: BuyRuleItem): void {
    this.editingRuleId.set(r.id);
    this.activeTab.set('explorer');
    this.actionError.set(null);
    this.saveSuccess.set(false);
    this.newRuleName = r.name;
    this.newRuleCurrency = r.currency;
    this.newRuleMaxPrice = formatDecimalValue(r.max_buy_price, '0').replace(/,/g, '');
    this.newRuleMinDiscount = formatDecimalValue(r.min_discount_pct, '0').replace(/,/g, '');
    this.newRuleMinRoi = formatDecimalValue(r.min_roi_pct, '0').replace(/,/g, '');
    this.newRuleRequireKnownFees = r.require_known_fees;
    this.selectedAccountIds.set([...(r.allowed_account_ids ?? [])]);
    this.selectedCollectionIds.set([...(r.collection_ids ?? [])]);
    const restoredAttrs: Record<string, string[]> = {};
    for (const [k, vals] of Object.entries(r.attribute_filters ?? {})) {
      if (vals.length > 0) restoredAttrs[k] = [...vals];
    }
    this.selectedAttributes.set(restoredAttrs);
    this.refreshCatalog();
    document.getElementById('sniping-conditions')?.scrollIntoView({ behavior: 'smooth' });
  }

  cancelEditRule(): void {
    this.editingRuleId.set(null);
    this.newRuleName = '';
    this.newRuleCurrency = 'TON';
    this.newRuleMaxPrice = '90.00';
    this.newRuleMinDiscount = '10.00';
    this.newRuleMinRoi = '0.00';
    this.newRuleRequireKnownFees = true;
    this.selectedAccountIds.set([]);
    this.selectedCollectionIds.set([]);
    this.selectedAttributes.set({});
    this.refreshCatalog();
  }

  toggleRuleActive(r: BuyRuleItem): void {
    this.actionError.set(null);
    this.api.updateBuyRule(r.id, { is_active: !r.is_active }).subscribe({
      next: () => this.load(),
      error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
    });
  }

  cloneRule(r: BuyRuleItem): void {
    this.actionError.set(null);
    this.saveSuccess.set(false);
    this.api.cloneBuyRule(r.id).subscribe({
      next: () => {
        this.saveSuccess.set(true);
        this.load();
      },
      error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
    });
  }

  runMatch(): void {
    this.matching.set(true);
    this.actionError.set(null);
    this.api.runOpportunitiesMatch({ include_mock: this.prefs().includeMock }).subscribe({
      next: (summary) => {
        this.matchSummary.set(summary);
        this.matching.set(false);
        this.load();
      },
      error: (err: ApiErrorInfo) => {
        this.actionError.set(err.detail || err.message);
        this.matching.set(false);
      },
    });
  }

  saveRule(): void {
    if (!this.newRuleName.trim()) return;
    this.actionError.set(null);
    this.saveSuccess.set(false);
    const editId = this.editingRuleId();
    if (editId !== null) {
      this.api
        .updateBuyRule(editId, {
          name: this.newRuleName.trim(),
          currency: this.newRuleCurrency,
          max_buy_price: this.newRuleMaxPrice,
          min_discount_pct: this.newRuleMinDiscount,
          min_roi_pct: this.newRuleMinRoi,
          collection_ids: this.selectedCollectionIds(),
          attribute_filters: this.selectedAttributes(),
          allowed_account_ids: this.selectedAccountIds(),
          require_known_fees: this.newRuleRequireKnownFees,
        })
        .subscribe({
          next: () => {
            this.cancelEditRule();
            this.saveSuccess.set(true);
            this.activeTab.set('rules');
            this.load();
          },
          error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
        });
      return;
    }
    this.api
      .createBuyRule({
        name: this.newRuleName.trim(),
        currency: this.newRuleCurrency,
        max_buy_price: this.newRuleMaxPrice,
        min_discount_pct: this.newRuleMinDiscount,
        min_expected_profit: '0',
        min_roi_pct: this.newRuleMinRoi,
        transaction_cost: '0',
        collection_ids: this.selectedCollectionIds(),
        attribute_filters: this.selectedAttributes(),
        allowed_account_ids: this.selectedAccountIds(),
        require_known_fees: this.newRuleRequireKnownFees,
        allow_mock: false,
      })
      .subscribe({
        next: () => {
          this.newRuleName = '';
          this.saveSuccess.set(true);
          this.activeTab.set('rules');
          this.load();
        },
        error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
      });
  }
}
