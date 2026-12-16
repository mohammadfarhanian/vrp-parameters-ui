FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    VRP_UI_DATA_FILE=/app/runtime/demo_store.json \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN pip install --no-cache-dir uv==0.13.4

COPY pyproject.toml uv.lock README.md .python-version ./
COPY vrp_ui ./vrp_ui

RUN uv sync --locked --no-dev --no-editable \
    --python /usr/local/bin/python

COPY data/demo_store.seed.json ./data/
COPY data/parameter_definitions.json ./data/

RUN groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid 10001 \
       --create-home appuser \
    && mkdir -p /app/runtime \
    && chown appuser:appuser /app/runtime

USER appuser

EXPOSE 8501

HEALTHCHECK --interval=10s --timeout=5s \
    --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3).close()"]

CMD ["streamlit", "run", "vrp_ui/main.py", \
     "--server.address=0.0.0.0", \
     "--server.port=8501", \
     "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
