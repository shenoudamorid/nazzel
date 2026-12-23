# Nazzel

An all-black app with one circle. Copy a video link, tap the circle, and the video comes to the iPhone. Everything happens inside the app.

**Open it:** https://shenoudamorid.github.io/nazzel/

## Set up (once)

1. Open the link in Safari, tap Share, then Add to Home Screen.
2. Make your own free server on [Railway](https://railway.com/new/github), which needs no card: sign in with GitHub, choose this repository, and wait for the build. Then open the service, Settings, Networking, Generate Domain.
3. Copy that address, open the app, and tap the circle.

The server is a plain `Dockerfile`, so any host that runs one will do.

## How it works

A web page may not read videos from other sites, so a small server does it. The app sends the link, the server downloads the video, and the app takes the file, keeps it in its library, and hands it to Photos.

No account is used anywhere. Each link is tried in more than one way:

1. [yt-dlp](https://github.com/yt-dlp/yt-dlp) with browser-like networking (`curl_cffi`). For X also its embed data.
2. The page a site offers for embedding the post (Instagram, Facebook, TikTok, Threads).
3. The post's own public page.

After the first failure the server fetches the newest yt-dlp and tries again.

## Limits

- Posts that a site shows only to its members, and DRM protected video, are not downloaded.
- Sites sometimes refuse servers. YouTube does it most of the time.
- Railway's Free plan gives $5 of usage a month and lets the server sleep after a few quiet minutes. Read its fair use policy.
- Only download what you have the right to keep.

| File | What it does |
| --- | --- |
| `index.html`, `app.js` | The app |
| `sw.js` | Opens the app without internet. Raise the `CACHE` number with every change |
| `server/server.py` | Takes jobs from the app and serves the files. Deletes them after 20 minutes |
| `server/engine.py` | Finds and downloads one video |
| `Dockerfile`, `railway.json` | How a host builds and runs the server |

Font: Jost, SIL Open Font License 1.1.
