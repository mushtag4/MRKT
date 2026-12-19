import { DatePipe } from '@angular/common';
import { Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { EMPTY, catchError, exhaustMap, forkJoin, of, timer } from 'rxjs';
import {
  TelegramLiveListingItem,
  TelegramListingDetail,
  TelegramMonitorStatus,
  TelegramPollCycleItem,
} from '../../core/models/telegram-monitoring.models';
import { AuthService } from '../../core/services/auth.service';
import { ApiErrorInfo, MrktApiService } from '../../core/services/mrkt-api.service';
import { PreferencesService } from '../../core/services/preferences.service';
import { StatePanelComponent } from '../../shared/components/state-panel.component';
import { StatusBadgeComponent } from '../../shared/components/status-badge.component';

@Component({
  selector: 'app-telegram-monitoring',
  standalone: true,
  imports: [DatePipe, FormsModule, StatePanelComponent, StatusBadgeComponent],
  template: `
    <div class="page-header">
      <div>
        <h1 class="page-title">مراقبة سوق Telegram</h1>
        <p class="page-subtitle">
          مراقبة حية للقراءة فقط عبر MTProto (<span class="mono">payments.getResaleStarGifts</span>) — دون أي شراء أو تحويل
        </p>
      </div>
      <div style="display: flex; gap: 0.5rem; flex-wrap: wrap; align-items: center;">
        <label style="display: inline-flex; align-items: center; gap: 0.4rem; color: var(--text-secondary); font-size: 0.85rem; cursor: pointer;">
          <input
            type="checkbox"
            [ngModel]="autoRefresh()"
            (ngModelChange)="toggleAutoRefresh($event)"
            name="autoRefresh"
          />
          <span>تحديث تلقائي (4ث)</span>
        </label>
        <button type="button" class="btn" (click)="refreshAll(false)" [disabled]="loading() || refreshing()">
          {{ refreshing() ? 'جاري التحديث...' : 'تحديث الآن' }}
        </button>
      </div>
    </div>

    @if (loading()) {
      <app-state-panel mode="loading" title="جاري تحميل حالة مراقبة Telegram..." />
    } @else if (loadError()) {
      <app-state-panel
        mode="error"
        title="تعذر تحميل بيانات مراقبة Telegram"
        [message]="loadError()!.message"
        [detail]="loadError()!.detail || ''"
        (retry)="refreshAll(true)"
      />
    } @else if (status(); as st) {
      @if (actionFeedback(); as fb) {
        <div
          class="card"
          style="margin-bottom: 1rem;"
          [style.border-color]="fb.kind === 'error' ? 'var(--status-danger)' : 'var(--status-success)'"
        >
          <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.75rem;">
            <span [style.color]="fb.kind === 'error' ? 'var(--status-danger)' : 'var(--status-success)'" style="font-weight: 600;">
              {{ fb.message }}
            </span>
            <button type="button" class="btn btn-sm" (click)="actionFeedback.set(null)">إغلاق</button>
          </div>
        </div>
      }

      @if (connectionAlert(); as alert) {
        <div
          class="card"
          style="margin-bottom: 1rem;"
          [style.border-color]="alert.level === 'danger' ? 'var(--status-danger)' : 'var(--status-warning)'"
        >
          <div style="display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; flex-wrap: wrap;">
            <div>
              <strong [style.color]="alert.level === 'danger' ? 'var(--status-danger)' : 'var(--status-warning)'">
                {{ alert.title }}
              </strong>
              <p style="margin: 0.25rem 0 0; color: var(--text-secondary); font-size: 0.88rem;">
                {{ alert.message }}
              </p>
            </div>
            <app-status-badge [value]="st.connection_state" />
          </div>
        </div>
      }

      <!-- Monitoring Controls -->
      <section class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <h2 class="card-title">التحكم في عامل المراقبة (Worker Controls)</h2>
          <div style="display: flex; gap: 0.45rem; align-items: center;">
            <span class="badge badge-neutral">قراءة فقط READ-ONLY</span>
            <app-status-badge [value]="st.worker_status" />
            <app-status-badge [value]="st.connection_state" />
          </div>
        </div>

        <div class="filters-bar" style="margin-bottom: 1rem;">
          <div class="field">
            <label>المجموعة المستهدفة (Collection)</label>
            <input
              class="input"
              list="tgCollectionsList"
              [(ngModel)]="startCollection"
              name="startCollection"
              [disabled]="st.worker_running || actionLoading() !== null || !canControl()"
              placeholder="Plush Pepe"
            />
            <datalist id="tgCollectionsList">
              @for (col of collections(); track col) {
                <option [value]="col"></option>
              }
            </datalist>
          </div>
          <div class="field">
            <label>فترة Polling (ثوانٍ، ≥ 5)</label>
            <input
              class="input mono"
              type="number"
              min="5"
              max="3600"
              [(ngModel)]="startInterval"
              name="startInterval"
              [disabled]="st.worker_running || actionLoading() !== null || !canControl()"
            />
          </div>
          <div class="field">
            <label>عدد العناصر/صفحة (1–100)</label>
            <input
              class="input mono"
              type="number"
              min="1"
              max="100"
              [(ngModel)]="startPageLimit"
              name="startPageLimit"
              [disabled]="st.worker_running || actionLoading() !== null || !canControl()"
            />
          </div>
          <div class="field">
            <label>الحد الأقصى للصفحات/جولة</label>
            <input
              class="input mono"
              type="number"
              min="1"
              max="50"
              [(ngModel)]="startMaxPages"
              name="startMaxPages"
              [disabled]="st.worker_running || actionLoading() !== null || !canControl()"
            />
          </div>
        </div>

        @if (canControl()) {
          <div style="display: flex; gap: 0.65rem; flex-wrap: wrap; align-items: center;">
            <button
              type="button"
              class="btn btn-primary"
              data-testid="tg-start-btn"
              (click)="onStartMonitoring()"
              [disabled]="st.worker_running || actionLoading() !== null"
            >
              {{ actionLoading() === 'start' ? 'جاري التشغيل والاتصال...' : 'بدء المراقبة' }}
            </button>

            @if (!confirmingStop()) {
              <button
                type="button"
                class="btn btn-danger"
                data-testid="tg-stop-btn"
                (click)="confirmingStop.set(true)"
                [disabled]="!st.worker_running || actionLoading() !== null"
              >
                {{ actionLoading() === 'stop' ? 'جاري الإيقاف...' : 'إيقاف المراقبة' }}
              </button>
            } @else {
              <div style="display: inline-flex; gap: 0.4rem; align-items: center;">
                <span style="font-size: 0.85rem; color: var(--status-warning);">تأكيد إيقاف المراقبة؟</span>
                <button
                  type="button"
                  class="btn btn-danger btn-sm"
                  data-testid="tg-confirm-stop-btn"
                  (click)="onStopMonitoring()"
                  [disabled]="actionLoading() !== null"
                >
                  نعم، أوقف العامل
                </button>
                <button
                  type="button"
                  class="btn btn-sm"
                  (click)="confirmingStop.set(false)"
                  [disabled]="actionLoading() !== null"
                >
                  إلغاء
                </button>
              </div>
            }

            <button
              type="button"
              class="btn"
              data-testid="tg-reconnect-btn"
              (click)="onReconnect()"
              [disabled]="actionLoading() !== null"
            >
              {{ actionLoading() === 'reconnect' ? 'جاري إعادة الاتصال...' : 'إعادة الاتصال' }}
            </button>
          </div>
        } @else {
          <p style="margin: 0; color: var(--text-muted); font-size: 0.85rem;">
            صلاحياتك الحالية للقراءة فقط؛ أوامر التشغيل والإيقاف متاحة لدور ADMIN أو OPERATOR.
          </p>
        }
      </section>

      <!-- Monitoring Overview KPIs -->
      <section class="kpi-grid" style="margin-bottom: 1.25rem;">
        <div class="kpi-card">
          <span class="kpi-label">حالة المراقبة والاتصال</span>
          <div style="display: flex; gap: 0.4rem; flex-wrap: wrap;">
            <app-status-badge [value]="st.worker_status" />
            <app-status-badge [value]="st.connection_state" />
          </div>
          <span class="kpi-meta">
            الحساب: <strong class="mono">{{ st.account_label || 'غير متصل' }}</strong>
          </span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">آخر اتصال ناجح / آخر جولة</span>
          <span class="kpi-value mono" style="font-size: 1rem;">
            {{ st.last_connected_at ? (st.last_connected_at | date: 'MM-dd HH:mm:ss') : '—' }}
          </span>
          <span class="kpi-meta">
            آخر Polling: {{ st.last_poll_finished_at ? (st.last_poll_finished_at | date: 'HH:mm:ss') : 'لم تبدأ' }}
          </span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">المدة وزمن الاستجابة</span>
          <span class="kpi-value mono" style="font-size: 1.15rem;">
            {{ st.last_poll_duration_ms !== null ? st.last_poll_duration_ms + ' ms' : '—' }}
          </span>
          <span class="kpi-meta">
            متوسط استجابة Telegram: <strong class="mono">{{ st.last_response_latency_ms !== null ? st.last_response_latency_ms + ' ms' : '—' }}</strong>
          </span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">الصفحات والعروض (آخر جولة)</span>
          <span class="kpi-value mono" style="font-size: 1.15rem;">
            {{ st.last_pages_processed }} صفحات / {{ st.latest_cycle_received }} عرض
          </span>
          <span class="kpi-meta">
            جديدة: <strong class="mono">{{ st.latest_cycle_created }}</strong> | محدثة: <strong class="mono">{{ st.latest_cycle_updated }}</strong> | مكررة ممنوعة: <strong class="mono">{{ st.latest_cycle_duplicates_skipped }}</strong>
          </span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">إجمالي العروض الحية والحداثة</span>
          <span class="kpi-value mono" style="font-size: 1.15rem;">
            {{ st.total_live_listings }}
          </span>
          <span class="kpi-meta">
            LIVE: <strong style="color: var(--status-success);" class="mono">{{ st.fresh_live_listings }}</strong> |
            STALE: <strong style="color: var(--status-warning);" class="mono">{{ st.stale_live_listings }}</strong> |
            TTL: <strong class="mono">{{ st.freshness_ttl_seconds !== null ? st.freshness_ttl_seconds + 's' : 'غير مضبوط' }}</strong>
          </span>
        </div>

        <div class="kpi-card">
          <span class="kpi-label">الجولات والأخطاء والرصد</span>
          <span class="kpi-value mono" style="font-size: 1.15rem;">
            {{ st.total_polls_completed }} جولات / {{ st.total_errors }} أخطاء
          </span>
          <span class="kpi-meta">
            آخر رصد عرض: <strong class="mono">{{ st.last_listing_observed_at ? (st.last_listing_observed_at | date: 'MM-dd HH:mm:ss') : '—' }}</strong>
          </span>
        </div>
      </section>

      <!-- Real Listings Table -->
      <section class="card" style="margin-bottom: 1.25rem;">
        <div class="card-header">
          <div>
            <h2 class="card-title">العروض الحقيقية من Telegram (<span class="mono">telegram_native</span>)</h2>
            <p style="margin: 0.2rem 0 0; color: var(--text-muted); font-size: 0.82rem;">
              بيانات حية غير Mock فقط — المصادر الوهمية معزولة بالكامل
            </p>
          </div>
          <div style="display: flex; gap: 0.45rem;">
            <span class="badge badge-success">LIVE: {{ listingsFreshCount() }}</span>
            <span class="badge badge-warning">STALE: {{ listingsStaleCount() }}</span>
          </div>
        </div>

        <form class="filters-bar" (ngSubmit)="applyListingFilters()">
          <div class="field">
            <label>بحث عام</label>
            <input
              class="input"
              [(ngModel)]="searchText"
              name="searchText"
              placeholder="اسم المجموعة، السمات، المعرّف، أو الرقم"
            />
          </div>
          <div class="field">
            <label>Collection</label>
            <input class="input" [(ngModel)]="filterCollection" name="filterCollection" placeholder="الكل" />
          </div>
          <div class="field">
            <label>العملة</label>
            <select class="select" [(ngModel)]="filterCurrency" name="filterCurrency">
              <option value="">الكل</option>
              <option value="TON">TON</option>
              <option value="STARS">STARS</option>
            </select>
          </div>
          <div class="field">
            <label>حالة الحداثة</label>
            <select class="select" [(ngModel)]="filterFreshness" name="filterFreshness">
              <option value="ALL">الكل (LIVE + STALE)</option>
              <option value="LIVE">LIVE فقط</option>
              <option value="STALE">STALE فقط</option>
            </select>
          </div>
          <div class="field">
            <label>الفرز حسب</label>
            <select class="select" [(ngModel)]="sortBy" name="sortBy">
              <option value="observed_at">وقت الرصد</option>
              <option value="price">السعر</option>
              <option value="gift_number">رقم الهدية</option>
            </select>
          </div>
          <div class="field">
            <label>الاتجاه</label>
            <select class="select" [(ngModel)]="sortOrder" name="sortOrder">
              <option value="desc">تنازلي</option>
              <option value="asc">تصاعدي</option>
            </select>
          </div>
          <button type="submit" class="btn btn-primary">تطبيق</button>
        </form>

        @if (listingsError()) {
          <app-state-panel
            mode="error"
            title="تعذر تحميل العروض الحية"
            [message]="listingsError()!.message"
            [detail]="listingsError()!.detail || ''"
            (retry)="loadListings()"
          />
        } @else if (listings().length === 0) {
          <app-state-panel
            mode="empty"
            title="لا توجد عروض مطابقة"
            message="ابدأ المراقبة لجلب عروض Telegram الحقيقية أو عدّل فلاتر البحث."
          />
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>Collection</th>
                  <th>Model</th>
                  <th>Backdrop</th>
                  <th>Symbol</th>
                  <th>رقم الهدية</th>
                  <th>Listing ID</th>
                  <th>السعر</th>
                  <th>العملة</th>
                  <th>المصدر</th>
                  <th>وقت الرصد</th>
                  <th>الحالة</th>
                  <th>تفاصيل</th>
                </tr>
              </thead>
              <tbody>
                @for (item of listings(); track item.id) {
                  <tr>
                    <td style="font-weight: 600;">{{ item.collection }}</td>
                    <td>{{ item.model || '—' }}</td>
                    <td>{{ item.backdrop || '—' }}</td>
                    <td>{{ item.symbol || '—' }}</td>
                    <td class="mono">{{ item.gift_number !== null ? '#' + item.gift_number : '—' }}</td>
                    <td class="mono" style="font-size: 0.8rem;">{{ item.external_listing_id }}</td>
                    <td class="mono" style="font-weight: 700; color: var(--accent-primary);">{{ item.price }}</td>
                    <td class="mono">{{ item.currency }}</td>
                    <td class="mono">{{ item.source_code }}</td>
                    <td class="mono" style="font-size: 0.78rem;">
                      {{ item.observed_at | date: 'yyyy-MM-dd HH:mm:ss' }}
                    </td>
                    <td>
                      <div style="display: flex; gap: 0.3rem; align-items: center; flex-wrap: wrap;">
                        <app-status-badge [value]="item.origin_status" />
                        <span class="mono" style="font-size: 0.75rem; color: var(--text-muted);">{{ item.age_seconds }}s</span>
                      </div>
                    </td>
                    <td>
                      <button type="button" class="btn btn-sm" (click)="openListingDetail(item.id)">
                        التفاصيل
                      </button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>

          <div class="pagination">
            <span>
              الإجمالي: <strong class="mono">{{ listingsTotal() }}</strong> — صفحة
              <strong class="mono">{{ listingsPage() }}</strong> من
              <strong class="mono">{{ listingsTotalPages() }}</strong>
            </span>
            <div style="display: flex; gap: 0.5rem;">
              <button type="button" class="btn btn-sm" [disabled]="listingsPage() <= 1" (click)="goListingsPage(listingsPage() - 1)">
                السابق
              </button>
              <button type="button" class="btn btn-sm" [disabled]="listingsPage() >= listingsTotalPages()" (click)="goListingsPage(listingsPage() + 1)">
                التالي
              </button>
            </div>
          </div>
        }
      </section>

      <!-- Selected Listing Details & Price History -->
      @if (selectedDetail() || detailLoading() || detailError()) {
        <section class="card" style="margin-bottom: 1.25rem; border-color: var(--accent-primary);">
          <div class="card-header">
            <h2 class="card-title">تفاصيل الهدية وسجل الأسعار</h2>
            <button type="button" class="btn btn-sm" (click)="closeDetail()">إغلاق</button>
          </div>
          @if (detailLoading()) {
            <app-state-panel mode="loading" title="جاري تحميل التفاصيل..." />
          } @else if (detailError()) {
            <app-state-panel mode="error" title="تعذر تحميل التفاصيل" [message]="detailError()!.message" />
          } @else if (selectedDetail(); as det) {
            <div class="grid-2" style="margin-bottom: 1rem;">
              <div>
                <p><strong>Listing ID:</strong> <span class="mono">{{ det.listing.external_listing_id }}</span></p>
                <p><strong>Collection:</strong> {{ det.listing.collection }} ({{ det.listing.gift_number !== null ? '#' + det.listing.gift_number : '—' }})</p>
                <p><strong>السمات:</strong> {{ det.listing.model || '—' }} / {{ det.listing.backdrop || '—' }} / {{ det.listing.symbol || '—' }}</p>
              </div>
              <div>
                <p><strong>السعر الحالي:</strong> <span class="mono">{{ det.listing.price }} {{ det.listing.currency }}</span></p>
                <p><strong>عدد الملاحظات / التغيرات:</strong> <span class="mono">{{ det.observation_count }} / {{ det.change_count ?? 0 }}</span></p>
                <p><strong>الاتجاه:</strong> <app-status-badge [value]="det.trend" /> (أدنى: <span class="mono">{{ det.min_price || '—' }}</span> — أعلى: <span class="mono">{{ det.max_price || '—' }}</span>)</p>
              </div>
            </div>
            @if (det.points.length > 0) {
              <div class="table-wrap">
                <table class="data-table compact">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>السعر</th>
                      <th>العملة</th>
                      <th>النوع</th>
                      <th>وقت الرصد</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (pt of det.points; track pt.observation_id) {
                      <tr>
                        <td class="mono">{{ pt.observation_id }}</td>
                        <td class="mono">{{ pt.price }}</td>
                        <td class="mono">{{ pt.currency }}</td>
                        <td class="mono">{{ pt.source_type }}</td>
                        <td class="mono">{{ pt.observed_at | date: 'yyyy-MM-dd HH:mm:ss' }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
          }
        </section>
      }

      <!-- Activity Log -->
      <section class="card">
        <div class="card-header">
          <h2 class="card-title">سجل نشاط المراقبة (Polling Activity Log)</h2>
          <div style="display: flex; gap: 0.5rem; align-items: center;">
            <select class="select" style="width: auto;" [(ngModel)]="activityFilterStatus" name="activityFilterStatus" (ngModelChange)="applyActivityFilter()">
              <option value="">كل الحالات</option>
              <option value="SUCCEEDED">SUCCEEDED</option>
              <option value="PARTIAL">PARTIAL</option>
              <option value="RATE_LIMITED">RATE_LIMITED</option>
              <option value="FAILED">FAILED</option>
              <option value="RUNNING">RUNNING</option>
              <option value="STOPPED">STOPPED</option>
            </select>
          </div>
        </div>

        @if (activity().length === 0) {
          <app-state-panel
            mode="empty"
            title="لا توجد دورات مراقبة مسجلة بعد"
            message="عند بدء المراقبة ستظهر هنا كل جولة وصفحاتها وأزمنة الاستجابة والأخطاء."
          />
        } @else {
          <div class="table-wrap">
            <table class="data-table" [class.compact]="prefs().compactTables">
              <thead>
                <tr>
                  <th>#</th>
                  <th>المجموعة</th>
                  <th>بداية الجولة</th>
                  <th>نهاية الجولة</th>
                  <th>الصفحات</th>
                  <th>النتائج</th>
                  <th>جديدة</th>
                  <th>محدثة</th>
                  <th>مكررة</th>
                  <th>المدة</th>
                  <th>الحالة</th>
                  <th>الأخطاء</th>
                  <th>تفاصيل</th>
                </tr>
              </thead>
              <tbody>
                @for (cyc of activity(); track cyc.id) {
                  <tr>
                    <td class="mono">{{ cyc.id }}</td>
                    <td>{{ cyc.collection_target }}</td>
                    <td class="mono" style="font-size: 0.78rem;">{{ cyc.started_at | date: 'MM-dd HH:mm:ss' }}</td>
                    <td class="mono" style="font-size: 0.78rem;">{{ cyc.finished_at ? (cyc.finished_at | date: 'MM-dd HH:mm:ss') : '—' }}</td>
                    <td class="mono">
                      {{ cyc.pages_processed }}
                      @if (cyc.exhausted) {
                        <span class="badge badge-neutral" style="margin-right: 0.25rem;">مكتمل</span>
                      } @else if (cyc.truncated_by_safety_cap) {
                        <span class="badge badge-warning" style="margin-right: 0.25rem;">حد أمان</span>
                      }
                    </td>
                    <td class="mono">{{ cyc.records_received }}</td>
                    <td class="mono" style="color: var(--status-success);">{{ cyc.records_created }}</td>
                    <td class="mono">{{ cyc.records_updated }}</td>
                    <td class="mono">{{ cyc.duplicates_skipped }}</td>
                    <td class="mono">{{ cyc.duration_ms !== null ? cyc.duration_ms + ' ms' : '—' }}</td>
                    <td><app-status-badge [value]="cyc.status" /></td>
                    <td style="max-width: 220px; font-size: 0.78rem; color: var(--status-danger);">
                      {{ cyc.error_message || '—' }}
                    </td>
                    <td>
                      <button
                        type="button"
                        class="btn btn-sm"
                        (click)="toggleCyclePages(cyc.id)"
                        [disabled]="cyc.pages.length === 0"
                      >
                        {{ expandedCycleId() === cyc.id ? 'إخفاء' : 'الصفحات (' + cyc.pages.length + ')' }}
                      </button>
                    </td>
                  </tr>
                  @if (expandedCycleId() === cyc.id) {
                    <tr>
                      <td colspan="13" style="background: var(--bg-canvas); padding: 0.75rem;">
                        <table class="data-table compact">
                          <thead>
                            <tr>
                              <th>صفحة #</th>
                              <th>Offset مستخدم</th>
                              <th>صفحة تالية؟</th>
                              <th>مستلمة</th>
                              <th>جديدة</th>
                              <th>محدثة</th>
                              <th>مكررة</th>
                              <th>زمن الاستجابة</th>
                              <th>الحالة</th>
                              <th>خطأ</th>
                            </tr>
                          </thead>
                          <tbody>
                            @for (pg of cyc.pages; track pg.id) {
                              <tr>
                                <td class="mono">{{ pg.page_index }}</td>
                                <td class="mono">{{ pg.offset_used || '""' }}</td>
                                <td>{{ pg.next_offset_present ? 'نعم' : 'لا' }}</td>
                                <td class="mono">{{ pg.records_received }}</td>
                                <td class="mono">{{ pg.records_created }}</td>
                                <td class="mono">{{ pg.records_updated }}</td>
                                <td class="mono">{{ pg.duplicates_skipped }}</td>
                                <td class="mono">{{ pg.latency_ms }} ms</td>
                                <td><app-status-badge [value]="pg.status" /></td>
                                <td style="color: var(--status-danger);">{{ pg.error_message || '—' }}</td>
                              </tr>
                            }
                          </tbody>
                        </table>
                      </td>
                    </tr>
                  }
                }
              </tbody>
            </table>
          </div>

          <div class="pagination">
            <span>
              الإجمالي: <strong class="mono">{{ activityTotal() }}</strong> — صفحة
              <strong class="mono">{{ activityPage() }}</strong> من
              <strong class="mono">{{ activityTotalPages() }}</strong>
            </span>
            <div style="display: flex; gap: 0.5rem;">
              <button type="button" class="btn btn-sm" [disabled]="activityPage() <= 1" (click)="goActivityPage(activityPage() - 1)">
                السابق
              </button>
              <button type="button" class="btn btn-sm" [disabled]="activityPage() >= activityTotalPages()" (click)="goActivityPage(activityPage() + 1)">
                التالي
              </button>
            </div>
          </div>
        }
      </section>
    }
  `,
})
export class TelegramMonitoringComponent implements OnInit {
  private readonly api = inject(MrktApiService);
  private readonly auth = inject(AuthService);
  private readonly prefsService = inject(PreferencesService);
  private readonly destroyRef = inject(DestroyRef);

  readonly prefs = this.prefsService.prefs;
  readonly canControl = computed(() => this.auth.hasAnyRole(['ADMIN', 'OPERATOR']));

  readonly loading = signal(true);
  readonly refreshing = signal(false);
  readonly loadError = signal<ApiErrorInfo | null>(null);
  readonly status = signal<TelegramMonitorStatus | null>(null);
  readonly collections = signal<string[]>(['Plush Pepe']);

  readonly actionLoading = signal<'start' | 'stop' | 'reconnect' | null>(null);
  readonly confirmingStop = signal(false);
  readonly actionFeedback = signal<{ kind: 'success' | 'error'; message: string } | null>(null);
  readonly autoRefresh = signal(true);

  readonly listings = signal<TelegramLiveListingItem[]>([]);
  readonly listingsTotal = signal(0);
  readonly listingsPage = signal(1);
  readonly listingsPageSize = 15;
  readonly listingsFreshCount = signal(0);
  readonly listingsStaleCount = signal(0);
  readonly listingsError = signal<ApiErrorInfo | null>(null);

  readonly activity = signal<TelegramPollCycleItem[]>([]);
  readonly activityTotal = signal(0);
  readonly activityPage = signal(1);
  readonly activityPageSize = 10;
  readonly expandedCycleId = signal<number | null>(null);

  readonly selectedDetail = signal<TelegramListingDetail | null>(null);
  readonly detailLoading = signal(false);
  readonly detailError = signal<ApiErrorInfo | null>(null);

  startCollection = 'Plush Pepe';
  startInterval = 15;
  startPageLimit = 20;
  startMaxPages = 10;
  private configInitialized = false;

  searchText = '';
  filterCollection = '';
  filterCurrency = '';
  filterFreshness: 'ALL' | 'LIVE' | 'STALE' = 'ALL';
  sortBy: 'observed_at' | 'price' | 'gift_number' = 'observed_at';
  sortOrder: 'asc' | 'desc' = 'desc';
  activityFilterStatus = '';

  readonly listingsTotalPages = computed(() =>
    Math.max(1, Math.ceil(this.listingsTotal() / this.listingsPageSize)),
  );
  readonly activityTotalPages = computed(() =>
    Math.max(1, Math.ceil(this.activityTotal() / this.activityPageSize)),
  );

  readonly connectionAlert = computed(() => {
    const st = this.status();
    if (!st) return null;
    if (st.connection_state === 'SESSION_EXPIRED') {
      return {
        level: 'danger',
        title: 'انتهت صلاحية جلسة Telegram',
        message: st.last_error_message || 'أعد تسجيل الدخول محليًا لتجديد الجلسة المشفرة ثم اضغط إعادة الاتصال.',
      };
    }
    if (st.connection_state === 'AUTH_ERROR') {
      return {
        level: 'danger',
        title: 'فشل مصادقة Telegram أو فك تشفير الجلسة',
        message: st.last_error_message || 'تحقق من إعدادات TELEGRAM_API_ID / HASH / KEY وملف الجلسة المشفرة.',
      };
    }
    if (st.connection_state === 'RATE_LIMITED') {
      return {
        level: 'warning',
        title: 'تم الوصول لحد طلبات Telegram (FloodWait)',
        message: `ينتظر العامل ${st.retry_after_seconds ?? '—'} ثانية احترامًا لحد Telegram الرسمي.`,
      };
    }
    if (st.connection_state === 'DISCONNECTED_ERROR' || st.worker_status === 'ERROR') {
      return {
        level: 'danger',
        title: 'انقطاع اتصال أو خطأ في عامل المراقبة',
        message: st.last_error_message || 'تعذر الاتصال بخوادم Telegram MTProto؛ يمكنك تجربة إعادة الاتصال.',
      };
    }
    if (!st.is_connected) {
      return {
        level: 'warning',
        title: 'غير متصل حاليًا بـ Telegram MTProto',
        message: 'لا يوجد اتصال فعلي نشط الآن. اضغط «بدء المراقبة» أو «إعادة الاتصال» للتحقق من الجلسة الحية.',
      };
    }
    if (st.stale_live_listings > 0 && st.fresh_live_listings === 0) {
      return {
        level: 'warning',
        title: 'البيانات المعروضة قديمة (STALE)',
        message: `تجاوزت العروض المسجلة مدة الحداثة TTL (${st.freshness_ttl_seconds ?? '—'}s). ابدأ المراقبة لتحديثها.`,
      };
    }
    return null;
  });

  ngOnInit(): void {
    this.refreshAll(true);
    this.startAutoPolling();
  }

  private startAutoPolling(): void {
    timer(4000, 4000)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        exhaustMap(() => {
          if (!this.autoRefresh() || this.loading() || this.actionLoading() !== null) {
            return EMPTY;
          }
          return this.fetchDashboardBundle().pipe(catchError(() => EMPTY));
        }),
      )
      .subscribe((bundle) => {
        this.applyBundle(bundle);
      });
  }

  toggleAutoRefresh(enabled: boolean): void {
    this.autoRefresh.set(enabled);
  }

  private fetchDashboardBundle() {
    return forkJoin({
      status: this.api.getTelegramMonitorStatus(),
      listings: this.api.getTelegramLiveListings({
        search: this.searchText.trim() || undefined,
        collection: this.filterCollection.trim() || undefined,
        currency: this.filterCurrency || undefined,
        freshness: this.filterFreshness,
        sort_by: this.sortBy,
        sort_order: this.sortOrder,
        page: this.listingsPage(),
        page_size: this.listingsPageSize,
      }),
      activity: this.api.getTelegramActivity({
        status: this.activityFilterStatus || undefined,
        page: this.activityPage(),
        page_size: this.activityPageSize,
      }),
      collections:
        this.collections().length <= 1
          ? this.api.getTelegramCollections().pipe(catchError(() => of(this.collections())))
          : of(this.collections()),
    });
  }

  private applyBundle(bundle: {
    status: TelegramMonitorStatus;
    listings: {
      items: TelegramLiveListingItem[];
      total: number;
      fresh_count: number;
      stale_count: number;
    };
    activity: {
      items: TelegramPollCycleItem[];
      total: number;
    };
    collections: string[];
  }): void {
    this.status.set(bundle.status);
    if (!this.configInitialized) {
      this.startCollection = bundle.status.collection_target || 'Plush Pepe';
      this.startInterval = bundle.status.poll_interval_seconds || 15;
      this.startPageLimit = bundle.status.page_limit || 20;
      this.startMaxPages = bundle.status.max_pages_per_poll || 10;
      this.configInitialized = true;
    }
    this.listings.set(bundle.listings.items);
    this.listingsTotal.set(bundle.listings.total);
    this.listingsFreshCount.set(bundle.listings.fresh_count);
    this.listingsStaleCount.set(bundle.listings.stale_count);
    this.listingsError.set(null);
    this.activity.set(bundle.activity.items);
    this.activityTotal.set(bundle.activity.total);
    if (bundle.collections.length > 0) {
      this.collections.set(bundle.collections);
    }
  }

  refreshAll(initial: boolean): void {
    if (initial) {
      this.loading.set(true);
      this.loadError.set(null);
    } else {
      this.refreshing.set(true);
    }

    this.fetchDashboardBundle().subscribe({
      next: (bundle) => {
        this.applyBundle(bundle);
        this.loading.set(false);
        this.refreshing.set(false);
      },
      error: (err: ApiErrorInfo) => {
        if (initial) {
          this.loadError.set(err);
          this.loading.set(false);
        } else {
          this.actionFeedback.set({
            kind: 'error',
            message: err.detail || err.message,
          });
          this.refreshing.set(false);
        }
      },
    });
  }

  onStartMonitoring(): void {
    if (this.actionLoading() !== null || !this.canControl()) return;
    this.actionLoading.set('start');
    this.actionFeedback.set(null);
    this.confirmingStop.set(false);

    this.api
      .startTelegramMonitor({
        collection: this.startCollection.trim() || 'Plush Pepe',
        poll_interval_seconds: Math.max(5, Number(this.startInterval) || 15),
        page_limit: Math.min(100, Math.max(1, Number(this.startPageLimit) || 20)),
        max_pages_per_poll: Math.min(50, Math.max(1, Number(this.startMaxPages) || 10)),
      })
      .subscribe({
        next: (st) => {
          this.status.set(st);
          this.actionLoading.set(null);
          this.actionFeedback.set({
            kind: 'success',
            message: `تم تشغيل المراقبة الحية لـ ${st.collection_target} والتحقق من اتصال Telegram بنجاح.`,
          });
          this.refreshAll(false);
        },
        error: (err: ApiErrorInfo) => {
          this.actionLoading.set(null);
          this.actionFeedback.set({
            kind: 'error',
            message: err.detail || err.message,
          });
          this.refreshAll(false);
        },
      });
  }

  onStopMonitoring(): void {
    if (this.actionLoading() !== null || !this.canControl()) return;
    this.actionLoading.set('stop');
    this.confirmingStop.set(false);
    this.actionFeedback.set(null);

    this.api.stopTelegramMonitor().subscribe({
      next: (st) => {
        this.status.set(st);
        this.actionLoading.set(null);
        this.actionFeedback.set({
          kind: 'success',
          message: 'تم إيقاف عامل المراقبة وإغلاق اتصال Telegram MTProto بنجاح.',
        });
        this.refreshAll(false);
      },
      error: (err: ApiErrorInfo) => {
        this.actionLoading.set(null);
        this.actionFeedback.set({
          kind: 'error',
          message: err.detail || err.message,
        });
      },
    });
  }

  onReconnect(): void {
    if (this.actionLoading() !== null || !this.canControl()) return;
    this.actionLoading.set('reconnect');
    this.actionFeedback.set(null);

    this.api.reconnectTelegramMonitor().subscribe({
      next: (st) => {
        this.status.set(st);
        this.actionLoading.set(null);
        this.actionFeedback.set({
          kind: 'success',
          message: `تمت إعادة الاتصال بـ Telegram بنجاح (${st.account_label || 'حساب الاختبار'}).`,
        });
        this.refreshAll(false);
      },
      error: (err: ApiErrorInfo) => {
        this.actionLoading.set(null);
        this.actionFeedback.set({
          kind: 'error',
          message: err.detail || err.message,
        });
        this.refreshAll(false);
      },
    });
  }

  loadListings(): void {
    this.listingsError.set(null);
    this.api
      .getTelegramLiveListings({
        search: this.searchText.trim() || undefined,
        collection: this.filterCollection.trim() || undefined,
        currency: this.filterCurrency || undefined,
        freshness: this.filterFreshness,
        sort_by: this.sortBy,
        sort_order: this.sortOrder,
        page: this.listingsPage(),
        page_size: this.listingsPageSize,
      })
      .subscribe({
        next: (res) => {
          this.listings.set(res.items);
          this.listingsTotal.set(res.total);
          this.listingsFreshCount.set(res.fresh_count);
          this.listingsStaleCount.set(res.stale_count);
        },
        error: (err: ApiErrorInfo) => this.listingsError.set(err),
      });
  }

  applyListingFilters(): void {
    this.listingsPage.set(1);
    this.loadListings();
  }

  goListingsPage(nextPage: number): void {
    this.listingsPage.set(nextPage);
    this.loadListings();
  }

  applyActivityFilter(): void {
    this.activityPage.set(1);
    this.refreshAll(false);
  }

  goActivityPage(nextPage: number): void {
    this.activityPage.set(nextPage);
    this.refreshAll(false);
  }

  toggleCyclePages(cycleId: number): void {
    this.expandedCycleId.set(this.expandedCycleId() === cycleId ? null : cycleId);
  }

  openListingDetail(listingId: number): void {
    this.detailLoading.set(true);
    this.detailError.set(null);
    this.api.getTelegramListingDetail(listingId).subscribe({
      next: (res) => {
        this.selectedDetail.set(res);
        this.detailLoading.set(false);
      },
      error: (err: ApiErrorInfo) => {
        this.detailError.set(err);
        this.detailLoading.set(false);
      },
    });
  }

  closeDetail(): void {
    this.selectedDetail.set(null);
    this.detailError.set(null);
  }
}
