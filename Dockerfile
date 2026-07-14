FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VRP_UI_DATA_FILE=/app/data/demo_store.json

WORKDIR /app

COPY pyproject.toml README.md ./
COPY vrp_ui ./vrp_ui
RUN pip install --no-cache-dir .

COPY data ./data

EXPOSE 8501

CMD ["streamlit", "run", "vrp_ui/main.py", "--server.address=0.0.0.0", "--server.port=8501"]
