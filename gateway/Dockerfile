FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /gateway
RUN pip install --no-cache-dir 'fastapi>=0.115,<1.0' 'uvicorn>=0.30,<1.0' 'httpx>=0.27,<1.0' 'pydantic>=2.8,<3.0'
COPY gateway/ ./
RUN useradd --create-home --uid 10002 gateway && chown -R gateway:gateway /gateway
USER gateway
EXPOSE 8443
CMD ["sh","-c","test -n \"$MEM0_GATEWAY_TLS_CERT\" && test -n \"$MEM0_GATEWAY_TLS_KEY\" && test -n \"$MEM0_GATEWAY_CLIENT_CA\" && exec uvicorn app:app --host 0.0.0.0 --port 8443 --ssl-certfile \"$MEM0_GATEWAY_TLS_CERT\" --ssl-keyfile \"$MEM0_GATEWAY_TLS_KEY\" --ssl-ca-certs \"$MEM0_GATEWAY_CLIENT_CA\" --ssl-cert-reqs 2"]
