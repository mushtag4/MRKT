import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [FormsModule],
  template: `
    <div
      style="min-height: 100vh; display: grid; place-items: center; padding: 1.5rem; background: radial-gradient(circle at top, rgba(56,189,248,0.12), transparent 55%), var(--bg-canvas);"
    >
      <div class="card" style="width: 100%; max-width: 430px; padding: 2rem;">
        <div style="display: flex; align-items: center; gap: 0.75rem; margin-bottom: 1.5rem;">
          <div
            style="width: 42px; height: 42px; border-radius: 12px; background: linear-gradient(135deg, var(--accent-primary), var(--accent-gold)); color: #06131f; font-weight: 800; font-family: var(--font-mono); display: grid; place-items: center; font-size: 1.1rem;"
          >
            M
          </div>
          <div>
            <h1 style="margin: 0; font-size: 1.35rem; font-weight: 700;">تسجيل الدخول — MRKT</h1>
            <p style="margin: 0.15rem 0 0; color: var(--text-secondary); font-size: 0.84rem;">
              منصة مراقبة وتحليل سوق هدايا تيليجرام
            </p>
          </div>
        </div>

        @if (errorMessage()) {
          <div class="notice notice-danger" role="alert">
            <span>{{ errorMessage() }}</span>
          </div>
        }

        <form (ngSubmit)="submit()" style="display: grid; gap: 1rem;">
          <div class="field">
            <label for="loginIdentifier">البريد الإلكتروني أو اسم المستخدم</label>
            <input
              id="loginIdentifier"
              class="input"
              type="text"
              [(ngModel)]="identifier"
              name="identifier"
              autocomplete="username"
              required
              placeholder="admin@example.com أو mrkt_admin"
            />
          </div>

          <div class="field">
            <label for="loginPassword">كلمة المرور</label>
            <div style="display: flex; gap: 0.45rem;">
              <input
                id="loginPassword"
                class="input"
                [type]="showPassword() ? 'text' : 'password'"
                [(ngModel)]="password"
                name="password"
                autocomplete="current-password"
                required
                placeholder="••••••••"
              />
              <button
                type="button"
                class="btn btn-sm"
                (click)="showPassword.set(!showPassword())"
                [attr.aria-label]="showPassword() ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور'"
              >
                {{ showPassword() ? 'إخفاء' : 'إظهار' }}
              </button>
            </div>
          </div>

          <button
            type="submit"
            class="btn btn-primary"
            style="margin-top: 0.35rem; padding: 0.7rem;"
            [disabled]="loading()"
          >
            {{ loading() ? 'جاري التحقق...' : 'دخول إلى المنصة' }}
          </button>
        </form>

        <p style="margin: 1.25rem 0 0; font-size: 0.78rem; color: var(--text-muted); text-align: center;">
          تُحفظ الجلسة بالذاكرة مع تجديد آمن عبر HttpOnly Cookie.
        </p>
      </div>
    </div>
  `,
})
export class LoginComponent {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  identifier = '';
  password = '';

  readonly showPassword = signal(false);
  readonly loading = signal(false);
  readonly errorMessage = signal<string | null>(null);

  submit(): void {
    const ident = this.identifier.trim();
    if (!ident || !this.password) {
      this.errorMessage.set('يرجى إدخال اسم المستخدم أو البريد الإلكتروني وكلمة المرور.');
      return;
    }

    this.loading.set(true);
    this.errorMessage.set(null);

    this.auth.login({ identifier: ident, password: this.password }).subscribe({
      next: () => {
        this.password = '';
        this.loading.set(false);
        const returnUrl = this.route.snapshot.queryParamMap.get('returnUrl') || '/dashboard';
        const safeUrl = returnUrl.startsWith('/') && !returnUrl.startsWith('//') ? returnUrl : '/dashboard';
        void this.router.navigateByUrl(safeUrl);
      },
      error: (err: unknown) => {
        this.loading.set(false);
        if (err instanceof HttpErrorResponse) {
          if (err.status === 429) {
            this.errorMessage.set('تم تجاوز عدد محاولات الدخول المسموحة. يرجى الانتظار 5 دقائق.');
          } else if (err.status === 403) {
            this.errorMessage.set('تم تعطيل هذا الحساب. تواصل مع مسؤول النظام.');
          } else if (err.status === 401) {
            this.errorMessage.set('بيانات الدخول غير صحيحة.');
          } else if (err.status === 0) {
            this.errorMessage.set('تعذر الاتصال بخادم Backend المحلي.');
          } else {
            this.errorMessage.set('حدث خطأ أثناء تسجيل الدخول.');
          }
        } else {
          this.errorMessage.set('تعذر إتمام تسجيل الدخول.');
        }
      },
    });
  }
}
