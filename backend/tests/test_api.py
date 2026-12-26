import time

import pytest


def sim(client, admin, n=1, mid="demo"):
    r = client.post(f"/api/matches/{mid}/simulate", json={"balls": n}, headers=admin)
    assert r.status_code == 200, r.text
    return r.json()["balls"]


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_auth_flow_and_roles(client, fan, admin):
    headers, user = fan
    assert user["role"] == "fan"
    assert client.get("/api/auth/me", headers=headers).json()["user"]["id"] == user["id"]
    assert client.post("/api/auth/login", json={"email": "nobody@x.dev", "password": "secret12"}).status_code == 401
    dup = client.post("/api/auth/signup", json={"email": "ADMIN@test.dev", "password": "secret12", "name": "X"})
    assert dup.status_code == 409
    # roles enforced on the server
    assert client.post("/api/matches/demo/simulate").status_code == 401
    assert client.post("/api/matches/demo/simulate", headers=headers).status_code == 403
    assert client.post("/api/matches/demo/simulate", headers={"Authorization": "Bearer junk"}).status_code == 401
    # a fan cannot promote themselves by signing up with a role
    r = client.post("/api/auth/signup", json={"email": "sneaky@x.dev", "password": "secret12", "name": "S", "role": "admin"})
    assert r.json()["user"]["role"] == "fan"
    # profile update changes username cleanly
    upd = client.patch("/api/auth/me", json={"name": "Virat Fan"}, headers=headers)
    assert upd.status_code == 200 and upd.json()["user"]["name"] == "Virat Fan"
    assert client.get("/api/auth/me", headers=headers).json()["user"]["name"] == "Virat Fan"
    assert client.patch("/api/auth/me", json={"name": "   "}, headers=headers).status_code == 422
    assert client.patch("/api/auth/me", json={"name": "NoAuth"}).status_code == 401


