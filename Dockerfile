FROM python:3.14-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py download.py ./
COPY static ./static

RUN mkdir -p downloads

ENV HOST=0.0.0.0
ENV PORT=8000
EXPOSE 8000

CMD ["python", "app.py"]
