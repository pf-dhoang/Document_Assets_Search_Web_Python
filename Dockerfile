# Laptop/Rancher Desktop build target: Linux container for local/test use.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DOCUMENT_ASSETS_ENV_FILE=/run/secrets/document-assets.env
WORKDIR /app
RUN groupadd --system appuser && useradd --system --gid appuser --home-dir /app appuser
COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
COPY check_part_usage.py input_utils.py app.py /app/
COPY .streamlit /app/.streamlit
RUN chown -R appuser:appuser /app
USER appuser
EXPOSE 8602
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
 CMD python -c "import urllib.request; u=urllib.request.urlopen('http://127.0.0.1:8602/documentassets/_stcore/health', timeout=6); assert u.read()==b'ok'" || exit 1
CMD ["python", "-m", "streamlit", "run", "/app/app.py", "--server.address=0.0.0.0", "--server.port=8602", "--server.baseUrlPath=documentassets", "--server.headless=true"]
