import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { PreferencesService } from '../../core/services/preferences.service';

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [FormsModule],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">إعدادات العرض والواجهة (Settings)</h1>
        <p class="page-subtitle">تفضيلات العرض المحلية فقط — لا تُخزن أي أسرار أو مفاتيح API أو جلسات في الواجهة</p>
      </div>
    </div>

    <div class="notice notice-info">
      <strong>نطاق المرحلة الرابعة:</strong>
      <span>هذه الصفحة مخصصة لإعدادات العرض المحلية فقط. لا توجد مفاتيح API أو إعدادات محافظ أو عمليات تنفيذ صفقات.</span>
    </div>

    <form class="card" (ngSubmit)="save()" style="max-width: 680px;">
      <div style="display: grid; gap: 1.1rem;">
        <div class="field">
          <label for="apiBaseUrl">رابط خادم Backend المحلي (Base URL)</label>
          <input
            id="apiBaseUrl"
            class="input mono"
            [(ngModel)]="apiBaseUrl"
            name="apiBaseUrl"
            placeholder="http://127.0.0.1:8000/api/v1"
          />
        </div>

        <div class="field">
          <label for="defaultPageSize">عدد الصفوف الافتراضي في الجداول</label>
          <select id="defaultPageSize" class="select" [(ngModel)]="defaultPageSize" name="defaultPageSize">
            <option [ngValue]="10">10</option>
            <option [ngValue]="20">20</option>
            <option [ngValue]="50">50</option>
            <option [ngValue]="100">100</option>
          </select>
        </div>

        <label style="display: flex; align-items: center; gap: 0.6rem; cursor: pointer;">
          <input type="checkbox" [(ngModel)]="includeMock" name="includeMock" />
          <span>تضمين سجلات الاختبار (Include Mock Data) في بيئة التطوير فقط</span>
        </label>

        <label style="display: flex; align-items: center; gap: 0.6rem; cursor: pointer;">
          <input type="checkbox" [(ngModel)]="includeStale" name="includeStale" />
          <span>تضمين العروض المتقادمة (Include Stale) افتراضياً في جدول الإدراجات</span>
        </label>

        <label style="display: flex; align-items: center; gap: 0.6rem; cursor: pointer;">
          <input type="checkbox" [(ngModel)]="compactTables" name="compactTables" />
          <span>عرض الجداول بنمط مضغوط (Compact Tables)</span>
        </label>

        <div style="display: flex; gap: 0.75rem; align-items: center; margin-top: 0.5rem;">
          <button type="submit" class="btn btn-primary">حفظ التفضيلات</button>
          <button type="button" class="btn" (click)="resetDefaults()">استعادة الافتراضي</button>
          @if (savedNotice()) {
            <span class="badge badge-success">تم الحفظ محلياً</span>
          }
        </div>
      </div>
    </form>
  `,
})
export class SettingsComponent {
  private readonly prefsService = inject(PreferencesService);

  apiBaseUrl = this.prefsService.prefs().apiBaseUrl;
  includeMock = this.prefsService.prefs().includeMock;
  includeStale = this.prefsService.prefs().includeStale;
  defaultPageSize = this.prefsService.prefs().defaultPageSize;
  compactTables = this.prefsService.prefs().compactTables;

  readonly savedNotice = signal(false);

  save(): void {
    this.prefsService.update({
      apiBaseUrl: this.apiBaseUrl,
      includeMock: this.includeMock,
      includeStale: this.includeStale,
      defaultPageSize: Number(this.defaultPageSize),
      compactTables: this.compactTables,
    });
    this.savedNotice.set(true);
    setTimeout(() => this.savedNotice.set(false), 2500);
  }

  resetDefaults(): void {
    this.prefsService.reset();
    const p = this.prefsService.prefs();
    this.apiBaseUrl = p.apiBaseUrl;
    this.includeMock = p.includeMock;
    this.includeStale = p.includeStale;
    this.defaultPageSize = p.defaultPageSize;
    this.compactTables = p.compactTables;
    this.savedNotice.set(true);
    setTimeout(() => this.savedNotice.set(false), 2500);
  }
}
