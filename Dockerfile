# WSA-Tool: Website Scraper Archive - runs in container with wget + Python
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY scraper.py .

# Default output volume; override with -v when running
ENV OUTPUT_DIR=/output
RUN mkdir -p /output

ENTRYPOINT ["python3", "/app/scraper.py"]
CMD ["--help"]
