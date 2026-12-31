import os
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from feed import get_social_feed
from places import PlaceServiceError, geocode_location, search_places

app = FastAPI(title="NESCA Prototypes API", version="1.0.0")

raw_origins = os.getenv(
    "ALLOWED_ORIGIN",
    "http://localhost:5500,http://127.0.0.1:5500,http://localhost:8080",
)
allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/geocode")
async def api_geocode(q: str = Query(..., min_length=2, description="City, area, or address")):
    try:
        results = await geocode_location(q)
        return {"query": q, "results": results}
    except PlaceServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@app.get("/api/places")
async def api_places(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    q: str = Query(..., min_length=1, description="Plain-language search or keyword"),
    radius: int = Query(2000, ge=200, le=15000, description="Search radius in meters"),
):
    try:
        return await search_places(lat=lat, lon=lon, query=q, radius_m=radius)
    except PlaceServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@app.get("/api/feed")
async def api_feed(
    tags: str = Query(..., min_length=1, description="Comma-separated keywords or tags, e.g. ai,agents"),
):
    return await get_social_feed(tags)
