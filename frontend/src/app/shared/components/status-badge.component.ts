import { Component, computed, input } from '@angular/core';

const STATUS_LABELS: Record<string, string> = {
  // Opportunity decisions
  APPROVED_FOR_DRY_RUN: 'مطابقة لشروط القاعدة',
  REJECTED_PRICE_LIMIT: 'السعر أعلى من الحد',
  REJECTED_DISCOUNT: 'الخصم أقل من المطلوب',
  REJECTED_PROFIT: 'الربح أقل من المطلوب',
  REJECTED_ROI: 'العائد أقل من المطلوب',
  REJECTED_NO_ELIGIBLE_ACCOUNT: 'لا يوجد حساب مؤهل',
  REJECTED_INSUFFICIENT_BALANCE: 'الرصيد غير كافٍ',
  REJECTED_ACCOUNT_CONFLICT: 'تعارض عملية على الحساب',
  REJECTED_ACCOUNT_DISCONNECTED: 'الحساب غير متصل',
  REJECTED_CURRENCY: 'عدم تطابق العملة',
  REJECTED_STALE_DATA: 'بيانات السعر قديمة',
  REJECTED_DUPLICATE: 'فرصة مكررة',
  REJECTED_KILL_SWITCH: 'موقوفة بالإيقاف الطارئ',
  INSUFFICIENT_DATA: 'بيانات غير كافية',

  // Freshness & listing states
  FRESH: 'حديث',
  LIVE: 'مباشر',
  STALE: 'قديم',
  UNKNOWN_FRESHNESS_POLICY: 'سياسة التحديث غير مضبوطة',
  FUTURE_TIMESTAMP: 'توقيت غير صالح',
  ACTIVE: 'نشط',
  SOLD: 'مباع',
  EXPIRED: 'منتهي',
  UNAVAILABLE: 'غير متاح',

  // Monitor & account states
  RUNNING: 'يعمل',
  STOPPED: 'متوقف',
  STARTING: 'جاري التشغيل',
  STOPPING: 'جاري الإيقاف',
  CONNECTED: 'متصل',
  DISCONNECTED: 'غير متصل',
  CONNECTING: 'جاري الاتصال',
  RECONNECTING: 'إعادة الاتصال',
  SESSION_EXPIRED: 'انتهت الجلسة',
  AUTH_ERROR: 'خطأ مصادقة',
  RATE_LIMITED: 'تجاوز حد الطلبات',

  // Ingestion & source states
  SUCCEEDED: 'اكتملت بنجاح',
  SUCCESS: 'نجاح',
  FAILED: 'فشلت',
  PARTIAL: 'مكتملة جزئياً',
  ENABLED: 'مفعّل',
  DISABLED: 'معطّل',
  CONFIGURED: 'مهيأ',
  MOCK_ONLY: 'اختباري فقط',
  NEEDS_APPROVAL: 'بانتظار الاعتماد',

  // Comparison, floors & history
  COMPARABLE: 'قابل للمقارنة',
  CURRENCY_MISMATCH: 'اختلاف العملة',
  NO_REFERENCE_DATA: 'لا يوجد سعر مرجعي',
  CANDIDATE_STALE: 'العرض قديم',
  PARTIAL_ATTRIBUTES: 'بعض السمات غير متوفرة',
  CANDIDATE_UNAVAILABLE: 'العرض غير متاح',
  COLLECTION: 'حسب المجموعة',
  MODEL: 'حسب النموذج',
  BACKDROP: 'حسب الخلفية',
  EXACT_IDENTITY: 'مطابقة تامة للسمات',
  UP: 'صاعد',
  DOWN: 'هابط',
  FLAT: 'مستقر',
  AVAILABLE: 'متاح',
  UNAVAILABLE_NO_LISTING_ID: 'غير متاح',

  // Purchases & ownership
  OWNED: 'مملوكة',
  LISTED_MANUAL: 'معروضة يدوياً',
  SOLD_MANUAL: 'مباعة يدوياً',
  TRANSFERRED: 'محوّلة',
  PENDING: 'قيد الانتظار',
  CONFIRMED: 'مؤكد',
  RECONCILIATION_REQUIRED: 'يتطلب مراجعة',
};

@Component({
  selector: 'app-status-badge',
  standalone: true,
  template: `<span class="badge" [class]="badgeClass()" [attr.title]="value()">{{ label() }}</span>`,
})
export class StatusBadgeComponent {
  readonly value = input.required<string>();

  readonly label = computed(() => STATUS_LABELS[this.value().toUpperCase()] ?? this.value());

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
