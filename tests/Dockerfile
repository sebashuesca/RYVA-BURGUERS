FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /repo

COPY services/requirements.base.txt /tmp/services/requirements.base.txt
COPY tests/requirements.txt /tmp/tests/requirements.txt
RUN pip install --no-cache-dir -r /tmp/tests/requirements.txt

# El código se monta en /repo en tiempo de ejecución (solo lectura).
CMD ["pytest", "-q", "-p", "no:cacheprovider", "tests"]
