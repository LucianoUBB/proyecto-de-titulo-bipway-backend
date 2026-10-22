FROM python:3.13-slim

# PC/SC daemon for pyscard (ACR122U NFC reader — optional in Docker)
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        libpcsclite-dev pcscd \
        gcc swig python3-dev && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (cache layer)
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code
COPY api/ ./api/

# Create directories for runtime
RUN mkdir -p logs data

EXPOSE 5000

ENV PYTHONUNBUFFERED=1

CMD ["python", "api/app.py"]
