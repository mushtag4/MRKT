import { Pipe, PipeTransform } from '@angular/core';

/**
 * Formats backend Decimal strings (including scientific notation like "0E-9" or
 * 9-decimal strings like "8999.000000000") into clean human-readable numbers
 * without floating-point rounding or precision loss.
 */
export function formatDecimalValue(
  value: string | number | null | undefined,
  fallback = 'غير متوفر',
): string {
  if (value === null || value === undefined) return fallback;
  const raw = String(value).trim();
  if (!raw) return fallback;

  const match = /^([+-])?(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(raw);
  if (!match) return raw;

  const sign = match[1] === '-' ? '-' : '';
  const intPart = match[2];
  const fracPart = match[3] ?? '';
  const exp = match[4] ? parseInt(match[4], 10) : 0;

  const rawDigits = intPart + fracPart;
  if (!/[1-9]/.test(rawDigits)) return '0';

  const decimalPos = intPart.length + exp;
  let resultInt = '';
  let resultFrac = '';

  if (decimalPos <= 0) {
    resultInt = '0';
    resultFrac = '0'.repeat(-decimalPos) + rawDigits;
  } else if (decimalPos >= rawDigits.length) {
    resultInt = rawDigits + '0'.repeat(decimalPos - rawDigits.length);
    resultFrac = '';
  } else {
    resultInt = rawDigits.slice(0, decimalPos);
    resultFrac = rawDigits.slice(decimalPos);
  }

  resultInt = resultInt.replace(/^0+/, '') || '0';
  resultFrac = resultFrac.replace(/0+$/, '');
  const formattedInt = resultInt.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return resultFrac ? `${sign}${formattedInt}.${resultFrac}` : `${sign}${formattedInt}`;
}

@Pipe({
  name: 'formatDecimal',
  standalone: true,
})
export class FormatDecimalPipe implements PipeTransform {
  transform(value: string | number | null | undefined, fallback = 'غير متوفر'): string {
    return formatDecimalValue(value, fallback);
  }
}
