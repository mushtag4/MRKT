import { DatePipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { KillSwitchState } from '../../core/models/kill-switch.models';
import { AuthService } from '../../core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';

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
  return info.detail || info.message;
}

@Component({
  selector: 'app-kill-switch',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent],
  template: `
    <div class="page-header" dir="rtl">
      <div>
        <h1 class="page-title">الإيقاف الطارئ العام (Global Kill Switch)</h1>
        <p class="page-subtitle">
          التحكم المركزي في قبول العمليات الجديدة عبر <code>SystemControlState</code> دون حذف بيانات
          أو إلغاء عمليات سابقة.
        </p>
      </div>
      <div class="ks-header-actions">
        <button type="button" class="btn" (click)="loadState()" [disabled]="loading() || updating()">
          {{ loading() ? 'جاري التحديث...' : 'تحديث الحالة' }}
        </button>
      </div>
    </div>

    <div class="notice notice-info" role="note" dir="rtl">
      <div class="notice-body">
        <strong>نطاق الإيقاف الطارئ (FR-29)</strong>
        <div>
          عند تفعيل الإيقاف الطارئ، يرفض الخادم تقييم أو اعتماد فرص <strong>Dry-run</strong> جديدة فقط
          بقرار <code>REJECTED_KILL_SWITCH</code>. لا تُحذف السجلات السابقة ولا تتغير الأرصدة أو المحافظ
          ولا يتعطل تسجيل الدخول أو القراءة.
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
        <div class="notice-body">{{ msg.text }}</div>
        <button type="button" class="btn btn-sm" (click)="feedback.set(null)">إغلاق</button>
      </div>
    }

    @if (error(); as err) {
      <app-state-panel mode="error" title="تعذّر تحميل حالة النظام" [message]="err" />
    } @else if (loading() && !state()) {
      <app-state-panel mode="loading" title="جاري تحميل حالة الإيقاف الطارئ..." />
    } @else if (state(); as current) {
      <section class="ks-grid" dir="rtl">
        <article
          class="card ks-status-card"
          [class.ks-card-stopped]="current.kill_switch_enabled"
          [class.ks-card-running]="!current.kill_switch_enabled"
        >
          <div class="card-header">
            <h2 class="card-title">حالة النظام الحالية</h2>
            <span
              class="badge"
              [class.badge-danger]="current.kill_switch_enabled"
              [class.badge-success]="!current.kill_switch_enabled"
            >
              {{ current.kill_switch_enabled ? 'DISABLED — متوقف' : 'ENABLED — يعمل' }}
            </span>
          </div>

          <div class="ks-status-headline">
            @if (current.kill_switch_enabled) {
              العمليات الجديدة متوقفة عالميًا
            } @else {
              العمليات الجديدة مسموحة
            }
          </div>
          <p class="ks-muted">
            @if (current.kill_switch_enabled) {
              النظام في وضع الإيقاف الطارئ (Kill Switch مُفعّل). أي تقييم فرصة جديد سيُرفض تلقائيًا.
            } @else {
              النظام يعمل بصورة طبيعية وفق قواعد الفرص والميزانيات المعتمدة.
            }
          </p>

          <dl class="ks-meta-list">
            <div>
              <dt>مصدر الحالة</dt>
              <dd><code>GET /api/v1/opportunities/kill-switch</code></dd>
            </div>
            <div>
              <dt>آخر تحديث</dt>
              <dd>{{ current.updated_at | date: 'medium' }}</dd>
            </div>
            <div>
              <dt>معرّف آخر مستخدم عدّل الحالة</dt>
              <dd>{{ current.updated_by_user_id !== null ? ('#' + current.updated_by_user_id) : 'غير مسجّل' }}</dd>
            </div>
            <div>
              <dt>سبب آخر تغيير</dt>
              <dd>{{ current.reason || 'لا يوجد سبب مسجّل' }}</dd>
            </div>
          </dl>
        </article>

        <article class="card">
          <div class="card-header">
            <h2 class="card-title">التحكم العام</h2>
            <span class="badge">{{ canManage() ? 'ADMIN' : 'قراءة فقط' }}</span>
          </div>

          @if (canManage()) {
            <p class="ks-muted">
              لا يُنفّذ التغيير مباشرةً عند الضغط؛ ستظهر نافذة تأكيد قبل إرسال الطلب إلى الخادم.
            </p>
            <div class="ks-control-actions">
              @if (current.kill_switch_enabled) {
                <button
                  type="button"
                  class="btn btn-primary"
                  (click)="openConfirm(false)"
                  [disabled]="updating()"
                >
                  إعادة السماح بالعمليات الجديدة
                </button>
              } @else {
                <button
                  type="button"
                  class="btn btn-danger"
                  (click)="openConfirm(true)"
                  [disabled]="updating()"
                >
                  إيقاف العمليات الجديدة عالميًا
                </button>
              }
            </div>
          } @else {
            <div class="notice notice-warning" role="note">
              <div class="notice-body">
                <strong>وضع القراءة فقط</strong>
                <div>
                  تغيير حالة الإيقاف الطارئ مقتصر على دور <code>ADMIN</code> فقط وفق سياسة RBAC.
                </div>
              </div>
            </div>
          }
        </article>
      </section>
    }

    @if (confirmTargetEnabled() !== null) {
      <div class="ks-dialog-backdrop" role="presentation" dir="rtl">
        <div
          class="card ks-dialog"
          role="dialog"
          aria-modal="true"
          [attr.aria-label]="confirmTargetEnabled() ? 'تأكيد إيقاف العمليات الجديدة' : 'تأكيد إعادة تشغيل العمليات'"
        >
          <h2 class="card-title">
            {{
              confirmTargetEnabled()
                ? 'تأكيد إيقاف العمليات الجديدة عالميًا'
                : 'تأكيد إعادة السماح بالعمليات الجديدة'
            }}
          </h2>
          <p class="ks-muted">
            @if (confirmTargetEnabled()) {
              سيؤدي هذا الإجراء إلى تفعيل الإيقاف الطارئ ومنع قبول أي فرص جديدة حتى يتم تعطيله يدويًا.
              تُسجّل العملية في <code>SecurityAuditLog</code>.
            } @else {
              سيعود النظام لقبول تقييم الفرص الجديدة وفق القواعد المعتمدة. تُسجّل العملية في
              <code>SecurityAuditLog</code>.
            }
          </p>

          <label class="ks-field">
            <span>
              {{ confirmTargetEnabled() ? 'سبب الإيقاف (إلزامي)' : 'سبب إعادة التشغيل (اختياري)' }}
            </span>
            <textarea
              class="input"
              rows="3"
              maxlength="512"
              [(ngModel)]="reasonInput"
              [placeholder]="
                confirmTargetEnabled() ? 'مثال: مراجعة طارئة للبيانات السوقية' : 'مثال: انتهت المراجعة'
              "
            ></textarea>
          </label>

          @if (validationError(); as verr) {
            <div class="ks-error-text" role="alert">{{ verr }}</div>
          }

          <div class="ks-dialog-actions">
            <button
              type="button"
              class="btn"
              [class.btn-danger]="confirmTargetEnabled()"
              [class.btn-primary]="!confirmTargetEnabled()"
              (click)="confirmChange()"
              [disabled]="updating()"
            >
              {{ updating() ? 'جاري التنفيذ...' : 'تأكيد وتنفيذ' }}
            </button>
            <button type="button" class="btn" (click)="cancelConfirm()" [disabled]="updating()">
              إلغاء
            </button>
          </div>
        </div>
      </div>
    }
  `,
  styles: `
    .ks-header-actions { display: flex; gap: 0.5rem; align-items: center; }
    .ks-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 1rem; }
    .card-header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.5rem; }
    .ks-card-running { border-inline-start: 4px solid #22c55e; }
    .ks-card-stopped { border-inline-start: 4px solid #ef4444; }
    .ks-status-headline { font-size: 1.35rem; font-weight: 700; margin: 0.5rem 0; }
    .ks-muted { color: var(--text-muted, #94a3b8); font-size: 0.88rem; }
    .ks-meta-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 0.75rem; margin-top: 1rem; }
    .ks-meta-list dt { color: var(--text-muted, #94a3b8); font-size: 0.78rem; }
    .ks-meta-list dd { margin: 0.2rem 0 0; font-size: 0.9rem; word-break: break-word; }
    .ks-control-actions { margin-top: 1rem; display: flex; gap: 0.5rem; flex-wrap: wrap; }
    .ks-dialog-backdrop { position: fixed; inset: 0; background: rgba(2, 6, 23, 0.72); display: flex; align-items: center; justify-content: center; padding: 1rem; z-index: 100; }
    .ks-dialog { width: 100%; max-width: 480px; display: flex; flex-direction: column; gap: 0.75rem; }
    .ks-field { display: flex; flex-direction: column; gap: 0.35rem; font-size: 0.85rem; }
    .ks-dialog-actions { display: flex; gap: 0.5rem; justify-content: flex-start; flex-wrap: wrap; }
    .ks-error-text { color: #fca5a5; font-size: 0.85rem; }
    .badge-success { background: rgba(34, 197, 94, 0.18); color: #86efac; }
    .badge-danger { background: rgba(239, 68, 68, 0.18); color: #fca5a5; }
    .btn-sm { padding: 0.3rem 0.65rem; font-size: 0.8rem; }
  `,
})
export class KillSwitchComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);

  readonly canManage = computed(() => this.auth.hasAnyRole(['ADMIN']));

  readonly state = signal<KillSwitchState | null>(null);
  readonly loading = signal(false);
  readonly updating = signal(false);
  readonly error = signal<string | null>(null);
  readonly feedback = signal<{ type: 'success' | 'error'; text: string } | null>(null);

  readonly confirmTargetEnabled = signal<boolean | null>(null);
  readonly validationError = signal<string | null>(null);
  reasonInput = '';

  ngOnInit(): void {
    this.loadState();
  }

  loadState(): void {
    this.loading.set(true);
    this.error.set(null);
    this.api.getKillSwitchState().subscribe({
      next: (res) => {
        this.state.set(res);
        this.loading.set(false);
      },
      error: (err) => {
        this.state.set(null);
        this.error.set(formatApiError(err));
        this.loading.set(false);
      },
    });
  }

  openConfirm(targetEnabled: boolean): void {
    if (!this.canManage() || this.updating()) {
      return;
    }
    this.validationError.set(null);
    this.reasonInput = '';
    this.confirmTargetEnabled.set(targetEnabled);
  }

  cancelConfirm(): void {
    if (this.updating()) {
      return;
    }
    this.confirmTargetEnabled.set(null);
    this.validationError.set(null);
    this.reasonInput = '';
  }

  confirmChange(): void {
    const target = this.confirmTargetEnabled();
    if (target === null || !this.canManage() || this.updating()) {
      return;
    }
    const trimmedReason = this.reasonInput.trim();
    if (target && !trimmedReason) {
      this.validationError.set('يجب إدخال سبب واضح قبل تفعيل الإيقاف الطارئ.');
      return;
    }
    if (trimmedReason.length > 512) {
      this.validationError.set('يجب ألا يتجاوز السبب 512 حرفًا.');
      return;
    }

    this.validationError.set(null);
    this.feedback.set(null);
    this.updating.set(true);

    this.api
      .updateKillSwitch({
        enabled: target,
        reason: trimmedReason || null,
      })
      .subscribe({
        next: (updated) => {
          this.state.set(updated);
          this.updating.set(false);
          this.confirmTargetEnabled.set(null);
          this.reasonInput = '';
          this.feedback.set({
            type: 'success',
            text: updated.kill_switch_enabled
              ? 'تم تفعيل الإيقاف الطارئ وإيقاف العمليات الجديدة بنجاح.'
              : 'تم تعطيل الإيقاف الطارئ وإعادة السماح بالعمليات الجديدة بنجاح.',
          });
          this.loadState();
        },
        error: (err) => {
          this.updating.set(false);
          this.feedback.set({
            type: 'error',
            text: formatApiError(err),
          });
        },
      });
  }
}
