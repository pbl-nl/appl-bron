FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    BRON_HOST=0.0.0.0 BRON_PORT=9635 BRON_DATA_DIR=/app/var \
    TIKTOKEN_CACHE_DIR=/opt/tokenizer-cache
COPY requirements.txt ./
RUN pip install -r requirements.txt && \
    python -c "import tiktoken; tiktoken.get_encoding('o200k_base'); tiktoken.get_encoding('cl100k_base')" && \
    useradd --uid 10001 --create-home bron && mkdir /app/var && chown bron:bron /app/var
COPY *.py ./
COPY backend/ ./backend/
COPY vendor/ ./vendor/
COPY source-viewer.html ./
COPY pilot-defaults.json entity_resolution_aliases.json ./
COPY webui/ ./webui/
USER bron
EXPOSE 9635
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9635/health',timeout=4)"
CMD ["python", "-B", "run.py"]
