# NESCA Round 1 Screening Prototypes

Two focused, live-data prototypes built for the **Founding Engineer, AI & Technology** screening task.

- **Live App (Netlify):** https://nesca-round1.netlify.app/
- **GitHub Repository:** https://github.com/pradeepkumar-ux/nesca-round1
- **Backend API (Render):** `https://nesca-round1.onrender.com` *(see `frontend/config.js`)*

---

## Prototypes

### 1. Live Nearby Marketplace (`frontend/nearby.html`)
- Detects GPS via browser geolocation or accepts manual city/area input.
- Converts plain-language searches (e.g., `"pharmacies near me"`, `"coffee shop"`) into sanitized OpenStreetMap queries.
- Uses **Nominatim** with automatic **Photon** fallback for geocoding, and **Overpass API** (`out center`) for live business/service results.
- Renders interactive **Leaflet** map markers, Haversine distances, quick-search category chips, and one-click Google Maps links.

### 2. Topic-Based Social Feed (`frontend/feed.html`)
- Accepts one or more comma-separated keywords/tags (plus one-tap topic presets).
- Fetches real, recent content from **YouTube Data API v3** and **Hacker News (Algolia API)**.
- Merges, de-duplicates by URL, decodes HTML entities, and sorts newest first with a 30-minute in-memory cache to protect YouTube quota.
- Includes source filter pills (`All sources`, `YouTube`, `Hacker News`), client-side keyword filtering, and partial-failure resilience (if one source fails, the other still loads with a warning banner).

---

## Architecture

- **Backend:** Python, FastAPI, `httpx`, `pytest` (`backend/`)
  - `GET /health` — Health check
  - `GET /api/geocode?q=...` — Geocoding (Nominatim + Photon fallback)
  - `GET /api/places?lat=...&lon=...&q=...&radius=...` — Live nearby search (Overpass API)
  - `GET /api/feed?tags=...` — Merged social feed (YouTube + Hacker News)
- **Frontend:** Plain HTML, CSS, JavaScript + Leaflet (`frontend/`) — no build step required.
- **Deployment:** Render (API) + Netlify (static frontend).

---

## Local Setup

### 1. Backend
```bash
cd backend
python3 -m venv ../.venv
source ../.venv/bin/activate   # Windows: ..\.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env           # Add YOUTUBE_API_KEY, CONTACT_EMAIL, ALLOWED_ORIGIN
uvicorn main:app --reload --port 8000
```

### 2. Frontend
In a second terminal:
```bash
cd frontend
python3 -m http.server 5500
```
Open `http://localhost:5500` (for local testing, point `frontend/config.js` to `http://localhost:8000`).

### 3. Run Tests
From `backend/` with the virtual environment active:
```bash
pytest -v
```
Runs 11 unit tests covering plain-language query parsing, Overpass regex sanitization, Haversine distance, tag normalization, URL de-duplication, newest-first sorting, and partial-failure resilience.

---

## Security & Secrets
- No API keys or credentials are committed to this repository (`.env` is gitignored).
- Production secrets (`YOUTUBE_API_KEY`, `CONTACT_EMAIL`, `ALLOWED_ORIGIN`) are configured via Render environment variables.
