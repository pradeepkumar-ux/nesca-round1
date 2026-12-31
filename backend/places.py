import asyncio
import math
import os
import re
import time
from typing import Any

import httpx

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
PHOTON_URL = "https://photon.komoot.io/api/"
OVERPASS_PRIMARY_URL = os.getenv(
    "OVERPASS_PRIMARY_URL", "https://overpass-api.de/api/interpreter"
)
OVERPASS_FALLBACK_URL = os.getenv(
    "OVERPASS_FALLBACK_URL", "https://overpass.kumi.systems/api/interpreter"
)

CACHE_TTL_SECONDS = 300
HTTP_TIMEOUT_SECONDS = 15.0

FILLER_PHRASES = [
    r"\bnear me\b",
    r"\bnearby\b",
    r"\baround me\b",
    r"\bclose to me\b",
    r"\bin my area\b",
    r"\bfind me\b",
    r"\bfind\b",
    r"\bshow me\b",
    r"\bshow\b",
    r"\blooking for\b",
    r"\bi need a\b",
    r"\bi need an\b",
    r"\bi need\b",
    r"\bwhere is the nearest\b",
    r"\bwhere is\b",
    r"\bnearest\b",
    r"\bbest\b",
    r"\bopen now\b",
    r"\bplease\b",
]

TAG_MAP: dict[str, list[tuple[str, str]]] = {
    "pharmacy": [("amenity", "pharmacy")],
    "chemist": [("amenity", "pharmacy")],
    "drugstore": [("amenity", "pharmacy")],
    "medical store": [("amenity", "pharmacy")],
    "hospital": [("amenity", "hospital")],
    "clinic": [("amenity", "clinic")],
    "doctor": [("amenity", "doctors"), ("healthcare", "doctor")],
    "physician": [("amenity", "doctors"), ("healthcare", "doctor")],
    "dentist": [("amenity", "dentist")],
    "restaurant": [("amenity", "restaurant")],
    "food": [("amenity", "restaurant"), ("amenity", "fast_food")],
    "eatery": [("amenity", "restaurant")],
    "dining": [("amenity", "restaurant")],
    "cafe": [("amenity", "cafe")],
    "coffee": [("amenity", "cafe")],
    "coffee shop": [("amenity", "cafe")],
    "bakery": [("shop", "bakery")],
    "supermarket": [("shop", "supermarket")],
    "grocery": [("shop", "supermarket"), ("shop", "convenience")],
    "groceries": [("shop", "supermarket"), ("shop", "convenience")],
    "mart": [("shop", "supermarket")],
    "atm": [("amenity", "atm")],
    "cash": [("amenity", "atm")],
    "bank": [("amenity", "bank")],
    "fuel": [("amenity", "fuel")],
    "petrol": [("amenity", "fuel")],
    "gas station": [("amenity", "fuel")],
    "diesel": [("amenity", "fuel")],
    "plumber": [("craft", "plumber")],
    "plumbing": [("craft", "plumber")],
    "electrician": [("craft", "electrician")],
    "electrical": [("craft", "electrician")],
    "mechanic": [("shop", "car_repair"), ("craft", "car_repair")],
    "car repair": [("shop", "car_repair")],
    "garage": [("shop", "car_repair")],
    "salon": [("shop", "hairdresser"), ("shop", "beauty")],
    "barber": [("shop", "hairdresser")],
    "haircut": [("shop", "hairdresser")],
    "gym": [("leisure", "fitness_centre")],
    "fitness": [("leisure", "fitness_centre")],
    "workout": [("leisure", "fitness_centre")],
}

_cache: dict[str, tuple[float, Any]] = {}
_nominatim_lock = asyncio.Lock()
_last_nominatim_call = 0.0


def _get_user_agent() -> str:
    email = os.getenv("CONTACT_EMAIL", "dev@example.com").strip()
    return f"NESCA-NearbyMarketplace/1.0 ({email})"


def _cache_get(key: str) -> Any | None:
    entry = _cache.get(key)
    if not entry:
        return None
    expires_at, value = entry
    if time.monotonic() > expires_at:
        _cache.pop(key, None)
        return None
    return value


