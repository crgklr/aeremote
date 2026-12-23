"""Thumbnails for YouTube, whose TV app never gives the Apple TV a picture.

The TV does report the title, channel and length, which is enough to find the
video by searching YouTube. Only a sure match counts; otherwise there is none.
"""
import aiohttp

APP = "com.google.ios.youtube"
SEARCH = "https://www.youtube.com/youtubei/v1/search"
CLIENT = {"client": {"clientName": "WEB", "clientVersion": "2.20261201.00.00", "hl": "en"}}


def _plain(text):
    return " ".join((text or "").split()).casefold()


def _seconds(clock):
    total = 0
    for part in clock.split(":"):
        total = total * 60 + int(part)
    return total


def _videos(node):
    if isinstance(node, dict):
        if "videoRenderer" in node:
            yield node["videoRenderer"]
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            yield from _videos(child)


def pick(results, title, channel, length):
    """The id of the video with this title and length (or channel, for live video)."""
    for video in _videos(results):
        name = "".join(run["text"] for run in video.get("title", {}).get("runs", []))
        if _plain(name) != _plain(title):
            continue
        clock = video.get("lengthText", {}).get("simpleText")
        owner = "".join(run["text"] for run in video.get("ownerText", {}).get("runs", []))
        if (abs(_seconds(clock) - length) <= 2) if clock and length else (channel and _plain(owner) == _plain(channel)):
            return video["videoId"]
    return None


async def thumbnail(title, channel, length):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as web:
        async with web.post(SEARCH, json={"context": CLIENT, "query": f"{title} {channel or ''}".strip()}) as reply:
            reply.raise_for_status()
            video = pick(await reply.json(), title, channel, length)
        if not video:
            return None
        async with web.get(f"https://i.ytimg.com/vi/{video}/mqdefault.jpg") as reply:
            return await reply.read() if reply.status == 200 else None
