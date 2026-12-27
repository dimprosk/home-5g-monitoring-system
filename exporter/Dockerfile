FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY exporter/requirements.txt /app/exporter/requirements.txt
RUN pip install --no-cache-dir -r /app/exporter/requirements.txt

COPY exporter/ /app/exporter/

RUN useradd --create-home --uid 10001 zte && chown -R zte:zte /app
USER zte

EXPOSE 9802
CMD ["python", "-m", "exporter.main"]
