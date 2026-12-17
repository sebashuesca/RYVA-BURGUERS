FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY services/requirements.base.txt ./requirements.base.txt
RUN pip install --no-cache-dir -r requirements.base.txt

COPY services/_common ./_common
COPY services/alembic.ini ./alembic.ini
COPY services/alembic ./alembic
COPY backend ./backend
COPY services/admin-api/app ./app

RUN adduser --disabled-password --gecos "" appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
