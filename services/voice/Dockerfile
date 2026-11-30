FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1

RUN pip install --no-cache-dir uv==0.6.14

COPY pyproject.toml ./
RUN uv pip install --system --no-cache \
    fastapi==0.115.6 \
    httpx==0.28.1 \
    "pipecat-ai[sarvam,websocket]==1.14.0" \
    pydantic==2.10.6 \
    pydantic-settings==2.7.1 \
    pyyaml==6.0.2 \
    uvicorn[standard]==0.34.0

COPY app ./app

EXPOSE 7860

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]

