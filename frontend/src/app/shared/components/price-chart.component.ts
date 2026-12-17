import { Component, computed, input, signal } from '@angular/core';
import { PricePoint } from '../../core/models/market.models';

interface ChartNode {
  x: number;
  y: number;
  price: number;
  rawPrice: string;
  observedAt: string;
  isMock: boolean;
}

@Component({
  selector: 'app-price-chart',
  standalone: true,
  template: `
    <div style="position: relative;">
      @if (nodes().length === 0) {
        <div style="padding: 1.5rem; text-align: center; color: var(--text-muted);">
          لا توجد نقاط سعرية كافية للرسم البياني.
        </div>
      } @else {
        <svg
          [attr.viewBox]="'0 0 ' + width + ' ' + height"
          style="width: 100%; height: 220px; display: block; overflow: visible;"
          role="img"
          [attr.aria-label]="'مخطط تغير السعر بعملة ' + currency()"
        >
          <defs>
            <linearGradient id="mrktAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.32" />
              <stop offset="100%" stop-color="#38bdf8" stop-opacity="0.01" />
            </linearGradient>
          </defs>

          <!-- Horizontal Grid Lines -->
          @for (tick of yTicks(); track tick.y) {
            <line
              [attr.x1]="padLeft"
              [attr.x2]="width - padRight"
              [attr.y1]="tick.y"
              [attr.y2]="tick.y"
              stroke="rgba(148,163,184,0.14)"
              stroke-dasharray="4 4"
            />
            <text
              [attr.x]="padLeft - 8"
              [attr.y]="tick.y + 4"
              fill="#94a3b8"
              font-size="11"
              font-family="JetBrains Mono, monospace"
              text-anchor="end"
            >
              {{ tick.label }}
            </text>
          }

          @if (areaPath()) {
            <path [attr.d]="areaPath()" fill="url(#mrktAreaGrad)" />
          }

          @if (linePath()) {
            <path
              [attr.d]="linePath()"
              fill="none"
              stroke="#38bdf8"
              stroke-width="2.4"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          }

          @for (node of nodes(); track $index) {
            <circle
              [attr.cx]="node.x"
              [attr.cy]="node.y"
              [attr.r]="activeIndex() === $index ? 6 : 4"
              [attr.fill]="node.isMock ? '#f59e0b' : '#38bdf8'"
              stroke="#090c12"
              stroke-width="2"
              style="cursor: pointer;"
              (mouseenter)="activeIndex.set($index)"
              (mouseleave)="activeIndex.set(null)"
            />
          }
        </svg>

        @if (activeNode(); as n) {
          <div
            class="card"
            style="margin-top: 0.5rem; padding: 0.55rem 0.85rem; display: flex; flex-wrap: wrap; gap: 1rem; align-items: center; font-size: 0.82rem;"
          >
            <span class="mono" style="font-weight: 700; color: var(--accent-primary);">
              {{ n.rawPrice }} {{ currency() }}
            </span>
            <span class="mono" style="color: var(--text-secondary);">{{ n.observedAt }}</span>
            @if (n.isMock) {
              <span class="badge badge-warning">MOCK</span>
            }
          </div>
        }
      }
    </div>
  `,
})
export class PriceChartComponent {
  readonly points = input.required<PricePoint[]>();
  readonly currency = input.required<string>();
  readonly activeIndex = signal<number | null>(null);

  readonly width = 680;
  readonly height = 220;
  readonly padLeft = 56;
  readonly padRight = 18;
  readonly padTop = 16;
  readonly padBottom = 22;

  readonly nodes = computed<ChartNode[]>(() => {
    const pts = this.points();
    if (!pts.length) return [];

    const nums = pts.map((p) => Number(p.price));
    const minVal = Math.min(...nums);
    const maxVal = Math.max(...nums);
    const span = maxVal - minVal || 1;

    const plotW = this.width - this.padLeft - this.padRight;
    const plotH = this.height - this.padTop - this.padBottom;

    return pts.map((p, idx) => {
      const val = Number(p.price);
      const x =
        pts.length === 1
          ? this.padLeft + plotW / 2
          : this.padLeft + (idx / (pts.length - 1)) * plotW;
      const y =
        maxVal === minVal
          ? this.padTop + plotH / 2
          : this.padTop + ((maxVal - val) / span) * plotH;
      return {
        x,
        y,
        price: val,
        rawPrice: p.price,
        observedAt: p.observed_at,
        isMock: p.is_test_mock,
      };
    });
  });

  readonly yTicks = computed(() => {
    const pts = this.points();
    if (!pts.length) return [];
    const nums = pts.map((p) => Number(p.price));
    const minVal = Math.min(...nums);
    const maxVal = Math.max(...nums);
    const midVal = (minVal + maxVal) / 2;
    const plotH = this.height - this.padTop - this.padBottom;

    if (maxVal === minVal) {
      return [{ y: this.padTop + plotH / 2, label: minVal.toFixed(2) }];
    }
    return [
      { y: this.padTop, label: maxVal.toFixed(2) },
      { y: this.padTop + plotH / 2, label: midVal.toFixed(2) },
      { y: this.padTop + plotH, label: minVal.toFixed(2) },
    ];
  });

  readonly linePath = computed(() => {
    const n = this.nodes();
    if (n.length < 2) return '';
    return n.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(' ');
  });

  readonly areaPath = computed(() => {
    const n = this.nodes();
    if (n.length < 2) return '';
    const baseY = this.height - this.padBottom;
    const line = this.linePath();
    return `${line} L ${n[n.length - 1].x.toFixed(1)} ${baseY} L ${n[0].x.toFixed(1)} ${baseY} Z`;
  });

  readonly activeNode = computed(() => {
    const idx = this.activeIndex();
    const list = this.nodes();
    if (idx === null || idx < 0 || idx >= list.length) return null;
    return list[idx];
  });
}
