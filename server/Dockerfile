FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -m compileall -q /usr/local/lib/python3.13/site-packages/yt_dlp
COPY engine.py server.py ./
RUN useradd --create-home nazzel
USER nazzel
ENV PYTHONUNBUFFERED=1
CMD ["python", "server.py"]
