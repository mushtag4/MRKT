import { Component, computed, input } from '@angular/core';

@Component({
  selector: 'app-status-badge',
  standalone: true,
  template: `<span class="badge" [class]="badgeClass()">{{ label() }}</span>`,
})
export class StatusBadgeComponent {
  readonly value = input.required<string>();

  readonly label = computed(() => this.value());

  readonly badgeClass = computed(() => {
    const v = this.value().toUpperCase();
    if (
      v === 'FRESH' ||
      v === 'LIVE' ||
      v === 'RUNNING' ||
      v === 'CONNECTED' ||
      v === 'SUCCEEDED' ||
      v === 'ENABLED' ||
      v === 'COMPARABLE' ||
      v === 'SUCCESS' ||
      v === 'ACTIVE' ||
      v === 'CONFIGURED' ||
      v === 'AVAILABLE' ||
      v === 'APPROVED_FOR_DRY_RUN'
    ) {
      return 'badge-success';
    }
    if (
      v === 'STALE' ||
      v === 'STARTING' ||
      v === 'STOPPING' ||
      v === 'CONNECTING' ||
      v === 'RECONNECTING' ||
      v === 'RATE_LIMITED' ||
      v === 'MOCK_ONLY' ||
      v === 'NEEDS_APPROVAL' ||
      v === 'PARTIAL' ||
      v === 'PARTIAL_ATTRIBUTES' ||
      v === 'CURRENCY_MISMATCH' ||
      v === 'UNKNOWN_FRESHNESS_POLICY' ||
      v === 'UNAVAILABLE_NO_LISTING_ID' ||
      v === 'INSUFFICIENT_DATA' ||
      v === 'REJECTED_DUPLICATE'
    ) {
      return 'badge-warning';
    }
    if (
      v === 'FAILED' ||
      v === 'ERROR' ||
      v === 'AUTH_ERROR' ||
      v === 'SESSION_EXPIRED' ||
      v === 'DISCONNECTED_ERROR' ||
      v === 'DISABLED' ||
      v === 'FUTURE_TIMESTAMP' ||
      v === 'CANDIDATE_STALE' ||
      v === 'CANDIDATE_UNAVAILABLE' ||
      v.startsWith('REJECTED_')
    ) {
      return 'badge-danger';
    }
    if (v === 'EXACT_IDENTITY' || v === 'UP') {
      return 'badge-info';
    }
    return 'badge-neutral';
  });
}
