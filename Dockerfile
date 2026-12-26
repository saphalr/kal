FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY static static
COPY data/shops.json data/shops.json
RUN useradd kal && mkdir /srv/store && chown kal /srv/store
USER kal
ENV KAL_DATA=/srv/store PORT=8000 KAL_ONLINE=true
# One worker on purpose: runs, queues and rate limits live in memory.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers"]
