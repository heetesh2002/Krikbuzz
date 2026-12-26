# Krikbuzz Live

Real-time cricket match centre: FastAPI + WebSockets + SQLAlchemy (SQLite/Postgres) + React (Vite).

## Run it
```bash
# one command: Postgres + Redis + two hub instances
cp .env.example .env && docker compose up --build        # http://localhost:8000

# or locally
cd frontend && npm i && npm run build && cp -r dist ../backend/static
cd ../backend && pip install -r requirements.txt && uvicorn app.main:app --port 8000
```
The `demo` match plays itself forever (one delivery every 2.5 s, `SIM_INTERVAL`). The admin login comes from
`ADMIN_EMAIL` / `ADMIN_PASSWORD` (defaults `admin@krikbuzz.live` / `admin12345`; change them in production).
Signup always creates a `fan`; the role is read from the database on every request.

## Tests
`cd backend && pytest` (contract, scorecard maths, replay, predictions, chat, Ask) and `cd frontend && npm test`.

## How the hard parts work
- **Reconnect without missing a ball.** Every delivery is stored with a per-match increasing `seq`, then broadcast.
  `/ws?matchId=demo&since=N`: the server subscribes the socket first, replays `seq > N` from the DB in order, then
  streams live; anything already replayed is skipped by `seq`. A client that falls behind is dropped and replays on reconnect.
- **Fan-out.** One JSON serialisation per ball, a bounded queue and writer task per socket, so a slow phone never delays others.
  Measured locally: 50 clients, worst arrival spread 7 ms.
- **Scoreboard.** Overs and run rate use legal balls only; running totals are stored on each ball so any client is correct to the ball.
- **Predictions.** Unique (user, match, game, innings, over); locked once any ball of that over exists; scored when the over ends (10 / 3 / 0).
- **AI never invents stats.** Commentary sees only that ball's data; "Ask the match" answers from SQL-derived facts. Every LLM output is
  checked (numbers and names must exist in the facts) and replaced by a template or a refusal if not. LLM calls are timeout-bounded and
  run off the live path. Without `LLM_API_KEY` everything still works with deterministic templates.
- **Moderation.** Keyword and obfuscation pass, then an LLM check: 422 on abuse, 429 above 5 messages per 10 s.
- **At 100,000 fans** the first things to break are per-process socket fan-out and the `/state` read on page load. Fixes: more hub
  instances (Redis pub/sub is supported via `REDIS_URL`), a CDN or cache in front of `/state`, a single simulator leader (`RUN_SIMULATOR`).

## Notes
Bonus features included: offline PWA scorecard caching, voice "Ask the match", live win probability bar, live fan reactions, full scorecard stats tab, shareable match summary, profile editor, and White/Dark winter theme.
The demo loops through games (game 1, 2, 3 ...); innings are 1 or 2 within a game.
