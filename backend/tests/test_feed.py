import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import feed
from feed import get_social_feed, merge_and_deduplicate, normalize_tags


def test_normalize_tags_deduplicates_and_lowercases():
    tags = normalize_tags("AI,  agents , ai, Python, FastAPI, extra1, extra2")
    assert tags == ["ai", "agents", "python", "fastapi", "extra1"]


def test_merge_and_deduplicate_sorts_newest_first():
    items = [
        {
            "source": "hacker_news",
            "title": "Older HN",
            "creator": "alice",
            "url": "https://example.com/post-1/",
            "published_at": "2026-12-30T10:00:00+00:00",
            "thumbnail": None,
        },
        {
            "source": "youtube",
            "title": "Duplicate URL",
            "creator": "bob",
            "url": "https://example.com/post-1",
            "published_at": "2026-12-31T08:00:00+00:00",
            "thumbnail": "https://img.example.com/thumb.jpg",
        },
        {
            "source": "youtube",
            "title": "Newest Video",
            "creator": "carol",
            "url": "https://www.youtube.com/watch?v=abc123",
            "published_at": "2026-12-31T12:00:00+00:00",
            "thumbnail": "https://img.example.com/thumb2.jpg",
        },
    ]

    merged = merge_and_deduplicate(items)
    assert len(merged) == 2
    assert merged[0]["title"] == "Newest Video"
    assert merged[1]["url"].startswith("https://example.com/post-1")


@pytest.mark.asyncio
async def test_partial_failure_returns_working_source_and_warning():
    feed._cache.clear()

    hn_mock = [
        {
            "source": "hacker_news",
            "title": "Working HN Story",
            "creator": "pg",
            "url": "https://news.ycombinator.com/item?id=99999",
            "published_at": "2026-12-31T09:00:00+00:00",
            "thumbnail": None,
        }
    ]

    with (
        patch("feed.fetch_youtube_items", new=AsyncMock(return_value=([], "YouTube quota exceeded"))),
        patch("feed.fetch_hn_items", new=AsyncMock(return_value=(hn_mock, None))),
    ):
        result = await get_social_feed("ai, agents")

    assert result["count"] == 1
    assert result["items"][0]["source"] == "hacker_news"
    assert result["sources"]["youtube"]["ok"] is False
    assert result["sources"]["hacker_news"]["ok"] is True
    assert any("YouTube quota exceeded" in w for w in result["warnings"])
