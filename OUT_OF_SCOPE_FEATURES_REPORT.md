# MRKT — Out-of-Scope Features Removal & Isolation Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**نقطة الانطلاق:** `d40b3843b02513bc5a9458a643ab159d22d048a5` (`phase-01-telegram-native-poc`)

---

## 1. الوظائف التي أُزيلت من التشغيل الفعلي لنسخة V1

| الميزة / المكون المستبعد | الإجراء المنفذ في `scope-alignment-cleanup` | الملفات المتأثرة | حالة DB / البقايا المشتركة |
|---|---|---|---|
| **إدارة الصرف والعملات اليدوية (`YER`/`USD`/`SAR` — Phase 11/12/P13-01)** | فُصل `fx_router` بالكامل من [router.py](file:///d:/MRKT/backend/app/api/v1/router.py) (فأصبحت مسارات `/api/v1/fx/*` غير متاحة وتعيد `404`)، وأُزيلت شاشة `/fx` وروابطها في القائمة الجانبية وخدمات [mrkt-api.service.ts](file:///d:/MRKT/frontend/src/app/core/services/mrkt-api.service.ts) وحُذفت ملفات واجهة واختبارات FX (`features/fx/`, `fx.models.ts`, `fx.component.spec.ts`). | `router.py`, `app.ts`, `app.routes.ts`, `mrkt-api.service.ts`, حذف `fx` UI/spec | بقيت جداول `fx_rate_snapshots` و`fx_transaction_links` وملفات Backend التاريخية غير متصلة بالواجهة/الراوتر احترامًا لبوابات الموافقة وعدم كسر الهجرات. |
| **إدارة محافظ TON Connect الخارجية (`Phase 08`)** | فُصل `ton_wallets_router` بالكامل من [router.py](file:///d:/MRKT/backend/app/api/v1/router.py) (مسارات `/api/v1/wallets/ton/*` تعيد `404`)، وأُزيلت شاشة `/wallets` وروابطها وحُذفت ملفات واجهة واختبارات TON Connect (`features/wallets/`, `ton-connect.service.ts`, `ton-wallet.models.ts`, `wallets.component.spec.ts`, `ton-connect.service.spec.ts`, `ton-wallets-api.spec.ts`). | `router.py`, `app.ts`, `app.routes.ts`, `mrkt-api.service.ts`, حذف `wallets` UI/spec | بقيت `linked_ton_wallets` و`wallets/models.py` دون حذف مدمر بانتظار موافقة مستقلة على أي تنظيف DB لاحق. |
| **المحافظ الداخلية / `TREASURY` Keeper / `BUY_WALLET` والأرصدة الافتراضية** | أُزيلت مسارات `GET/POST /api/v1/opportunities/wallets` من [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py) (تعيد `404`)، وأُزيلت واجهة إنشاء/عرض المحافظ الافتراضية وخيار `TREASURY` والأرصدة المتبقية من [opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts) و[market.models.ts](file:///d:/MRKT/frontend/src/app/core/models/market.models.ts) (`SimulatedWalletItem`) و[mrkt-api.service.ts](file:///d:/MRKT/frontend/src/app/core/services/mrkt-api.service.ts). | `opportunities.py`, `opportunities.component.ts`, `market.models.ts`, `mrkt-api.service.ts`, `test_phase_06_rules.py` | حُوفظ على جدول `simulated_wallets` في DB دون تعديل لتبعية FK `BuyRule.wallet_id -> simulated_wallets.id`، واستُعيض تشغيلياً بربط داخلي مخفي (`__v1_rule_anchor_*`). |
| **التبعية المدمجة في حساب تحويل عملات الهدايا** | فُصل [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) و[engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py) بالكامل عن استيراد `fx_contracts.py` (الخاصة بـ `YER/SANA_A/ADEN`)، واقتصر [fx.py](file:///d:/MRKT/backend/app/modules/pricing/fx.py) على تحويل عملات الهدايا (`TON`, `STARS`, `GRAM`) بسعر موثق فقط. | `pricing/fx.py`, `rules/engine.py` | مستقل تماماً عن أي صرف عملات ورقية أو محاسبة داخلية. |
| **البيع التلقائي / التحويلات المالية / الإيداع والسحب** | غير متوفرة لا في Backend ولا في Frontend؛ والبيع المعتمد في V1 يدوي فقط. | لا يوجد كود تشغيلي لها | لم تُنشأ أي أنظمة مالية داخل `accounts/`, `execution/`, `ledger/`, `notifications/`. |

---

## 2. العناصر المؤجلة لقرار المالك (Mandatory Approval Gates)

التزاماً بقواعد التوقف قبل تعديل المخطط أو الحذف:
1. **إسقاط FK `BuyRule.wallet_id -> simulated_wallets.id` و`DryRunOpportunity.wallet_id`:** يتطلب Migration مستقلة بعد اعتماد ربط القواعد بحسابات Telegram المستقلة في Phase 1.4.
2. **إضافة عمود `gift_number` لجدول `buy_rules`:** يتطلب Migration جديدة (الجدول الحالي يدعم `collection`, `model`, `backdrop`, `symbol` فقط بينما `gift_identities` تدعم `gift_number`).
3. **حذف الجداول التاريخية غير التشغيلية (`simulated_wallets`, `linked_ton_wallets`, `fx_rate_snapshots`, `fx_transaction_links`) وملفات Backend المؤرشفة (`api/v1/{fx,ton_wallets}.py`, `pricing/fx_{cache,contracts,health,registry,service}.py`, `wallets/*`, والاختبارات الخاصة بها):** يتطلب موافقة صريحة على Migration/حذف الجداول واختبارات الترحيل.
