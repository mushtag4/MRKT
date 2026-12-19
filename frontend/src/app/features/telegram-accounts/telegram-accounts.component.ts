import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { TelegramAccountItem } from '../../core/models/market.models';
import { AuthService } from '../../core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';

@Component({
  selector: 'app-telegram-accounts',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent, StatusBadgeComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">حسابات Telegram المستقلة</h1>
        <p class="page-subtitle">
          إدارة حسابات Telegram وحالة الاتصال والرصيد الفعلي لكل حساب على حدة (دون تجميع أرصدة أو محافظ داخلية)
        </p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث الحسابات
      </button>
    </div>

    <div class="notice notice-info">
      <strong>عزل الحسابات (V1 Scope):</strong>
      <span>كل حساب يحتفظ برصيده الفعلي وعملته خارج النظام، ويُستخدم في التوزيع التلقائي فقط عند التحقق من اتصاله وكفاية رصيده.</span>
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
            <h2 class="card-title">إضافة حساب Telegram</h2>
          </div>
          <form class="filters-bar" (ngSubmit)="create()" style="margin-bottom: 0;">
            <div class="field">
              <label>كود الحساب</label>
              <input class="input mono" [(ngModel)]="accountCode" name="accountCode" placeholder="tg_acc_1" required />
            </div>
            <div class="field">
              <label>اسم العرض</label>
              <input class="input" [(ngModel)]="displayName" name="displayName" placeholder="حساب الاقتناص 1" required />
            </div>
            <div class="field">
              <label>المعرف (@username)</label>
              <input class="input mono" [(ngModel)]="accountLabel" name="accountLabel" placeholder="@acc_name" />
            </div>
            <div class="field">
              <label>عملة الرصيد الفعلي</label>
              <select class="select" [(ngModel)]="balanceCurrency" name="balanceCurrency">
                <option value="TON">TON</option>
                <option value="STARS">STARS</option>
                <option value="GRAM">GRAM</option>
              </select>
            </div>
            <button type="submit" class="btn btn-primary" [disabled]="!accountCode.trim() || !displayName.trim()">
              إضافة الحساب
            </button>
          </form>
          @if (actionError()) {
            <div class="notice notice-danger" style="margin-top: 0.75rem; margin-bottom: 0;">
              {{ actionError() }}
            </div>
          }
        </section>
      }

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">الحسابات المسجلة ({{ accounts().length }})</h2>
        </div>
        @if (accounts().length === 0) {
          <app-state-panel
            mode="empty"
            title="لا توجد حسابات Telegram مسجلة"
            message="أضف حساب Telegram لربطه بقواعد الاقتناص والتوزيع التلقائي."
          />
        } @else {
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>الكود</th>
                  <th>الاسم / المعرف</th>
                  <th>حالة الاتصال</th>
                  <th>الرصيد الفعلي الموثق</th>
                  <th>التفعيل</th>
                  <th>آخر اتصال</th>
                </tr>
              </thead>
              <tbody>
                @for (acc of accounts(); track acc.id) {
                  <tr>
                    <td class="mono">{{ acc.id }}</td>
                    <td class="mono">{{ acc.account_code }}</td>
                    <td>
                      <div style="font-weight: 600;">{{ acc.display_name }}</div>
                      <div class="mono" style="font-size: 0.78rem; color: var(--text-secondary);">
                        {{ acc.account_label || '—' }}
                      </div>
                    </td>
                    <td><app-status-badge [value]="acc.connection_state" /></td>
                    <td class="mono">
                      @if (acc.last_balance_amount !== null) {
                        {{ acc.last_balance_amount }} {{ acc.last_balance_currency }}
                      } @else {
                        <span style="color: var(--text-muted);">غير متحقق</span>
                      }
                    </td>
                    <td><app-status-badge [value]="acc.is_active ? 'ACTIVE' : 'DISABLED'" /></td>
                    <td class="mono" style="font-size: 0.78rem;">
                      {{ acc.last_connected_at ? (acc.last_connected_at | date: 'yyyy-MM-dd HH:mm') : '—' }}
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
export class TelegramAccountsComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);

  readonly canWrite = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR']));
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly actionError = signal<string | null>(null);
  readonly accounts = signal<TelegramAccountItem[]>([]);

  accountCode = '';
  displayName = '';
  accountLabel = '';
  balanceCurrency = 'TON';

  ngOnInit(): void {
    this.load();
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

  create(): void {
    if (!this.accountCode.trim() || !this.displayName.trim()) return;
    this.actionError.set(null);
    this.api
      .createTelegramAccount({
        account_code: this.accountCode.trim(),
        display_name: this.displayName.trim(),
        account_label: this.accountLabel.trim() || null,
        last_balance_currency: this.balanceCurrency,
      })
      .subscribe({
        next: () => {
          this.accountCode = '';
          this.displayName = '';
          this.accountLabel = '';
          this.load();
        },
        error: (err: ApiErrorInfo) => this.actionError.set(err.detail || err.message),
      });
  }
}
