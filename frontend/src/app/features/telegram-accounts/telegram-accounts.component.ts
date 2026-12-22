import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { TelegramAccountItem } from '../../core/models/market.models';
import { AuthService } from '../../core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe } from '../../shared/pipes/format-decimal.pipe';

@Component({
  selector: 'app-telegram-accounts',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe],
  styles: `
    .tg-acc-desktop { display: block; }
    .tg-acc-cards { display: none; gap: 0.75rem; }
    @media (max-width: 1023px) {
      .tg-acc-desktop { display: none; }
      .tg-acc-cards { display: grid; }
    }
    .tg-acc-card {
      padding: 0.9rem;
      border-radius: var(--radius-md);
      border: 1px solid var(--border-subtle);
      background: var(--bg-surface-elevated);
      display: grid;
      gap: 0.6rem;
    }
    .confirm-backdrop {
      position: fixed;
      inset: 0;
      z-index: 70;
      background: rgba(0, 0, 0, 0.68);
      display: grid;
      place-items: center;
      padding: 1rem;
    }
    .confirm-dialog {
      width: 100%;
      max-width: 440px;
      border-radius: 16px;
      background: var(--bg-surface);
      border: 1px solid var(--border-strong);
      padding: 1.25rem;
      display: grid;
      gap: 0.85rem;
    }
  `,
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">حسابات Telegram التشغيلية</h1>
        <p class="page-subtitle">
          ربط حسابات اقتناص مستقلة عبر Telethon بجلسات مشفرة منفصلة تماماً عن حساب خدمة مراقبة السوق
        </p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث الحسابات
      </button>
    </div>

    <div class="notice notice-info">
      <strong>فصل المراقبة عن الاقتناص:</strong>
      <span>
        حساب خدمة مراقبة السوق يعمل بشكل مستقل في صفحة «مراقبة سوق Telegram». أضف هنا فقط الحسابات التشغيلية الخاصة بك عبر رمز التحقق.
      </span>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل حسابات Telegram"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else {
      @if (canWrite()) {
        <section class="card" style="margin-bottom: 1.25rem;">
          <div class="card-header">
            <h2 class="card-title">ربط حساب Telegram جديد (Telethon OTP / 2FA)</h2>
            @if (loginStage() !== 'PHONE') {
              <button type="button" class="btn" (click)="resetLoginFlow()">إلغاء / بدء جديد</button>
            }
          </div>

          @if (loginStage() === 'PHONE') {
            <form class="filters-bar" (ngSubmit)="sendCode()" style="margin-bottom: 0;">
              <div class="field">
                <label>رقم الهاتف (مع رمز الدولة)</label>
                <input
                  class="input mono"
                  [(ngModel)]="phoneNumber"
                  name="phoneNumber"
                  placeholder="+9665XXXXXXXX"
                  required
                />
              </div>
              <div class="field">
                <label>اسم العرض (اختياري)</label>
                <input class="input" [(ngModel)]="displayName" name="displayName" placeholder="حساب الاقتناص 1" />
              </div>
              <div class="field">
                <label>كود داخلي (اختياري)</label>
                <input class="input mono" [(ngModel)]="accountCode" name="accountCode" placeholder="tg_snipe_1" />
              </div>
              <button type="submit" class="btn btn-primary" [disabled]="submitting() || !phoneNumber.trim()">
                {{ submitting() ? 'جاري الإرسال...' : 'إرسال رمز التحقق' }}
              </button>
            </form>
          } @else if (loginStage() === 'CODE') {
            <form class="filters-bar" (ngSubmit)="verifyCode()" style="margin-bottom: 0;">
              <div class="field">
                <label>رمز التحقق المرسل إلى <span class="mono">{{ maskedPhone() }}</span></label>
                <input
                  class="input mono"
                  [(ngModel)]="otpCode"
                  name="otpCode"
                  placeholder="12345"
                  autocomplete="one-time-code"
                  required
                />
              </div>
              <button type="submit" class="btn btn-primary" [disabled]="submitting() || !otpCode.trim()">
                {{ submitting() ? 'جاري التحقق...' : 'تأكيد الرمز' }}
              </button>
            </form>
          } @else {
            <form class="filters-bar" (ngSubmit)="verifyCode()" style="margin-bottom: 0;">
              <div class="field">
                <label>كلمة مرور التحقق بخطوتين (Two-Step Verification)</label>
                <input
                  class="input"
                  type="password"
                  [(ngModel)]="twoFactorPassword"
                  name="twoFactorPassword"
                  placeholder="••••••••"
                  autocomplete="current-password"
                  required
                />
              </div>
              <button type="submit" class="btn btn-primary" [disabled]="submitting() || !twoFactorPassword">
                {{ submitting() ? 'جاري التأكيد...' : 'تأكيد كلمة المرور' }}
              </button>
            </form>
          }

          @if (actionError()) {
            <div class="notice notice-danger" style="margin-top: 0.75rem; margin-bottom: 0;">
              {{ actionError() }}
            </div>
          }
          @if (actionSuccess()) {
            <div class="notice" style="margin-top: 0.75rem; margin-bottom: 0; border-color: var(--status-success); color: var(--status-success);">
              {{ actionSuccess() }}
            </div>
          }
        </section>
      }

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">الحسابات التشغيلية المسجلة ({{ accounts().length }})</h2>
        </div>
        @if (accounts().length === 0) {
          <app-state-panel
            mode="empty"
            title="لا توجد حسابات تشغيلية مسجلة"
            message="أضف حساب Telegram تشغيلي عبر رقم الهاتف ورمز التحقق أعلاه لربطه بقواعد الاقتناص."
          />
        } @else {
          <div class="table-wrap tg-acc-desktop">
            <table class="data-table">
              <thead>
                <tr>
                  <th>الحساب</th>
                  <th>الهاتف</th>
                  <th>الجلسة</th>
                  <th>حالة الاتصال</th>
                  <th>الرصيد الفعلي</th>
                  <th>آخر اتصال</th>
                  @if (canWrite()) {
                    <th>إجراءات</th>
                  }
                </tr>
              </thead>
              <tbody>
                @for (acc of accounts(); track acc.id) {
                  <tr>
                    <td>
                      <div style="font-weight: 600;">{{ acc.display_name }}</div>
                      <div class="mono" style="font-size: 0.78rem; color: var(--text-secondary);">
                        {{ acc.account_label || acc.account_code }}
                      </div>
                    </td>
                    <td class="mono">{{ acc.masked_phone || '—' }}</td>
                    <td>
                      <app-status-badge [value]="acc.has_encrypted_session ? 'ACTIVE' : 'DISABLED'" />
                    </td>
                    <td><app-status-badge [value]="acc.connection_state" /></td>
                    <td class="mono" style="font-size: 0.78rem;">
                      @if ((acc.balances || []).length > 0) {
                        <div style="display: grid; gap: 0.2rem;">
                          @for (b of (acc.balances || []); track b.currency) {
                            <div>
                              <strong>{{ b.currency }}:</strong>
                              <span>{{ b.balance_amount | formatDecimal }}</span>
                              @if (b.verified_at) {
                                <span style="color: var(--text-muted); margin-inline-start: 0.35rem;">
                                  ({{ b.verified_at | date: 'MM-dd HH:mm' }})
                                </span>
                              }
                              @if (b.last_error) {
                                <span style="color: var(--status-warning); margin-inline-start: 0.3rem;">(تعذر التحديث)</span>
                              }
                            </div>
                          }
                        </div>
                      } @else if (acc.last_balance_amount !== null) {
                        <div>
                          {{ acc.last_balance_amount | formatDecimal }} {{ acc.last_balance_currency }}
                          @if (acc.balance_verified_at) {
                            <span style="color: var(--text-muted);">({{ acc.balance_verified_at | date: 'MM-dd HH:mm' }})</span>
                          }
                        </div>
                      } @else {
                        <span style="color: var(--text-muted);">غير متاح</span>
                      }
                    </td>
                    <td class="mono" style="font-size: 0.78rem;">
                      {{ acc.last_connected_at ? (acc.last_connected_at | date: 'yyyy-MM-dd HH:mm') : '—' }}
                    </td>
                    @if (canWrite()) {
                      <td>
                        <div style="display: flex; flex-wrap: wrap; gap: 0.35rem;">
                          <button type="button" class="btn" (click)="refreshBalance(acc.id)" [disabled]="busyId() === acc.id">
                            تحديث الرصيد
                          </button>
                          <button type="button" class="btn" (click)="reconnect(acc.id)" [disabled]="busyId() === acc.id">
                            إعادة اتصال
                          </button>
                          <button type="button" class="btn" (click)="disconnect(acc.id)" [disabled]="busyId() === acc.id">
                            فصل
                          </button>
                          <button type="button" class="btn btn-danger" (click)="confirmRemove(acc)" [disabled]="busyId() === acc.id">
                            إزالة
                          </button>
                        </div>
                      </td>
                    }
                  </tr>
                }
              </tbody>
            </table>
          </div>

          <!-- Responsive Cards for Tablet & Mobile (<= 1023px) -->
          <div class="tg-acc-cards">
            @for (acc of accounts(); track acc.id) {
              <article class="tg-acc-card">
                <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 0.5rem;">
                  <div>
                    <div style="font-weight: 700;">{{ acc.display_name }}</div>
                    <div class="mono" style="font-size: 0.78rem; color: var(--text-secondary);">
                      {{ acc.account_label || acc.account_code }} · {{ acc.masked_phone || '—' }}
                    </div>
                  </div>
                  <app-status-badge [value]="acc.connection_state" />
                </div>

                <div class="mono" style="font-size: 0.8rem; display: grid; gap: 0.2rem; padding: 0.5rem; border-radius: var(--radius-sm); background: rgba(9, 12, 18, 0.45);">
                  @if ((acc.balances || []).length > 0) {
                    @for (b of (acc.balances || []); track b.currency) {
                      <div>
                        <strong>{{ b.currency }}:</strong>
                        <span>{{ b.balance_amount | formatDecimal }}</span>
                        @if (b.verified_at) {
                          <span style="color: var(--text-muted); margin-inline-start: 0.35rem;">({{ b.verified_at | date: 'MM-dd HH:mm' }})</span>
                        }
                      </div>
                    }
                  } @else if (acc.last_balance_amount !== null) {
                    <div>{{ acc.last_balance_amount | formatDecimal }} {{ acc.last_balance_currency }}</div>
                  } @else {
                    <div style="color: var(--text-muted);">الرصيد: غير متاح</div>
                  }
                </div>

                @if (canWrite()) {
                  <div style="display: flex; flex-wrap: wrap; gap: 0.4rem;">
                    <button type="button" class="btn btn-sm" (click)="refreshBalance(acc.id)" [disabled]="busyId() === acc.id">
                      تحديث الرصيد
                    </button>
                    <button type="button" class="btn btn-sm" (click)="reconnect(acc.id)" [disabled]="busyId() === acc.id">
                      إعادة اتصال
                    </button>
                    <button type="button" class="btn btn-sm" (click)="disconnect(acc.id)" [disabled]="busyId() === acc.id">
                      فصل
                    </button>
                    <button type="button" class="btn btn-sm btn-danger" (click)="confirmRemove(acc)" [disabled]="busyId() === acc.id">
                      إزالة
                    </button>
                  </div>
                }
              </article>
            }
          </div>
        }
      </section>

      @if (pendingDeleteAccount(); as targetAcc) {
        <div class="confirm-backdrop" role="dialog" aria-modal="true" (click)="cancelRemove()">
          <div class="confirm-dialog" (click)="$event.stopPropagation()">
            <h3 style="margin: 0; font-size: 1.05rem;">تأكيد إزالة حساب Telegram</h3>
            <p style="margin: 0; font-size: 0.88rem; color: var(--text-secondary);">
              هل أنت متأكد من إزالة الحساب <strong>{{ targetAcc.display_name }}</strong>
              (<span class="mono">{{ targetAcc.account_label || targetAcc.account_code }}</span>)؟
              سيتم فك ارتباطه بقواعد الاقتناص وحذف جلسته المشفرة من المنصة، ولا يمكن التراجع عن هذا الإجراء.
            </p>
            <div style="display: flex; justify-content: flex-end; gap: 0.5rem;">
              <button type="button" class="btn" (click)="cancelRemove()">إلغاء</button>
              <button type="button" class="btn btn-danger" (click)="executeRemove()" [disabled]="busyId() === targetAcc.id">
                تأكيد الإزالة
              </button>
            </div>
          </div>
        </div>
      }
    }
  `,
})
export class TelegramAccountsComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);

  readonly canWrite = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR']));
  readonly loading = signal(true);
  readonly submitting = signal(false);
  readonly busyId = signal<number | null>(null);
  readonly pendingDeleteAccount = signal<TelegramAccountItem | null>(null);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly actionError = signal<string | null>(null);
  readonly actionSuccess = signal<string | null>(null);
  readonly accounts = signal<TelegramAccountItem[]>([]);

  readonly loginStage = signal<'PHONE' | 'CODE' | 'PASSWORD'>('PHONE');
  readonly loginToken = signal<string | null>(null);
  readonly maskedPhone = signal<string>('');

  phoneNumber = '';
  accountCode = '';
  displayName = '';
  otpCode = '';
  twoFactorPassword = '';

  ngOnInit(): void {
    this.load();
  }

  resetLoginFlow(): void {
    this.loginStage.set('PHONE');
    this.loginToken.set(null);
    this.maskedPhone.set('');
    this.otpCode = '';
    this.twoFactorPassword = '';
    this.actionError.set(null);
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    this.api.getTelegramAccounts().subscribe({
      next: (items) => {
        this.accounts.set(items);
        this.loading.set(false);
      },
      error: (err: ApiErrorInfo) => {
        this.error.set(err);
        this.loading.set(false);
      },
    });
  }

  sendCode(): void {
    if (!this.phoneNumber.trim()) return;
    this.submitting.set(true);
    this.actionError.set(null);
    this.actionSuccess.set(null);
    this.api
      .startTelegramAccountLogin({
        phone_number: this.phoneNumber.trim(),
        account_code: this.accountCode.trim() || null,
        display_name: this.displayName.trim() || null,
      })
      .subscribe({
        next: (res) => {
          this.loginToken.set(res.login_token);
          this.maskedPhone.set(res.masked_phone);
          this.loginStage.set('CODE');
          this.submitting.set(false);
        },
        error: (err: ApiErrorInfo) => {
          this.actionError.set(err.detail || err.message);
          this.submitting.set(false);
        },
      });
  }

  verifyCode(): void {
    const token = this.loginToken();
    if (!token || !this.otpCode.trim()) return;
    this.submitting.set(true);
    this.actionError.set(null);
    this.api
      .verifyTelegramAccountLogin({
        login_token: token,
        code: this.otpCode.trim(),
        password: this.twoFactorPassword || null,
        account_code: this.accountCode.trim() || null,
        display_name: this.displayName.trim() || null,
      })
      .subscribe({
        next: (res) => {
          this.submitting.set(false);
          if (res.status === 'PASSWORD_REQUIRED') {
            this.loginStage.set('PASSWORD');
            return;
          }
          this.phoneNumber = '';
          this.accountCode = '';
          this.displayName = '';
          this.resetLoginFlow();
          this.actionSuccess.set('تم ربط حساب Telegram وحفظ جلسته المشفرة بنجاح.');
          this.load();
        },
        error: (err: ApiErrorInfo) => {
          this.actionError.set(err.detail || err.message);
          this.submitting.set(false);
        },
      });
  }

  refreshBalance(id: number): void {
    this.busyId.set(id);
    this.actionError.set(null);
    this.actionSuccess.set(null);
    this.api.refreshTelegramAccountBalance(id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.actionSuccess.set('تم تحديث أرصدة Telegram الفعلية بنجاح.');
        this.load();
      },
      error: (err: ApiErrorInfo) => {
        this.actionError.set(err.detail || err.message);
        this.busyId.set(null);
      },
    });
  }

  reconnect(id: number): void {
    this.busyId.set(id);
    this.actionError.set(null);
    this.api.reconnectTelegramAccount(id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.load();
      },
      error: (err: ApiErrorInfo) => {
        this.actionError.set(err.detail || err.message);
        this.busyId.set(null);
      },
    });
  }

  disconnect(id: number): void {
    this.busyId.set(id);
    this.actionError.set(null);
    this.api.disconnectTelegramAccount(id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.load();
      },
      error: (err: ApiErrorInfo) => {
        this.actionError.set(err.detail || err.message);
        this.busyId.set(null);
      },
    });
  }

  confirmRemove(acc: TelegramAccountItem): void {
    this.pendingDeleteAccount.set(acc);
  }

  cancelRemove(): void {
    this.pendingDeleteAccount.set(null);
  }

  executeRemove(): void {
    const acc = this.pendingDeleteAccount();
    if (!acc) return;
    this.busyId.set(acc.id);
    this.actionError.set(null);
    this.api.deleteTelegramAccount(acc.id).subscribe({
      next: () => {
        this.busyId.set(null);
        this.pendingDeleteAccount.set(null);
        this.load();
      },
      error: (err: ApiErrorInfo) => {
        this.actionError.set(err.detail || err.message);
        this.busyId.set(null);
        this.pendingDeleteAccount.set(null);
      },
    });
  }
}
