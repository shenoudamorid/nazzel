"""Nazzel: the part that runs on the iPhone, inside a-Shell.

    python3 nazzel.py ready                 check that everything is installed
    python3 nazzel.py paste <mode>          download the link that "pbpaste > .nazzel-link" saved
    python3 nazzel.py get <link64> <mode>   download a link given by the app
    python3 nazzel.py clean                 delete the downloaded files

<link64> is the video link in base64url, so no character of it can reach the shell.
<mode> is best, 720, 480 or audio. Messages are short English on purpose: the terminal
does not join Arabic letters.
"""
import base64
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SAVE = os.path.join(HERE, "Nazzel")
COPIED = os.path.join(HERE, ".nazzel-link")
# One post on these sites can hold several videos. Everywhere else only the linked video is taken.
ALBUM_SITES = ("instagram.com", "twitter.com", "x.com", "threads.net", "threads.com", "reddit.com", "facebook.com")
ALBUM_MAX = 10
# These hide some posts from visitors. The person can sign in inside a-Shell's own browser (Nazzel settings).
ACCOUNT_SITES = ("twitter.com", "x.com", "instagram.com", "facebook.com", "fb.watch", "threads.net", "threads.com")
SIGN_INS = os.path.expanduser("~/Library/Cookies/Cookies.binarycookies")
MODES = ("best", "720", "480", "audio")
PHOTOS_CODECS = ("avc", "h264", "hev", "hvc", "h265")

GREEN, YELLOW, RED, BOLD, END = "\033[92m", "\033[93m", "\033[91m", "\033[1m", "\033[0m"


class Log:
    """Keeps yt-dlp's own messages off the screen and remembers the last error."""
    last = ""
    prepared = False

    def debug(self, _):
        pass

    info = warning = debug

    def error(self, text):
        Log.last = text


def say(text, color=""):
    print(f"{color}{text}{END if color else ''}", flush=True)


def decode_link(text):
    return find_link(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode("utf-8"))


def copied_link():
    """The clipboard often holds a sentence with the link inside it. The file is removed after reading."""
    if not os.path.exists(COPIED):
        return find_link("")
    with open(COPIED, encoding="utf-8", errors="ignore") as source:
        text = source.read(20000)
    os.remove(COPIED)
    return find_link(text)


def find_link(text):
    found = re.search(r"https?://[^\s\x00-\x1f\"'<>\\`\u0600-\u06ff]+", text, re.I)
    if not found:
        raise ValueError("no link")
    return found.group(0).rstrip(".,;:!?)]}\u200e\u200f\u2069")


def on_site(link, sites):
    host = re.sub(r"^https?://([^/:?#]+).*$", r"\1", link, flags=re.I).lower()
    return any(host == s or host.endswith("." + s) for s in sites)