def _cache_set(key: str, value: Any, ttl: int = CACHE_TTL_SECONDS) -> None:
    _cache[key] = (time.monotonic() + ttl, value)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = (
        math.sin(dp / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    )
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def sanitize_overpass_regex(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\s\-&]", "", text).strip()
    return re.sub(r"\s+", " ", cleaned)[:60]


def _normalize_word(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("es") and len(word) > 4 and word[-3] in "sxzho":
        return word[:-2]
    if word.endswith("s") and len(word) > 3 and not word.endswith("ss"):
        return word[:-1]
    return word


def parse_search_query(raw_query: str) -> dict[str, Any]:
    q = raw_query.lower().strip()
    for pattern in FILLER_PHRASES:
        q = re.sub(pattern, " ", q)
    q = re.sub(r"\s+", " ", q).strip(" ,.?!-")

    if not q:
        return {"mode": "empty", "term": "", "tags": []}

    if q in TAG_MAP:
        return {"mode": "tags", "term": q, "tags": TAG_MAP[q]}

    singular_phrase = _normalize_word(q)
    if singular_phrase in TAG_MAP:
        return {"mode": "tags", "term": singular_phrase, "tags": TAG_MAP[singular_phrase]}

    matched_tags: list[tuple[str, str]] = []
    for token in q.split():
        norm = _normalize_word(token)
        if token in TAG_MAP:
            matched_tags.extend(TAG_MAP[token])
        elif norm in TAG_MAP:
            matched_tags.extend(TAG_MAP[norm])

    if matched_tags:
        unique_tags = list(dict.fromkeys(matched_tags))
        return {"mode": "tags", "term": q, "tags": unique_tags}

    safe_term = sanitize_overpass_regex(q)
    if not safe_term:
        return {"mode": "empty", "term": "", "tags": []}
    return {"mode": "name", "term": safe_term, "tags": []}


def build_overpass_query(lat: float, lon: float, radius_m: int, parsed: dict[str, Any]) -> str:
    clauses: list[str] = []
    if parsed["mode"] == "tags":
        for key, value in parsed["tags"]:
            clauses.append(f'nwr["{key}"="{value}"](around:{radius_m},{lat},{lon});')
    elif parsed["mode"] == "name":
        term = parsed["term"]
        clauses.append(f'nwr["name"~"{term}",i](around:{radius_m},{lat},{lon});')
    else:
        return ""

    body = "\n  ".join(clauses)
    return f"""[out:json][timeout:12];
(
  {body}
);
out center 50;"""


def _format_address(tags: dict[str, str]) -> str | None:
    parts = [
        tags.get("addr:housenumber"),
        tags.get("addr:street"),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
        tags.get("addr:city"),
        tags.get("addr:postcode"),
    ]
    cleaned = [p.strip() for p in parts if p and p.strip()]
    return ", ".join(cleaned) if cleaned else None


class PlaceServiceError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


async def geocode_location(query: str) -> list[dict[str, Any]]:
    q = query.strip()
    if len(q) < 2:
        raise PlaceServiceError(400, "Please enter at least 2 characters for the location.")

    cache_key = f"geocode:{q.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    global _last_nominatim_call
    headers = {"User-Agent": _get_user_agent()}
    results: list[dict[str, Any]] = []
    nominatim_error: PlaceServiceError | None = None

    # 1. Try Nominatim first (max 1 req/sec)
    async with _nominatim_lock:
        elapsed = time.monotonic() - _last_nominatim_call
        if elapsed < 1.0:
            await asyncio.sleep(1.0 - elapsed)
        _last_nominatim_call = time.monotonic()

        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
                resp = await client.get(
                    NOMINATIM_URL,
                    params={"q": q, "format": "json", "limit": 5},
                    headers=headers,
                )
            if resp.status_code == 200:
                raw = resp.json()
                results = [
                    {
                        "display_name": item.get("display_name", "Unknown location"),
                        "lat": float(item["lat"]),
                        "lon": float(item["lon"]),
                    }
                    for item in raw
                    if "lat" in item and "lon" in item
                ]
            else:
                nominatim_error = PlaceServiceError(
                    502, f"Geocoding service returned HTTP {resp.status_code}. Please retry."
                )
        except (httpx.TimeoutException, httpx.RequestError):
            nominatim_error = PlaceServiceError(502, "Could not reach Nominatim geocoding service.")

    # 2. If Nominatim blocked (403/429) or failed, fall back to Photon (OSM-based)
    if not results and nominatim_error is not None:
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
                resp = await client.get(
                    PHOTON_URL,
                    params={"q": q, "limit": 5},
                    headers=headers,
                )
            if resp.status_code == 200:
                features = resp.json().get("features", [])
                for feat in features:
                    coords = feat.get("geometry", {}).get("coordinates", [])
                    props = feat.get("properties", {})
                    if len(coords) == 2:
                        name_parts = [
                            props.get("name"),
                            props.get("district") or props.get("suburb"),
                            props.get("city"),
                            props.get("state"),
                            props.get("country"),
                        ]
                        display = ", ".join(p for p in name_parts if p) or q
                        results.append(
                            {
                                "display_name": display,
                                "lat": float(coords[1]),
                                "lon": float(coords[0]),
                            }
                        )
            else:
                raise PlaceServiceError(
                    502, f"Geocoding fallback returned HTTP {resp.status_code}. Please retry."
                )
        except (httpx.TimeoutException, httpx.RequestError):
            raise nominatim_error

    _cache_set(cache_key, results, ttl=600)
    return results


async def _post_overpass(url: str, ql: str) -> httpx.Response:
    headers = {
        "User-Agent": _get_user_agent(),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
        return await client.post(url, data={"data": ql}, headers=headers)


async def search_places(lat: float, lon: float, query: str, radius_m: int) -> dict[str, Any]:
    radius_m = max(200, min(radius_m, 15000))
    parsed = parse_search_query(query)
    if parsed["mode"] == "empty":
        raise PlaceServiceError(400, "Please enter a business or service to search for.")

    cache_key = f"places:{round(lat, 3)}:{round(lon, 3)}:{radius_m}:{parsed['mode']}:{parsed['term']}:{parsed['tags']}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    ql = build_overpass_query(lat, lon, radius_m, parsed)
    servers = [OVERPASS_PRIMARY_URL]
    if OVERPASS_FALLBACK_URL and OVERPASS_FALLBACK_URL != OVERPASS_PRIMARY_URL:
        servers.append(OVERPASS_FALLBACK_URL)

    last_error: PlaceServiceError | None = None
    data: dict[str, Any] | None = None
    used_server = ""

    for server_url in servers:
        try:
            resp = await _post_overpass(server_url, ql)
            if resp.status_code == 429:
                last_error = PlaceServiceError(
                    429, "OpenStreetMap Overpass rate limit reached. Please wait and retry."
                )
                continue
            if resp.status_code >= 500:
                last_error = PlaceServiceError(
                    502, "OpenStreetMap Overpass server is temporarily unavailable."
                )
                continue
            if resp.status_code >= 400:
                last_error = PlaceServiceError(
                    502, "OpenStreetMap Overpass rejected the query."
                )
                continue
            data = resp.json()
            used_server = server_url
            break
        except httpx.TimeoutException:
            last_error = PlaceServiceError(
                504, "OpenStreetMap Overpass timed out. Try a smaller radius or retry."
            )
        except httpx.RequestError:
            last_error = PlaceServiceError(
                502, "Could not connect to OpenStreetMap Overpass."
            )

    if data is None:
        raise last_error or PlaceServiceError(502, "Failed to fetch nearby places.")

    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for el in data.get("elements", []):
        osm_type = el.get("type", "node")
        osm_id = el.get("id")
        unique_key = f"{osm_type}/{osm_id}"
        if unique_key in seen_ids:
            continue
        seen_ids.add(unique_key)

        el_lat = el.get("lat") if "lat" in el else el.get("center", {}).get("lat")
        el_lon = el.get("lon") if "lon" in el else el.get("center", {}).get("lon")
        if el_lat is None or el_lon is None:
            continue

        tags = el.get("tags", {})
        name = tags.get("name") or tags.get("brand") or tags.get("operator") or f"Unnamed {parsed['term'].title()}"
        distance_km = haversine_km(lat, lon, el_lat, el_lon)

        results.append(
            {
                "id": unique_key,
                "name": name,
                "category": (
                    tags.get("amenity")
                    or tags.get("shop")
                    or tags.get("craft")
                    or tags.get("leisure")
                    or "place"
                ),
                "lat": el_lat,
                "lon": el_lon,
                "distance_km": round(distance_km, 2),
                "address": _format_address(tags),
                "opening_hours": tags.get("opening_hours"),
                "osm_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
            }
        )

    results.sort(key=lambda item: item["distance_km"])

    payload = {
        "query": query,
        "parsed": parsed,
        "radius_m": radius_m,
        "server": used_server,
        "count": len(results),
        "results": results,
        "cached": False,
    }
    _cache_set(cache_key, payload, ttl=CACHE_TTL_SECONDS)
    return payload
