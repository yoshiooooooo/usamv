FROM python:3.13-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 USAMV_DATA=/data USAMV_WEB=/app/web
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core sqlite3 \
 && rm -rf /var/lib/apt/lists/*
COPY server/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
RUN groupadd -g 10001 usamv && useradd -u 10001 -g usamv -M -d /app -s /usr/sbin/nologin usamv
COPY server/usamv /app/usamv
COPY web /app/web
WORKDIR /app
USER usamv
EXPOSE 8080
CMD ["python", "-m", "usamv.web"]
