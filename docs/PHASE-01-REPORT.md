# تقرير المرحلة الأولى — PHASE-01-REPORT

**المشروع:** MRKT — منصة اقتناص ومقارنة هدايا تيليجرام  
**المسار الجذري:** `D:\MRKT`  
**تاريخ التقرير:** 17 ديسمبر 2026  

---

## 1. ملخص تحليل الوثائق (DOC-00 إلى DOC-04)

تمت قراءة ومراجعة ملفات PDF المرجعية (`00_دليل_الحزمة_والاعتماد.pdf` إلى `04_خطة_التنفيذ_والاختبارات.pdf`) واستخلاص الأسس التالية:
- **فكرة النظام ونطاق V1:** منصة ويب مستقلة (وليست Telegram Bot) لمراقبة ومقارنة أسعار الهدايا القابلة للتداول (`Collectible Gifts`) وتنفيذ الشراء وفق قواعد محددة مسبقاً. يشمل V1: `Telegram Native` عبر `MTProto`، و`MRKT` (بشرط إثبات وجود واجهة تكامل رسمية/مسموحة)، و`Portals` بوضع قراءة ومقارنة فقط دون شراء، مع إبقاء البيع يدوياً في V1.
- **الأدوار والصلاحيات:** مدير المنصة، مشغل الاقتناص، محاسب/مراجع، وقارئ، مع فصل صلاحيات التشغيل عن أسرار الحسابات وسجل تدقيق غير قابل للتعديل من المستخدم العادي.
- **التصميم المعماري:** Modular Monolith يعتمد موصلات مستقلة لكل سوق (`Market Connectors`)، مع طبقة توحيد المواصفات (`Listing Normalizer`)، وتجميع الأسعار (`Price Aggregator`)، وتحويل العملات (`FX / Currency Service`)، ومحرك القواعد (`Rules Engine`)، ومنسق التنفيذ (`Execution Coordinator`) مع أقفال منع التكرار (`idempotency locks`)، وخدمة التسوية (`Reconciliation`)، وسجل التدقيق والمحاسبة (`Audit & Ledger`)، وخدمة الإشعارات (`Notification Service`).
- **القيود والمخاطر الحرجة:** عدم وجود دليل عام رسمي حتى الآن لواجهة شراء آلي في `MRKT`، وعدم افتراض قدرة `Keeper / TON Connect` على التوقيع الآلي غير التفاعلي من الخادم، وحظر استخدام أي APIs غير رسمية أو تخزين `Seed Phrase` / `Private Key` أو تجاوز حدود الطلبات.

---

## 2. ما تم إنجازه في هذه المرحلة

1. **إعداد الجذر والأمان:**
   - تحديث `.gitignore` لاستثناء `.env` و`.env.*` (مع إبقاء `.env.example`)، والأسرار، وملفات جلسات Telegram (`*.session`)، و`.venv/`، و`node_modules/`، و`dist/`، و`.angular/`.
   - إنشاء `.env.example` بقيم تطوير محلية افتراضية خالية من أي أسرار أو كلمات مرور حقيقية.
   - تحديث `README.md` بتعليمات التشغيل والاختبار الكاملة عبر Windows PowerShell.
2. **البنية التحتية المحلية (`infra/`):**
   - إنشاء `infra/docker-compose.yml` لتشغيل `postgres:16-alpine` و`redis:7-alpine` مع `healthcheck` وحجوم تخزين دائمة (`postgres_data`, `redis_data`).
3. **تطبيق Backend (`backend/`):**
   - تهيئة مشروع FastAPI بنمط **Modular Monolith**.
   - إعداد `Settings` عبر `pydantic-settings` لقراءة متغيرات البيئة وإعداد CORS للتطوير المحلي فقط (`http://localhost:4200` و`http://127.0.0.1:4200`).
   - تجهيز SQLAlchemy (`Base`, `engine`, `SessionLocal`, `get_db`) وعميل Redis (`get_redis_client`).
   - تهيئة Alembic (`alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/.gitkeep`) لقراءة `DATABASE_URL` ديناميكياً من الإعدادات.
   - إنشاء نقطة الفحص `GET /api/v1/health` التي تتحقق فعلياً من اتصال PostgreSQL (`SELECT 1`) وRedis (`PING`).
   - إنشاء هيكل الوحدات المستقلة (`app/modules/*`) دون منطق وهمي:
     `auth`, `users`, `accounts`, `wallets`, `marketplaces`, `gifts`, `listings`, `pricing`, `rules`, `execution`, `ledger`, `notifications`.
   - إنشاء اختبارات Pytest أولية لنقطة الصحة وCORS في `backend/tests/test_health.py`.
4. **تطبيق Frontend (`frontend/`):**
   - تهيئة مشروع Angular 21 + TypeScript (SCSS، Routing، بدون SSR) داخل `frontend/`.

---

## 3. الملفات والمجلدات التي أُنشئت أو عُدّلت

