FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 TOKENIZERS_PARALLELISM=false
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 90 -r requirements.txt
RUN groupadd --gid 10001 rag && useradd -m --uid 10001 --gid rag rag \
    && mkdir /models && chown rag:rag /models
LABEL org.opencontainers.image.title="BlueKatt-Rag" org.opencontainers.image.licenses="Apache-2.0"
COPY LICENSE NOTICE THIRD_PARTY.md ./
COPY scripts ./scripts
COPY app ./app
ENTRYPOINT ["python", "/srv/scripts/entrypoint.py"]
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
