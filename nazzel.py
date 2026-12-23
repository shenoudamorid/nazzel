"""Nazzel: the part that runs on the iPhone, inside a-Shell.

    python3 nazzel.py ready                 check that everything is installed
    python3 nazzel.py paste <mode>          download the link that "pbpaste > .nazzel-link" saved
    python3 nazzel.py get <link64> <mode>   download a link given by the app
    python3 nazzel.py clean                 delete the downloaded files

<link64> is the video link in base64url, so no character of it can reach the shell.
<mode> is best, 720, 480 or audio.

There is no sign-in. A link is tried with yt-dlp first. If that fails, the public page that the
site itself offers for embedding the post is read, and then the post's own page. What the site
shows only to its members is not downloaded.
"""
import base64
import html
import os
import re
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SAVE = os.path.join(HERE, "Nazzel")
COPIED = os.path.join(HERE, ".nazzel-link")
MODES = ("best", "720", "480", "audio")
# One post on these sites can hold several videos. Everywhere else only the linked video is taken.
ALBUM_SITES = ("instagram.com", "twitter.com", "x.com", "threads.net", "threads.com", "reddit.com", "facebook.com")
ALBUM_MAX = 10
SITES = {
    "youtube.com": "YouTube", "youtu.be": "YouTube", "tiktok.com": "TikTok", "instagram.com": "Instagram",
    "facebook.com": "Facebook", "fb.watch": "Facebook", "fb.com": "Facebook", "twitter.com": "X", "x.com": "X",
    "threads.net": "Threads", "threads.com": "Threads", "reddit.com": "Reddit", "redd.it": "Reddit",
    "snapchat.com": "Snapchat", "pinterest.com": "Pinterest", "pin.it": "Pinterest", "vimeo.com": "Vimeo",
    "dailymotion.com": "Dailymotion", "twitch.tv": "Twitch", "linkedin.com": "LinkedIn", "t.me": "Telegram",
}
SOCIAL = ("Instagram", "Facebook", "X", "Threads", "TikTok", "Snapchat", "Reddit", "LinkedIn", "Pinterest", "Telegram")
PHOTOS_CODECS = ("avc", "h264", "hev", "hvc", "h265")

GREEN, YELLOW, RED, BOLD, DIM, END = "\033[92m", "\033[93m", "\033[91m", "\033[1m", "\033[2m", "\033[0m"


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


# ---- the link -------------------------------------------------------------------------------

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
    return next((s for s in sites if host == s or host.endswith("." + s)), None)


def site_name(link):
    return SITES.get(on_site(link, SITES)) or re.sub(r"^https?://(?:www\.)?([^/:?#]+).*$", r"\1", link, flags=re.I)


# ---- yt-dlp ---------------------------------------------------------------------------------

def options(mode, link, stamp, **more):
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
        **more,
    }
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
        speed = f"  {state['speed'] / 1048576:.1f} MB/s" if state.get("speed") else ""
        if total:
            part = min(done / total, 1)
            bar = "█" * int(part * 20) + "░" * (20 - int(part * 20))
            print(f"\r{bar} {part:4.0%}{speed}   ", end="", flush=True)
        else:
            print(f"\r{done / 1048576:.1f} MB{speed}   ", end="", flush=True)
    elif state["status"] == "finished":
        print(f"\r{GREEN}{'█' * 20} 100%{END}               ", flush=True)


def on_process(state):
    if state["status"] == "started" and not Log.prepared:
        Log.prepared = True
        say("Preparing the file...", DIM)


def run(ydl, link):
    Log.last = ""
    info = ydl.extract_info(link, download=True)
    if info and "entries" in info:
        info["entries"] = list(info["entries"] or [])
    entries = [e for e in (info or {}).get("entries", [info]) if e]
    if not any(os.path.exists(d.get("filepath") or "") for e in entries for d in e.get("requested_downloads") or []):
        raise RuntimeError(Log.last or "no video")
    return entries


# ---- the site's own public pages --------------------------------------------------------------

def read_page(ydl, link):
    """The page as a visitor gets it, and its final address."""
    from yt_dlp.networking import Request
    from yt_dlp.networking.impersonate import ImpersonateTarget

    target = ImpersonateTarget()
    ways = [{"impersonate": target}] if ydl._impersonate_target_available(target) else []
    problem = None
    for extensions in [*ways, {}]:
        try:
            with ydl.urlopen(Request(link, headers={"Accept-Language": "en-US,en;q=0.9"}, extensions=extensions)) as page:
                return page.read(12_000_000).decode("utf-8", "replace"), page.url
        except Exception as error:
            problem = error
    raise problem


