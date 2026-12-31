# NESCA Round 1 Submission Note

**Live Frontend:** https://nesca-round1.netlify.app/  
**Repository:** https://github.com/pradeepkumar-ux/nesca-round1  

*(No API keys, passwords, or secrets are included in this note or the repository.)*

---

## 1. Approach

I kept both prototypes deliberately focused and dependency-light: a **FastAPI** backend (`backend/`) serving a static **HTML/CSS/JS** frontend (`frontend/`), deployed on **Render** and **Netlify**.

- **Scenario 1 (Live Nearby Marketplace):** Uses **OpenStreetMap** (Nominatim for geocoding with **Photon** as a fallback, and **Overpass API** for live POIs) paired with **Leaflet** for the map. I chose OpenStreetMap over Google Places to stay within free, keyless public data without requiring a billing account.
- **Scenario 2 (Topic-Based Social Feed):** Combines **YouTube Data API v3** and **Hacker News (Algolia API)** in a single backend endpoint. Both sources are fetched, normalized into a shared schema, de-duplicated by URL, sorted newest first, and cached in memory for 30 minutes to protect YouTube's daily quota.
- **Git hygiene:** Work was committed phase by phase (Phase 1 Marketplace → Phase 2 Social Feed → Phase 3 pytest suite → Phase 4 UI polish & animations) so the repository history is easy to review.

---

## 2. Problem-Solving

Several real-world obstacles came up while building and deploying on free tiers:

- **Plain-language queries to Overpass QL:** Users type things like `"pharmacies near me"` or `"petrol pump"`, not OSM tags. I built a lightweight parser that strips filler words, handles plurals and synonyms, and falls back to a regex-sanitized name search to prevent malformed queries.
- **Polygon POIs missing coordinates:** Overpass returns nodes, ways, and relations; ways/relations do not carry top-level `lat`/`lon`. Using `out center;` ensures every result has usable coordinates for map pins and Haversine distance calculations.
- **YouTube HTML-escaped titles:** Live YouTube responses returned strings like `can&#39;t`. I added client-side entity decoding so titles and creator names render cleanly.
- **Shared-IP rate limiting on Render:** During live testing of `nearby.html`, Render's shared egress IP hit OpenStreetMap's rate limit. Rather than failing silently or faking results, the app surfaces a clear message (`"OpenStreetMap rate limit reached. Wait a few seconds and retry."`) with a working **Retry** button.
- **Testing without burning live quota:** In `backend/tests/test_feed.py`, I used `AsyncMock` *strictly inside the unit test* to verify partial-failure resilience (YouTube failing while Hacker News still returns results with a warning).

---

## 3. Use of AI

I used **Gemini** as a collaborative engineering partner throughout the task—specifically for:
- Structuring the FastAPI endpoints, Overpass QL query builder, and frontend layout.
- Writing the initial `pytest` unit test cases and documentation drafts (`README.md`, `NOTE.md`).
- Debugging environment/deployment details (virtual environment paths, Render/Netlify config, and CORS setup).

All live API integrations, YouTube Cloud Console key restrictions, Git commits, `pytest` runs, and live Render/Netlify verifications were executed and tested by me locally and in production.

---

## 4. Limitations

- **OpenStreetMap rate limits:** Public Overpass and Nominatim instances throttle shared cloud IPs (as seen on Render's free tier). At scale, I would use a self-hosted Overpass/Nominatim mirror, a paid places API (e.g., Google Places / Mapbox), or a shared Redis cache.
- **In-memory cache:** The 30-minute feed cache lives in process memory, so it resets whenever Render restarts or spins down on the free tier. Production would use Redis with per-topic TTLs and stale-while-revalidate.
- **Render free-tier cold starts:** First requests after inactivity can take ~30–50 seconds; the UI uses skeleton loaders and generous timeouts to handle this gracefully.
- **Feed breadth:** Only two platforms (YouTube and Hacker News) are integrated. Adding Reddit, X/Twitter, or RSS requires additional auth, rate-limit handling, and content moderation.

---

## 5. Business Thinking

- **Live Nearby Marketplace:** Serves everyday consumers (and hyperlocal delivery/errand teams) who want instant, real-time discovery without app installs or stale directories. **Monetization:** Verified local business listings, featured placement in search results, booking/click-out commissions, or a B2B API for hyperlocal marketplaces.
- **Topic-Based Social Feed:** Serves founders, researchers, and engineers tired of switching between video platforms and discussion forums to track a fast-moving topic. **Monetization:** Freemium SaaS (free public topics, paid tiers for saved/private feeds, email/Slack digests, AI-summarized daily briefs, and team curation).
