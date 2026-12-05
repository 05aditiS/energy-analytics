FROM python:3.12-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    RAW_DATA_DIR=data/raw \
    WINDFOR_DATA_DIR=data/validated_windfor_2025 \
    NWP_DATA_DIR=data/validated_nwp_2025 \
    DATABASE_PATH=data/processed/energy_analytics_2025.db \
    ANALYSIS_YEAR=2025 \
    ANALYSIS_MONTH=1 \
    ANALYSIS_START=2025-01-01 \
    ANALYSIS_END=2025-12-31 \
    CUTOFF_HOUR_UTC=11

WORKDIR /app

# LightGBM requires the OpenMP runtime provided by libgomp1.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Install Python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend application source code and raw data files
COPY . .

# Ensure processed data directory exists and build SQLite database from committed raw JSON data
RUN mkdir -p /app/data/processed && \
    python -m app.services.ingestion

# Expose backend API port
EXPOSE 8000

# Start FastAPI application in production mode, respecting dynamic $PORT if set by cloud hosts (e.g. Render)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