- الجذر `D:\MRKT\`:
  - `.gitignore`
  - `.env.example`
  - `README.md`
- البنية التحتية `D:\MRKT\infra\`:
  - `docker-compose.yml`
- الخلفية `D:\MRKT\backend\`:
  - `requirements.txt`
  - `alembic.ini`
  - `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/.gitkeep`
  - `app/__init__.py`, `app/main.py`
  - `app/core/__init__.py`, `app/core/config.py`, `app/core/database.py`, `app/core/redis.py`
  - `app/api/__init__.py`, `app/api/v1/__init__.py`, `app/api/v1/router.py`, `app/api/v1/health.py`
  - `app/modules/__init__.py` وحزم الوحدات الاثنتي عشرة (`auth`, `users`, `accounts`, `wallets`, `marketplaces`, `gifts`, `listings`, `pricing`, `rules`, `execution`, `ledger`, `notifications`)
  - `tests/__init__.py`, `tests/conftest.py`, `tests/test_health.py`
- الواجهة الأمامية `D:\MRKT\frontend\`:
  - هيكل مشروع Angular 21 القياسي (`angular.json`, `package.json`, `tsconfig*.json`, `src/*`, `public/*`)
- التوثيق `D:\MRKT\docs\`:
  - `PHASE-01-REPORT.md` (دون المساس بملفات PDF المرجعية)

---

## 4. إصدارات التقنيات المستخدمة

| المكون | الإصدار الفعلي |
|---|---|
| Node.js | `v22.18.0` |
| npm | `10.9.3` |
| Angular CLI / Core | `21.1.1` / `^21.1.0` |
| TypeScript | `~5.9.2` |
| Python | `3.13.7` |
| FastAPI | `0.168.1` |
| Uvicorn | `0.58.0` |
| SQLAlchemy | `2.1.10` |
| Alembic | `1.20.1` |
| psycopg (binary) | `3.3.10` |
| redis-py | `5.3.1` |
| Pytest | `8.4.2` |
| Docker Engine | `29.0.1` |
| Docker Compose | `v2.40.3-desktop.1` |
| PostgreSQL (Container) | `postgres:16-alpine` |
| Redis (Container) | `redis:7-alpine` |

---

## 5. نتائج الاختبارات الفعلية

1. **Docker Compose (PostgreSQL & Redis):**
   - `mrkt-postgres`: `Up (healthy)` — `pg_isready` أعاد `accepting connections`.
   - `mrkt-redis`: `Up (healthy)` — `redis-cli ping` أعاد `PONG`.
2. **Alembic:**
   - `.\.venv\Scripts\alembic.exe current` نجح وتعرّف على `PostgresqlImpl` دون أخطاء اتصال.
3. **Pytest (`backend/tests/test_health.py`):**
   - النتيجة: `2 passed, 1 warning in 0.14s` (`test_health_endpoint_returns_service_status` و`test_health_endpoint_cors_header_for_local_angular`).
4. **اختبار نقطة الصحة الحية (`GET http://127.0.0.1:8000/api/v1/health`):**
   - الاستجابة: `200 OK` مع JSON:
     - `status`: `"ok"`
     - `service`: `"MRKT"`
     - `environment`: `"development"`
     - `checks.database`: `"ok"`
     - `checks.redis`: `"ok"`
5. **بناء Angular (`frontend/`):**
   - `npx ng build` اكتمل بنجاح خلال `16.818 seconds` وأنتج مخرجات البناء في `D:\MRKT\frontend\dist\mrkt-frontend`.

---

## 6. أوامر تشغيل المشروع (Windows PowerShell)

```powershell
# 1. إعداد متغيرات البيئة (من D:\MRKT)
Copy-Item .env.example .env

# 2. تشغيل PostgreSQL وRedis
docker compose -f infra/docker-compose.yml up -d

# 3. تشغيل Backend (من D:\MRKT\backend)
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 4. تشغيل اختبارات Backend (من D:\MRKT\backend)
pytest -v

# 5. تشغيل أو بناء Frontend (من D:\MRKT\frontend)
npm start
npm run build
```

---

## 7. المشكلات التي لم تُحل / ملاحظات التنفيذ

- **عدم توليد `frontend/package-lock.json`:** واجه `npm@10.9.3` خطأً معروفاً في شجرة الاعتماديات (`Cannot read properties of null (reading 'edgesOut')`) مع حزم `vitest` الافتراضية؛ تم تثبيت الحزم باستخدام `--legacy-peer-deps` ونجح `ng build`، لكن يُنصح لاحقاً بتثبيت/ترقية `npm` أو توليد `package-lock.json` نظيف قبل اعتماد CI/CD.
- **تحذير `StarletteDeprecationWarning` في Pytest:** ظهر تحذير واحد من `fastapi.testclient` حول استخدام `httpx` مع `starlette.testclient` في FastAPI `0.168.1` (يقترح `httpx2`)، ولم يؤثر على نجاح الاختبارات.
- **بوابات المشروع المفتوحة من الوثائق (DOC-00 إلى DOC-04):** لم تُثبت بعد واجهة شراء رسمية لـ `MRKT`، ولم تُحسم قيم القواعد الرقمية (`Max Buy Price`, `Min Discount %`, `Min ROI %`) ولا آلية التوقيع غير التفاعلي عبر `Keeper / TON Connect`.

---

## 8. ما يلزم إنجازه قبل المرحلة التالية

1. اعتماد أصحاب المشروع لوثيقتي `DOC-01` و`DOC-02` وحسم القيم الرقمية وحدود المخاطر والميزانيات.
2. تنفيذ **المرحلة 1 (POC إثبات التكامل)** وفق `DOC-04`: التحقق العملي الموثق من `Telegram MTProto` و`Portals read-only` والتحقق من وجود واجهة رسمية/مسموحة لـ `MRKT` وحدود `Keeper / TON Connect`.
3. تصميم جداول قاعدة البيانات الأولية وإنشاء أول Migration عبر Alembic بعد اعتماد النماذج المطلوبة.
