# Nazzel

A black screen with one circle. Copy a video link, tap the circle, and the download starts.

**Open it:** https://shenoudamorid.github.io/nazzel/

## Set up on iPhone (once)

1. Open the link in Safari, tap Share, then Add to Home Screen.
2. Open Nazzel from the Home Screen and tap the circle to get the free [a-Shell mini](https://apps.apple.com/app/id1543537943).
3. Come back and tap the circle again. Wait for a green READY.

## How it works

The circle opens a-Shell and runs `nazzel.py`, which reads the copied link and downloads the video on the iPhone itself with [yt-dlp](https://github.com/yt-dlp/yt-dlp). There is no server. Videos come out as MP4 files that the Photos app accepts.

For posts that only members can see, sign in from the settings. The account is used only when the download finds no video without it, and the sign-in stays inside a-Shell on the phone.

It does not download DRM protected video (Netflix, Shahid). Only download what you have the right to keep.

| File | What it does |
| --- | --- |
| `index.html`, `app.js` | The screen, the circle and the settings |
| `nazzel.py` | The download; runs inside a-Shell. Raise `SCRIPT` in `app.js` with every change |
| `sw.js` | Opens the screen without internet. Raise the `CACHE` number with every change |

Fonts: Lalezar and Readex Pro, SIL Open Font License 1.1.
