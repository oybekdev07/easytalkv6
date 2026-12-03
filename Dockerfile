FROM python:3.11-slim

# ffmpeg: WAV bo'lmagan audioni o'girish uchun; libgl/libglib: mediapipe uchun
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/data /app/logs

EXPOSE 8000
# Jadvallar ilova ishga tushganda Alembic orqali avtomatik yangilanadi.
# --proxy-headers: nginx/Cloudflare ortida haqiqiy IP ko'rinishi (rate limit uchun muhim)
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