def full_address(ydl, link):
    """Share links (fb.watch, vm.tiktok.com, /share/...) lead to the post's real address."""
    if not re.search(r"/share/|//(?:fb\.watch|fb\.com|v[mt]\.tiktok\.com|(?:www\.)?tiktok\.com/t/)", link):
        return link
    try:
        final = read_page(ydl, link)[1]
    except Exception:
        return link
    forward = urllib.parse.parse_qs(urllib.parse.urlsplit(final).query).get("next")
    return forward[0] if forward and forward[0].startswith("https://") else final


def public_pages(link):
    """Where the site shows this post to everybody: first its embed page, then the post itself."""
    name, pages = site_name(link), []
    if name == "Instagram" and (post := re.search(r"/(?:p|reels?|tv)/([\w-]+)", link)):
        pages = [f"https://www.instagram.com/p/{post[1]}/embed/captioned/", f"https://www.instagram.com/p/{post[1]}/"]
    elif name == "Facebook":
        pages = ["https://www.facebook.com/plugins/video.php?href=" + urllib.parse.quote(link, safe=""), link]
    elif name == "TikTok" and (post := re.search(r"/(?:video|v|photo|embed)/(?:v2/)?(\d+)", link)):
        pages = [f"https://www.tiktok.com/embed/v2/{post[1]}", link]
    elif name == "Threads" and (post := re.search(r"/(@[\w.]+)/post/([\w-]+)", link)):
        pages = [f"https://www.threads.com/{post[1]}/post/{post[2]}/embed", link]
    elif name not in ("YouTube", "X"):
        pages = [link]
    return pages


MEDIA = r'"(https?:[^"\s]{12,}?)"'
CLUES = [re.compile(pattern) for pattern in (
    r'"video_url"\s*:\s*' + MEDIA,
    r'"video_versions"\s*:\s*\[\s*\{[^\]]*?"url"\s*:\s*' + MEDIA,
    r'"(?:browser_native_hd_url|playable_url_quality_hd|hd_src_no_ratelimit|hd_src)"\s*:\s*' + MEDIA,
    r'"(?:browser_native_sd_url|playable_url|sd_src_no_ratelimit|sd_src)"\s*:\s*' + MEDIA,
    r'"playAddr"\s*:\s*' + MEDIA,
    r'"video"\s*:\s*\{[^{}]*?"urls"\s*:\s*\[\s*' + MEDIA,
    r'<meta[^>]+(?:property|name)="(?:og:video(?::secure_url|:url)?|twitter:player:stream)"[^>]+content=' + MEDIA,
    r'<meta[^>]+content=' + MEDIA + r'[^>]+(?:property|name)="(?:og:video(?::secure_url|:url)?|twitter:player:stream)"',
    r'"contentUrl"\s*:\s*' + MEDIA,
    r'<(?:video|source)\b[^>]*?\ssrc=' + MEDIA,
)]


def find_videos(page, post=""):
    """Video addresses in a page, best first. The data is often JSON quoted inside JSON, so quotes are peeled."""
    text = page
    for _ in range(4):
        # Read from where the post itself starts, so a suggested video is not taken in its place.
        spots = [text[text.find(post):]] if post and post in text else []
        for part in [*spots, text]:
            for clue in CLUES:
                found = []
                for match in clue.finditer(part):
                    address = html.unescape(match[1]).replace("\\/", "/").replace("\\u0026", "&").replace("\\u0025", "%")
                    if "\\" not in address and address not in found:
                        found.append(address)
                if found:
                    return found
        peeled = text.replace("\\\\", "\\").replace('\\"', '"').replace("\\/", "/")
        if peeled == text:
            break
        text = peeled
    return []


def from_public_pages(ydl, link):
    link = full_address(ydl, link)
    for address in public_pages(link):
        try:
            page, final = read_page(ydl, address)
        except Exception:
            continue
        if re.search(r"/(?:accounts/)?login", urllib.parse.urlsplit(final).path):
            continue
        post = next(iter(re.findall(r"/(?:p|reels?|tv|post|video|videos)/(?:v2/)?([\w-]{6,})", link)), "")
        videos = find_videos(page, post)
        # An Instagram embed lists the videos of that one post. Any other page may add suggestions after it.
        limit = ALBUM_MAX if "/embed/captioned" in address else 1
        entries = []
        for video in videos[:limit]:
            try:
                entries += run(ydl, video)
            except Exception:
                continue
        if entries:
            for entry in entries:
                entry["title"] = site_name(link)
            return entries
    return []


def ways(link, mode, stamp):
    """Every way to get the link, in order. Each one gives a list of downloaded entries."""
    import yt_dlp

    def direct(**more):
        with yt_dlp.YoutubeDL(options(mode, link, stamp, **more)) as ydl:
            return run(ydl, link)

    def pages():
        with yt_dlp.YoutubeDL(options(mode, link, stamp)) as ydl:
            return from_public_pages(ydl, link)

    yield direct
    if site_name(link) == "X":
        yield lambda: direct(extractor_args={"twitter": {"api": ["syndication"]}})
    elif site_name(link) != "YouTube":
        yield pages


