# MRKT V1 — Production Adoption & Real Database Deployment Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**الحالة النهائية:** **معتمد ومطبق فعلياً على قاعدة البيانات الرئيسية `mrkt` ويعمل مع Backend وFrontend الحقيقيين**

---

## 1. Git Commit & Push
- **الفرع:** `scope-alignment-cleanup` (لم يُعدّل الفرع الأصلي `phase-01-telegram-native-poc`).
- **رسالة الـ Commit:** `feat: finalize MRKT V1 architecture and database alignment`
- **Commit SHA:** `d06599168d3fdb5dabcb6793ccaf3b60eefc2787` (`63 files changed`)
- **Remote Push:** رُفع إلى `origin/scope-alignment-cleanup`؛ تطابَق `Local HEAD == Remote HEAD` عند `d06599168d3fdb5dabcb6793ccaf3b60eefc2787`.

---

## 2. النسخة الاحتياطية لقاعدة البيانات الرئيسية (`mrkt`)
- **ملف النسخة الاحتياطية:** `D:\MRKT_BACKUPS\mrkt_pre_v1_b4d2e8f1c903_20261220.dump` (`81,371` bytes)
- **التحقق من القابلية للاستعادة:** تم التحقق عبر `pg_restore --list` بنجاح (`EXIT=0`) قبل تنفيذ أي Migration.

---

## 3. تطبيق Migration على قاعدة البيانات الرئيسية `mrkt`
- **الإصدار السابق:** `b4d2e8f1c903` (`19` جدولاً)
- **سلسلة الترقية المطبقة:**
  1. `b4d2e8f1c903 -> c7e4a9d2f105` (`add telegram_monitor_states, telegram_poll_cycles, and telegram_poll_pages`)
  2. `c7e4a9d2f105 -> d9a4c3e2b810` (`V1 Scope Alignment & Database Architecture Cleanup`)
- **الإصدار الحالي:** `d9a4c3e2b810 (head)`

---

## 4. الجداول والعلاقات النهائية في `mrkt`
- **عدد الجداول النهائي:** `22` جدولاً في مخطط `public` (`36` قيد Foreign Key).
- **الجداول المُضافة:** `telegram_monitor_states`، `telegram_poll_cycles`، `telegram_poll_pages`، `telegram_accounts`، `buy_rule_accounts`، `purchase_records`، `gift_ownerships`.
- **الجداول المُعدّلة:** `buy_rules` (+`gift_number`، -`wallet_id`)، `dry_run_opportunities` (-`wallet_id`، +`selected_account_id`).
- **الجداول المُزالة (خارج نطاق V1):** `simulated_wallets`، `linked_ton_wallets`، `fx_rate_snapshots`، `fx_transaction_links`.

---

## 5. حالة البيانات قبل Migration وبعدها في `mrkt`
| الجدول | قبل Migration | بعد Migration | الملاحظة |
|---|---|---|---|
| `users` | `2` | `2` | محفوظ بالكامل (`OPERATOR` + `ANALYST`) |
| `roles` | `4` | `4` | محفوظ بالكامل |
| `market_data_sources` | `2` | `2` | محفوظ بالكامل |
| `ingestion_runs` | `6` | `6` | محفوظ بالكامل |
| `gift_collections` | `6` | `6` | محفوظ بالكامل |
| `gift_identities` | `6` | `6` | محفوظ بالكامل |
| `market_listings` | `12` | `12` | محفوظ بالكامل |
| `price_observations` | `13` | `13` | محفوظ بالكامل |
| `security_audit_logs` | `2` | `2` | محفوظ بالكامل |
| `telegram_accounts` | — | `0` | جاهز لاستقبال حسابات Telegram الحقيقية |
| `buy_rules` / `buy_rule_accounts` | `0` / — | `0` / `0` | جاهز لقواعد V1 بدون محافظ افتراضية |
| `dry_run_opportunities` | `0` | `0` | نظيف بدون تبعية `wallet_id` |
| `purchase_records` / `gift_ownerships` | — | `0` / `0` | جاهز لتسجيل المشتريات والملكية |
- **سجلات يتيمة (Orphan Records):** `0` في جميع الجداول المفحوصة (`buy_rules`, `dry_run_opportunities`, `market_listings`, `price_observations`).

---

## 6. اتصال Backend الفعلي بقاعدة الإنتاج
- يعمل خادم FastAPI/Uvicorn على `http://127.0.0.1:8000` (`--workers 1`) متصلاً مباشرة بقاعدة `localhost:5432/mrkt` (وليس بقاعدة الاختبار).
- `GET http://127.0.0.1:8000/api/v1/health` → `200 OK` (`{"status":"ok","service":"MRKT","environment":"development","checks":{"database":"ok","redis":"ok"}}`).
- **فحوصات المسارات الحية على `mrkt`:**
  - `GET /api/v1/telegram-accounts` بدون توثيق → `401` (المصادقة مفعلة).
  - `GET /api/v1/fx/snapshots`، `GET /api/v1/wallets/ton/`، `GET /api/v1/opportunities/wallets` → `404` (المسارات الخارجة عن النطاق غير متاحة).
  - `GET /api/v1/telegram-accounts`، `/api/v1/opportunities/rules`، `/api/v1/opportunities`، `/api/v1/purchases`، `/api/v1/ownerships` (بتوثيق `OPERATOR`) → `200` (قوائم فارغة دون أي بيانات وهمية أو أرصدة افتراضية).
  - `GET /api/v1/listings?include_mock=false` → `200` (`total: 0`؛ لا تتسرب أي بيانات Mock إلى استعلامات الإنتاج الحية).

---

## 7. حالة Frontend الفعلي (`http://localhost:4200`)
- يعمل Angular Dev Server على `http://localhost:4200/`.
- تم التحقق عبر متصفح Chrome الحي:
  - تحميل `/login?returnUrl=%2Fdashboard` بعنوان `MRKT — مراقبة وتحليل سوق هدايا تيليجرام` دون أي أخطاء JS غير معالجة.
  - نجاح اتصال الواجهة بـ `GET http://127.0.0.1:8000/api/v1/health` (`200 OK`).
  - المسارات الجديدة `/telegram-accounts` و`/purchases` محمية بـ AuthGuard وتوجه إلى `/login?returnUrl=...` دون أي أخطاء `404` أو أعطال توجيه.

---

## 8. نتائج الاختبارات والبناء
- **Backend (`pytest` على قاعدة الاختبار المعزولة `mrkt_mig_test_p12`):** `95 passed, 0 failed` (`12` ملف اختبار).
- **Frontend (`Vitest`):** `4 test files, 25 tests passed`.
- **Frontend (`ng build`):** نجح بالكامل (`EXIT=0`).

---

## 9. التكاملات غير الجاهزة بعد (خارج الإطلاق الحالي أو مقفلة أمانياً)
1. **تكامل الشراء الحقيقي (`PurchaseExecutorProtocol`):** مقفل عمداً (`IntegrationNotApprovedError`) حتى يتوفر مسار شراء رسمي ومصرح به ومُثبت.
2. **MRKT API (`FR-06`):** `BLOCKED` بانتظار التفويض الرسمي ومفاتيح API.
3. **Portals Partners API (`FR-08`):** ينتظر مفتاح القراءة فقط لتفعيل المقارنة الحية.
4. **حساب `ADMIN` في `mrkt`:** قاعدة `mrkt` تحتوي حالياً مستخدمي `OPERATOR` و`ANALYST` (`users=2`)؛ يمكن إنشاء حساب `ADMIN` عند الحاجة عبر سكربت `bootstrap` دون أي بيانات وهمية.
