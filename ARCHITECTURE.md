# Krikbuzz Live — Architecture

## 1. System Diagram

```mermaid
flowchart LR
    Client["React + Vite PWA<br/>(HTTP + WebSocket + Service Worker)"]
    API["FastAPI App (backend/app/main.py)<br/>REST API • /ws • Static SPA"]
    Engine["Match Engine (service.py)<br/>Per-match lock • Scorecard • Predictions"]
    Hub["WebSocket Hub (hub.py)<br/>Single JSON serialize • Bounded queues (512)"]
    AI["Grounded AI (ai.py)<br/>4s timeout • Semaphore(4) • Template fallback"]
    DB[("SQLite (WAL) / PostgreSQL (asyncpg)<br/>users, matches, balls, predictions,<br/>chat_messages, innings_summaries, site_settings")]
    Redis[("Optional Redis Pub/Sub<br/>kb:* channels for multi-hub scaling")]
    LLM["OpenAI-compatible LLM<br/>(Groq / Gemini / OpenRouter)"]

    Client <-->|"REST + /ws?matchId=...&since=N"| API
    API --> Engine
    API --> AI
    Engine --> DB
    Engine --> Hub
    Engine -->|"Off-path tasks<br/>(commentary, summary)"| AI
    AI -.->|"Optional when LLM_API_KEY set"| LLM
    Hub <-->|"When REDIS_URL set"| Redis
    Hub -->|"Non-blocking queue push"| Client
```

### Reconnect-Safe Live Delivery Flow

```mermaid
sequenceDiagram
    participant C as Client (useMatch.js)
    participant WS as /ws Endpoint
    participant H as Hub
    participant E as Engine / DB

    Note over E,H: Live delivery path (RUN_SIMULATOR=1 or admin /simulate)
    E->>E: Persist Ball with strictly increasing seq + running totals
    E->>H: hub.publish(matchId, ball)
    E-->>E: Spawn async commentary, over scoring, innings summary

    Note over C,WS: Client connect / reconnect with ?since=N
    C->>WS: Connect /ws?matchId=demo&since=N
    WS->>H: hub.join(matchId) (subscribe first so no live ball is missed)
    WS->>E: Query balls where seq > N (batches of 500)
    E-->>WS: Ordered missed balls
    WS-->>C: Replay missed balls, update client.last_seq
    loop Live pump
        H-->>WS: Queued live events (ball, commentary, chat, reaction, settings, summary, over_result)
        WS-->>C: Skip if seq <= last_seq, else send
    end
```

---

## 2. Data Model

Defined in `backend/app/db.py` using SQLAlchemy 2 async ORM (`Base`):

```mermaid
erDiagram
    USER ||--o{ PREDICTION : places
    USER ||--o{ CHAT_MESSAGE : sends
    MATCH ||--o{ BALL : records
    MATCH ||--o{ PREDICTION : receives
    MATCH ||--o{ CHAT_MESSAGE : hosts
    MATCH ||--o{ INNINGS_SUMMARY : summarizes

    USER {
        int id PK
        string email UK "indexed, lowercase"
        string name
        string password_hash "bcrypt"
        string role "fan | admin"
        bool is_banned "default false"
        datetime created_at
    }
    MATCH {
        string id PK "e.g. demo, derby"
        string title
        string team_a
        string team_b
        int overs "overs per innings"
        string status "upcoming | live"
        datetime created_at
    }
    BALL {
        int id PK
        string match_id FK
        int seq "unique per match (uq_ball_seq)"
        int game "1, 2, 3 ..."
        int innings "1 | 2"
        int over "0-based"
        int ball "legal ball in over"
        string batting_team
        string batter
        string non_striker
        string bowler
        int batter_runs
        int extras
        string extra_type "wide | noball | bye | legbye"
        int runs
        bool is_legal
        bool is_wicket
        string wicket_kind
        string dismissed
        int total_runs "running innings total"
        int total_wickets "running innings total"
        int total_legal "running innings total"
        bool innings_end
        text commentary "async AI or template"
        datetime created_at
    }
    PREDICTION {
        int id PK
        int user_id FK
        string match_id FK
        int game
        int innings
        int over "unique per user/match/game/innings/over (uq_pred)"
        string bucket "0-5 | 6-10 | 11+"
        int points "10 exact, 3 neighbor, 0 miss, null pending"
        int over_runs
        datetime created_at
    }
    CHAT_MESSAGE {
        int id PK
        string match_id FK
        int user_id FK
        string name
        string text
        datetime created_at
    }
    INNINGS_SUMMARY {
        int id PK
        string match_id FK
        int game
        int innings "unique per match/game/innings (uq_summary)"
        string headline
        json highlights
        datetime created_at
    }
    SITE_SETTING {
        string key PK "chat_enabled | predictions_enabled"
        string value "true | false"
    }
```

