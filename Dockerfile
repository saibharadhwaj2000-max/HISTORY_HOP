FROM python:3.10-slim

WORKDIR /app

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY . .

RUN mkdir -p /app/.historyhop

ENV PORT=10000
ENV HISTORYHOP_DATA_DIR=/app/.historyhop
EXPOSE 10000
VOLUME ["/app/.historyhop"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT','8500') + '/health', timeout=3)" || exit 1

CMD ["python", "webapp.py"]
