import asyncio
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"

FEED_CACHE_TTL_SECONDS = 1800  # 30 minutes (protects YouTube ~100/day search quota)
HTTP_TIMEOUT_SECONDS = 15.0
LOOKBACK_DAYS = 14

_cache: dict[str, tuple[float, Any]] = {}


def _cache_get(key: str) -> Any | None:
    entry = _cache.get(key)
    if not entry:
        return None
    expires_at, value = entry
    if time.monotonic() > expires_at:
        _cache.pop(key, None)
        return None
    return value


def _cache_set(key: str, value: Any, ttl: int = FEED_CACHE_TTL_SECONDS) -> None:
    _cache[key] = (time.monotonic() + ttl, value)


def normalize_tags(raw_tags: str) -> list[str]:
    """Split comma-separated tags, lowercase, deduplicate, and limit count."""
    seen: set[str] = set()
    result: list[str] = []
    for part in raw_tags.split(","):
        tag = re.sub(r"\s+", " ", part.strip().lower())
        if len(tag) >= 1 and tag not in seen:
            seen.add(tag)
            result.append(tag[:40])
    return result[:5]


def _parse_iso_to_utc(value: str | None) -> str:
    """Ensure publication timestamps are normalized to ISO-8601 UTC."""
    if not value:
        return datetime.now(timezone.utc).isoformat()
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        return datetime.now(timezone.utc).isoformat()


def _sort_key_utc(item: dict[str, Any]) -> str:
    return item.get("published_at") or ""


def merge_and_deduplicate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate by URL (case-insensitive, stripped) and sort newest first."""
    seen_urls: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in items:
        url = (item.get("url") or "").strip().lower().rstrip("/")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        unique.append(item)
    unique.sort(key=_sort_key_utc, reverse=True)
    return unique


async def fetch_youtube_items(tags: list[str]) -> tuple[list[dict[str, Any]], str | None]:
    """Fetch recent YouTube videos matching any of the tags (joined with |)."""
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key or api_key == "your_youtube_data_api_v3_key_here":
        return [], "YOUTUBE_API_KEY is not configured on the server."

    published_after = (
        datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    params = {
        "part": "snippet",
        "type": "video",
        "order": "date",
        "q": " | ".join(tags),
        "publishedAfter": published_after,
        "maxResults": 25,
        "key": api_key,
    }

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            resp = await client.get(YOUTUBE_SEARCH_URL, params=params)
    except httpx.TimeoutException:
        return [], "YouTube Data API timed out."
    except httpx.RequestError:
        return [], "Could not reach YouTube Data API."

    if resp.status_code == 403:
        return [], "YouTube API quota exceeded or key restricted (HTTP 403)."
    if resp.status_code == 429:
        return [], "YouTube API rate limit reached (HTTP 429)."
    if resp.status_code >= 400:
        return [], f"YouTube Data API returned HTTP {resp.status_code}."

    data = resp.json()
    items: list[dict[str, Any]] = []
    for raw in data.get("items", []):
        video_id = raw.get("id", {}).get("videoId")
        snippet = raw.get("snippet", {})
        if not video_id:
            continue

        thumbs = snippet.get("thumbnails", {})
        thumb_url = (
            thumbs.get("medium", {}).get("url")
            or thumbs.get("high", {}).get("url")
            or thumbs.get("default", {}).get("url")
        )

        items.append(
            {
                "source": "youtube",
                "title": snippet.get("title") or "Untitled video",
                "creator": snippet.get("channelTitle") or "Unknown channel",
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "published_at": _parse_iso_to_utc(snippet.get("publishedAt")),
                "thumbnail": thumb_url,
            }
        )
    return items, None


async def fetch_hn_items(tags: list[str]) -> tuple[list[dict[str, Any]], str | None]:
    """Query Hacker News Algolia API separately for each tag (recent 14 days)."""
    cutoff_ts = int(
        (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).timestamp()
    )

    async def _fetch_single_tag(client: httpx.AsyncClient, tag: str) -> list[dict[str, Any]]:
        params = {
            "query": tag,
            "tags": "story",
            "numericFilters": f"created_at_i>{cutoff_ts}",
            "hitsPerPage": 20,
        }
        resp = await client.get(HN_SEARCH_URL, params=params)
        if resp.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HN HTTP {resp.status_code}", request=resp.request, response=resp
            )
        hits = resp.json().get("hits", [])
        results: list[dict[str, Any]] = []
        for hit in hits:
            obj_id = hit.get("objectID")
            url = hit.get("url") or (
                f"https://news.ycombinator.com/item?id={obj_id}" if obj_id else None
            )
            if not url:
                continue
            results.append(
                {
                    "source": "hacker_news",
                    "title": hit.get("title") or "Untitled story",
                    "creator": hit.get("author") or "unknown",
                    "url": url,
                    "published_at": _parse_iso_to_utc(hit.get("created_at")),
                    "thumbnail": None,
                }
            )
        return results

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            tasks = [_fetch_single_tag(client, tag) for tag in tags]
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    except httpx.RequestError:
        return [], "Could not reach Hacker News Algolia API."

    collected: list[dict[str, Any]] = []
    errors = 0
    for outcome in outcomes:
        if isinstance(outcome, Exception):
            errors += 1
        else:
            collected.extend(outcome)

    if errors == len(tags):
        return [], "Hacker News Algolia API failed for all requested tags."
    if errors > 0:
        return collected, f"Hacker News partially failed for {errors} of {len(tags)} tag(s)."
    return collected, None


async def get_social_feed(raw_tags: str) -> dict[str, Any]:
    """Fetch, normalize, merge, deduplicate, and cache the multi-source feed."""
    tags = normalize_tags(raw_tags)
    if not tags:
        return {
            "tags": [],
            "count": 0,
            "items": [],
            "sources": {},
            "warnings": ["Please provide at least one keyword or tag."],
            "cached": False,
        }

    cache_key = f"feed:{','.join(sorted(tags))}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    (yt_items, yt_err), (hn_items, hn_err) = await asyncio.gather(
        fetch_youtube_items(tags),
        fetch_hn_items(tags),
    )

    merged = merge_and_deduplicate(yt_items + hn_items)
    warnings: list[str] = []
    if yt_err:
        warnings.append(yt_err)
    if hn_err:
        warnings.append(hn_err)

    payload = {
        "tags": tags,
        "count": len(merged),
        "items": merged,
        "sources": {
            "youtube": {"ok": yt_err is None, "count": len(yt_items), "error": yt_err},
            "hacker_news": {"ok": hn_err is None, "count": len(hn_items), "error": hn_err},
        },
        "warnings": warnings,
        "cached": False,
    }

    # Cache only if at least one source succeeded without error
    if yt_err is None or hn_err is None:
        _cache_set(cache_key, payload, ttl=FEED_CACHE_TTL_SECONDS)

    return payload
