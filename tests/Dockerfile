FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /repo

COPY services/requirements.base.txt /tmp/requirements.base.txt
RUN pip install --no-cache-dir -r /tmp/requirements.base.txt

# El código se monta en /repo en tiempo de ejecución (solo lectura).
CMD ["pytest", "-q", "-p", "no:cacheprovider", "tests"]
