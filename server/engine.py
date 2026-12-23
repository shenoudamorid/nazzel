"""Finds and downloads one public video. server.py starts this file and talks to it in JSON lines.

It reads one job from standard input:   {"link": ..., "mode": "best|720|480|audio", "folder": ...}
and writes progress, then one result:   {"progress": 0.4}   {"files": [...]}   {"error": ..., "retry": true}

No account is used. A link is tried with yt-dlp first. If that fails, the public page that the
site itself offers for embedding the post is read, and then the post's own page. What a site
shows only to its members is not downloaded.
"""
import html
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import urllib.parse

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
MAX_BYTES = 500 << 20  # what an iPhone can hold in memory before saving

class Log:
    """Keeps yt-dlp's own messages out of the answer and remembers the last error."""
    last = ""

    def debug(self, _):
        pass

    info = warning = debug

    def error(self, text):
        Log.last = text


def tell(**message):
    print(json.dumps(message), flush=True)


# ---- the link -------------------------------------------------------------------------------

def find_link(text):
    found = re.search(r"https?://[^\s\x00-\x1f\"'<>\\`\u0600-\u06ff]+", text, re.I)
    if not found:
        raise ValueError("no link")
    return tidy(found.group(0).rstrip(".,;:!?)]}\u200e\u200f\u2069"))


# Mirror addresses that chat apps use for previews. The post itself is on the real site.
MIRRORS = {"vxtwitter.com": "x.com", "fxtwitter.com": "x.com", "fixupx.com": "x.com", "fixvx.com": "x.com",
           "twittpr.com": "x.com", "ddinstagram.com": "www.instagram.com", "vxtiktok.com": "www.tiktok.com"}


def tidy(link):
    mirror = on_site(link, MIRRORS)
    if mirror:
        link = re.sub(r"^https?://[^/]+", "https://" + MIRRORS[mirror], link, flags=re.I)
    if site_name(link) == "X" and (post := re.search(r"/([\w]+|i/web)/status(?:es)?/(\d+)(/video/\d)?", link)):
        link = f"https://x.com/{post[1]}/status/{post[2]}{post[3] or ''}"
    return link


def check_public(link):
    """The server must not be used to reach addresses inside the host's own network."""
    if os.environ.get("NAZZEL_LOCAL"):
        return
    host = urllib.parse.urlsplit(link).hostname or ""
    try:
        found = {item[4][0] for item in socket.getaddrinfo(host, None)}
    except OSError:
        raise RuntimeError("could not resolve the address") from None
    if not found or not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
        raise RuntimeError("unsupported url")


def on_site(link, sites):
    host = re.sub(r"^https?://([^/:?#]+).*$", r"\1", link, flags=re.I).lower()
    return next((s for s in sites if host == s or host.endswith("." + s)), None)


def site_name(link):
    return SITES.get(on_site(link, SITES)) or re.sub(r"^https?://(?:www\.)?([^/:?#]+).*$", r"\1", link, flags=re.I)


# ---- yt-dlp ---------------------------------------------------------------------------------

def options(mode, link, folder, **more):
    album = on_site(link, ALBUM_SITES)
    opts = {
        "outtmpl": os.path.join(folder, "%(autonumber)02d.%(ext)s"),
        "noplaylist": True,
        "playlist_items": f"1-{ALBUM_MAX}" if album else "1",
        "ignoreerrors": "only_download" if album else False,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 4,
        "fragment_retries": 4,
        "socket_timeout": 25,
        "concurrent_fragment_downloads": 4,
        "max_filesize": MAX_BYTES,
        "logger": Log(),
        "progress_hooks": [on_progress],
        "cachedir": False,
        **more,
    }
    if mode == "audio":
        opts["format"] = "ba[ext=m4a]/ba/b"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]
        return opts
    # H.264 in MP4 first: it is what the iPhone Photos app always accepts.
    size = mode if mode in ("720", "480") else "1080"
    opts["format"] = "bv*+ba/b"
    opts["format_sort"] = ["vcodec:h264", "lang", f"res:{size}", "quality", "fps", "hdr:12", "acodec:aac"]
    opts["merge_output_format"] = "mp4"
    opts["postprocessors"] = [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}]
    return opts


def on_progress(state):
    if state["status"] == "downloading":
        done = state.get("downloaded_bytes") or 0
        total = state.get("total_bytes") or state.get("total_bytes_estimate")
        if total:
            tell(progress=round(min(done / total, 1), 3))


def run(ydl, link):
    check_public(link)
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


