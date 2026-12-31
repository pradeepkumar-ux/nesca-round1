import math
import sys
from pathlib import Path

# Allow importing backend modules directly when running pytest from backend/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from places import (
    build_overpass_query,
    haversine_km,
    parse_search_query,
    sanitize_overpass_regex,
)


def test_parse_strips_filler_and_handles_plural():
    parsed = parse_search_query("Find pharmacies near me please")
    assert parsed["mode"] == "tags"
    assert ("amenity", "pharmacy") in parsed["tags"]


def test_parse_handles_synonyms():
    assert parse_search_query("I need a petrol pump")["tags"] == [("amenity", "fuel")]
    assert parse_search_query("coffee shop nearby")["tags"] == [("amenity", "cafe")]
    assert parse_search_query("plumber around me")["tags"] == [("craft", "plumber")]


def test_parse_unknown_term_sanitizes_for_name_search():
    parsed = parse_search_query('find "Apollo; DROP TABLE"!!')
    assert parsed["mode"] == "name"
    assert ";" not in parsed["term"]
    assert '"' not in parsed["term"]
    assert "!" not in parsed["term"]


def test_parse_empty_after_stripping_filler():
    assert parse_search_query("near me find please")["mode"] == "empty"


def test_sanitize_overpass_regex_truncates_and_cleans():
    dirty = 'Cafe$^*()[]\n' + ("a" * 100)
    cleaned = sanitize_overpass_regex(dirty)
    assert len(cleaned) <= 60
    assert "$" not in cleaned
    assert "[" not in cleaned


def test_build_overpass_query_uses_out_center():
    parsed = {"mode": "tags", "term": "cafe", "tags": [("amenity", "cafe")]}
    ql = build_overpass_query(12.92, 77.59, 1000, parsed)
    assert 'nwr["amenity"="cafe"](around:1000,12.92,77.59);' in ql
    assert "out center" in ql


def test_haversine_km_same_point_is_zero():
    assert haversine_km(12.9279, 77.5937, 12.9279, 77.5937) == 0.0


def test_haversine_km_known_distance():
    # Bengaluru (~12.9716, 77.5946) to Mysuru (~12.2958, 76.6394) is ~128 km straight-line
    dist = haversine_km(12.9716, 77.5946, 12.2958, 76.6394)
    assert 120 < dist < 135
    assert math.isfinite(dist)
