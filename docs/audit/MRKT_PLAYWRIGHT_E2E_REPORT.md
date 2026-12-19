# MRKT — Live Browser E2E Audit Report

**تاريخ التنفيذ:** `2026-12-18`  
**الأداة:** Chrome Browser Subagent (DevTools live inspection)  
**البيئة:** Angular `http://127.0.0.1:4200` + FastAPI `http://127.0.0.1:8000` + PostgreSQL 16 + Redis 7  
**المستخدم:** `mrkt_audit_admin` (`ADMIN`) — حساب مؤقت معزول  
**التسجيلات:** `recording.mp4`, `recording_2.mp4`, `recording_3.mp4` في مجلد artifacts للمحادثة.

---

## 1. نتائج التنقل عبر جميع المسارات (12 سيناريو)
| ID | المسار / السيناريو | النتيجة | HTTP / الملاحظات |
|---|---|---|---|
| `E2E-01` | `/` (غير مسجّل) | **PASS** | إعادة توجيه إلى `/login?returnUrl=%2Fdashboard`، RTL عربي سليم |
| `E2E-02` | تسجيل الدخول (`mrkt_audit_admin`) | **PASS** | `POST /api/v1/auth/login` -> `200`، انتقال إلى `/dashboard` |
| `E2E-03` | `/dashboard` | **PASS** | جميع الطلبات `200`، عرض `MOCK MODE` ومصادر `mock_alpha`/`mock_beta` |
| `E2E-04` | `/listings` | **PASS** | `GET /api/v1/listings` -> `200`، الفلاتر وحالة الفراغ سليمة |
| `E2E-05` | `/floors` | **PASS** | `GET /api/v1/pricing/floors` -> `200`، عدّاد استبعاد القديم (`4`) ظاهر |
| `E2E-06` | `/comparison` | **PASS** | `GET /api/v1/listings` -> `200`، زر الإرسال معطل حتى اختيار عرض |
| `E2E-07` | `/history` | **PASS** | `GET /api/v1/listings` -> `200`، النموذج سليم |
| `E2E-08` | `/opportunities` | **PASS** | جميع الطلبات الـ 4 -> `200`، لافتة Dry-run واضحة |
| `E2E-09` | `/monitoring` | **PASS (تم إصلاح Bug)** | كانت قائمة الحالة تستخدم `SUCCESS` بدل `SUCCEEDED` — **تم الإصلاح** |
| `E2E-10` | `/wallets` (حالة فارغة + تحديث) | **PASS** | `GET /api/v1/wallets/ton/` -> `200 {"items":[]}`، لا توجد محافظ وهمية، لافتة الأمان و5 KPIs |
| `E2E-11` | `/settings` | **PASS** | تفضيلات العرض المحلية تعمل (ملاحظة نصية قديمة: `نطاق المرحلة الرابعة:`) |
| `E2E-12` | تسجيل الخروج وحماية `/wallets` | **PASS** | Redirect إلى `/login?returnUrl=%2Fwallets` عند الدخول غير المصرح |

## 2. اختبار التجاوب على المقاسات الأربعة (`/wallets`)
| المقاس | `scrollWidth / clientWidth` | overflow أفقي | الملاحظات |
|---|---|---|---|
| `1440×900` (Desktop) | `1440 / 1440` | لا | تخطيط RTL نظيف؛ صف KPIs يلتف `4 + 1` |
| `1024×768` | `1011 / 1011` | لا | التفاف منظم للأزرار؛ KPIs `3 + 2` |
| `768×1024` (Tablet) | `768 / 768` | لا | Sidebar يتحول لزر `القائمة`؛ الشريط العلوي في صف واحد |
| `390×844` (Mobile) | `390 / 390` | لا | تم اكتشاف فيض عمودي في `.topbar` بسبب `height: 60px` — **تم الإصلاح في `app.scss` (`min-height: 60px; flex-wrap: wrap;`)** |

## 3. أخطاء Console / Network الملاحظة
- `POST /api/v1/auth/refresh` -> `403` عند تحميل `/login` دون جلسة (ضوضاء متوقعة من التحقق المسبق للجلسة).
- `https://analytics.ton.org/events` -> `ERR_BLOCKED_BY_CLIENT` وبعض جسور SSE الخارجية (`bridge.stower.money`, `ton-connect-bridge.echooo.link`) تعطي أخطاء اتصال/CORS خارج سيطرة التطبيق.
- `Live Tonkeeper E2E`: **BLOCKED** (يتطلب Staging HTTPS ومطابقة `TONCONNECT_EXPECTED_DOMAIN`).
