import { Pipe, PipeTransform } from '@angular/core';
import { formatDecimalValue } from './format-decimal.pipe';

const CONN_STATE_LABELS: Record<string, string> = {
  CONNECTED: 'متصل',
  DISCONNECTED: 'غير متصل',
  SESSION_EXPIRED: 'انتهت الجلسة',
  AUTH_ERROR: 'خطأ مصادقة',
  RATE_LIMITED: 'مقيّد مؤقتاً',
};

/**
 * Translates raw backend eligibility, matching, comparison, and Portals messages
 * into clear Arabic explanations while preserving exact backend values and currencies.
 */
export function formatOperationalReason(raw: string | null | undefined): string {
  if (!raw) return '';
  const msg = raw.trim();
  if (!msg) return '';

  // 1. Account eligibility: "Insufficient TON balance (0E-9 < 98.000000000)"
  const insuffMatch = /^Insufficient\s+(TON|STARS|GRAM)\s+balance\s*\(([^<]+)<\s*([^)]+)\)$/i.exec(msg);
  if (insuffMatch) {
    const [, cur, bal, req] = insuffMatch;
    return `رصيد ${cur.toUpperCase()} غير كافٍ. الرصيد الحالي ${formatDecimalValue(bal)} ${cur.toUpperCase()}، والمطلوب ${formatDecimalValue(req)} ${cur.toUpperCase()}.`;
  }

  // 2. Balance unavailable: "TON balance unavailable" / "Balance unavailable"
  const unavailMatch = /^(?:(TON|STARS|GRAM)\s+)?balance unavailable$/i.exec(msg);
  if (unavailMatch) {
    const cur = unavailMatch[1] ? ` ${unavailMatch[1].toUpperCase()}` : '';
    return `رصيد${cur} غير متاح (لم يتم التحقق منه بعد).`;
  }

  if (msg === 'Account is inactive') return 'الحساب معطّل.';
  if (msg === 'Operation in progress') return 'الحساب مشغول بعملية أخرى حالياً.';

  const connStateEq = /^(?:Account\s+'([^']+)':\s*)?connection_state=([A-Z_]+)\.?$/i.exec(msg);
  if (connStateEq) {
    const [, code, st] = connStateEq;
    const label = CONN_STATE_LABELS[st.toUpperCase()] ?? st;
    return code ? `الحساب ${code}: غير متصل (${label}).` : `الحساب غير متصل (${label}).`;
  }

  const curMismatch = /^Currency mismatch\s*\(([^!]+)!=\s*([^)]+)\)$/i.exec(msg);
  if (curMismatch) {
    return `عملة الحساب (${curMismatch[1].trim()}) لا تطابق عملة القاعدة (${curMismatch[2].trim()}).`;
  }

  // 3. Stale / inactive listing
  const staleMatch = /^Listing is not active\/fresh\s*\(status=([^,]+),\s*freshness=([^,]+),\s*source=([^)]+)\)\.?$/i.exec(msg);
  if (staleMatch) {
    const [, st, fresh, src] = staleMatch;
    if (fresh.trim().toUpperCase() === 'STALE') {
      return 'بيانات العرض قديمة (تجاوزت مدة صلاحية التحديث).';
    }
    if (st.trim().toUpperCase() !== 'ACTIVE') {
      return 'العرض لم يعد نشطاً في السوق.';
    }
    if (src.trim().toUpperCase() === 'DISABLED') {
      return 'مصدر هذا العرض معطّل حالياً.';
    }
    return 'بيانات العرض غير متاحة حالياً.';
  }

  // 4. Price / discount / profit / ROI rejections
  const priceLimit = /^Candidate price\s+([^\s]+)\s+exceeds max_buy_price\s+([^\s.]+)\.?$/i.exec(msg);
  if (priceLimit) {
    return `سعر العرض (${formatDecimalValue(priceLimit[1])}) أعلى من أقصى سعر شراء (${formatDecimalValue(priceLimit[2])}).`;
  }

  const discLimit = /^Discount\s+([^\s%]+)%?\s+is below min_discount_pct\s+([^\s%.]+)%?\.?$/i.exec(msg);
  if (discLimit) {
    return `الخصم (${formatDecimalValue(discLimit[1])}%) أقل من الحد الأدنى المطلوب (${formatDecimalValue(discLimit[2])}%).`;
  }

  const profLimit = /^Expected net profit\s+([^\s]+)\s+is below min_expected_profit\s+([^\s.]+)\.?$/i.exec(msg);
  if (profLimit) {
    return `الربح المتوقع (${formatDecimalValue(profLimit[1])}) أقل من الحد الأدنى المطلوب (${formatDecimalValue(profLimit[2])}).`;
  }

  const roiLimit = /^Expected ROI\s+([^\s%]+)%?\s+is below min_roi_pct\s+([^\s%.]+)%?\.?$/i.exec(msg);
  if (roiLimit) {
    return `العائد المتوقع (${formatDecimalValue(roiLimit[1])}%) أقل من الحد الأدنى المطلوب (${formatDecimalValue(roiLimit[2])}%).`;
  }

  // 5. Missing fees / reference price / attributes / kill switch / duplicate
  if (msg.startsWith('No comparable cross-market reference available')) {
    return 'لا يوجد سعر مرجعي مطابق في سوق آخر للمقارنة.';
  }
  if (msg.startsWith('Known fees are unavailable and rule.require_known_fees=True')) {
    return 'رسوم الشراء غير معروفة والقاعدة تشترط معرفتها.';
  }
  if (msg.startsWith('Known fees are unavailable (require_known_fees=False)')) {
    return 'رسوم الشراء غير معروفة؛ لم يتم حساب صافي الربح أو العائد.';
  }
  if (msg.startsWith('Known fees are unavailable;')) {
    return 'رسوم الشراء غير معروفة؛ لا يمكن تأكيد صافي الربح أو العائد.';
  }
  if (msg.startsWith('No Telegram accounts are linked and allowed')) {
    return 'لا توجد حسابات Telegram مرتبطة بهذه القاعدة.';
  }
  if (msg.startsWith('Opportunity already approved')) {
    return 'تم تسجيل هذه الفرصة مسبقاً لهذه القاعدة.';
  }
  if (msg.startsWith('Global Kill Switch is active')) {
    return 'تم إيقاف الفرص الجديدة عبر إيقاف الطوارئ.';
  }
  if (msg.startsWith('Approved for execution:')) {
    return 'الفرصة مطابقة لشروط القاعدة.';
  }

  // 6. Account allocation notes
  const allocOk = /^Allocated Telegram account\s+'([^']+)'\s*\(balance=([^\s]+)\s+([A-Z]+)\)\.?$/i.exec(msg);
  if (allocOk) {
    return `تم اختيار الحساب ${allocOk[1]} (الرصيد المتاح: ${formatDecimalValue(allocOk[2])} ${allocOk[3]}).`;
  }

  const allocBal = /^Account\s+'([^']+)':\s*(TON|STARS|GRAM)\s+balance=([^\s<]+)\s*<\s*required=([^\s.]+)\.?$/i.exec(msg);
  if (allocBal) {
    const [, code, cur, bal, req] = allocBal;
    return `الحساب ${code}: رصيد ${cur} غير كافٍ (${formatDecimalValue(bal)} من أصل ${formatDecimalValue(req)} ${cur}).`;
  }

  const allocUnverified = /^Account\s+'([^']+)':\s*(TON|STARS|GRAM)\s+balance unverified \(NULL\)\.?$/i.exec(msg);
  if (allocUnverified) {
    return `الحساب ${allocUnverified[1]}: رصيد ${allocUnverified[2]} غير متحقق منه بعد.`;
  }

  // 7. Comparison & Portals messages
  if (msg === 'No fresh matching reference listings found in other sources.') {
    return 'لا توجد عروض مرجعية حديثة مطابقة في مصادر أخرى.';
  }
  if (msg.includes('partner api subscription required')) {
    return 'يلزم تفعيل اشتراك Partner API من حسابك في Portals.';
  }

  return msg;
}

@Pipe({
  name: 'formatReason',
  standalone: true,
})
export class FormatReasonPipe implements PipeTransform {
  transform(value: string | null | undefined): string {
    return formatOperationalReason(value);
  }
}
