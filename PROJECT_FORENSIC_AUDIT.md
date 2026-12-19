# PROJECT FORENSIC AUDIT — Telegram Gift Sniping & Cross-Market Intelligence Platform (`D:\MRKT`)

**تاريخ التدقيق:** `2026-12-19`  
**نوع المهمة:** تحقيق وتدقيق جنائي قرائي بالكامل (`READ-ONLY FORENSIC AUDIT`)  
**المراجع الملزمة:** [00_دليل_الحزمة_والاعتماد.pdf](file:///d:/MRKT/docs/00_دليل_الحزمة_والاعتماد.pdf) (`DOC-00`), [01_ميثاق_المشروع_والنطاق.pdf](file:///d:/MRKT/docs/01_ميثاق_المشروع_والنطاق.pdf) (`DOC-01`), [02_وثيقة_متطلبات_النظام_SRS.pdf](file:///d:/MRKT/docs/02_وثيقة_متطلبات_النظام_SRS.pdf) (`DOC-02`), [03_التصميم_المعماري_والتكاملات.pdf](file:///d:/MRKT/docs/03_التصميم_المعماري_والتكاملات.pdf) (`DOC-03`), [04_خطة_التنفيذ_والاختبارات.pdf](file:///d:/MRKT/docs/04_خطة_التنفيذ_والاختبارات.pdf) (`DOC-04`).  
**مؤكد:** لم يُعدّل أي كود أو قاعدة بيانات أو إعداد أو Git.

---

## 1. Executive Summary (الملخص التنفيذي الصريح)

**الخلاصة المباشرة:** المشروع الحالي **ليس منصة اقتناص هدايا Telegram حقيقية بعد**؛ إنه حاليًا **منصة مراقبة/مقارنة محلية ببيانات `MOCK` بنسبة 100%** + بنية مصادقة وصلاحيات وتدقيق حقيقية (`Phase 07`) + بنية ربط محافظ TON Read-Only ضخمة (`Phase 08`) + نظام أسعار صرف للريال اليمني **`YER` منفصل تمامًا عن منطق الهدايا** (`Phases 11–12` + `P13-01`) + زر إيقاف طارئ يعمل على **Dry-run فقط** (`Phase 09` + `P13-02`).

**أقسى الحقائق المثبتة بالأدلة:**
1. **0% بيانات سوق حقيقية:** جميع صفوف `market_listings` (`12/12`) في قاعدة `mrkt` هي **`is_test_mock = true`** من مصدرين وهميين (`mock_alpha`, `mock_beta`)، وآخر تحديث لها `2026-12-17 16:08:29+00`.
2. **0% تكامل سوق حي:** لا يوجد تكامل حي مع **`MRKT`** (`BLOCKED`)، ولا **`Telegram MTProto`** (لا توجد حتى مكتبة `telethon`/`pyrogram` في `requirements.txt`)، ولا **`Portals Partners API`** (ملف `adapters/portals.py` غير موجود أصلًا).
3. **0% محرك أتمتة/مراقبة مستمرة:** لا يوجد أي Worker أو Queue أو Scheduler أو WebSocket أو Polling Loop في كامل الـ Backend.
4. **الوحدات الأساسية الأربع لـ Sniping فارغة تمامًا (`4 أسطر` فقط عبر 4 ملفات `__init__.py`):** `accounts/`, `execution/`, `ledger/`, `notifications/`.
5. **انحراف ضخم في النطاق والموارد:**
   - وحدة `wallets/` (TON Connect + Redis Lua rate limiter) = **`2,099` سطر كود Backend + `3,397` سطر اختبارات + `962` سطر UI + `664 kB` حزمة JS** — بينما `tonconnect_expected_domain = None` و`linked_ton_wallets = 0 rows`، و`DOC-03` يحذر صراحةً أن TON Connect لا يسمح بالشراء التلقائي غير التفاعلي (`unattended`).
   - نظام **`FX` لليمن (`YER`, `SANA_A`, `ADEN`, `OLD_NOTES`, `NEW_NOTES`)** = **`~1,500+` سطر Backend + `949` سطر اختبارات + `773` سطر UI** — بينما `GET /api/v1/pricing/compare` و`POST /api/v1/opportunities/evaluate` **لا يستدعيانه أصلًا**، ولا يوجد أي ذكر للريال اليمني أو صنعاء/عدن في `DOC-00`–`DOC-04`!

**المرحلة الفعلية الحقيقية حسب `DOC-04`:** المشروع عالق بين **المرحلة 1 (POC — غير مكتمل، جميع الأسواق الثلاثة لم تُثبت حيًا)** و**المرحلة 3 (محرك قواعد ومحاكي Dry-run يعمل فقط على بيانات Mock)**، ولم يجتز بوابة المرحلة 1 أصلًا!

---

## 2. Current Project Architecture (المعمارية الفعلية)

- **المسار الفعلي:** `D:\MRKT`
- **Backend:** Python `3.13.7` | FastAPI `>=0.115` | SQLAlchemy `2.0` | Alembic `>=1.14` | PostgreSQL `16-alpine` (`mrkt-postgres:5432`) | Redis `7-alpine` (`mrkt-redis:6379`) | PyJWT + Argon2id (`pwdlib`) + `httpx` + `pytoniq-core` + `PyNaCl`.
  - **مكتبات غائبة ضرورية للمواصفات:** لا توجد `telethon`/`pyrogram` (MTProto)، لا `celery`/`rq`/`apscheduler` (Workers/Polling)، لا `websockets`.
  - **إجمالي المسارات المسجلة:** **`37` مسار OpenAPI** تحت `/api/v1`.
  - **Background Workers / Jobs / WebSockets:** **`0`** (البحث الشامل أثبت عدم وجود أي Worker أو Scheduler أو WebSocket؛ `while True` الوحيد موجود داخل `wallets/rate_limit.py:529`).
- **Frontend:** Angular `21.1` Standalone + Signals + TypeScript `5.9` + Vitest `4.0.8` + `@tonconnect/ui ^6.2.1` | Arabic RTL Dark Premium UI.
  - **الشاشات:** `12` شاشة تحت `frontend/src/app/features/`.
- **Infrastructure:** [docker-compose.yml](file:///d:/MRKT/infra/docker-compose.yml) (حاويتا `mrkt-postgres` و`mrkt-redis` فقط — لا توجد حاوية backend/frontend/worker/nginx مفعّلة). مجلد `infra/nginx` موجود دون ملفات تشغيلية.
- **Git State:** الفرع `master` عند `6e3c26d` (تطابق `origin/master`) مع **13 ملفًا متتبعًا معدّلًا** وعدد كبير من الملفات غير المتتبعة من **Phases 08–13** لم تُرفع بعد.
- **الخدمات الخارجية المتصلة فعليًا الآن:**
  - PostgreSQL محلي (`mrkt`, `mrkt_mig_test_p12`, `mrkt_restore_check`).
  - Redis محلي (`redis://localhost:6379/0`).
  - `toncenter.com` / `testnet.toncenter.com` (مهيّأ في الإعدادات لـ `getAddressBalance` فقط، لم يُختبر على محفظة مرتبطة في `mrkt` لأن `linked_ton_wallets = 0`).
  - **MRKT / Telegram MTProto / Portals / FX Live APIs:** **`0` اتصالات حية.**

---

## 3. Complete Development History (التسلسل الزمني من Git والوثائق)

| المرحلة | التاريخ (من Git/الوثائق) | ما بُني فعليًا | الحالة |
|---|---|---|---|
| **Phase 01** | `2026-12-17 01:46 +03` (`3bf052f`) | هيكل المشروع الأساسي | Committed |
| **Phase 02** | `2026-12-17 02:01 +03` (`f384e4d`) | عقود Adapters (`mrkt.py`, `telegram_native.py`, `giftsniper.py`, `ton_connect.py`) — جميعها بدون تكامل حي | Committed |
| **Phase 03.1–03.2** | `2026-12-17 16:38 +03` (`0b9574d`) | جداول `gift_collections`, `gift_identities`, `market_data_sources`, `market_listings`, `price_observations`, `ingestion_runs` + محرك الاستقبال | Committed |
| **Phase 03.3 / 04 / 05 / 06** | `2026-12-17 20:05 +03` (`3fc7338`) | Floors/Comparison/History + Angular UI + محاكاة `mock_alpha`/`mock_beta` + `BuyRule` و`DryRunOpportunity` و`SimulatedWallet` | Committed |
| **Phase 07** | `2026-12-17 21:33 +03` (`4860729`) | Auth (Argon2id + JWT + Refresh Rotation + CSRF) + RBAC + `SecurityAuditLog` + `owner_user_id` | Committed |
| **Phase 08 Backend** | `2026-12-18 18:06 +03` (`6e3c26d`) | `LinkedTonWallet`, TON Proof Challenge/Verifier, Balance Service, Redis Lua Rate Limiter (`2,099` سطر) | Committed |
| **Phase 08 Frontend (`P8-T1`)** | `2026-12-18` (غير committed) | `ton-connect.service.ts`, `wallets.component.ts` (`962` سطر) | Working Tree |
| **Phase 09** | `2026-12-18` (غير committed) | `a91c2e4b7d01`: `min_roi_pct`, `transaction_cost`, `conversion_cost`, `SystemControlState` Kill Switch, `clone_rule`, `pricing/fx.py` | Working Tree |
| **Phase 10–11** | `2026-12-18` (غير committed) | أبحاث POC وFX (`Frankfurter v2` فقط `HTTP 200` تجريبيًا؛ **تحوّل إلى تصميم YER**) | Working Tree (Docs) |
| **Phase 12** | `2026-12-19` (غير committed) | `b4d2e8f1c903`: `fx_rate_snapshots`, `fx_transaction_links`, `fx_contracts/registry/cache/service/health`, `/api/v1/fx/*` | Working Tree |
| **Phase 13 (`P13-00..02`)** | `2026-12-19` (غير committed) | ترقية `mrkt` إلى `b4d2e8f1c903` + نسخة احتياطية + `fx.component.ts` (`773` سطر) + `kill-switch.component.ts` (`332` سطر) + إصلاح `auth.interceptor.ts` | Working Tree |

---

## 4. Complete Modules Inventory (`backend/app/modules/`)

| الوحدة | ملفات Python | عدد الأسطر | الوظيفة الفعلية |
|---|---:|---:|---|
| **`accounts`** | `1` (`__init__.py`) | **`1`** | **فارغ تمامًا** (حسابات Telegram الخمس + QR Login غير منفذة) |
| **`execution`** | `1` (`__init__.py`) | **`1`** | **فارغ تمامًا** (Execution Coordinator / PurchaseAttempt / Reconciliation غير منفذة) |
| **`ledger`** | `1` (`__init__.py`) | **`1`** | **فارغ تمامًا** (InventoryItem / Manual Resale / Real Ledger غير منفذة) |
| **`notifications`** | `1` (`__init__.py`) | **`1`** | **فارغ تمامًا** (Notifications / Value Alerts غير منفذة) |
| **`gifts`** | `2` | `59` | `GiftCollection` و`GiftIdentityModel` (ينقصه `gift_number`) |
| **`listings`** | `4` | `502` | `MarketListing` + query/repository |
| **`marketplaces`** | `11` | `1,245` | عقود + Ingestion + Monitoring + **`simulation.py` (Mock)** + 3 adapters بدون اتصال حي |
| **`pricing`** | `11` | **`2,219`** | Floor/Comparison/History + **~1,500 سطر FX (`YER`/`SANA_A`/`ADEN`) غير موصول بـ `/compare` أو `/evaluate`** |
| **`rules`** | `3` | `908` | `BuyRule`, `DryRunOpportunity`, `SystemControlState`, `RuleEngineService` (**Dry-run فقط**) |
| **`auth`** | `7` | `616` | **REAL:** JWT, Argon2id, Refresh Rotation, CSRF, Rate Limit, `AuditService` |
| **`users`** | `4` | `373` | **REAL:** Users/Roles/Bootstrap Admin (لكن بلا شاشة Angular لإدارة المستخدمين) |
| **`wallets`** | `13` | **`2,099`** | `SimulatedWallet` (Dry-run) + **`LinkedTonWallet` / TON Proof / Balance / Redis Lua RL** |

---

## 5. Screens and Features Inventory (`frontend/src/app/features/`)

| الشاشة / المسار | الأسطر | مصدر البيانات الفعلي | الحالة | فجوات / ملاحظات |
|---|---:|---|---|---|
| **`/login`** | `131` | `POST /auth/login` | **REAL** | تعمل فعليًا |
| **`/dashboard`** | `273` | `/health`, `/monitoring/*` | **PARTIAL / MOCK DATA** | تعرض أرقام `mock_alpha`/`mock_beta` فقط (0 بيانات حقيقية) |
| **`/listings`** | `268` | `GET /listings` | **PARTIAL / MOCK DATA** | تعرض `12` صفًا تجريبيًا فقط؛ لا تحديث حي |
| **`/floors`** | `182` | `GET /pricing/floors` | **PARTIAL / MOCK DATA** | حساب Floor صحيح برمجيًا لكن على بيانات Mock فقط |
| **`/comparison`** | `242` | `GET /pricing/compare` | **PARTIAL / MOCK DATA** | **لا يدعم تحويل العملات** (`fx_rate` غير موصول بالمسار) |
| **`/history`** | `232` | `GET /pricing/history` | **PARTIAL / MOCK DATA** | سجل `price_observations` (`13` صفًا تجريبيًا) |
| **`/opportunities`** | `370` | `/opportunities/*` | **PARTIAL (Dry-run Only)** | ينقصها: **تعديل قاعدة، إيقاف قاعدة، استنساخ قاعدة، `model`/`backdrop`/`symbol`/`gift_number`، `min_roi_pct`، `transaction_cost`، `conversion_cost`، `buy_market`، `reference_markets`، وحساب Telegram** |
| **`/monitoring`** | `218` | `/monitoring/{sources,ingestion-runs}` | **PARTIAL** | لا تعرض Rate Limits ولا حالة اتصالات MTProto/MRKT/Portals |
| **`/wallets`** | **`962`** | `/wallets/ton/*` | **PARTIAL / OVERBUILT** | ربط محفظة قراءة فقط؛ `tonconnect_expected_domain = None`؛ لم يُختبر مع Tonkeeper حي؛ تحذير CSS budget `4.62 kB > 4.00 kB` |
| **`/fx`** | **`773`** | `/fx/*` | **REAL (Backend) / SCOPE DEVIATION** | منفذة ومختبرة (`P13-01`) لكنها تخدم **أسعار `YER` يدوية** ولا ترتبط بتسعير أو مقارنة هدايا Telegram! |
| **`/kill-switch`** | `332` | `/opportunities/kill-switch` | **REAL (Dry-run scope)** | توقف تقييم `Dry-run` فقط لأن محرك التنفيذ الحقيقي غير موجود |
| **`/settings`** | `93` | `localStorage` فقط | **PARTIAL (Local Prefs)** | إعدادات عرض محلية (`apiBaseUrl`, `includeMock`, `includeStale`, `compactTables`) فقط |
| **User Management** | — | API موجود (`/users`) | **NOT IMPLEMENTED (UI)** | لا توجد صفحة Angular |
| **Audit Log Viewer** | — | API موجود (`/audit-logs`) | **NOT IMPLEMENTED (UI)** | لا توجد صفحة Angular |
| **Telegram Accounts / QR Login** | — | لا يوجد Backend | **NOT IMPLEMENTED** | لا توجد صفحة |
| **Inventory & Manual Resale** | — | لا يوجد Backend | **NOT IMPLEMENTED** | لا توجد صفحة |
| **Notifications / Alerts** | — | لا يوجد Backend | **NOT IMPLEMENTED** | لا توجد صفحة |

---

## 6. Backend and Database Audit (`mrkt`)

**عدد الجداول في `mrkt`:** `19` جدولًا | **Alembic:** `b4d2e8f1c903 (head)`

| الجدول | عدد الصفوف في `mrkt` | الحقيقة الفعلية |
|---|---:|---|
| `market_data_sources` | `2` | **`mock_alpha` و`mock_beta` فقط** (`MOCK_ONLY`, `is_enabled=false`) |
| `market_listings` | `12` | **`12/12` (`100%`) `is_test_mock=true`** (آخر تحديث `2026-12-17`) |
| `price_observations` | `13` | Mock بالكامل |
| `gift_collections` / `gift_identities` | `6` / `6` | من بيانات المحاكاة (`concpepe`, `plush-pepe`, `durov-cap`, `vintage-cigar`, `astral-shard`, `loot-bag`) |
| `ingestion_runs` | `6` | جميعها `is_test_mock=true` |
| `buy_rules` / `dry_run_opportunities` / `simulated_wallets` | `0` / `0` / `0` | فارغة |
| `linked_ton_wallets` | `0` | فارغة |
| `fx_rate_snapshots` / `fx_transaction_links` | `0` / `0` | فارغة |
| `system_control_state` | `1` | `kill_switch_enabled=false` |
| `users` / `roles` / `user_roles` | `2` / `4` / `2` | حسابا اختبار متبقيان (`rlapi_operator_a1732525`, `rlapi_analyst_0dd88a7f`) — **صفر `ADMIN`!** |
| `security_audit_logs` | `2` | حقيقية |
| **جداول مطلوبة في `DOC-03` وغير موجودة أصلًا** | **`0`** | **`TelegramAccount`, `MarketAccount`, `PurchaseAttempt`, `InventoryItem`, `Notification`** |

---

## 7. External Integrations Audit

| التكامل | الدور في `DOC-01`/`03` | الحالة الفعلية | الدليل |
|---|---|---|---|
| **MRKT API** | Primary (مراقبة + مقارنة + شراء) | **`BLOCKED`** | [mrkt.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/mrkt.py): `NEEDS_APPROVAL`, `approved=False`, endpoint `https://tgmrkt.io/api/v1/listings` **غير موثق رسميًا** |
| **Telegram Native (`MTProto`)** | Primary/Secondary (مراقبة + شراء رسمي) | **`BLOCKED` / `NOT IMPLEMENTED`** | [telegram_native.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py): لا توجد مكتبة MTProto (`telethon`/`pyrogram`) ولا `api_id`/`api_hash` ولا transport حقيقي |
| **Portals Partners API** | Secondary (قراءة ومقارنة فقط في V1) | **`NOT IMPLEMENTED`** | لا يوجد ملف `adapters/portals.py`؛ كلمة `portals` غير موجودة في كامل `backend/app/` |
| **GiftSniper** | غير مطلوب في `DOC-01` (خارج النطاق) | **`MOCK` / `BLOCKED`** | [giftsniper.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/giftsniper.py): بلا مفتاح API، `fetch_listings()` تُرجع `[]` |
| **Keeper / TON Connect** | ربط المحافظ وقراءة الرصيد | **`PARTIAL` / `UNVERIFIED` (Live)** | `tonconnect_expected_domain = None`، `0` محافظ مرتبطة في `mrkt`، ولم يُثبت ربط Tonkeeper حي على Staging HTTPS |
| **Toncenter RPC (`v2`)** | قراءة رصيد TON العام | **`UNVERIFIED` (Live)** | مهيّأ (`https://toncenter.com/api/v2`) لكن لم يُثبت ضد محفظة مرتبطة حية |
| **FX Live Providers** | تحويل `GRAM/Stars/TON` | **`NOT IMPLEMENTED`** | لا يوجد Adapter حي مربوط بـ `FxProviderRegistry`؛ اختبار `Frankfurter v2` كان curl/script يدوي فقط في Phase 10 |

---

## 8. Real vs Mock Functionality Matrix

| الوظيفة | التصنيف | الدليل |
|---|---|---|
| Auth (Login / Logout / Refresh / CSRF / Argon2id / RBAC) | **`REAL`** | `modules/auth/*`, `modules/users/*`, `api/v1/auth.py` |
| Security Audit Log (Append-only) | **`REAL`** | `modules/auth/audit.py`, `security_audit_logs` |
| PostgreSQL Persistence & Alembic Migrations | **`REAL`** | `alembic/versions/` (`b4d2e8f1c903`), `mrkt` DB |
| Redis Connectivity & Rate Limiter Lua Script | **`REAL`** | `core/redis.py`, `wallets/rate_limit.py` |
| Market Listings / Floors / Comparison / History | **`MOCK` (بيانات) / `PARTIAL` (كود)** | `12/12` صفًا `is_test_mock=true`؛ منطق `pricing/` يعمل فعليًا لكنه يفتقر إلى `gift_number` وFX التلقائي |
| MRKT Monitoring & Auto-Buy | **`BLOCKED`** | `adapters/mrkt.py` (`approved=False`) |
| Telegram Native Monitoring & Buy (`MTProto`) | **`NOT IMPLEMENTED` / `BLOCKED`** | لا مكتبة MTProto ولا `transport` |
| Portals Read-Only Monitoring | **`NOT IMPLEMENTED`** | لا يوجد Adapter |
| Continuous Polling / WebSocket / Background Worker | **`NOT IMPLEMENTED`** | `0` Workers/Schedulers/WebSockets |
| Rules Engine (`BuyRule`) | **`PARTIAL`** | Backend يدعم `min_roi_pct`/costs لكن يفتقر إلى `gift_number`, `buy_market`, `reference_markets`, `account_id`؛ وUI ينقصه edit/disable/clone/traits |
| Opportunity Execution (شراء حقيقي) | **`NOT IMPLEMENTED`** | `modules/execution/` فارغ (`1` سطر)؛ الموجود **Dry-run فقط** |
| 5 Telegram Accounts + QR Login | **`NOT IMPLEMENTED`** | `modules/accounts/` فارغ (`1` سطر) |
| Real Purchase Wallets (5) + Treasury + Funding | **`NOT IMPLEMENTED`** | الموجود `SimulatedWallet` (محاكاة) + `LinkedTonWallet` (قراءة فقط) |
| TON Wallet Linking (`TON Proof` Backend + UI) | **`PARTIAL` / `UNVERIFIED` (Live)** | كود حقيقي لكن `tonconnect_expected_domain=None` و`0` محافظ مرتبطة حيًا |
| Inventory & Manual Resale (`InventoryItem`) | **`NOT IMPLEMENTED`** | `modules/ledger/` فارغ (`1` سطر) |
| Notifications & Value Alerts | **`NOT IMPLEMENTED`** | `modules/notifications/` فارغ (`1` سطر) |
| Global Kill Switch (`FR-29`) | **`PARTIAL`** | يعمل فعليًا لـ **`Dry-run` فقط** (لا يوجد محرك شراء حي ليوقفه!) |
| FX System (`YER`, `SANA_A`/`ADEN`) | **`REAL` (معزول) / `SCOPE DEVIATION`** | يعمل في `/fx` لكنه **غير موصول** بـ `/pricing/compare` أو `/opportunities/evaluate` |

---

## 9. SRS Requirements Traceability Matrix (`FR-01`–`FR-30` & `NFR` & `BR`)

> الجدول الكامل والمفصل لكل متطلب (`FR-01`–`FR-30`, `BR-01`–`BR-12`, `NFR-01`–`NFR-12`, `T-01`–`T-15`) مرفق في [PROJECT_IMPLEMENTATION_STATUS.md](file:///d:/MRKT/PROJECT_IMPLEMENTATION_STATUS.md).

**ملخص العدّ الدقيق لـ `FR-01` إلى `FR-30` (مقابل التنفيذ الحقيقي، لا التوثيق المتفائل):**
- **`REAL`:** `1` فقط (`FR-28`: Audit Log، رغم غياب صفحة UI له!).
- **`PARTIAL`:** `10` (`FR-01`, `FR-02`, `FR-09`, `FR-10`, `FR-11`, `FR-12`, `FR-13`, `FR-14`, `FR-15`, `FR-29`).
- **`MOCK` / `BLOCKED` / `NOT IMPLEMENTED`:** **`19`** (`FR-03`, `FR-04`, `FR-05`, `FR-06`, `FR-07`, `FR-08`, `FR-16` [للعملات الأصلية `TON/STARS/GRAM` غير موصول], `FR-17`, `FR-18`, `FR-19`, `FR-20`, `FR-21`, `FR-22`, `FR-23`, `FR-24`, `FR-25`, `FR-26`, `FR-27`, `FR-30`).

---

## 10. Scope Deviation Report (تقرير الانحراف عن النطاق الأصلي)

| الانحراف | الحجم في الكود | التصنيف | التبرير مقابل `DOC-01`/`DOC-02` |
|---|---|---|---|
| **نظام أسعار الصرف للريال اليمني (`YER`, `SANA_A`, `ADEN`, `OLD_NOTES`, `NEW_NOTES`, `Manual Audited Entry`)** (`Phases 11–12` + `P13-01`) | `~1,500+` سطر Backend + `949` سطر اختبار + `773` سطر UI + Migration `b4d2e8f1c903` | **`غير مبرر ويجب إعادة النظر فيه` (أو خارج نطاق V1)** | `FR-16` يطلب فقط تحويل **`GRAM / Stars / TON`** للمقارنة! لا ذكر للريال اليمني أو صنعاء/عدن في `DOC-00`–`DOC-04`، والنظام أصلًا غير موصول بمقارنة الهدايا! |
| **التوسع الضخم في TON Connect (`Redis Lua State-Generation Rate Limiter` + `664 kB` UI)** (`Phase 08`) | `2,099` سطر Backend + `3,397` سطر اختبار + `962` سطر UI | **`مفيد لكنه مؤجل` (متضخم مقارنة بـ V1)** | `DOC-03` يوضح أن Keeper لا يدعم auto-buy تلقائيًا. كان المطلوب POC بسيط لقراءة العنوان والرصيد لا بناء منظومة بنكية كاملة قبل وجود تكامل سوق واحد! |
| **`GiftSniperAdapter` (`adapters/giftsniper.py`)** | `82` سطر | **`خارج نطاق V1`** | غير مذكور في `DOC-01` (المصادر المعتمدة: MRKT, Telegram Native, Portals فقط). |
| **طبقة `RBAC` متعددة الأدوار + `CSRF` + `Refresh Rotation` + `AuditLog`** (`Phase 07`) | `989` سطر Backend | **`ضروري`** | يخدم `NFR-03` و`FR-28` مباشرةً ويحمي النظام المالي، رغم أنه بُني قبل إثبات أي تكامل سوق. |
| **حفظ `Dry-run Simulator` (`Phase 05–06`)** | `~1,180` سطر | **`ضروري`** (مطلوب في `DOC-04` المرحلة 3) | لكنه تحوّل إلى نهاية المسار بدل أن يكون خطوة تمهيدية نحو تنفيذ حقيقي. |
| **واجهة `Kill Switch` مستقلة (`P13-02`)** | `332` سطر UI | **`ضروري`** (`FR-29`) | لكن قيمته الفعلية محدودة حاليًا لأنه لا يوجد محرك شراء حقيقي لإيقافه! |

---

## 11. Performance and Latency Audit (تدقيق السرعة والأداء)

- **زمن اكتشاف العرض (`Detection Latency`):** **`غير مقاس` (`NOT IMPLEMENTED`)** — لا توجد أي آلية Polling أو WebSocket أو Streaming.
- **زمن جلب البيانات (`Fetch Latency`):** **`غير مقاس`** — جميع الـ Adapters محجوبة عن الأسواق الحية.
- **زمن مطابقة الخصائص والمقارنة وقرار الاقتناص:** **`غير مقاس`** على حمل حقيقي؛ يعمل بشكل متزامن (`synchronous SQLAlchemy`) عند استدعاء REST يدوي فقط.
- **زمن تنفيذ طلب الشراء:** **`غير مقاس` (`NOT IMPLEMENTED`)**.
- **معدل المعالجة والطلبات المتزامنة:** **`غير مقاس`**.
- **الاختناقات المعمارية المكتشفة:**
  1. غياب كامل لـ Worker / Async Queue / Event Loop لجلب العروض.
  2. استعلامات `MonitoringQueryService.get_overview` تحمّل صفوفًا كاملة في الذاكرة (`len(list(db.scalars(...)))`) بدل `COUNT(*)` في SQL — سيصبح اختناقًا مع نمو البيانات.
  3. غياب فهارس مخصصة على `gift_number` وتصفيات `BuyRule`.
- **آلية منع التكرار:** موجودة فقط لـ `DryRunOpportunity` (`uq_dry_run_opps_approved_rule_listing` + `FOR UPDATE` على `SimulatedWallet`). غير موجودة لأي شراء حقيقي.

---

## 12. Security Audit (تدقيق الأمان)

- **نقاط القوة المثبتة:**
  - `Argon2id` + `JWT` في الذاكرة فقط (`localStorage` لا يحتوي Tokens) + `HttpOnly` Refresh Cookie + `CSRF` double-submit (`Phase 07`).
  - صفر تخزين لـ `Seed Phrase` أو `Private Key` للمحافظ (`NFR-02`).
  - `Decimal` (`Numeric`) للمبالغ المالية في الكود وDB (`NFR-08`).
  - إصلاح `auth.interceptor.ts` (منع تخطي `Authorization` على المسارات التي تحوي `/health`).
  - نسخة احتياطية `pg_dump -Fc` خارج المستودع (`D:\MRKT_BACKUPS\`)، لكنها **غير مشفرة** (`NFR-11` يطلب نسخًا احتياطيًا مشفرًا).
- **المخاطر والفجوات الأمنية:**
  1. **متغيرات أسرار غير مهيأة للتكاملات:** لا توجد في `.env.example` أو `config.py` أي متغيرات لـ `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `PORTALS_API_KEY`, `MRKT_API_KEY`, أو مفتاح تشفير جلسات MTProto (`NFR-01`).
  2. **قائمة `_REDACTED_KEYS` في [audit.py](file:///d:/MRKT/backend/app/modules/auth/audit.py#L10-L24)** لا تحتوي بعد على `api_id`, `api_hash`, `session_string`, `private_key`, `seed_phrase`, `mnemonic`, `signature`, `nonce`, `state_init`.
  3. **إعدادات التطوير الافتراضية في `config.py`:** `debug: True`, `database_url` يحتوي كلمة مرور محلية افتراضية `change_me_local_dev`, `tonconnect_expected_domain: None`.
  4. **قاعدة `mrkt` بلا حساب `ADMIN`:** تحتوي فقط على حسابَي اختبار قديمَين (`rlapi_operator_*`, `rlapi_analyst_*`).
  5. **حالة `Git`:** `13` ملفًا معدّلًا وعشرات الملفات غير مرفوعة (من phases 08–13) بلا commit/tag.

---

## 13. Missing Features (الوظائف الأساسية المفقودة)

1. **التكامل الحي مع `Telegram Native MTProto`** (`payments.getResaleStarGifts` + `inputInvoiceStarGiftResale`) — **الطريق الرسمي الوحيد الموثق بالكامل في `DOC-00`–`DOC-03`!**
2. **التكامل الرسمي مع `Portals Partners API` (قراءة فقط في V1)** (`adapters/portals.py`).
3. **إثبات وصول رسمي لـ `MRKT API`** (أو قرار صريح بتعديل النطاق حسب `DOC-04` المرحلة 1!).
4. **Background Workers / Polling / Scheduler / Queues** لمراقبة الأسواق تلقائيًا.
5. **إدارة حسابات Telegram الخمس + QR Login + تشفير الجلسات** (`modules/accounts/`).
6. **Execution Coordinator + `PurchaseAttempt` + Pre-Buy Re-Verification + `Reconciliation`** (`modules/execution/`).
7. **Inventory (`InventoryItem`) + Manual Resale + Real Ledger** (`modules/ledger/`).
8. **Notifications & Value Alerts** (`modules/notifications/`).
9. **توحيد تحويل `TON / STARS / GRAM`** وتفعيله داخل `/pricing/compare` و`/opportunities/evaluate`.
10. **دعم `gift_number` و`buy_market` و`reference_markets` و`account_id`** في `GiftIdentityModel` و`BuyRule` و`CrossMarketComparisonService`.
11. **اكتمال شاشة `/opportunities`** (تعديل/إيقاف/استنساخ القاعدة، `model/backdrop/symbol/gift_number`, `min_roi_pct`, `transaction_cost`, `conversion_cost`).
12. **شاشتا User Management وAudit Log Viewer** في Angular (الـ API موجود، UI غائب).
13. **كشف القفزات/التضخم المرجعي (`T-06` outlier detection)**.

---

## 14. Technical Blockers (العوائق التقنية)

1. **`MRKT API`:** لا يوجد API رسمي عام/توثيق/تفويض مكتوب. *(وحسب `DOC-04` المرحلة 1: "إذا لم يثبت شراء MRKT، تتوقف وعود MRKT auto-buy ويعاد التفاوض على النطاق".)*
2. **`Telegram MTProto`:** غياب `api_id` / `api_hash` / حساب اختبار مصرح به / مكتبة MTProto (`telethon`/`pyrogram`).
3. **`Portals Partners API`:** غياب مفتاح قراءة فقط (Partners API key).
4. **`Keeper / TON Connect`:** عدم وجود آلية موافقة غير تفاعلية (`unattended`) في Keeper نفسه + غياب `TONCONNECT_EXPECTED_DOMAIN` (HTTPS).
5. **غياب محرك `fx_rate` للعملات الأساسية (`TON`/`STARS`/`GRAM`):** لا يوجد مصدر موثق ومربوط لسعر صرف `STARS ↔ TON ↔ GRAM`.

---

## 15. Current Implementation Stage (مقابل `DOC-04`)

| المرحلة في `DOC-04` | الحالة الفعلية | السبب |
|---|---|---|
| **المرحلة 0: تثبيت المتطلبات** | **مكتملة جزئيًا (`PARTIAL`)** | الوثائق `DOC-00..04` جاهزة، لكن قيم `Max Buy Price / Discount / ROI` وملّاك الحسابات وموافقة MRKT لم تُحسم عند بدء البرمجة |
| **المرحلة 1: إثبات التكامل (POC)** | **غير مجتازة (`BLOCKED / NOT PASSED`)** | لم يُثبت أي سوق واحد حيًا (لا MRKT ولا MTProto ولا Portals ولا Keeper الحي!) |
| **المرحلة 2: المراقبة والمقارنة** | **كود جزئي + بيانات `MOCK` فقط** | لا يوجد Connector حي ولا Polling ولا `gift_number` matching ولا `TON/STARS/GRAM` FX موصول |
| **المرحلة 3: محرك القواعد والمحاكاة** | **منجز جزئيًا (`Dry-run` فقط)** | محرك القواعد ممتاز ماليًا لكن تنقصه حقول `DOC-02` والواجهة ناقصة |
| **المرحلة 4: شراء محدود بحساب واحد** | **لم تبدأ (`0%`)** | `execution/` و`accounts/` فارغان |
| **المرحلة 5: التوسع إلى 5 حسابات** | **لم تبدأ (`0%`)** | لم تبدأ |

**النتيجة الصريحة:** **المشروع تخطّى بوابة المرحلة 1 دون اجتيازها**، وأمضى أغلب جهده في `wallets` (Phase 08) و`YER FX` (Phases 11–12 + `P13-01`) بدل إثبات جلب/شراء هدية واحدة حقيقية من Telegram أو MRKT أو قراءة Portals!

---

## 16. Critical Bugs & Architectural Defects

1. **فصل تام لـ FX عن المقارنة والقواعد (`CRITICAL`):** `GET /api/v1/pricing/compare` ([pricing.py:174](file:///d:/MRKT/backend/app/api/v1/pricing.py#L174)) و`POST /api/v1/opportunities/evaluate` لا يمرران `fx_rate` مطلقًا؛ أي مقارنة بين `TON` و`STARS` أو `GRAM` ترجع `CURRENCY_MISMATCH` دائمًا!
2. **تجاهل `gift_number` في المطابقة والـ `GiftIdentityModel` (`HIGH`):** `MarketListing.gift_number` يُحفظ فقط لكنه لا يُطابق في `CrossMarketComparisonService` ولا يوجد في `BuyRule` أو `GiftIdentityModel`.
3. **غياب حقول `BuyRule` الأساسية (`HIGH`):** `buy_market`, `reference_markets`, `account_id`, `gift_number` غير موجودة في `BuyRule` ([rules/models.py](file:///d:/MRKT/backend/app/modules/rules/models.py)).
4. **شاشة `/opportunities` لا تعكس إمكانيات Backend (`MEDIUM-HIGH`):** لا أزرار تعديل/إيقاف/استنساخ القاعدة، ولا حقول `model/backdrop/symbol`, `min_roi_pct`, `transaction_cost`, `conversion_cost` ([opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts)).
5. **قاعدة التطوير `mrkt` بلا حساب `ADMIN` وتضم حسابَي اختبار قديمَين (`MEDIUM`):** يمنع تشغيل أي اختبار إدارة حقيقي مباشرةً على `mrkt`.
6. **تجميد العمل في Working Tree غير مرفوع (`MEDIUM`):** 13 ملفًا معدّلًا + ملفات Phases 08–13 غير committed.
7. **عدم تشفير النسخ الاحتياطية (`LOW-MEDIUM` — `NFR-11`):** ملف `pg_dump` في `D:\MRKT_BACKUPS\` غير مشفر.

---

## 17. Recommended Recovery Roadmap (خارطة التصحيح للعودة إلى النطاق الحقيقي)

1. **إيقاف أي توسع إضافي فورًا في `YER FX` و`TON Connect`.** (تجميدها كما هي دون حذف، وعدم إنفاق ساعة إضافية عليها قبل إثبات أول سوق حقيقي!)
2. **العودة الصارمة إلى بوابة المرحلة 1 (`POC` حقيقي واحد على الأقل):**
   - **الأولوية القصوى (أسرع مسار رسمي وموثق):** توفير `api_id`/`api_hash` وحساب اختبار مصرح به → إضافة `telethon` (أو `pyrogram`) → **POC قراءة فعلية** عبر `payments.getResaleStarGifts` (هدايا حقيقية من Telegram!).
   - **بالتوازي:** طلب مفتاح قراءة فقط من **Portals Partners API** → بناء `adapters/portals.py` (`GET` فقط) → إثبات مقارنة حية بين **Telegram Native** و**Portals**.
   - **بشأن `MRKT API`:** التحقق الرسمي النهائي من توفر API/تفويض مكتوب؛ وإذا لم يتوفر، تطبيق قاعدة `DOC-04` الصريحة وإعادة التفاوض على نطاق `MRKT auto-buy` بدل انتظار مجهول إلى ما لا نهاية!
3. **بناء حلقة المراقبة المستمرة (Worker/Polling Service)** + تحديث `BuyRule`/`GiftIdentity`/`opportunities UI` (`gift_number`, `buy_market`, `reference_markets`, `edit/disable/clone`, `min_roi_pct`, `costs`) + ربط تحويل `TON/STARS/GRAM`.
4. **إثبات المرحلة 4 (شراء محدود حقيقي بحساب Telegram واحد):** بناء `modules/accounts/` + `modules/execution/` (`PurchaseAttempt` + Re-verify + Reconciliation) + ربط `Kill Switch` الفعلي بمحرك الشراء + `modules/ledger/` (`InventoryItem` + بيع يدوي) + `modules/notifications/`.
5. **المرحلة 5:** التوسع إلى 5 حسابات بميزانيات مستقلة بعد نجاح دورة اختبار حساب واحد كاملة (`0` تكرار، `0` تجاوز ميزانية/سقف).

---

## 18. Evidence and File References

- المواصفات: [00_دليل_الحزمة_والاعتماد.pdf](file:///d:/MRKT/docs/00_دليل_الحزمة_والاعتماد.pdf), [01_ميثاق_المشروع_والنطاق.pdf](file:///d:/MRKT/docs/01_ميثاق_المشروع_والنطاق.pdf), [02_وثيقة_متطلبات_النظام_SRS.pdf](file:///d:/MRKT/docs/02_وثيقة_متطلبات_النظام_SRS.pdf), [03_التصميم_المعماري_والتكاملات.pdf](file:///d:/MRKT/docs/03_التصميم_المعماري_والتكاملات.pdf), [04_خطة_التنفيذ_والاختبارات.pdf](file:///d:/MRKT/docs/04_خطة_التنفيذ_والاختبارات.pdf).
- الـ Adapters: [mrkt.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/mrkt.py), [telegram_native.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py), [giftsniper.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/giftsniper.py), [ton_connect.py](file:///d:/MRKT/backend/app/modules/wallets/adapters/ton_connect.py).
- العقود والنماذج والمحركات: [contracts.py](file:///d:/MRKT/backend/app/modules/marketplaces/contracts.py), [simulation.py](file:///d:/MRKT/backend/app/modules/marketplaces/simulation.py), [models.py](file:///d:/MRKT/backend/app/modules/rules/models.py), [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py), [comparison_service.py](file:///d:/MRKT/backend/app/modules/pricing/comparison_service.py), [pricing.py](file:///d:/MRKT/backend/app/api/v1/pricing.py), [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py), [audit.py](file:///d:/MRKT/backend/app/modules/auth/audit.py).
- الواجهة: [opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts), [dashboard.component.ts](file:///d:/MRKT/frontend/src/app/features/dashboard/dashboard.component.ts), [settings.component.ts](file:///d:/MRKT/frontend/src/app/features/settings/settings.component.ts), [wallets.component.ts](file:///d:/MRKT/frontend/src/app/features/wallets/wallets.component.ts), [fx.component.ts](file:///d:/MRKT/frontend/src/app/features/fx/fx.component.ts), [kill-switch.component.ts](file:///d:/MRKT/frontend/src/app/features/kill-switch/kill-switch.component.ts).
- مصفوفة المتطلبات التفصيلية: [PROJECT_IMPLEMENTATION_STATUS.md](file:///d:/MRKT/PROJECT_IMPLEMENTATION_STATUS.md).
