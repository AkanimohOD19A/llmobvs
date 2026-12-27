FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir pyyaml "opentelemetry-sdk>=1.27" "opentelemetry-exporter-otlp-proto-http>=1.27"
COPY app app
COPY telemetry telemetry
COPY evals evals
COPY traffic traffic