### Key Constraints & Migration Notes
- **`uq_ball_seq (match_id, seq)` & `ix_ball_innings (match_id, game, innings, over)`:** Guarantee monotonic replay cursors (`seq`) and fast scorecard/over aggregations.
- **`uq_pred (user_id, match_id, game, innings, over)`:** Enforces one prediction per user per over at the database level alongside the server-side lock check (`over < next_over` returns `409`).
- **Startup schema safety (`init_db`):** Uses `pg_advisory_xact_lock` on PostgreSQL to prevent concurrent startup races across hub instances, and runs an idempotent `is_banned` column migration for existing SQLite/Postgres databases.

---

## 3. Architectural Trade-Offs

| Decision | Trade-Off & Rationale |
| --- | --- |
| **Persist-then-broadcast (`seq` cursor)** vs. in-memory-only streaming | Writing every `Ball` to the DB before `hub.publish` adds one write transaction per delivery, but guarantees lossless WebSocket replay (`?since=N`) and exact ball-by-ball scorecards on any reconnect. |
| **Denormalized running totals on `Ball`** (`total_runs`, `total_wickets`, `total_legal`) | Slightly wider `balls` rows in exchange for O(1) latest-score derivation per delivery without scanning the entire innings on every broadcast. |
| **Bounded per-client queues (`QUEUE_SIZE = 512`)** vs. awaiting each socket | `Hub.deliver` serializes JSON once per broadcast and flags overflowing sockets (`dropped = True`, closed with `1013`), preventing a single slow client from stalling other viewers; dropped clients seamlessly catch up via `?since=last_seq`. |
| **Off-path LLM calls with strict grounding (`ai.py`)** vs. inline generation | Commentary and summaries run in background `asyncio` tasks with `Semaphore(4)` and a 4 s timeout; `grounded()` rejects any LLM output introducing ungrounded numbers or capitalized names and falls back to deterministic templates, keeping live delivery fast and hallucination-free even with no `LLM_API_KEY`. |
| **DB-checked roles & bans (`current_user`)** vs. stateless JWT trust | Every authenticated request fetches the `User` row by primary key instead of trusting JWT claims alone. This adds one small DB read per authenticated call, but makes admin bans (`is_banned`) and role checks immediate instead of waiting up to `JWT_HOURS` (72h). |
| **Single simulator leader (`RUN_SIMULATOR`) + optional Redis pub/sub** | Single-instance deployments (like Render Free) need zero external broker; horizontal scaling only requires setting `REDIS_URL`, `RUN_SIMULATOR=0` on replica hubs, and a CDN/cache in front of `/state`. |
| **SQLite (WAL) default vs. PostgreSQL (`asyncpg`)** | SQLite WAL enables zero-config local/test runs with concurrent reads, while `config.py` normalizes `postgres://` / `postgresql://` URLs to `postgresql+asyncpg://` for persistent production deployments (avoiding data loss on ephemeral container disks). |
| **Single-container SPA + API (`Dockerfile`) & network-first HTML `sw.js`** | Serving `frontend/dist` from FastAPI eliminates CORS and extra hosting services. Using network-first for HTML navigation in `sw.js` (`kb-shell-v4`) ensures new deploys appear on the next load while `kb-data-v1` preserves offline scoreboard viewing. |
