### Fixed
- The hosted backend on Vercel starts faster and uses less CPU. Its bundle was just over Vercel's 250 MB limit, so every cold start reinstalled 56 packages before it could answer. Uvicorn's optional speedups (only Docker and local dev use them) now come from `backend/requirements-server.txt`, which brings the bundle back under the limit.
- `GET /api/mcp` now answers 405 at once. The connector server never sends messages on its own, so the event stream a GET opened sat idle until the platform timeout and kept the function running.