def options(mode, link, stamp, signed_in=False):
    album = on_site(link, ALBUM_SITES)
    opts = {
        "outtmpl": os.path.join(SAVE, stamp + "_%(autonumber)02d.%(ext)s"),
        "noplaylist": True,
        "playlist_items": f"1-{ALBUM_MAX}" if album else "1",
        "ignoreerrors": "only_download" if album else False,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 5,
        "fragment_retries": 5,
        "logger": Log(),
        "progress_hooks": [on_progress],
        "postprocessor_hooks": [on_process],
        "cachedir": os.path.join(HERE, ".nazzel-cache"),
    }
    if signed_in:
        opts["cookiesfrombrowser"] = ("safari",)
    if mode == "audio":
        opts["format"] = "ba[ext=m4a]/ba/b"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]
        return opts
    # H.264 in MP4 first: it is what the Photos app always accepts.
    order = ["vcodec:h264", "lang"]
    order += [f"res:{mode}", "quality"] if mode in ("720", "480") else ["quality", "res"]
    opts["format"] = "bv*+ba/b"
    opts["format_sort"] = order + ["fps", "hdr:12", "acodec:aac"]
    opts["merge_output_format"] = "mp4"
    opts["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}]
    return opts


def on_progress(state):
    if state["status"] == "downloading":
        done = state.get("downloaded_bytes") or 0
        total = state.get("total_bytes") or state.get("total_bytes_estimate")
        amount = f"{min(done / total, 1):.0%}" if total else f"{done / 1048576:.1f} MB"
        print(f"\r{YELLOW}Downloading {amount}{END}   ", end="", flush=True)
    elif state["status"] == "finished":
        print(f"\r{GREEN}Downloaded{END}            ", flush=True)


def on_process(state):
    if state["status"] == "started" and not Log.prepared:
        Log.prepared = True
        say("Preparing the file...", YELLOW)


def needs_account(link, error):
    """True for errors that these sites also give when a post is only hidden from visitors."""
    signs = ("no video", "log in", "login", "logged", "cookies", "authenticat", "authoriz", "not available",
             "unavailable", "empty media", "nsfw", "cannot parse", "unsupported url")
    return on_site(link, ACCOUNT_SITES) and any(sign in str(error).lower() for sign in signs)


def explain(error, link=""):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    low = text.lower()
    if needs_account(link, error):
        if os.path.exists(SIGN_INS):
            return ("No video here, or your account cannot see it. If you are not signed in, "
                    "open Nazzel settings and choose the site under Sign in."), text
        return ("No video is visible without an account. If the post does have a video, "
                "open Nazzel settings and choose the site under Sign in."), text
    rules = [
        (("drm",), "This video is DRM protected. It cannot be downloaded."),
        (("unsupported url", "no video", "no media", "there is no video"), "No video was found on this page."),
        (("log in", "login", "logged-in", "private", "cookies", "sign in to confirm your age", "members-only"),
         "This video is private or needs an account."),
        (("not a bot", "error 429", "rate-limit", "rate limit"), "The site is refusing for now. Wait a little and try again."),
        (("not available in your country", "geo restrict", "geo-restrict"), "This video is not available in your country."),
        (("unavailable", "removed", "error 404", "error 410"), "This video was removed, or the link is wrong."),
        (("no space left",), "The iPhone is full. Free some space and try again."),
        (("resolve", "timed out", "network", "connection", "unreachable"), "The site did not answer. Check the internet and try again."),
    ]
    for keys, message in rules:
        if any(k in low for k in keys):
            return message, text
    return "The download did not work. In the Nazzel app tap Update, then try again.", text


def safe_name(title, stamp):
    name = re.sub(r"[^A-Za-z0-9]+", "_", title or "").strip("_")[:50].strip("_")
    return f"{name}_{stamp}" if len(name) > 2 else f"video_{stamp}"


def video_codec(path):
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=codec_name", "-of", "csv=p=0", path], stdout=subprocess.PIPE)
        return probe.stdout.decode("utf-8", "ignore").strip().strip(",")
    except OSError:
        return ""


def photos_ready(path, codec):
    """Re-encode the rare video whose codec the Photos app refuses. Keeps the original on failure."""
    if not codec or codec == "none":
        codec = video_codec(path)
    if not codec or codec.lower().startswith(PHOTOS_CODECS):
        return path
    say("Converting for the Photos app. This can take a while...", YELLOW)
    target = os.path.splitext(path)[0] + "_h264.mp4"
    for encoder in (["h264_videotoolbox", "-b:v", "6M"], ["libx264", "-preset", "veryfast", "-crf", "21"]):
        command = ["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-c:v", *encoder,
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", target]
        try:
            subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        if os.path.exists(target) and os.path.getsize(target) > 10000:
            os.remove(path)
            return target
    if os.path.exists(target):
        os.remove(target)
    return path


def fetch(link, opts):
    import yt_dlp

    Log.last = ""
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(link, download=True)
    if info and "entries" in info:
        info["entries"] = list(info["entries"] or [])
    if not info or info.get("entries") == []:
        raise RuntimeError(Log.last or "no video")
    return info


def download(link, mode):
    os.makedirs(SAVE, exist_ok=True)
    stamp = time.strftime("%m%d_%H%M%S")
    say("Reading the link...", YELLOW)
    try:
        info = fetch(link, options(mode, link, stamp))
    except Exception as error:
        # The account is used only for a post that visitors cannot see, never for ordinary downloads.
        if not (needs_account(link, error) and os.path.exists(SIGN_INS)):
            raise
        say("Trying with your account...", YELLOW)
        info = fetch(link, options(mode, link, stamp, signed_in=True))
    entries = [e for e in info.get("entries") or [info] if e]
    files = []
    for number, entry in enumerate(entries, 1):
        for item in entry.get("requested_downloads") or []:
            path = item.get("filepath")
            if not path or not os.path.exists(path):
                continue
            if mode != "audio":
                path = photos_ready(path, item.get("vcodec") or entry.get("vcodec"))
            label = stamp if len(entries) == 1 else f"{stamp}_{number}"
            final = os.path.join(SAVE, safe_name(entry.get("title"), label) + os.path.splitext(path)[1])
            os.replace(path, final)
            files.append(final)
    if not files:
        raise RuntimeError(Log.last or "no video")
    return files


def share(files, mode):
    hint = "Save to Files" if mode == "audio" else "Save Video"
    for number, path in enumerate(files, 1):
        size = os.path.getsize(path) / 1048576
        say(f"\nDONE  {size:.1f} MB", BOLD + GREEN)
        say(f"Now choose: {hint}")
        subprocess.run(["open", path])
        if number < len(files):
            try:
                input(f"\nVideo {number} of {len(files)}. Press return for the next one. ")
            except EOFError:
                break


def main(args):
    action = args[0] if args else ""
    if action == "ready":
        import yt_dlp

        os.makedirs(SAVE, exist_ok=True)
        say(f"\nREADY  (yt-dlp {yt_dlp.version.__version__})", BOLD + GREEN)
        say("Go back to the Nazzel app.")
        return 0
    if action == "clean":
        names = [n for n in (os.listdir(SAVE) if os.path.isdir(SAVE) else []) if os.path.isfile(os.path.join(SAVE, n))]
        size = sum(os.path.getsize(os.path.join(SAVE, n)) for n in names)
        for name in names:
            os.remove(os.path.join(SAVE, name))
        say(f"\nDeleted {len(names)} files, freed {size / 1048576:.0f} MB.", GREEN)
        return 0
    if action == "paste" or (action == "get" and len(args) >= 2):
        mode = args[-1] if args[-1] in MODES else "best"
        try:
            link = copied_link() if action == "paste" else decode_link(args[1])
        except ValueError:
            say("\nNo link is copied.", BOLD + RED)
            say("Copy the video link, go back to Nazzel and tap the circle.")
            say("If iPhone asks to paste, choose Allow Paste.")
            return 1
        say(link[:70], GREEN)
        try:
            share(download(link, mode), mode)
            return 0
        except KeyboardInterrupt:
            say("\nStopped.", RED)
        except ImportError:
            say("\nSetup is not finished. In the Nazzel app tap Update.", RED)
        except Exception as error:
            message, detail = explain(error, link)
            say(f"\n{message}", BOLD + RED)
            say(detail[:300])
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