# ---- files ------------------------------------------------------------------------------------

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
    say("Converting for the Photos app. This can take a while...", DIM)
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


def download(link, mode):
    os.makedirs(SAVE, exist_ok=True)
    stamp = time.strftime("%m%d_%H%M%S")
    say("Finding the video...", DIM)
    first_error, entries = None, []
    for number, way in enumerate(ways(link, mode, stamp)):
        if number:
            say("Trying another way...", DIM)
        try:
            entries = way()
        except Exception as error:
            first_error = first_error or error
            if final_answer(error):
                break
        if entries:
            break
    if not entries:
        raise first_error or RuntimeError("no video")
    files = []
    for entry in entries:
        for item in entry.get("requested_downloads") or []:
            path = item.get("filepath")
            if not path or not os.path.exists(path):
                continue
            if mode != "audio":
                path = photos_ready(path, item.get("vcodec") or entry.get("vcodec"))
            label = stamp if len(entries) == 1 else f"{stamp}_{len(files) + 1}"
            final = os.path.join(SAVE, safe_name(entry.get("title"), label) + os.path.splitext(path)[1])
            os.replace(path, final)
            files.append(final)
    return files


def share(files, mode):
    hint = "Save to Files" if mode == "audio" else "Save Video"
    for number, path in enumerate(files, 1):
        say(f"\nDONE  {os.path.getsize(path) / 1048576:.1f} MB", BOLD + GREEN)
        say(f"Now choose: {hint}")
        subprocess.run(["open", path])
        if number < len(files):
            try:
                input(f"\nVideo {number} of {len(files)}. Press return for the next one. ")
            except EOFError:
                break


# ---- messages -----------------------------------------------------------------------------------

def final_answer(error):
    """Errors that no other way can change."""
    low = str(error).lower()
    return "drm" in low or "no space left" in low


def explain(error, link=""):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    low, name = text.lower(), site_name(link) if link else ""
    rules = [
        (("drm",), "This video is DRM protected. It cannot be downloaded."),
        (("no space left",), "The iPhone is full. Free some space and try again."),
        (("not a bot", "error 429", "rate-limit", "rate limit"), "The site is refusing for now. Wait a little and try again."),
        (("not available in your country", "geo restrict", "geo-restrict"), "This video is not available in your country."),
        (("resolve", "timed out", "network", "connection", "unreachable"), "The site did not answer. Check the internet and try again."),
    ]
    hidden = ("no video", "log in", "login", "logged", "private", "cookies", "authenticat", "authoriz", "empty media",
              "nsfw", "unavailable", "not available", "unsupported url", "members-only", "age-restrict", "confirm your age")
    if name in SOCIAL:
        rules.append((hidden, f"{name} does not show a video here to the public. "
                              "The post has no video, or only signed-in members can see it."))
    rules += [
        (("unsupported url", "no video", "no media"), "No video was found on this page."),
        (("log in", "login", "private", "cookies", "confirm your age", "members-only"), "This video is not public."),
        (("unavailable", "removed", "error 404", "error 410"), "This video was removed, or the link is wrong."),
    ]
    for keys, message in rules:
        if any(k in low for k in keys):
            return message, text
    return "The download did not work. In Nazzel settings tap Update, then try again.", text


def browser_mode():
    """Instagram, TikTok and Facebook answer visitors reliably only through a-Shell's curl_cffi."""
    try:
        import yt_dlp
        from yt_dlp.networking.impersonate import ImpersonateTarget
        with yt_dlp.YoutubeDL({"quiet": True, "logger": Log()}) as ydl:
            return ydl._impersonate_target_available(ImpersonateTarget())
    except Exception:
        return False


def main(args):
    action = args[0] if args else ""
    if action == "ready":
        import yt_dlp

        os.makedirs(SAVE, exist_ok=True)
        say(f"\nREADY  (yt-dlp {yt_dlp.version.__version__})", BOLD + GREEN)
        if not browser_mode():
            say("Update a-Shell in the App Store: Instagram, TikTok and Facebook need the latest one.", YELLOW)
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
        say(f"\n{site_name(link)}", BOLD)
        try:
            share(download(link, mode), mode)
            return 0
        except KeyboardInterrupt:
            say("\nStopped.", RED)
        except ImportError:
            say("\nSetup is not finished. In Nazzel settings tap Update.", RED)
        except Exception as error:
            message, detail = explain(error, link)
            say(f"\n{message}", BOLD + RED)
            say(detail[:240], DIM)
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
