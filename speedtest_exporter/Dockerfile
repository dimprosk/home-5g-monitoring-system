FROM golang:1.27-alpine AS librespeed-builder

RUN go install github.com/librespeed/speedtest-cli@v1.0.15

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LIBRESPEED_BIN=/bin/librespeed-cli

WORKDIR /app

COPY --from=librespeed-builder /go/bin/speedtest-cli /bin/librespeed-cli

RUN pip install --no-cache-dir "prometheus-client>=0.20,<1"

COPY speedtest_exporter/ /app/speedtest_exporter/

RUN useradd --create-home --uid 10002 speedtest && chown -R speedtest:speedtest /app
USER speedtest

EXPOSE 9803
CMD ["python", "-m", "speedtest_exporter.main"]
