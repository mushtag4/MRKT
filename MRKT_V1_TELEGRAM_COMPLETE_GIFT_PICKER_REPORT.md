# MRKT V1 — Telegram-Native Complete Gift Picker Report

**التاريخ:** `2026-12-20`  
**الفرع:** `scope-alignment-cleanup`  
**التدقيق المرجعي:** [TELEGRAM_GIFT_ATTRIBUTES_AUDIT.md](file:///d:/MRKT/TELEGRAM_GIFT_ATTRIBUTES_AUDIT.md)

---

## 1. خصائص Telegram المكتشفة وأسماؤها الأصلية
فُحصت مكتبة `Telethon` (Layer 233) في `backend/.venv` وكائنات `StarGift` و`StarGiftUnique` و`payments.ResaleStarGifts`:
- **خصائص `StarGiftAttribute*` الأصلية:**
  - `Model` (`StarGiftAttributeModel`): `name`, `document.id`, `emoji` (`DocumentAttributeSticker.alt`), `rarity.permille`.
  - `Backdrop` (`StarGiftAttributeBackdrop`): `name`, `backdrop_id`, `center_color`, `edge_color`, `pattern_color`, `text_color` (Hex أصلية), `rarity.permille`.
  - `Pattern` (`StarGiftAttributePattern`): `name`, `document.id`, `emoji` (`DocumentAttributeSticker.alt`), `rarity.permille`.
  - `OriginalDetails` (`StarGiftAttributeOriginalDetails`): `has_original_details` (دون تخزين PII).
- **خصائص `StarGiftUnique` الإضافية:** `gift_id`, `num`, `resale_ton_only`, `crafted`, `require_premium`, `theme_available`.
- **الحقل غير الموجود في المصدر:** `fees` لا يرسله Telegram في `StarGiftUnique` ويبقى `NULL` دون اختراع.

---

## 2. التخزين، Migration (`e3f1a8c4d920`)، والاحتفاظ بالأسماء الأصلية
- أُنشئت Migration عكسية [e3f1a8c4d920_add_telegram_gift_attributes_and_multiselect_rules.py](file:///d:/MRKT/backend/alembic/versions/e3f1a8c4d920_add_telegram_gift_attributes_and_multiselect_rules.py) واختُبرت (`upgrade -> downgrade -> upgrade`) على `mrkt_mig_test_p12` ثم طُبّقت على `mrkt`:
  - `gift_collections`: `telegram_gift_id`, `telegram_emoji`.
  - `market_listings`: `telegram_attributes_json`.
  - `buy_rules`: `criteria_json` (يخزن `{ "collection_ids": [...], "attribute_filters": { "<key>": [...] } }` مع الحفاظ على توافق القواعد القديمة).
- حُدّث [telegram_native.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py) و[repository.py](file:///d:/MRKT/backend/app/modules/listings/repository.py) لاستخراج وتخزين جميع الخصائص الأصلية والألوان والإيموجيات تلقائياً عند كل دورة جلب.

---

## 3. Multi-Select في Backend وRule Engine وFrontend (دون قائمة ثابتة)
- **Backend:**
  - `GET /api/v1/opportunities/gift-catalog` ([catalog_service.py](file:///d:/MRKT/backend/app/modules/listings/catalog_service.py) + [opportunities.py](file:///d:/MRKT/backend/app/api/v1/opportunities.py)) يكتشف ديناميكياً كل خاصية موجودة في الإدراجات الحية ويعيدها ضمن `attributes[]` بأسمائها الأصلية وأنواعها وألوانها وإيموجياتها.
  - [engine.py](file:///d:/MRKT/backend/app/modules/rules/engine.py) يطبّق منطق **`OR` داخل الخاصية الواحدة** و**`AND` بين الخصائص المختلفة** على جميع الخصائص المكتشفة.
- **Frontend Mobile-First ([opportunities.component.ts](file:///d:/MRKT/frontend/src/app/features/opportunities/opportunities.component.ts)):**
  - شبكة هدايا متعددة الاختيار (`repeat(2, 1fr)` على الهاتف → `3` على التابلت → `4` على الديسكتوب) مع البحث، عداد المحدد، `تحديد الكل`، و`مسح التحديد`.
  - توليد أقسام الخصائص ديناميكياً من `catalog()?.attributes` دون أي قائمة خصائص ثابتة، مع شرائح قابلة للفتح والبحث ومؤشرات الألوان والإيموجيات الأصلية.

---

## 4. نتائج الاختبارات والتحقق
- **Backend (`pytest` على `mrkt_mig_test_p12`):** `19 passed, 0 failed` (بما فيها اختبارات استخراج `StarGiftUnique` / `StarGiftAttribute*` و`OR`/`AND` Multi-Select).
- **Frontend (`Vitest`):** `4 test files, 25 passed`.
- **Frontend (`ng build`):** `BUILD_EXIT=0`.
- **التحقق الحي على `mrkt` (`e3f1a8c4d920`):** `GET /api/v1/opportunities/gift-catalog?source_code=telegram_native` أعاد `Plush Pepe` (`106` إدراج) و`attributes`: `Model` (`38`), `Backdrop` (`48`), `Pattern` (`87`), `num` (`106`) مع `floor_price=8999.000000000 TON` و`missing_fields=['fees']`.
- *(الفحص البصري التفاعلي في Chrome متوقف عند شاشة `/login?returnUrl=%2Fopportunities` بانتظار تسجيل الدخول اليدوي لحساب `ADMIN`).*
