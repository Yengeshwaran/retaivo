FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1

RUN pip install --no-cache-dir uv==0.6.14

COPY pyproject.toml ./
RUN uv pip install --system --no-cache \
    alembic==1.14.0 \
    fastapi==0.115.6 \
    openpyxl==3.1.5 \
    pydantic==2.10.5 \
    pydantic-settings==2.7.1 \
    python-multipart==0.0.20 \
    rapidfuzz==3.10.1 \
    reportlab==4.2.5 \
    sqlalchemy==2.0.36 \
    uvicorn[standard]==0.34.0

COPY app ./app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

