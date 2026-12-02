FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY app.py .
COPY templates templates
USER 10001:10001
ENV ERP_DB=/data/erp.sqlite3
VOLUME /data
EXPOSE 8000
HEALTHCHECK CMD python -c "from urllib.request import urlopen; urlopen('http://localhost:8000/health', timeout=2).close()"
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "app:app"]
