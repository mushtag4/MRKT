# MRKT — Telegram Gift Sniping & Cross-Market Intelligence Platform

منصة ويب مستقلة لمراقبة أسواق هدايا تيليجرام القابلة للتداول ومقارنة الأسعار وتنفيذ قواعد الاقتناص المحددة مسبقاً (المرحلة الأولى: تهيئة البنية التحتية والهيكل الأساسي).

> راجع الوثائق في مجلد [`docs/`](docs/) (`00` إلى `05`) لفهم النطاق والمتطلبات والتصميم المعماري وقواعد السلامة.

## البنية المعتمدة (Tech Stack)
- **Frontend:** Angular 21 + TypeScript (`frontend/`)
- **Backend:** Python + FastAPI + SQLAlchemy + Alembic (`backend/`)
- **Database:** PostgreSQL 16 (`infra/docker-compose.yml`)
- **Cache / Broker:** Redis 7 (`infra/docker-compose.yml`)
- **Testing:** Pytest (`backend/tests/`)

## هيكل المشروع
- `backend/`: تطبيق FastAPI بنمط Modular Monolith (`app/core`, `app/api/v1`, `app/modules/*`, `alembic/`, `tests/`)
- `frontend/`: تطبيق Angular 21
- `infra/`: ملف `docker-compose.yml` لتشغيل PostgreSQL وRedis محلياً
- `docs/`: وثائق المشروع الرسمية وتقارير المراحل

---

## التشغيل من Windows PowerShell

### 1. تجهيز ملف البيئة
من المجلد الجذري `D:\MRKT`:
```powershell
Copy-Item .env.example .env
```
> لا تضع أسراراً حقيقية أو مفاتيح محافظ أو جلسات Telegram داخل المستودع.

### 2. تشغيل PostgreSQL وRedis عبر Docker Compose
```powershell
docker compose -f infra/docker-compose.yml up -d
docker compose -f infra/docker-compose.yml ps
```

### 3. إعداد وتشغيل Backend (FastAPI)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --workers 1
```
> **ملاحظة تشغيلية مهمة:** يجب إبقاء Backend مضبوطًا على **`--workers 1`** حتى يُثبت التشغيل متعدد العمليات (`Multi-Process`) بالكامل.

فحص نقطة الصحة من نافذة PowerShell أخرى:
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/health"
```

تشغيل اختبارات Backend:
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
```

### 4. إعداد وتشغيل Frontend (Angular)
```powershell
cd frontend
npm install
npm start
```
يفتح التطبيق محلياً على `http://localhost:4200`.

للتحقق من البناء الإنتاجي:
```powershell
cd frontend
npm run build
```
