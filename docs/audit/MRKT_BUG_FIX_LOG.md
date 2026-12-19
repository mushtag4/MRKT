# MRKT — Bug & Auto-Fix Log

| المعرّف | الخطورة | الملف والسطر | السبب الجذري | الإصلاح المنفذ | التحقق |
|---|---|---|---|---|---|
| `BUG-01` | **MEDIUM** | `frontend/src/app/app.scss:120-133` | `.topbar` كان بارتفاع ثابت `height: 60px` ودون `flex-wrap: wrap`، مما سبب فيضًا عموديًا وتداخلًا مع عنوان الصفحة على شاشة الجوال `390×844`. | تحويله إلى `min-height: 60px; flex-wrap: wrap; padding: 0.6rem 1.35rem;` و`padding: 0.6rem 1rem;` تحت `900px`. | `ng test` + `ng build` + `tsc` |
| `BUG-02` | **LOW** | `frontend/src/app/features/monitoring/monitoring.component.ts:109` | خيار تصفية الحالة في جدول `Ingestion Runs` كان `SUCCESS` بينما Backend يعيد `SUCCEEDED`. | تحديث القيمة والنص إلى `SUCCEEDED`. | `ng test` + `ng build` + `tsc` |

## ملاحظات لم تُعدّل تلقائيًا (تحتاج قرارًا أو خارج نطاق الإصلاح الآمن)
- `SEC-01`: حسابات اختبار قديمة في قاعدة بيانات التطوير (`rlapi_operator_*`, `rlapi_analyst_*`) — لم تُحذف احترامًا لقيد عدم حذف بيانات البيئة.
- `UX-01`: استدعاء `auth/refresh` عند الدخول دون جلسة يعطي `403` في Console.
- `UX-02`: تحذيرات `analytics.ton.org` وجسور SSE الخارجية داخل `@tonconnect/ui`.
- `BLD-01`: تحذير CSS Budget في `wallets.component.ts` (`4.62 kB` vs `4.00 kB`).
