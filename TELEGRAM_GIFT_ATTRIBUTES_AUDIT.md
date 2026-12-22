# TELEGRAM GIFT ATTRIBUTES AUDIT (Telethon Layer 233 / MTProto)

**تاريخ التدقيق:** `2026-12-20`  
**المصدر المفحوص:** مكتبة `Telethon` المثبتة في `backend/.venv` + [telegram_mtproto.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_mtproto.py) + [telegram_native.py](file:///d:/MRKT/backend/app/modules/marketplaces/adapters/telegram_native.py)  
**طرق MTProto المستخدمة:**
- `payments.GetStarGiftsRequest(hash)` → `payments.StarGifts` (`List[StarGift]`)
- `payments.GetResaleStarGiftsRequest(gift_id, offset, limit, ...)` → `payments.ResaleStarGifts` (`List[StarGiftUnique]`, `attributes`, `counters`)

---

## 1. خصائص كائن الهدية الأساسية (`StarGift` و`StarGiftUnique`)

| الاسم الأصلي في Telegram (`Field Name`) | النوع (`TL Type`) | المصدر | المعنى / القيمة | هل يصل حالياً من Telegram؟ | حالة التخزين الحالية في MRKT | القرار |
|---|---|---|---|---|---|---|
| `gift_id` | `int` | `StarGift.id` / `StarGiftUnique.gift_id` | المعرّف الأصلي لمجموعة الهدية في Telegram | نعم | يُلتقط في `raw_metadata` ولا يُحفظ في `gift_collections` | حفظه في `gift_collections.telegram_gift_id` |
| `id` | `int` | `StarGiftUnique.id` | المعرّف الفريد للهدية المرقّاة | نعم | يُلتقط في `raw_metadata` | حفظه في `market_listings.telegram_attributes_json` |
| `title` | `str` | `StarGift.title` / `StarGiftUnique.title` | اسم العرض الأصلي للمجموعة (مثل `Plush Pepe`) | نعم | محفوظ في `gift_collections.name` | الإبقاء عليه مع ربطه بـ `telegram_gift_id` |
| `slug` | `str` | `StarGiftUnique.slug` | المعرّف النصي الفريد (مثل `PlushPepe-1837`) | نعم | محفوظ في `market_listings.external_listing_id` | الإبقاء عليه |
| `num` | `int` | `StarGiftUnique.num` | رقم الهدية التسلسلي | نعم | محفوظ في `market_listings.gift_number` | الإبقاء عليه وتطويره لدعم Multi-Select |
| `sticker` / `DocumentAttributeSticker.alt` | `Document` / `str` | `StarGift.sticker` | الإيموجي الأصلي للهدية من Telegram | نعم (عند جلب `getStarGifts`) | غير محفوظ حالياً | استخراج `alt` وحفظه في `gift_collections.telegram_emoji` |
| `resell_amount` | `Vector<StarsAmount>` | `StarGiftUnique.resell_amount` | سعر إعادة البيع (`StarsAmount` / `StarsTonAmount`) | نعم | محفوظ في `market_listings.price` و`currency` | الإبقاء عليه |
| `resale_ton_only` | `bool` | `StarGiftUnique.resale_ton_only` | البيع بـ TON فقط | نعم | في `raw_metadata` فقط | حفظه كخاصية ديناميكية أصلية |
| `crafted` | `bool` | `StarGiftUnique.crafted` | هدية مصنوعة (Crafted) | نعم | في `raw_metadata` فقط | حفظه كخاصية ديناميكية أصلية |
| `burned` | `bool` | `StarGiftUnique.burned` | هدية محروقة | نعم | يُحوّل إلى `status = UNAVAILABLE` | الإبقاء عليه |
| `require_premium` | `bool` | `StarGiftUnique.require_premium` | يتطلب Premium | نعم | غير محفوظ | حفظه كخاصية ديناميكية أصلية |
| `theme_available` | `bool` | `StarGiftUnique.theme_available` | يدعم ثيم محادثة | نعم | غير محفوظ | حفظه كخاصية ديناميكية أصلية |
| `availability_issued` / `availability_total` | `int` | `StarGiftUnique` | العدد المُصدر والحد الأقصى | نعم | في `raw_metadata` فقط | حفظه للعرض في التفاصيل |
| `value_amount` / `value_currency` / `value_usd_amount` | `int` / `str` | `StarGiftUnique` | القيمة التقديرية الرسمية من Telegram إن وجدت | اختياري | في `raw_metadata` فقط | حفظه إن وُجد دون اختراع |
| `offer_min_stars` | `int` | `StarGiftUnique` | أقل عرض Stars مقبول | اختياري | في `raw_metadata` فقط | حفظه إن وُجد |
| `fees` | — | غير موجود في `StarGiftUnique` | تفصيل رسوم إعادة البيع | **لا يصل من Telegram** | `NULL` في `market_listings.fees` | يبقى `NULL` ولا يُخترع |

---

## 2. خصائص `attributes: List[TypeStarGiftAttribute]` في Telegram

| النوع الأصلي (`TL Constructor`) | المفتاح الأصلي (`attribute_key`) | الحقول الأصلية داخل الكائن | هل يصل من `getResaleStarGifts`؟ | التخزين الحالي | التحديث المطلوب |
|---|---|---|---|---|---|
| `StarGiftAttributeModel` | `Model` | `name: str`, `document: TypeDocument` (`id`, `alt` emoji), `rarity: TypeStarGiftAttributeRarity`, `crafted: bool` | نعم | `gift_identities.model` (الاسم فقط) | حفظ `name`, `document_id`, `emoji` (`alt`), `rarity_permille`, `crafted` |
| `StarGiftAttributeBackdrop` | `Backdrop` | `name: str`, `backdrop_id: int`, `center_color: int`, `edge_color: int`, `pattern_color: int`, `text_color: int`, `rarity` | نعم | `gift_identities.backdrop` (الاسم فقط) | حفظ `name`, `backdrop_id`, `center_color`, `edge_color`, `pattern_color`, `text_color` كـ Hex أصلية من Telegram! |
| `StarGiftAttributePattern` | `Pattern` | `name: str`, `document: TypeDocument` (`id`, `alt` emoji), `rarity` | نعم | `gift_identities.symbol` (الاسم فقط) | الاحتفاظ بالاسم الأصلي `Pattern` (مع الإشارة لـ `symbol` للتوافق) وحفظ `document_id`, `emoji` (`alt`), `rarity` |
| `StarGiftAttributeOriginalDetails` | `OriginalDetails` | `date`, `sender_id`, `recipient_id`, `message` | أحياناً | غير مخزن (لتجنب PII) | حفظ `has_original_details: bool` فقط دون تخزين `sender_id`/`recipient_id` PII |

---

## 3. الفجوات المكتشفة وخطة الإغلاق
1. **تخزين الخصائص الأصلية كاملةً وبطريقة ديناميكية قابلة للتوسع:**
   - إضافة أعمدة على الجداول القائمة عبر Migration عكسية جديدة (دون حذف بيانات `mrkt`):
     - `gift_collections`: `telegram_gift_id` (`BigInteger`, nullable, indexed) و`telegram_emoji` (`String(32)`, nullable).
     - `market_listings`: `telegram_attributes_json` (`Text`, nullable — يحفظ قائمة الخصائص الأصلية المكتشفة من Telegram مع `attribute_key`, `tl_type`, `value`, `telegram_id`, `emoji`, `colors`, `rarity`, `boolean_flags`).
     - `buy_rules`: `criteria_json` (`Text`, nullable — يحفظ شروط Multi-Select الديناميكية لجميع الخصائص المكتشفة بصيغة `{ "collection_ids": [...], "attributes": { "<attribute_key>": ["val1", "val2", ...] } }`، مع الإبقاء على الأعمدة القديمة `collection`, `model`, `backdrop`, `symbol`, `gift_number` متوافقة للوراء!).
2. **استخراج الخصائص الأصلية في `telegram_native.py` و`telegram_mtproto.py`:**
   - توسيع `parse_tl_gift_attributes` و`parse_tl_star_gift_to_listing` لاستخراج `Model` (`document_id`, `emoji`, `rarity`), `Backdrop` (`backdrop_id`, `center_color`, `edge_color`, `pattern_color`, `text_color`, `rarity`), `Pattern` (`document_id`, `emoji`, `rarity`), `OriginalDetails` (`has_original_details`), وخصائص `StarGiftUnique` المنطقية (`resale_ton_only`, `crafted`, `require_premium`, `theme_available`), وحفظها في `MarketListingDTO.raw_attributes` → `market_listings.telegram_attributes_json` + `gift_collections.telegram_gift_id`/`telegram_emoji`!
3. **جلب كتالوج خصائص `Plush Pepe` الحية الموجودة في `mrkt`:**
   - لأن `mrkt` يحتوي بالفعل `106` إدراجاً من `Plush Pepe` قبل هذا التحديث، يعمل `GiftCatalogService` بسلاسة على كل من السجلات الجديدة (التي تحمل `telegram_attributes_json` الكامل) والسجلات الموجودة (بـ `collection`, `model`, `backdrop`, `symbol`, `gift_number`) دون اختراع أي بيانات! وعند أول دورة مراقبة تالية، تُحدّث السجلات تلقائياً بخصائصها الأصلية الكاملة من Telegram!
