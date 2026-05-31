FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System deps:
#   poppler-utils + tesseract   → pdf2image, pytesseract (ats2026 OCR)
#   libsndfile1                 → audio processing (voiceagent)
#   build-essential + libssl    → wheel fallbacks
RUN apt-get update && apt-get install -y --no-install-recommends \
        poppler-utils \
        tesseract-ocr \
        libsndfile1 \
        build-essential \
        libssl-dev \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 5000
ENV PORT=5000 \
    HOST=0.0.0.0 \
    FLASK_ENV=production \
    SKIP_PIP_INSTALL=1

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://localhost:${PORT}/health || exit 1

CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:application"]
