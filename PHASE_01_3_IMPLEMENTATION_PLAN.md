# PHASE 01.3 — Telegram Live Monitoring Implementation Plan (Complete Vertical Slice)

**التاريخ:** `2026-12-20`  
**الفرع:** `phase-01-telegram-native-poc`  
**النطاق:** مراقبة سوق Telegram Native (`READ-ONLY`) كشريحة متكاملة: `Database + Backend Engine + REST APIs + Angular Dashboard + Live UI Polling + Tests + Audit`

---

## 1. الوضع الحالي (نتائج الفحص الفعلي)

- **الفرع الحالي:** `phase-01-telegram-native-poc` (بدون Commit/Push؛ Working tree يحتوي على تعديلات وملفات Phases 08–13 + Phase 1.2).
- **البنية الخلفية (`backend/`):** FastAPI + SQLAlchemy 2.0 + Alembic (`b4d2e8f1c903` head) + PostgreSQL 16 (`mrkt-postgres:5432`) + Redis 7 (`mrkt-redis:6379`) + Telethon `1.46.0` (Layer `233`) + PyNaCl (`xsalsa20poly1305`).
  - **لا توجد أي خدمات Worker أو Scheduler أو WebSocket حالية** في `backend/app/`.
  - مسجل حاليًا `37` مسارًا تحت `/api/v1` مع RBAC (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`) و`SecurityAuditLog`.
- **البنية الأمامية (`frontend/`):** Angular 21 Standalone + Signals + Arabic RTL Dark UI + Vitest. تضم `12` شاشة تحت `features/` (بما فيها `monitoring.component.ts` للقراءة فقط لمصادر البيانات و`ingestion_runs`).
- **قواعد البيانات:**
  - **`mrkt` (الرئيسية):** `19` جدولًا، `12` صفًا `is_test_mock=true` (`mock_alpha`/`mock_beta`)، `0` صفوف حية. **ممنوع تعديل بياناتها أو تشغيل Migrations عليها في هذه المرحلة.**
  - **`mrkt_mig_test_p12` (قاعدة الاختبار المعزولة):** `19` جدولًا (`b4d2e8f1c903`)، تحتوي على السجل الحي `PlushPepe-1885` (`id=240`, `14000 TON`, `is_test_mock=False`) و`4` أدوار RBAC (`ADMIN..VIEWER`) و`0` مستخدمين حاليًا.
- **تكامل Telegram الحالي:** الجلسة المشفرة جاهزة في `D:\MRKT_SECRETS\tg_poc.session.enc`، والإعداد `SOURCE_FRESHNESS_TTL_SECONDS` يضم `"telegram_native": 120` في `.env` و`.env.example`.

---

## 2. المكونات التي ستُعاد الاستفادة منها دون تكرار

1. **طبقة MTProto والتشفير:**
   - [telegram_session.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_session.py) (`load_encrypted_session_file`, `TelegramSessionError`)
   - [telegram_mtproto.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_mtproto.py) (`TelethonMtprotoTransport`, `TelegramMtprotoConfig`, `MtprotoConnectionState`, `TelegramRateLimitError`, `TelegramSessionExpiredError`, `TelegramConnectionError`)
   - [telegram_native.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py) (`parse_tl_resale_result`, `parse_tl_star_gift_to_listing`)
2. **طبقة الاستقبال والسياسات والاستعلام:**
   - [ingestion.py](file:///d:/MRKT/backend/app/modules/marketplaces/ingestion.py) (`MarketDataIngestionService`, `sanitize_error_message`)
   - [repository.py](file:///d:/MRKT/backend/app/modules/listings/repository.py) (`upsert_listing_detailed`, `PriceObservation` append-only)
   - [policies.py](file:///d:/MRKT/backend/app/modules/marketplaces/policies.py) (`classify_data_origin`, `classify_freshness`, `DataOriginState`)
   - [query_service.py](file:///d:/MRKT/backend/app/modules/listings/query_service.py) (`ListingsQueryService`)
   - [history_service.py](file:///d:/MRKT/backend/app/modules/pricing/history_service.py) (`PriceHistoryService`)
3. **الأمان والتدقيق:**
   - [dependencies.py](file:///d:/MRKT/backend/app/modules/auth/dependencies.py) (`require_roles`)
   - [audit.py](file:///d:/MRKT/backend/app/modules/auth/audit.py) (`AuditService` مع `_REDACTED_KEYS`)
4. **مكونات Angular المشتركة:**
   - `StatePanelComponent`, `StatusBadgeComponent`, `MrktApiService`, `PreferencesService`, `AuthService`, وأنماط `styles.scss`.

---

## 3. الفجوات التي تحتاج إلى تنفيذ

1. **جدول حالة عامل المراقبة وسجل الجولات/الصفحات:** لا يوجد تخزين دائم لحالة Worker (`RUNNING`/`STOPPED`/`ERROR`/`RATE_LIMITED`)، ولا لقفل العامل الواحد، ولا لتفاصيل الصفحات (`next_offset`, `pages_processed`, `duplicates_skipped`, `duration_ms`).
2. **محرك المراقبة المستمر (`TelegramMonitoringManager`):** تشغيل دورة Polling خلفية في FastAPI (`asyncio.Task` + `lifespan` shutdown)، مع:
   - Single Active Worker Lock (`asyncio.Lock` + قفل Redis/DB).
   - Pagination حقيقية متتابعة عبر `next_offset` مع منع التكرار بين الصفحات وحفظ كل صفحة فورًا.
   - التعامل الصريح مع `FloodWaitError`، `RPCError`، انقطاع الشبكة، وانتهاء الجلسة.
   - جلب اسم عرض غير حساس للحساب الاختباري (`@username` أو معرف مقنّع) بعد التحقق من المصادقة.
3. **واجهات REST API (`monitoring/telegram/*` + تعزيز استعلامات العروض):**
   - `GET /api/v1/monitoring/telegram/status`
   - `POST /api/v1/monitoring/telegram/start` (`ADMIN`, `OPERATOR`)
   - `POST /api/v1/monitoring/telegram/stop` (`ADMIN`, `OPERATOR`)
   - `POST /api/v1/monitoring/telegram/reconnect` (`ADMIN`, `OPERATOR`)
   - `GET /api/v1/monitoring/telegram/activity` (سجل الجولات + تفاصيل الصفحات + الأخطاء)
   - `GET /api/v1/monitoring/telegram/listings` (عروض `telegram_native` الحقيقية مع البحث/الفرز/التصفية/التصفح وحالة `LIVE/STALE/FAILED` دون تسريب Mock)
4. **صفحة Angular متكاملة: `مراقبة سوق Telegram` (`/telegram-monitoring`):**
   - لوحة حالة المراقبة والاتصال + أزرار `بدء المراقبة` / `إيقاف المراقبة` / `إعادة الاتصال` مع Loading/Disable/Confirmation.
   - جدول العروض الحقيقية مع Search/Filter/Sort/Pagination ونافذة تفاصيل الهدية وسجل الأسعار (`PriceHistoryService`).
   - سجل النشاط (`Activity Log`) مع تفاصيل الصفحات والأخطاء.
   - تحديث تلقائي مضبوط (`RxJS timer + exhaustMap` كل `4s` مع إيقاف فوري عند مغادرة الصفحة ومنع الطلبات المتداخلة).

---

## 4. تصميم دورة المراقبة (Monitoring Lifecycle & Pagination)

```text
[POST /start] -> RBAC(ADMIN|OPERATOR) -> Acquire Lock -> Validate Config & Session
   -> Connect MTProto + Verify is_user_authorized() + Read Safe Account Label
   -> Confirm Worker Task Started -> Persist State (RUNNING / CONNECTED) -> Return 200
   -> Loop until stop_event:
        1. Resolve collection gift_id via payments.getStarGifts (cached per session)
        2. Page Loop (offset = "", page_index = 1):
             - Call payments.getResaleStarGifts(gift_id, offset, limit)
             - Deduplicate slug/id against cycle seen_ids
             - Persist page immediately via MarketDataIngestionService (allow_mock=False)
             - Record TelegramPollPage row (offset, next_offset_present, received, created, updated, skipped, latency_ms)
             - Stop if: not next_offset OR empty gifts -> exhausted = True
             - Stop if: page_index >= max_pages_per_poll -> truncated_by_safety_cap = True
             - On page failure (FloodWait / RPC / Network): save partial progress, mark cycle PARTIAL/FAILED/RATE_LIMITED
        3. Update TelegramPollCycle + TelegramMonitorState (durations, counts, last_observed_at, connection_state)
        4. Wait poll_interval_seconds (or retry_after_seconds if FloodWait) interruptible by stop_event
[POST /stop] -> Set stop_event -> Await Task & transport.disconnect_async() -> Release Lock -> Persist STOPPED -> Return 200
```

- **ضمان عدم التضارب:**
  - `POST /start` عند وجود عامل نشط يُرجع `409 Conflict` ولا ينشئ عاملًا ثانيًا.
  - `POST /stop` ينتظر توقف العامل فعليًا وإغلاق اتصال MTProto قبل إعادة `STOPPED`.
  - `POST /reconnect` يفك تشفير الجلسة من القرص، يعيد الاتصال ويتحقق من المصادقة فعليًا، ويحدث `last_connected_at` و`connection_state` (أو يسجل الخطأ الفعلي).

---

## 5. تصميم قاعدة البيانات (بدون تكرار، على قاعدة الاختبار المعزولة فقط)

إعادة استخدام الجداول القائمة (`market_data_sources`, `ingestion_runs`, `gift_collections`, `gift_identities`, `market_listings`, `price_observations`, `security_audit_logs`) مع إضافة **3 جداول خفيفة ومحدودة النطاق** في Migration جديدة تُطبَّق **حصريًا على قاعدة الاختبار المعزولة `mrkt_mig_test_p12`** (ولا تُطبَّق على `mrkt` الرئيسية):

1. **`telegram_monitor_states`** (صف واحد لكل مصدر، `source_code='telegram_native'`):
   - `id`, `source_code` (unique), `desired_state`, `worker_status`, `connection_state`
   - `account_label`, `collection_target`, `poll_interval_seconds`, `page_limit`, `max_pages_per_poll`
   - `active_worker_token`, `worker_heartbeat_at`
   - `last_connected_at`, `last_poll_started_at`, `last_poll_finished_at`, `last_poll_duration_ms`, `last_response_latency_ms`, `last_listing_observed_at`
   - `last_pages_processed`, `last_total_available_count`, `last_error_code`, `last_error_message`, `retry_after_seconds`
   - `total_polls_completed`, `total_errors`, `updated_by_user_id`, `updated_at`
2. **`telegram_poll_cycles`** (ملخص كل دورة Polling مرتبط بـ `ingestion_runs.id` اختياريًا عند الجلب أو متعدد الصفحات):
   - `id`, `source_code`, `collection_target`, `status` (`RUNNING|SUCCEEDED|PARTIAL|FAILED|RATE_LIMITED|STOPPED`), `connection_state`
   - `started_at`, `finished_at`, `duration_ms`, `avg_latency_ms`
   - `pages_processed`, `total_available_count`, `exhausted`, `truncated_by_safety_cap`
   - `records_received`, `records_accepted`, `records_rejected`, `records_created`, `records_updated`, `duplicates_skipped`, `observations_recorded`
   - `error_code`, `error_message`
3. **`telegram_poll_pages`** (تفاصيل كل صفحة في الدورة):
   - `id`, `cycle_id` (FK `telegram_poll_cycles.id`), `ingestion_run_id` (FK `ingestion_runs.id` nullable), `page_index`, `offset_used`, `next_offset_present`, `status`, `records_received`, `records_accepted`, `records_rejected`, `records_created`, `records_updated`, `duplicates_skipped`, `observations_recorded`, `latency_ms`, `error_message`, `created_at`

---

## 6. خطة Backend APIs

جميعها محمية بـ JWT + RBAC (`require_roles`):
- `GET /api/v1/monitoring/telegram/status` (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`)
- `POST /api/v1/monitoring/telegram/start` (`ADMIN`, `OPERATOR`) — يدعم `{ "collection": "Plush Pepe", "poll_interval_seconds": 15, "page_limit": 20, "max_pages_per_poll": 10 }`
- `POST /api/v1/monitoring/telegram/stop` (`ADMIN`, `OPERATOR`)
- `POST /api/v1/monitoring/telegram/reconnect` (`ADMIN`, `OPERATOR`)
- `GET /api/v1/monitoring/telegram/activity` (`ADMIN`, `OPERATOR`, `ANALYST`) — pagination للجولات + صفحات كل جولة
- `GET /api/v1/monitoring/telegram/listings` (`ADMIN`, `OPERATOR`, `ANALYST`, `VIEWER`) — عروض `telegram_native` الحية/القديمة فقط (`is_test_mock=False` دومًا، تدعم `search`, `collection`, `model`, `backdrop`, `symbol`, `currency`, `freshness` `ALL|LIVE|STALE`, `sort_by`, `sort_order`, `page`, `page_size`)، وإضافة `origin_status` (`LIVE|STALE|FAILED`)، و`last_listing_observed_at`.

---

## 7. تصميم الواجهة (`مراقبة سوق Telegram`)

- مسار جديد: `/telegram-monitoring` (`ADMIN`, `OPERATOR`, `ANALYST`) داخل قائمة التنقل الحالية في `app.ts` و`app.routes.ts`.
- الأقسام:
  1. **بطاقة التحكم والحالة (Controls & Connection Banner):** أزرار `بدء المراقبة`، `إيقاف المراقبة`، `إعادة الاتصال` + اختيار المجموعة المستهدفة والفترة + تنبيهات واضحة لحالات (`DISCONNECTED`, `SESSION_EXPIRED`, `AUTH_ERROR`, `RATE_LIMITED`, `DISCONNECTED_ERROR`, `STALE`, فشل API).
  2. **بطاقات المؤشرات (KPIs):** حالة المراقبة، حالة الاتصال، الحساب المستخدم (مقنّع)، آخر اتصال ناجح، آخر دورة Polling، مدة الدورة، زمن الاستجابة، الصفحات المعالجة، العروض المكتشفة، الجديدة، المحدثة، الأخطاء.
  3. **جدول العروض الحقيقية (`telegram_native` فقط):** Collection, Model, Backdrop, Symbol, Gift Number, Listing ID, Price, Currency, Source, Observed At, Freshness (`LIVE`/`STALE`/`FAILED`) + بحث + فلاتر + فرز + تصفح + نافذة/لوحة تفاصيل الهدية وسجل الأسعار (`PriceHistory`).
  4. **سجل النشاط (`Activity Log`):** بداية ونهاية كل جولة، عدد الصفحات، النتائج، الجديدة، المحدثة، التكرارات الممنوعة، مدة التنفيذ، الحالة، الأخطاء، وإمكانية عرض صفحات الجولة.

---

## 8. خطة الاختبارات

1. **Unit Tests:** Pagination (`next_offset` + deduplication + page failure safety), Single-worker lock, Idempotency, Freshness classification (`LIVE`/`STALE`/`FAILED`), FloodWait/Auth/Network error states, Redaction.
2. **Integration Tests:** API endpoints + RBAC (`403` لـ `VIEWER`/`ANALYST` على أوامر التحكم) + Start/Stop/Reconnect + DB persistence (`telegram_monitor_states`, `telegram_poll_cycles`, `telegram_poll_pages`, `market_listings`, `price_observations`, `ingestion_runs`).
3. **Database Tests:** عزل `mrkt_mig_test_p12` مع Rollback للاختبارات المؤقتة، عدم المساس بـ `PlushPepe-1885` وقاعدة `mrkt` الرئيسية.
4. **Live End-to-End Tests (Playwright / Browser + FastAPI + Angular + Real Telegram):** تشغيل Backend على `mrkt_mig_test_p12` وFrontend على `http://127.0.0.1:4200`، تسجيل الدخول، فتح `مراقبة سوق Telegram`، بدء المراقبة الحقيقية، التحقق من Polling وPagination وظهور العروض وسجل النشاط في الواجهة، ثم الإيقاف وإعادة الاتصال، ثم فحص سلامة `mrkt` الرئيسية.

---

## 9. مخاطر Telegram والاتصال وخطة التراجع

- **مخاطر:** `FloodWaitError` عند زيادة الصفحات أو قصر الفترة؛ انتهاء/إلغاء الجلسة؛ انقطاع الشبكة المؤقت؛ تعارض تشغيل عدة Workers؛ تشغيل Backend بالخطأ على قاعدة `mrkt` الرئيسية.
- **الضوابط:** احترام `retry_after_seconds` حرفيًا، حد أدنى `>= 5s` للفترة (افتراضي `15s`)، قفل أحادي صارم، إيقاف نظيف في `lifespan`، والتحقق الصريح قبل E2E أن `DATABASE_URL` موجّه إلى `mrkt_mig_test_p12` فقط.
- **خطة التراجع:** في حال فشل التنفيذ، يُغلق العامل عبر `stop`، تُتراجع الاختبارات عبر `rollback`، وتبقى قاعدة `mrkt` الرئيسية دون أي تغيير أو Migration.