def ways(link, mode, folder):
    """Every way to get the link, in order. Each one gives a list of downloaded entries."""
    import yt_dlp

    def direct(**more):
        with yt_dlp.YoutubeDL(options(mode, link, folder, **more)) as ydl:
            return run(ydl, link)

    def pages():
        with yt_dlp.YoutubeDL(options(mode, link, folder)) as ydl:
            return from_public_pages(ydl, link)

    yield direct
    if site_name(link) == "X":
        yield lambda: direct(extractor_args={"twitter": {"api": ["syndication"]}})
    elif site_name(link) != "YouTube":
        yield pages


# ---- one job ----------------------------------------------------------------------------------

def kind_of(path):
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", path],
                               capture_output=True, text=True, timeout=60)
        return "video" if "video" in probe.stdout else "audio"
    except (OSError, subprocess.SubprocessError):
        return "video"


def safe_name(title):
    name = re.sub(r"[^\w]+", " ", title or "").strip()[:60].strip()
    return name or "video"


def work(link, mode, folder):
    link = find_link(link)
    tell(site=site_name(link))
    first_error, entries = None, []
    for way in ways(link, mode, folder):
        try:
            entries = way()
        except Exception as error:
            first_error = first_error or error
            if final_answer(error):
                break
        if entries:
            break
    if not entries:
        return explain(first_error or RuntimeError("no video"), link)
    files = []
    for entry in entries:
        for item in entry.get("requested_downloads") or []:
            path = item.get("filepath")
            if path and os.path.exists(path):
                files.append({"path": path, "name": safe_name(entry.get("title")) + os.path.splitext(path)[1],
                              "size": os.path.getsize(path), "kind": kind_of(path)})
    return {"files": files}


def final_answer(error):
    """Errors that no other way can change."""
    return "drm" in str(error).lower()


def hidden_on_x(link):
    """X tells its public embeds why a post is not shown."""
    import yt_dlp

    try:
        post = re.search(r"/status/(\d+)", link)[1]
        with yt_dlp.YoutubeDL({"quiet": True, "logger": Log()}) as ydl:
            token = ydl.get_info_extractor("Twitter")._generate_syndication_token(post)
            page, _ = read_page(ydl, f"https://cdn.syndication.twimg.com/tweet-result?id={post}&token={token}")
        data = json.loads(page)
        return bool(data.get("tombstone") or data.get("possibly_sensitive"))
    except Exception:
        return False


def explain(error, link):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    low, name = text.lower(), site_name(link)

    def said(*words):
        return any(word in low for word in words)

    if said("drm"):
        return {"error": "This video is DRM protected. It cannot be downloaded."}
    if said("not a bot", "error 429", "rate-limit", "rate limit", "exceeded the"):
        return {"error": f"{name} is refusing the server right now. Try again later.", "retry": True}
    if said("larger than max-filesize"):
        return {"error": "This video is too big. Choose 720 or 480 in settings and try again."}
    if said("not available in your country", "geo restrict", "geo-restrict"):
        return {"error": "This video is not available in the server's country."}
    if name == "X" and said("no video", "nsfw", "authenticat", "not authorized", "protected"):
        if said("nsfw", "protected", "not authorized") or hidden_on_x(link):
            return {"error": "X shows this post only to signed-in members, so it cannot be downloaded."}
        return {"error": "This X post has no public video."}
    if name in SOCIAL and said("no video", "log in", "login", "logged", "private", "cookies", "authenticat",
                               "authoriz", "empty media", "not available", "unavailable", "unsupported url",
                               "age-restrict", "confirm your age"):
        return {"error": f"{name} does not show this video to the public, or it is refusing the server right now.",
                "retry": True}
    if said("unsupported url", "no video", "no media", "no link"):
        return {"error": "No video was found on this page.", "retry": True}
    if said("log in", "login", "private", "cookies", "confirm your age", "members-only"):
        return {"error": "This video is not public."}
    if said("unavailable", "removed", "error 404", "error 410"):
        return {"error": "This video was removed, or the link is wrong."}
    if said("resolve", "timed out", "network", "connection", "unreachable"):
        return {"error": f"{name} did not answer. Try again.", "retry": True}
    return {"error": f"{name} did not give the video. Try again later.", "retry": True}


def main():
    import yt_dlp  # loaded before the job arrives, so the job starts at once
    import yt_dlp.extractor.extractors  # noqa: F401

    line = sys.stdin.readline()
    if not line.strip():
        return
    job = json.loads(line)
    try:
        answer = work(job["link"], job["mode"] if job["mode"] in MODES else "best", job["folder"])
    except ValueError:
        answer = {"error": "This is not a link."}
    except Exception as error:
        answer = {"error": "The server could not do this. Try again.", "retry": True, "detail": str(error)[:300]}
    tell(**answer, version=yt_dlp.version.__version__)


if __name__ == "__main__":
    main()
