"""Nazzel's server: takes a link from the app, downloads the video, and hands it over.

    GET  /health            is it awake
    POST /jobs              {"link": ..., "mode": ...}  ->  {"id": ...}
    GET  /jobs/<id>         progress, then the files or an error
    GET  /files/<id>/<n>    one finished file

Nothing is kept: a file is deleted 20 minutes after its job. Only the app's own page may start jobs.
"""
import http.server
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

APP = os.environ.get("APP_ORIGIN", "https://shenoudamorid.github.io")
APP_PAGE = os.environ.get("APP_PAGE", APP + "/nazzel/")
PORT = int(os.environ.get("PORT", "10000"))
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(tempfile.gettempdir(), "nazzel")
FRESH = os.path.join(tempfile.gettempdir(), "nazzel-fresh")  # a newer yt-dlp, fetched when a site stops working
KEEP = 20 * 60
LONGEST = 10 * 60
HOURLY = 40

jobs, visits, lock = {}, {}, threading.Lock()
slots = threading.Semaphore(2)


class Workers:
    """Keeps one engine started and waiting, because starting it is slow on a small machine."""

    def __init__(self):
        self.spare, self.lock = None, threading.Lock()

    def start(self):
        path = os.pathsep.join(p for p in (FRESH if os.path.isdir(FRESH) else "", os.environ.get("PYTHONPATH", "")) if p)
        return subprocess.Popen([sys.executable, os.path.join(HERE, "engine.py")], text=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": path})

    def warm(self):
        with self.lock:
            if not self.spare or self.spare.poll() is not None:
                self.spare = self.start()

    def take(self):
        with self.lock:
            worker, self.spare = self.spare, None
        return worker if worker and worker.poll() is None else self.start()

    def renew(self):
        with self.lock:
            if self.spare:
                self.spare.kill()
            self.spare = None


workers = Workers()
refreshed = threading.Event()


def refresh():
    """Sites change often. After the first failure since start, get the newest yt-dlp. True if it was newer."""
    with lock:
        if refreshed.is_set():
            return False
        refreshed.set()
    current = subprocess.run([sys.executable, "-c", "import yt_dlp; print(yt_dlp.version.__version__)"],
                             capture_output=True, text=True).stdout.strip()
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", "--target", FRESH, "yt-dlp"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
    newest = subprocess.run([sys.executable, "-c", "import yt_dlp; print(yt_dlp.version.__version__)"],
                            capture_output=True, text=True, env={**os.environ, "PYTHONPATH": FRESH}).stdout.strip()
    workers.renew()
    return bool(newest) and newest != current


def attempt(job):
    """One run of the engine. Its last line is the result."""
    worker, result = workers.take(), {}
    stop = threading.Timer(LONGEST, worker.kill)
    stop.start()
    try:
        worker.stdin.write(json.dumps({"link": job["link"], "mode": job["mode"], "folder": job["folder"]}) + "\n")
        worker.stdin.close()
        for line in worker.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if "progress" in message:
                job["progress"] = message["progress"]
            elif "site" in message:
                job["site"] = message["site"]
            else:
                result = message
    except OSError:
        pass
    finally:
        worker.wait()
        stop.cancel()
    return result or {"error": "This took too long. Try a lower quality in settings."}


def run(job):
    with slots:
        os.makedirs(job["folder"], exist_ok=True)
        job["state"] = "working"
        result = attempt(job)
        if result.get("retry"):
            try:
                if refresh():
                    result = attempt(job)
            except (OSError, subprocess.SubprocessError):
                pass
        if result.get("files"):
            job["files"] = result["files"]
            job["state"] = "done"
        else:
            job["error"] = result.get("error") or "No video was found on this page."
            job["state"] = "failed"
            print("failed:", job.get("site"), result.get("version"), result.get("detail") or job["error"], flush=True)
        job["ended"] = time.time()
    workers.warm()


def sweep():
    while True:
        time.sleep(60)
        now = time.time()
        with lock:
            old = [k for k, j in jobs.items() if now - (j.get("ended") or j["began"] + 2 * LONGEST) > KEEP]
            for key in old:
                shutil.rmtree(jobs.pop(key)["folder"], ignore_errors=True)
            for who in [w for w, times in visits.items() if now - times[-1] > 3600]:
                del visits[who]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120

    def log_message(self, *_):
        pass

    def head(self, status, kind, length, **more):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", APP)
        self.send_header("Vary", "Origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in more.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()

    def answer(self, status, **data):
        body = json.dumps(data).encode()
        self.head(status, "application/json", len(body))
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            return self.answer(200, app="nazzel")
        if path == "/":
            self.head(302, "text/plain", 0, Location=APP_PAGE)
            return None
        if found := re.fullmatch(r"/jobs/([\w-]+)", path):
            job = jobs.get(found[1])
            if not job:
                return self.answer(404, error="This download has expired. Tap to start again.")
            files = [{"name": f["name"], "size": f["size"], "kind": f["kind"]} for f in job.get("files", [])]
            return self.answer(200, state=job["state"], progress=job["progress"], site=job.get("site"),
                               error=job.get("error"), files=files)
        if found := re.fullmatch(r"/files/([\w-]+)/(\d+)", path):
            files = (jobs.get(found[1]) or {}).get("files", [])
            if int(found[2]) < len(files):
                return self.send_file(files[int(found[2])])
        return self.answer(404, error="Not found.")

    def send_file(self, file):
        try:
            source = open(file["path"], "rb")
        except OSError:
            return self.answer(404, error="This download has expired. Tap to start again.")
        with source:
            kind = "audio/mp4" if file["kind"] == "audio" else "video/mp4"
            self.head(200, kind if file["name"].endswith((".mp4", ".m4a")) else "application/octet-stream", file["size"],
                      Content_Disposition="attachment; filename*=UTF-8''" + urllib.parse.quote(file["name"]))
            try:
                shutil.copyfileobj(source, self.wfile, 1 << 18)
            except OSError:
                self.close_connection = True
        return None

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(size, 8192))
        if size > 8192:
            self.close_connection = True
            return self.answer(413, error="This link is too long.")
        if self.path != "/jobs":
            return self.answer(404, error="Not found.")
        if self.headers.get("Origin") != APP:
            return self.answer(403, error="Open Nazzel to use this server.")
        try:
            data = json.loads(body)
            link, mode = str(data["link"])[:4000], str(data.get("mode") or "best")
        except (ValueError, KeyError, TypeError):
            return self.answer(400, error="This is not a link.")
        who = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        now = time.time()
        with lock:
            times = [t for t in visits.get(who, []) if now - t < 3600]
            if len(times) >= HOURLY:
                return self.answer(429, error="That is a lot of downloads. Wait a little and try again.")
            visits[who] = [*times, now]
            key = secrets.token_urlsafe(12)
            job = {"link": link, "mode": mode, "folder": os.path.join(WORK, key), "state": "waiting",
                   "progress": 0, "began": now}
            jobs[key] = job
        threading.Thread(target=run, args=(job,), daemon=True).start()
        return self.answer(200, id=key)


if __name__ == "__main__":
    shutil.rmtree(WORK, ignore_errors=True)
    threading.Thread(target=workers.warm, daemon=True).start()
    threading.Thread(target=sweep, daemon=True).start()
    server = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True
    print("Nazzel is listening on", PORT, flush=True)
    server.serve_forever()
