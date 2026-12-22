import { DatePipe } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { forkJoin } from 'rxjs';
import { GiftOwnershipItem, PurchaseRecordItem } from '../../core/models/market.models';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';
import { FormatDecimalPipe } from '../../shared/pipes/format-decimal.pipe';

@Component({
  selector: 'app-purchases',
  standalone: true,
  imports: [DatePipe, StatePanelComponent, StatusBadgeComponent, FormatDecimalPipe],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">المشتريات والملكية (Purchases &amp; Ownership)</h1>
        <p class="page-subtitle">سجل عمليات الشراء الفعلية، الحساب المنفذ، والهدايا المملوكة وتكلفة اقتنائها (البيع يدوي في V1)</p>
      </div>
      <button type="button" class="btn btn-primary" (click)="load()" [disabled]="loading()">
        تحديث السجل
      </button>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" />
    } @else if (error()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل سجل المشتريات والملكية"
        [message]="error()!.message"
        [detail]="error()!.detail || ''"
        (retry)="load()"
      />
    } @else {
      <section class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <h2 class="card-title">الهدايا المملوكة ({{ ownerships().length }})</h2>
        </div>
        @if (ownerships().length === 0) {
          <app-state-panel mode="empty" title="لا توجد هدايا مملوكة مسجلة" message="تظهر الهدايا هنا بعد تأكيد الشراء على الحساب المنفذ." />
        } @else {
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>الهدية</th>
                  <th>الحساب المالك</th>
                  <th>تكلفة الاقتناء</th>
                  <th>الحالة (بيع يدوي)</th>
                  <th>سعر البيع اليدوي</th>
                  <th>تاريخ الاقتناء</th>
                </tr>
              </thead>
              <tbody>
                @for (o of ownerships(); track o.id) {
                  <tr>
                    <td class="mono">{{ o.id }}</td>
                    <td>
                      <div style="font-weight: 600;">{{ o.collection }} {{ o.gift_number ? '#' + o.gift_number : '' }}</div>
                      <div class="mono" style="font-size: 0.78rem; color: var(--text-secondary);">
                        {{ o.model || '-' }} / {{ o.backdrop || '-' }} / {{ o.symbol || '-' }}
                      </div>
                    </td>
                    <td class="mono">{{ o.account_code }}</td>
                    <td class="mono">{{ o.acquisition_cost | formatDecimal }} {{ o.currency }}</td>
                    <td><app-status-badge [value]="o.status" /></td>
                    <td class="mono">
                      {{ o.manual_sale_price ? ((o.manual_sale_price | formatDecimal) + ' ' + (o.manual_sale_currency || o.currency)) : '—' }}
                    </td>
                    <td class="mono" style="font-size: 0.78rem;">{{ o.acquired_at | date: 'yyyy-MM-dd HH:mm' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <section class="card">
        <div class="card-header">
          <h2 class="card-title">سجل عمليات الشراء ({{ purchases().length }})</h2>
        </div>
        @if (purchases().length === 0) {
          <app-state-panel mode="empty" title="لا توجد عمليات شراء مسجلة" message="تُحفظ هنا محاولات الشراء ونتائج التسوية." />
        } @else {
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>القاعدة</th>
                  <th>الحساب المنفذ</th>
                  <th>السوق / العرض</th>
                  <th>التكلفة الإجمالية</th>
                  <th>الحالة</th>
                  <th>التوقيت</th>
                </tr>
              </thead>
              <tbody>
                @for (p of purchases(); track p.id) {
                  <tr>
                    <td class="mono">{{ p.id }}</td>
                    <td>{{ p.rule_name }}</td>
                    <td class="mono">{{ p.account_code }}</td>
                    <td class="mono">{{ p.source_code }} / {{ p.external_listing_id }}</td>
                    <td class="mono">{{ p.total_cost | formatDecimal }} {{ p.currency }}</td>
                    <td><app-status-badge [value]="p.status" /></td>
                    <td class="mono" style="font-size: 0.78rem;">{{ p.executed_at | date: 'yyyy-MM-dd HH:mm' }}</td>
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
export class PurchasesComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  readonly loading = signal(true);
  readonly error = signal<ApiErrorInfo | null>(null);
  readonly purchases = signal<PurchaseRecordItem[]>([]);
  readonly ownerships = signal<GiftOwnershipItem[]>([]);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.error.set(null);
    forkJoin({
      purchases: this.api.getPurchases(),
      ownerships: this.api.getOwnerships(),
    }).subscribe({
      next: (res) => {
        this.purchases.set(res.purchases);
        this.ownerships.set(res.ownerships);
        this.loading.set(false);
      },
      error: (err: ApiErrorInfo) => {
        this.error.set(err);
        this.loading.set(false);
      },
    });
  }
}
