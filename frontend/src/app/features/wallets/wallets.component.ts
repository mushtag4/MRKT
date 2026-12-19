import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { LinkedTonWalletItem, TonChainId, TonWalletBalanceResponse } from '../../core/models/ton-wallet.models';
import { AuthService } from '../../core/services/auth.service';
import { TonConnectService, TonLinkingError } from '../../core/services/ton-connect.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';

@Component({
  selector: 'app-wallets',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">TON Wallets — إدارة محافظ TON</h1>
        <p class="page-subtitle">
          ربط وتوثيق محافظ TON عبر بروتوكول TON Proof، وقراءة الرصيد العام وفك الارتباط بأمان.
        </p>
      </div>

      <div class="wallets-actions">
        <div class="chain-select-wrap">
          <label for="ton-chain-select" class="sr-only">شبكة TON</label>
          <select
            id="ton-chain-select"
            class="select"
            [ngModel]="selectedChainId()"
            (ngModelChange)="onChainChange($event)"
            [disabled]="isConnecting()"
          >
            <option [ngValue]="-239">Mainnet (-239)</option>
            <option [ngValue]="-3">Testnet (-3)</option>
          </select>
        </div>

        <button
          type="button"
          class="btn"
          (click)="refreshList()"
          [disabled]="ton.walletsLoading()"
        >
          {{ ton.walletsLoading() ? 'جاري التحديث...' : 'تحديث القائمة' }}
        </button>

        <button
          type="button"
          class="btn btn-primary"
          (click)="connectWallet()"
          [disabled]="isConnecting()"
        >
          @if (isConnecting()) {
            <span>جاري الربط...</span>
          } @else {
            <span>Connect Wallet</span>
          }
        </button>
      </div>
    </div>

    <!-- Security Boundary Banner -->
    <div class="notice notice-info" role="note">
      <div class="notice-body">
        <strong>قراءة وتوثيق ملكية فقط (Read-Only)</strong>
        <div>
          لا يطلب MRKT مطلقًا المفتاح الخاص أو عبارة الاسترداد (Seed Phrase)، ولا ينفّذ أي تحويلات
          أو توقيع معاملات مالية. حالة اتصال SDK في المتصفح لا تعني التوثيق قبل نجاح تحقق الخادم.
        </div>
      </div>
    </div>

    <!-- Toast Notification -->
    @if (toastMessage(); as toast) {
      <div class="toast-banner" [class.toast-error]="toast.type === 'error'" role="status">
        <span>{{ toast.text }}</span>
        <button type="button" class="toast-close" (click)="toastMessage.set(null)" aria-label="إغلاق">×</button>
      </div>
    }

    <!-- SDK Init Error -->
    @if (ton.sdkInitError(); as initErr) {
      <div class="notice notice-danger" role="alert">
        <div class="notice-body">
          <strong>تعذر تهيئة TON Connect</strong>
          <div>{{ initErr }}</div>
        </div>
      </div>
    }

    <!-- Linking Flow Status Banner -->
    @if (ton.linkingState() === 'challenging') {
      <div class="notice notice-info" role="status">
        <div class="notice-body">
          <strong>جاري إنشاء تحدي TON Proof...</strong>
          <div>يرجى الانتظار بينما يصدر الخادم رمز تحقق لمرة واحدة.</div>
        </div>
      </div>
    } @else if (ton.linkingState() === 'awaiting_wallet') {
      <div class="notice notice-warning" role="status">
        <div class="notice-body">
          <strong>بانتظار تأكيد المحفظة...</strong>
          <div>اختر محفظتك ووافق على طلب TON Proof داخل نافذة TonConnect.</div>
        </div>
      </div>
    } @else if (ton.linkingState() === 'verifying') {
      <div class="notice notice-info" role="status">
        <div class="notice-body">
          <strong>جاري التحقق من التوقيع في الخادم...</strong>
          <div>لن تُعرض المحفظة كموثّقة إلا بعد اعتماد Backend.</div>
        </div>
      </div>
    } @else if (ton.linkingState() === 'linked') {
      <div class="notice notice-success" role="status">
        <div class="notice-body">
          <strong>تم توثيق المحفظة وربطها بنجاح</strong>
          @if (ton.walletsError()) {
            <div>
              نجح توثيق المحفظة، لكن تعذر تحديث قائمة المحافظ مؤقتًا. يمكنك إعادة المحاولة من زر «تحديث القائمة».
            </div>
          } @else {
            <div>تم تحديث قائمة المحافظ المرتبطة من الخادم.</div>
          }
        </div>
        <button type="button" class="btn btn-sm" (click)="ton.clearLinkingFeedback()">إغلاق</button>
      </div>
    } @else if (ton.linkingState() === 'error' && ton.linkingError(); as linkErr) {
      <div class="notice notice-danger" role="alert">
        <div class="notice-body">
          <strong>تعذر إكمال ربط المحفظة</strong>
          <div>{{ linkErr.message }}</div>
          @if (getRetryAfter(linkErr); as retrySec) {
            <div class="mono meta-line">Retry-After: {{ retrySec }}s</div>
          }
          @if (linkErr.code) {
            <div class="mono meta-line">code: {{ linkErr.code }}</div>
          }
        </div>
        <button type="button" class="btn btn-sm" (click)="ton.clearLinkingFeedback()">إغلاق</button>
      </div>
    }

    <!-- Unlink Error Banner -->
    @if (ton.unlinkError(); as uErr) {
      <div class="notice notice-danger" role="alert">
        <div class="notice-body">
          <strong>فشل فك ارتباط المحفظة</strong>
          <div>{{ uErr.message }}</div>
          @if (uErr.code) {
            <div class="mono meta-line">code: {{ uErr.code }}</div>
          }
        </div>
        <button type="button" class="btn btn-sm" (click)="ton.clearUnlinkError()">إغلاق</button>
      </div>
    }

    <!-- Summary KPI Grid -->
    <div class="kpi-grid">
      <div class="kpi-card">
        <span class="kpi-label">إجمالي المحافظ المرتبطة</span>
        <span class="kpi-value">{{ ton.linkedWallets().length }}</span>
        <span class="kpi-meta">حسب استجابة Backend الحالية</span>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">المحافظ الموثقة (TON Proof)</span>
        <span class="kpi-value">{{ verifiedWalletsCount() }}</span>
        <span class="kpi-meta">محافظ نشطة بتوثيق معتمد</span>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">ملخص الأرصدة المُحدّثة</span>
        @if (fetchedBalancesCount() > 0) {
          <span class="kpi-value kpi-value-sm">{{ balanceSummaryText() }}</span>
          <span class="kpi-meta">{{ fetchedBalancesCount() }} من {{ ton.linkedWallets().length }} محفظة مجلوبة</span>
        } @else {
          <span class="kpi-value kpi-value-sm">—</span>
          <span class="kpi-meta">اضغط «تحديث الرصيد» لجلب الرصيد</span>
        }
      </div>

      <div class="kpi-card">
        <span class="kpi-label">آخر تحديث للقائمة</span>
        @if (ton.lastWalletsUpdatedAt(); as lastAt) {
          <span class="kpi-value kpi-value-sm mono">{{ lastAt | date: 'HH:mm:ss' }}</span>
          <span class="kpi-meta">{{ lastAt | date: 'yyyy-MM-dd' }}</span>
        } @else {
          <span class="kpi-value kpi-value-sm">—</span>
          <span class="kpi-meta">لم يُحدّث بعد</span>
        }
      </div>

      <div class="kpi-card">
        <span class="kpi-label">حالة الاتصال</span>
        <div class="connection-badges">
          <span class="badge" [class.badge-info]="ton.sdkConnected()" [class.badge-neutral]="!ton.sdkConnected()">
            {{ ton.sdkConnected() ? 'SDK متصل' : 'SDK غير متصل' }}
          </span>
          <span class="badge" [class]="linkingBadgeClass()">
            {{ linkingBadgeLabel() }}
          </span>
        </div>
        <span class="kpi-meta">التوثيق يعتمد على Backend فقط</span>
      </div>
    </div>

    <!-- Main Content Area -->
    @if (ton.walletsLoading() && ton.linkedWallets().length === 0) {
      <app-state-panel mode="loading" />
    } @else if (ton.walletsError(); as wErr) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل قائمة المحافظ"
        [message]="wErr.message"
        [detail]="wErr.code ? 'code: ' + wErr.code : (wErr.detail || '')"
        (retry)="refreshList()"
      />
    } @else if (ton.linkedWallets().length === 0) {
      <div class="card empty-wallets">
        <div class="empty-icon mono">TON</div>
        <h2 class="empty-title">لا توجد محافظ مرتبطة بحسابك حاليًا</h2>
        <p class="empty-desc">
          اربط محفظة TON باستخدام زر Connect Wallet وأكمل توقيع TON Proof لإثبات الملكية.
        </p>
        <button
          type="button"
          class="btn btn-primary"
          (click)="connectWallet()"
          [disabled]="isConnecting()"
        >
          Connect Wallet
        </button>
      </div>
    } @else {
      <div class="wallets-layout">
        <!-- Wallet Cards Grid -->
        <section class="wallets-grid" aria-label="قائمة المحافظ المرتبطة">
          @for (wallet of ton.linkedWallets(); track wallet.id) {
            <article
              class="card wallet-card"
              [class.wallet-card-selected]="ton.selectedWalletId() === wallet.id"
            >
              <div class="wallet-card-top">
                <div class="wallet-identity">
                  <div class="wallet-avatar mono">T</div>
                  <div>
                    <h2 class="wallet-name">
                      {{ wallet.wallet_app || wallet.wallet_version }}
                    </h2>
                    <div class="wallet-sub mono">{{ wallet.wallet_version }}</div>
                  </div>
                </div>

                <div class="wallet-badges">
                  <span class="badge" [class.badge-info]="wallet.chain_id === -239" [class.badge-warning]="wallet.chain_id === -3">
                    {{ networkLabel(wallet.chain_id) }}
                  </span>
                  @if (wallet.is_active && wallet.ton_proof_verified_at) {
                    <span class="badge badge-success">موثّقة</span>
                  } @else {
                    <span class="badge badge-neutral">غير نشطة</span>
                  }
                </div>
              </div>

              <div class="wallet-address-box">
                <span class="field-label">عنوان المحفظة</span>
                <div class="address-row">
                  <code class="mono address-text" [title]="wallet.public_address">
                    {{ shortenAddress(wallet.public_address) }}
                  </code>
                  <button
                    type="button"
                    class="btn btn-sm"
                    (click)="copyAddress(wallet.public_address)"
                  >
                    نسخ
                  </button>
                </div>
              </div>

              <div class="wallet-stats">
                <div class="stat-item">
                  <span class="field-label">الرصيد</span>
                  @if (ton.balanceLoadingByWalletId()[wallet.id]) {
                    <span class="stat-value">جاري التحديث...</span>
                  } @else if (ton.balanceErrorByWalletId()[wallet.id]; as bErr) {
                    <span class="stat-value stat-error" [title]="bErr.message">
                      تعذر الجلب ({{ bErr.status || 'ERR' }})
                    </span>
                  } @else if (ton.balancesByWalletId()[wallet.id]; as bal) {
                    <span class="stat-value mono">{{ bal.balance_ton }} TON</span>
                  } @else {
                    <span class="stat-value muted">لم يُجلب بعد</span>
                  }
                </div>

                <div class="stat-item">
                  <span class="field-label">تاريخ الربط</span>
                  <span class="stat-value mono">
                    {{ wallet.ton_proof_verified_at | date: 'yyyy-MM-dd HH:mm' }}
                  </span>
                </div>

                <div class="stat-item">
                  <span class="field-label">آخر تحديث للرصيد</span>
                  @if (ton.balancesByWalletId()[wallet.id]; as bal) {
                    <span class="stat-value mono">{{ bal.fetched_at | date: 'HH:mm:ss' }}</span>
                  } @else {
                    <span class="stat-value muted">—</span>
                  }
                </div>
              </div>

              <div class="wallet-card-actions">
                <button
                  type="button"
                  class="btn btn-sm"
                  (click)="ton.selectWallet(wallet.id)"
                >
                  التفاصيل
                </button>
                <button
                  type="button"
                  class="btn btn-sm"
                  (click)="ton.refreshBalance(wallet.id)"
                  [disabled]="ton.balanceLoadingByWalletId()[wallet.id] || !wallet.is_active"
                >
                  تحديث الرصيد
                </button>
                <button
                  type="button"
                  class="btn btn-sm btn-danger-outline"
                  (click)="openUnlinkDialog(wallet)"
                  [disabled]="ton.unlinkingWalletId() !== null || !wallet.is_active"
                >
                  فك الارتباط
                </button>
              </div>
            </article>
          }
        </section>

        <!-- Selected Wallet Details Panel -->
        @if (selectedWallet(); as sel) {
          <aside class="card details-panel" aria-label="تفاصيل المحفظة">
            <div class="card-header">
              <h2 class="card-title">تفاصيل المحفظة</h2>
              <button type="button" class="btn btn-sm" (click)="ton.selectWallet(null)">إغلاق</button>
            </div>

            <dl class="details-list">
              <div class="detail-row">
                <dt>المعرف (ID)</dt>
                <dd class="mono">#{{ sel.id }}</dd>
              </div>
              <div class="detail-row">
                <dt>التطبيق</dt>
                <dd>{{ sel.wallet_app || 'غير محدد' }}</dd>
              </div>
              <div class="detail-row">
                <dt>إصدار العقد</dt>
                <dd class="mono">{{ sel.wallet_version }}</dd>
              </div>
              <div class="detail-row">
                <dt>الشبكة</dt>
                <dd class="mono">{{ networkLabel(sel.chain_id) }} ({{ sel.chain_id }})</dd>
              </div>
              <div class="detail-row">
                <dt>Workchain</dt>
                <dd class="mono">{{ sel.workchain }}</dd>
              </div>
              <div class="detail-row">
                <dt>الحالة</dt>
                <dd>
                  <span class="badge" [class.badge-success]="sel.is_active" [class.badge-neutral]="!sel.is_active">
                    {{ sel.is_active ? 'نشطة وموثقة' : 'مفصولة' }}
                  </span>
                </dd>
              </div>
              <div class="detail-row detail-col">
                <dt>العنوان الكامل</dt>
                <dd class="mono full-address">{{ sel.public_address }}</dd>
              </div>
              <div class="detail-row">
                <dt>تاريخ التحقق</dt>
                <dd class="mono">{{ sel.ton_proof_verified_at | date: 'yyyy-MM-dd HH:mm:ss' }}</dd>
              </div>
              <div class="detail-row">
                <dt>تاريخ الإنشاء</dt>
                <dd class="mono">{{ sel.created_at | date: 'yyyy-MM-dd HH:mm:ss' }}</dd>
              </div>
              @if (sel.unlinked_at) {
                <div class="detail-row">
                  <dt>تاريخ فك الارتباط</dt>
                  <dd class="mono">{{ sel.unlinked_at | date: 'yyyy-MM-dd HH:mm:ss' }}</dd>
                </div>
              }
            </dl>

            <div class="details-balance-section">
              <div class="card-header" style="margin-bottom: 0.65rem;">
                <h3 class="card-title" style="font-size: 0.92rem;">الرصيد العام</h3>
                <button
                  type="button"
                  class="btn btn-sm"
                  (click)="ton.refreshBalance(sel.id)"
                  [disabled]="ton.balanceLoading() || !sel.is_active"
                >
                  {{ ton.balanceLoading() ? 'جاري التحديث...' : 'تحديث' }}
                </button>
              </div>

              @if (ton.balanceError(); as bErr) {
                <div class="notice notice-danger" style="margin-bottom: 0;">
                  <div class="notice-body">
                    <strong>تعذر جلب الرصيد</strong>
                    <div>{{ bErr.message }}</div>
                  </div>
                </div>
              } @else if (ton.selectedBalance(); as bal) {
                <dl class="details-list">
                  <div class="detail-row">
                    <dt>TON</dt>
                    <dd class="mono" style="font-weight: 700;">{{ bal.balance_ton }}</dd>
                  </div>
                  <div class="detail-row">
                    <dt>Nanotons</dt>
                    <dd class="mono">{{ bal.balance_nanotons }}</dd>
                  </div>
                  <div class="detail-row">
                    <dt>المصدر</dt>
                    <dd class="mono">{{ bal.source }} ({{ bal.cached ? 'cached' : 'live' }})</dd>
                  </div>
                  <div class="detail-row">
                    <dt>وقت الجلب</dt>
                    <dd class="mono">{{ bal.fetched_at | date: 'yyyy-MM-dd HH:mm:ss' }}</dd>
                  </div>
                </dl>
              } @else {
                <div class="muted" style="font-size: 0.85rem;">لم يُجلب الرصيد لهذه المحفظة بعد.</div>
              }
            </div>
          </aside>
        }
      </div>
    }

    <!-- Unlink Confirmation Modal -->
    @if (walletPendingUnlink(); as target) {
      <div class="modal-backdrop" (click)="cancelUnlinkDialog()">
        <div
          class="card modal-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="unlink-dialog-title"
          (click)="$event.stopPropagation()"
        >
          <h2 id="unlink-dialog-title" class="card-title" style="margin-bottom: 0.65rem;">
            تأكيد فك ارتباط المحفظة
          </h2>
          <p class="modal-text">
            هل أنت متأكد من رغبتك في فك ارتباط المحفظة التالية من حسابك؟
          </p>
          <div class="modal-wallet-summary">
            <div><strong>{{ target.wallet_app || target.wallet_version }}</strong> ({{ networkLabel(target.chain_id) }})</div>
            <div class="mono full-address" style="margin-top: 0.3rem;">{{ target.public_address }}</div>
          </div>
          <p class="muted" style="font-size: 0.82rem; margin: 0.65rem 0 1rem;">
            لن تُحذف المحفظة من الواجهة قبل تأكيد الخادم لعملية فك الارتباط.
          </p>
          <div class="modal-actions">
            <button
              type="button"
              class="btn"
              (click)="cancelUnlinkDialog()"
              [disabled]="ton.unlinkingWalletId() !== null"
            >
              إلغاء
            </button>
            <button
              type="button"
              class="btn btn-danger"
              (click)="confirmUnlink()"
              [disabled]="ton.unlinkingWalletId() !== null"
            >
              {{ ton.unlinkingWalletId() === target.id ? 'جاري فك الارتباط...' : 'تأكيد فك الارتباط' }}
            </button>
          </div>
        </div>
      </div>
    }
  `,
  styles: [
    `
      .wallets-actions {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.65rem;
      }

      .chain-select-wrap {
        min-width: 155px;
      }

      .sr-only {
        position: absolute;
        width: 1px;
        height: 1px;
        overflow: hidden;
        clip: rect(0, 0, 0, 0);
        white-space: nowrap;
      }

      .notice-body {
        flex: 1;
        display: flex;
        flex-direction: column;
        gap: 0.2rem;
      }

      .notice-success {
        background: var(--status-success-dim);
        border: 1px solid rgba(16, 185, 129, 0.3);
        color: #a7f3d0;
      }

      .meta-line {
        font-size: 0.78rem;
        opacity: 0.9;
      }

      .toast-banner {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
        padding: 0.65rem 1rem;
        border-radius: var(--radius-sm);
        background: var(--status-success-dim);
        border: 1px solid rgba(16, 185, 129, 0.35);
        color: #a7f3d0;
        margin-bottom: 1rem;
        font-size: 0.86rem;
      }

      .toast-banner.toast-error {
        background: var(--status-danger-dim);
        border-color: rgba(239, 68, 68, 0.35);
        color: #fecaca;
      }

      .toast-close {
        background: transparent;
        border: none;
        color: inherit;
        font-size: 1.15rem;
        cursor: pointer;
        line-height: 1;
      }

      .kpi-value-sm {
        font-size: 1.15rem;
      }

      .connection-badges {
        display: flex;
        flex-wrap: wrap;
        gap: 0.35rem;
      }

      .empty-wallets {
        text-align: center;
        padding: 2.75rem 1.5rem;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 0.75rem;
      }

      .empty-icon {
        width: 52px;
        height: 52px;
        border-radius: 50%;
        display: grid;
        place-items: center;
        background: var(--accent-primary-dim);
        color: var(--accent-primary);
        border: 1px solid rgba(56, 189, 248, 0.3);
        font-weight: 700;
      }

      .empty-title {
        margin: 0;
        font-size: 1.12rem;
      }

      .empty-desc {
        margin: 0;
        max-width: 440px;
        color: var(--text-secondary);
        font-size: 0.9rem;
      }

      .wallets-layout {
        display: grid;
        grid-template-columns: minmax(0, 1fr) minmax(290px, 360px);
        gap: 1.25rem;
        align-items: start;
      }

      .wallets-layout:not(:has(.details-panel)) {
        grid-template-columns: 1fr;
      }

      .wallets-grid {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
        gap: 1rem;
      }

      .wallet-card {
        display: flex;
        flex-direction: column;
        gap: 0.9rem;
        transition: border-color 0.15s ease;
      }

      .wallet-card-selected {
        border-color: var(--accent-primary);
      }

      .wallet-card-top {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 0.75rem;
        flex-wrap: wrap;
      }

      .wallet-identity {
        display: flex;
        align-items: center;
        gap: 0.65rem;
      }

      .wallet-avatar {
        width: 36px;
        height: 36px;
        border-radius: 10px;
        display: grid;
        place-items: center;
        background: var(--accent-primary-dim);
        color: var(--accent-primary);
        font-weight: 700;
      }

      .wallet-name {
        margin: 0;
        font-size: 1rem;
        font-weight: 600;
      }

      .wallet-sub {
        font-size: 0.75rem;
        color: var(--text-muted);
      }

      .wallet-badges {
        display: flex;
        gap: 0.35rem;
        flex-wrap: wrap;
      }

      .wallet-address-box {
        background: var(--bg-canvas);
        border: 1px solid var(--border-subtle);
        border-radius: var(--radius-sm);
        padding: 0.6rem 0.75rem;
      }

      .field-label {
        display: block;
        font-size: 0.74rem;
        color: var(--text-muted);
        margin-bottom: 0.25rem;
      }

      .address-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.5rem;
      }

      .address-text {
        font-size: 0.84rem;
        color: var(--text-primary);
      }

      .wallet-stats {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.6rem;
      }

      .stat-item {
        display: flex;
        flex-direction: column;
        gap: 0.15rem;
      }

      .stat-value {
        font-size: 0.82rem;
        font-weight: 600;
      }

      .stat-error {
        color: #f87171;
      }

      .muted {
        color: var(--text-muted);
      }

      .wallet-card-actions {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
        padding-top: 0.5rem;
        border-top: 1px solid var(--border-subtle);
      }

      .btn-danger-outline {
        border-color: rgba(239, 68, 68, 0.45);
        color: #fca5a5;
      }

      .btn-danger-outline:hover:not(:disabled) {
        background: var(--status-danger-dim);
        border-color: var(--status-danger);
      }

      .btn-danger {
        background: var(--status-danger);
        color: #fff;
        border-color: var(--status-danger);
      }

      .btn-danger:hover:not(:disabled) {
        background: #f87171;
      }

      .details-panel {
        position: sticky;
        top: 1rem;
      }

      .details-list {
        margin: 0;
        display: flex;
        flex-direction: column;
        gap: 0.55rem;
      }

      .detail-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 0.75rem;
        font-size: 0.84rem;
        border-bottom: 1px solid var(--border-subtle);
        padding-bottom: 0.45rem;
      }

      .detail-col {
        flex-direction: column;
        align-items: flex-start;
      }

      .detail-row dt {
        color: var(--text-secondary);
      }

      .detail-row dd {
        margin: 0;
        text-align: left;
      }

      .full-address {
        word-break: break-all;
        font-size: 0.78rem;
        color: var(--text-primary);
      }

      .details-balance-section {
        margin-top: 1rem;
        padding-top: 0.75rem;
        border-top: 1px solid var(--border-strong);
      }

      .modal-backdrop {
        position: fixed;
        inset: 0;
        background: rgba(0, 0, 0, 0.65);
        display: grid;
        place-items: center;
        padding: 1rem;
        z-index: 1000;
      }

      .modal-dialog {
        width: 100%;
        max-width: 460px;
      }

      .modal-text {
        margin: 0 0 0.75rem;
        color: var(--text-secondary);
      }

      .modal-wallet-summary {
        background: var(--bg-canvas);
        border: 1px solid var(--border-subtle);
        border-radius: var(--radius-sm);
        padding: 0.75rem;
      }

      .modal-actions {
        display: flex;
        justify-content: flex-end;
        gap: 0.65rem;
      }

      @media (max-width: 1024px) {
        .wallets-layout {
          grid-template-columns: 1fr;
        }
        .details-panel {
          position: static;
        }
      }

      @media (max-width: 640px) {
        .wallet-stats {
          grid-template-columns: 1fr;
        }
        .wallets-actions {
          width: 100%;
        }
        .chain-select-wrap {
          flex: 1;
        }
      }
    `,
  ],
})
export class WalletsComponent implements OnInit {
  private readonly auth = inject(AuthService);
  readonly ton = inject(TonConnectService);

  private lastAuthUserId: number | null = this.auth.user()?.id ?? null;

  readonly selectedChainId = signal<TonChainId>(-239);
  readonly walletPendingUnlink = signal<LinkedTonWalletItem | null>(null);
  readonly toastMessage = signal<{ text: string; type: 'success' | 'error' } | null>(null);

  constructor() {
    effect(() => {
      const currentUserId = this.auth.user()?.id ?? null;
      if (currentUserId === this.lastAuthUserId) {
        return;
      }
      this.lastAuthUserId = currentUserId;
      this.walletPendingUnlink.set(null);
      this.toastMessage.set(null);
    });
  }

  readonly isConnecting = computed(() => {
    const st = this.ton.linkingState();
    return st === 'challenging' || st === 'awaiting_wallet' || st === 'verifying';
  });

  readonly verifiedWalletsCount = computed(
    () =>
      this.ton
        .linkedWallets()
        .filter((w) => w.is_active && Boolean(w.ton_proof_verified_at)).length,
  );

  readonly fetchedBalancesCount = computed(() => {
    const map = this.ton.balancesByWalletId();
    return this.ton.linkedWallets().filter((w) => Boolean(map[w.id])).length;
  });

  readonly balanceSummaryText = computed(() => {
    const map = this.ton.balancesByWalletId();
    let mainnetNano = 0n;
    let testnetNano = 0n;
    let hasMainnet = false;
    let hasTestnet = false;

    for (const w of this.ton.linkedWallets()) {
      const bal: TonWalletBalanceResponse | undefined = map[w.id];
      if (!bal) {
        continue;
      }
      try {
        const nano = BigInt(bal.balance_nanotons);
        if (w.chain_id === -239) {
          mainnetNano += nano;
          hasMainnet = true;
        } else {
          testnetNano += nano;
          hasTestnet = true;
        }
      } catch {
        // Ignore unparseable nanoton strings rather than fabricating totals.
      }
    }

    const parts: string[] = [];
    if (hasMainnet) {
      parts.push(`${this.formatNanotons(mainnetNano)} TON`);
    }
    if (hasTestnet) {
      parts.push(`${this.formatNanotons(testnetNano)} TON (Testnet)`);
    }
    return parts.length > 0 ? parts.join(' / ') : '—';
  });

  readonly selectedWallet = computed(() => {
    const id = this.ton.selectedWalletId();
    if (id === null) {
      return null;
    }
    return this.ton.linkedWallets().find((w) => w.id === id) ?? null;
  });

  readonly linkingBadgeLabel = computed(() => {
    switch (this.ton.linkingState()) {
      case 'challenging':
        return 'جاري التحدي';
      case 'awaiting_wallet':
        return 'بانتظار المحفظة';
      case 'verifying':
        return 'جاري التوثيق';
      case 'linked':
        return 'تم الربط';
      case 'error':
        return 'خطأ';
      default:
        return 'جاهز';
    }
  });

  readonly linkingBadgeClass = computed(() => {
    switch (this.ton.linkingState()) {
      case 'linked':
        return 'badge badge-success';
      case 'error':
        return 'badge badge-danger';
      case 'awaiting_wallet':
        return 'badge badge-warning';
      case 'challenging':
      case 'verifying':
        return 'badge badge-info';
      default:
        return 'badge badge-neutral';
    }
  });

  ngOnInit(): void {
    this.ton.loadLinkedWallets();
  }

  onChainChange(chainId: TonChainId | string): void {
    const parsed = Number(chainId);
    if (parsed === -239 || parsed === -3) {
      this.selectedChainId.set(parsed);
    }
  }

  refreshList(): void {
    this.ton.loadLinkedWallets();
  }

  connectWallet(): void {
    void this.ton.startLinking(this.selectedChainId());
  }

  shortenAddress(address: string): string {
    if (address.length <= 18) {
      return address;
    }
    return `${address.slice(0, 10)}…${address.slice(-6)}`;
  }

  networkLabel(chainId: TonChainId): string {
    return chainId === -239 ? 'Mainnet' : 'Testnet';
  }

  getRetryAfter(err: TonLinkingError): number | undefined {
    return 'retryAfterSeconds' in err &&
      typeof err.retryAfterSeconds === 'number' &&
      err.retryAfterSeconds > 0
      ? err.retryAfterSeconds
      : undefined;
  }

  async copyAddress(address: string): Promise<void> {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(address);
      } else {
        throw new Error('Clipboard unavailable');
      }
      this.showToast('تم نسخ عنوان المحفظة.', 'success');
    } catch {
      this.showToast('تعذر نسخ العنوان تلقائيًا. يمكنك نسخه من التفاصيل.', 'error');
    }
  }

  openUnlinkDialog(wallet: LinkedTonWalletItem): void {
    this.ton.clearUnlinkError();
    this.walletPendingUnlink.set(wallet);
  }

  cancelUnlinkDialog(): void {
    if (this.ton.unlinkingWalletId() !== null) {
      return;
    }
    this.walletPendingUnlink.set(null);
  }

  async confirmUnlink(): Promise<void> {
    const target = this.walletPendingUnlink();
    if (!target) {
      return;
    }
    const ok = await this.ton.unlinkWallet(target.id);
    if (ok) {
      this.walletPendingUnlink.set(null);
      this.showToast('تم فك ارتباط المحفظة بنجاح.', 'success');
    } else if (this.ton.unlinkError()) {
      this.walletPendingUnlink.set(null);
      this.showToast('تعذر فك ارتباط المحفظة. بقيت البيانات دون تغيير.', 'error');
    } else {
      this.walletPendingUnlink.set(null);
    }
  }

  private showToast(text: string, type: 'success' | 'error'): void {
    this.toastMessage.set({ text, type });
  }

  private formatNanotons(nanotons: bigint): string {
    const negative = nanotons < 0n;
    const abs = negative ? -nanotons : nanotons;
    const divisor = 1_000_000_000n;
    const whole = abs / divisor;
    const frac = (abs % divisor).toString().padStart(9, '0').replace(/0+$/, '');
    const formatted = frac.length > 0 ? `${whole}.${frac}` : whole.toString();
    return negative ? `-${formatted}` : formatted;
  }
}
