FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONUNBUFFERED=1
ENV BATCH_WORK_DIR=/app/batch_work

RUN mkdir -p /app/batch_work

EXPOSE 8000

CMD ["uvicorn", "pilot:app", "--host", "0.0.0.0", "--port", "8000"]
