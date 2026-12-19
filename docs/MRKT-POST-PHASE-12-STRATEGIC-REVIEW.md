# MRKT — Post-Phase 12 Strategic Review

**تاريخ المراجعة:** `2026-12-19`  
**الحالة:** **`PHASE 12 = COMPLETED & ACCEPTED`** | **`PHASE 13 = APPROVED / READY FOR IMPLEMENTATION`** *(رهنًا ببوابات الأمان وتصريح التنفيذ المستقل — [PHASE-13-FINAL-EXECUTION-PLAN.md](file:///d:/MRKT/docs/PHASE-13-FINAL-EXECUTION-PLAN.md))*  
**خط الأساس:** `master` @ `6e3c26d` | Alembic head: `b4d2e8f1c903 (head)` | Backend Final Acceptance: **`163 passed, 0 failed, 0 skipped`**

---

## 1. الوضع الحقيقي للمستودع والبيئة
- **تغييرات غير `committed`:** جميع أعمال Phases 08–12 (بما فيها `a91c2e4b7d01` و`b4d2e8f1c903` وواجهة TON Wallet) موجودة وسليمة في working tree لكنها لم تُرفع بعد.
- **قواعد البيانات:** قاعدة الاختبار المعزولة `mrkt_mig_test_p12` عند `b4d2e8f1c903 (head)`؛ قاعدة التطوير `mrkt` ما زالت عند `a91c2e4b7d01`.
- **المجلدات الفارغة فعليًا في Backend:** `accounts/`, `execution/`, `ledger/`, `notifications/` (لا تحتوي أي كود تنفيذي بعد).
- **فجوات Angular UI:** لا توجد واجهة بعد لـ `/api/v1/fx/*` (Phase 12) ولا لـ `Kill Switch` (`FR-29`) ولا للإشعارات أو المخزون.

---

## 2. تصنيف جميع الأعمال المتبقية حسب الأولوية
| العمل / الميزة | الأولوية | القيمة التجارية | التعقيد | محلي بالكامل؟ | يحتاج مفتاح/وصول خارجي؟ | الاعتمادية / العائق |
|---|---|---|---|---|---|---|
| **`MRKT API` Primary Integration (`FR-06`)** | **`CRITICAL`** | عالية جدًا | مرتفع | لا | **نعم (`BLOCKED`)** | `DEC-10-01`: لا يوجد API رسمي/تفويض مكتوب |
| **`FX Management & Manual Audited Entry UI`** | **`HIGH`** | عالية | متوسط | **نعم** | لا | Backend جاهز (`Phase 12`) |
| **`Global Kill Switch UI` (`FR-29`)** | **`HIGH`** | عالية (أمان) | منخفض | **نعم** | لا | Backend جاهز (`Phase 09`) |
| **`OFFICIAL_RATE` Live Provider (`DEC-10-07`)** | **`HIGH`** | عالية | منخفض–متوسط | لا | **نعم (`NOT APPROVED`)** | اختيار المالك للمزود النهائي |
| **`Notifications & Value Alerts` (`FR-24`, `FR-27`, `IN_APP`)** | **`HIGH`** | متوسطة–عالية | متوسط | **نعم** | لا (للـ `IN_APP`) | يحتاج `modules/notifications/` |
| **`Inventory & Manual Resale` (`FR-25`, `FR-26`)** | **`HIGH`** | عالية | متوسط | **نعم** | لا | يحتاج `modules/ledger/` |
| **`Telegram MTProto` (`FR-07`)** | **`HIGH`** | عالية (مساند) | مرتفع | لا | **نعم (`BLOCKED`)** | `api_id`/`api_hash` وجلسة مصرح بها |
| **`Telegram Accounts (5) & QR Login` (`FR-17`, `FR-18`)** | **`MEDIUM`** | متوسطة–عالية | مرتفع | جزئيًا | **نعم** (لاختبار حي) | `NFR-01` تشفير الجلسات + MTProto |
| **`Portals Read-Only Integration` (`FR-08`)** | **`MEDIUM`** | متوسطة | منخفض–متوسط | لا | **نعم (`BLOCKED`)** | مفتاح Partners API قراءة فقط |
| **`Execution Coordinator & Reconciliation` (`FR-20`–`FR-23`)** | **`CRITICAL`** (لاحقًا) | عالية جدًا | عالٍ جدًا | لا | **نعم** | يتطلب `MRKT API` / `MTProto` أولًا |
| **`Treasury + 5 Purchase Wallets` (`DEC-10-05`, `FR-19`)** | **`CRITICAL`** (لاحقًا) | عالية جدًا | مرتفع | جزئيًا | **نعم** (للتمويل الحي) | مرتبط بـ `Execution Coordinator` |
| **`Tonkeeper Staging HTTPS` (`P10.5`)** | **`MEDIUM`** | متوسطة | منخفض | لا | **نعم** (نطاق HTTPS) | مطابقة `TONCONNECT_EXPECTED_DOMAIN` |
| **تحسينات UX (CSS `wallets.component.ts`, `auth/refresh`)** | **`LOW`** | منخفضة | منخفض | **نعم** | لا | غير مانع |
| **عزل DB اختبار دائمة + تنظيف حسابات قديمة** | **`MEDIUM`** | متوسطة | منخفض | **نعم** | لا | موافقة المالك |

---

## 3. التوصية الاستراتيجية
اعتماد **Phase 13 — Operational Control Plane, Notifications & Inventory Foundation** لأنها تقدم أعلى عائد عملي وأمني محلي **دون انتظار أي طرف خارجي**، وتحفظ **`MRKT API = Primary Integration`** دون المساس بأي قرار معتمد (`DEC-10-01`–`DEC-12-03`).

**مؤكد:** لم يُعدّل أي كود Backend أو Frontend، ولم تُنشأ أي Migration، ولم تبدأ Phase 13، ولم يُنفّذ `commit` أو `push`.