def test_balls_have_increasing_seq_and_since(client, admin):
    sim(client, admin, 8)
    balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    seqs = [b["seq"] for b in balls]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs) and seqs[0] == 1
    mid = seqs[len(seqs) // 2]
    tail = client.get(f"/api/matches/demo/balls?since={mid}").json()["balls"]
    assert [b["seq"] for b in tail] == [s for s in seqs if s > mid]
    assert client.get("/api/matches/nope/balls").status_code == 404


def test_scoreboard_is_correct_to_the_ball(client, admin):
    sim(client, admin, 20)
    st = client.get("/api/matches/demo/state").json()
    balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    inn = [b for b in balls if b["game"] == st["game"] and b["innings"] == st["innings"]]
    assert st["score"]["runs"] == sum(b["runs"] for b in inn)
    assert st["score"]["wickets"] == sum(1 for b in inn if b["wicket"])
    legal = sum(1 for b in inn if b["legal"])
    assert st["score"]["legal_balls"] == legal and st["score"]["overs"] == f"{legal // 6}.{legal % 6}"
    assert st["score"]["run_rate"] == pytest.approx(round(st["score"]["runs"] * 6 / legal, 2))


def test_websocket_replay_in_order_then_live(client, admin):
    sim(client, admin, 5)
    last = client.get("/api/matches/demo/state").json()["last_seq"]
    sim(client, admin, 4)  # these are "missed" while the fan was offline
    with client.websocket_connect(f"/ws?matchId=demo&since={last}") as ws:
        got = []
        while len(got) < 4:
            m = ws.receive_json()
            if m["type"] == "ball":
                got.append(m["seq"])
        assert got == list(range(last + 1, last + 5))
        sim(client, admin, 1)  # a live ball arrives after the replay
        while True:
            m = ws.receive_json()
            if m["type"] == "ball":
                assert m["seq"] == last + 5
                break


def test_prediction_rules_and_scoring(client, admin, fan):
    headers, _ = fan
    st = client.get("/api/matches/demo/state").json()
    o = st["open_over"]
    body = {"innings": o["innings"], "over": o["over"], "bucket": "6-10"}
    assert client.post("/api/matches/demo/predictions", json=body).status_code == 401
    assert client.post("/api/matches/demo/predictions", json={**body, "bucket": "7-9"}, headers=headers).status_code == 422
    assert client.post("/api/matches/demo/predictions", json=body, headers=headers).status_code == 201
    assert client.post("/api/matches/demo/predictions", json=body, headers=headers).status_code == 409  # no doubles
    # bowl until that over has started -> locked for everyone else
    other_token = client.post("/api/auth/signup", json={"email": "late@test.dev", "password": "secret12", "name": "Late"}).json()["token"]
    for _ in range(80):  # bowl until that over has been completed
        cur = client.get("/api/matches/demo/state").json()
        oo = cur["open_over"]
        if oo and (oo["innings"] != o["innings"] or oo["over"] >= o["over"] + 2):
            break
        sim(client, admin, 1)
    late = client.post("/api/matches/demo/predictions", json=body, headers={"Authorization": f"Bearer {other_token}"})
    assert late.status_code == 409
    time.sleep(0.3)  # scoring runs in a background task
    me = client.get("/api/matches/demo/predictions/me", headers=headers).json()["predictions"]
    assert me[0]["points"] in (0, 3, 10)
    lb = client.get("/api/matches/demo/leaderboard").json()["leaderboard"]
    assert lb and lb[0]["rank"] == 1 and lb[0]["points"] >= 0


def test_chat_rate_limit_and_moderation(client, fan):
    headers, _ = fan
    ok = client.post("/api/matches/demo/chat", json={"text": "What a shot!"}, headers=headers)
    assert ok.status_code == 201
    bad = client.post("/api/matches/demo/chat", json={"text": "you are a stupid idiot, go die"}, headers=headers)
    assert bad.status_code == 422
    codes = [client.post("/api/matches/demo/chat", json={"text": f"msg {i}"}, headers=headers).status_code for i in range(4)]
    assert codes == [201, 201, 429, 429] or codes[-1] == 429  # 5 attempts allowed per 10 s (2 used above)
    assert client.post("/api/matches/demo/chat", json={"text": "hi"}).status_code == 401


def test_ask_the_match_is_grounded(client, admin):
    sim(client, admin, 12)
    facts_state = client.get("/api/matches/demo/state").json()
    r = client.post("/api/matches/demo/ask", json={"question": "Who is the top scorer?"}).json()
    assert r["grounded"] and "top scorer" in r["answer"]
    balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    game = facts_state["game"]
    runs = {}
    for b in balls:
        if b["game"] == game:
            runs[b["batter"]] = runs.get(b["batter"], 0) + b["batter_runs"]
    best = max(runs, key=runs.get)
    assert best in r["answer"] and f"{runs[best]} off" in r["answer"]
    no = client.post("/api/matches/demo/ask", json={"question": "Who won the 2011 World Cup final?"}).json()
    assert no["grounded"] is False
    no2 = client.post("/api/matches/demo/ask", json={"question": "What will the weather be tomorrow?"}).json()
    assert no2["grounded"] is False


def test_upcoming_match_can_be_started_by_admin(client, admin):
    derby = client.get("/api/matches/derby/state").json()
    assert derby["score"] is None
    assert derby["match"]["team_a"] == "Malabar Mavericks"
    assert derby["match"]["team_b"] == "Konkan Knights"
    sim(client, admin, 3, mid="derby")
    st = client.get("/api/matches/derby/state").json()
    assert st["last_seq"] == 3 and st["batting_team"] == "Malabar Mavericks"


def test_fan_reaction_broadcasts_live(client, fan):
    headers, user = fan
    with client.websocket_connect("/ws?matchId=demo") as ws:
        r = client.post("/api/matches/demo/react", json={"emoji": "🔥"}, headers=headers)
        assert r.status_code == 201
        msg = ws.receive_json()
        assert msg["type"] == "reaction" and msg["emoji"] == "🔥" and msg["name"] == user["name"]
    assert client.post("/api/matches/demo/react", json={"emoji": "🚫"}).status_code == 422


def test_seed_admin_syncs_updated_password(client):
    import asyncio
    from app.auth import seed_admin
    from app.config import settings

    original = settings.admin_password
    try:
        settings.admin_password = "rotated-password-1"
        asyncio.run(seed_admin())
        r = client.post("/api/auth/login", json={"email": settings.admin_email, "password": "rotated-password-1"})
        assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
    finally:
        settings.admin_password = original
        asyncio.run(seed_admin())


def test_admin_can_toggle_chat_and_predictions_and_broadcasts_ws(client, admin, fan):
    headers, _ = fan
    sim(client, admin, 1)
    assert client.patch("/api/admin/settings", json={"chat_enabled": False}, headers=headers).status_code == 403

    with client.websocket_connect("/ws?matchId=demo") as ws:
        r = client.patch("/api/admin/settings", json={"chat_enabled": False, "predictions_enabled": False}, headers=admin)
        assert r.status_code == 200
        assert r.json() == {"chat_enabled": False, "predictions_enabled": False}
        msg = ws.receive_json()
        assert msg == {"type": "settings", "chat_enabled": False, "predictions_enabled": False}

    assert client.get("/api/settings").json() == {"chat_enabled": False, "predictions_enabled": False}
    assert client.post("/api/matches/demo/chat", json={"text": "hello"}, headers=headers).status_code == 403
    o = None
    for _ in range(12):
        o = client.get("/api/matches/demo/state").json()["open_over"]
        if o is not None:
            break
        sim(client, admin, 1)
    assert o is not None
    assert client.post("/api/matches/demo/predictions", json={"innings": o["innings"], "over": o["over"], "bucket": "6-10"}, headers=headers).status_code == 403

    restore = client.patch("/api/admin/settings", json={"chat_enabled": True, "predictions_enabled": True}, headers=admin)
    assert restore.status_code == 200
    assert client.post("/api/matches/demo/chat", json={"text": "back on!"}, headers=headers).status_code == 201
    assert client.post("/api/matches/demo/predictions", json={"innings": o["innings"], "over": o["over"], "bucket": "6-10"}, headers=headers).status_code == 201


def test_admin_can_ban_and_unban_users(client, admin):
    r = client.post("/api/auth/signup", json={"email": "troll@x.dev", "password": "secret12", "name": "Troll"})
    assert r.status_code == 201
    tok = r.json()["token"]
    uid = r.json()["user"]["id"]
    fan_headers = {"Authorization": f"Bearer {tok}"}

    assert client.get("/api/admin/users", headers=fan_headers).status_code == 403
    assert client.patch(f"/api/admin/users/{uid}", json={"is_banned": True}, headers=fan_headers).status_code == 403

    users = client.get("/api/admin/users", headers=admin).json()["users"]
    admin_row = next(u for u in users if u["role"] == "admin")
    assert client.patch(f"/api/admin/users/{admin_row['id']}", json={"is_banned": True}, headers=admin).status_code == 400

    banned = client.patch(f"/api/admin/users/{uid}", json={"is_banned": True}, headers=admin)
    assert banned.status_code == 200 and banned.json()["user"]["is_banned"] is True

    assert client.get("/api/auth/me", headers=fan_headers).status_code == 403
    assert client.post("/api/matches/demo/chat", json={"text": "blocked"}, headers=fan_headers).status_code == 403
    assert client.post("/api/matches/demo/react", json={"emoji": "🔥"}, headers=fan_headers).status_code == 403
    assert client.post("/api/auth/login", json={"email": "troll@x.dev", "password": "secret12"}).status_code == 403

    unbanned = client.patch(f"/api/admin/users/{uid}", json={"is_banned": False}, headers=admin)
    assert unbanned.status_code == 200 and unbanned.json()["user"]["is_banned"] is False
    assert client.post("/api/auth/login", json={"email": "troll@x.dev", "password": "secret12"}).status_code == 200
    assert client.get("/api/auth/me", headers=fan_headers).status_code == 200
