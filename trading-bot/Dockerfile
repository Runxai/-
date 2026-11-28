FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# heartbeat file is touched after every loop step; stale > 5 min => container marked unhealthy
HEALTHCHECK --interval=60s --timeout=5s --retries=3 CMD python -c "import pathlib,time,sys; f=pathlib.Path('state/heartbeat'); sys.exit(0 if f.exists() and time.time()-f.stat().st_mtime<300 else 1)"
CMD ["python", "main.py", "run"]
