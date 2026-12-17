import { Component, input, output } from '@angular/core';

@Component({
  selector: 'app-state-panel',
  standalone: true,
  template: `
    @if (mode() === 'loading') {
      <div class="card" aria-busy="true">
        <div class="skeleton" style="width: 35%; margin-bottom: 0.75rem;"></div>
        <div class="skeleton" style="width: 100%; margin-bottom: 0.5rem;"></div>
        <div class="skeleton" style="width: 82%;"></div>
      </div>
    } @else if (mode() === 'error') {
      <div class="notice notice-danger" role="alert">
        <div style="flex: 1;">
          <strong>{{ title() || 'تعذر تحميل البيانات' }}</strong>
          @if (message()) {
            <div style="margin-top: 0.25rem; opacity: 0.9;">{{ message() }}</div>
          }
          @if (detail()) {
            <div class="mono" style="margin-top: 0.25rem; font-size: 0.78rem; opacity: 0.85;">
              {{ detail() }}
            </div>
          }
        </div>
        @if (retryable()) {
          <button type="button" class="btn btn-sm" (click)="retry.emit()">إعادة المحاولة</button>
        }
      </div>
    } @else if (mode() === 'empty') {
      <div class="card" style="text-align: center; padding: 2.2rem 1.25rem; color: var(--text-secondary);">
        <div style="font-weight: 600; color: var(--text-primary); margin-bottom: 0.35rem;">
          {{ title() || 'لا توجد بيانات مطابقة' }}
        </div>
        @if (message()) {
          <div style="font-size: 0.86rem;">{{ message() }}</div>
        }
      </div>
    }
  `,
})
export class StatePanelComponent {
  readonly mode = input.required<'loading' | 'error' | 'empty'>();
  readonly title = input<string>('');
  readonly message = input<string>('');
  readonly detail = input<string>('');
  readonly retryable = input<boolean>(true);
  readonly retry = output<void>();
}
