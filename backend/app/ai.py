"""AI features: per-ball commentary, "Ask the match", chat moderation and innings summaries.

Guardrails (the point of this module):
  * the LLM only ever sees structured data we computed from the database;
  * every answer is checked: numbers and names must already exist in that data, otherwise we
    throw the LLM output away and use a deterministic, template-based answer;
  * every LLM call has a short timeout and a fallback, so AI can never block the live feed.
"""
from __future__ import annotations

import asyncio
import json
import re
import unicodedata

import httpx

from .config import llm_endpoint, settings

_client: httpx.AsyncClient | None = None
_sem = asyncio.Semaphore(4)  # never more than 4 LLM calls in flight


def llm_enabled() -> bool:
    return bool(settings.llm_api_key)


async def _chat(system: str, user: str, max_tokens: int = 120, json_mode: bool = False) -> str | None:
    """One OpenAI-compatible chat completion (Groq, Gemini and OpenRouter all speak it)."""
    global _client
    if not llm_enabled():
        return None
    if _client is None:
        _client = httpx.AsyncClient(timeout=settings.llm_timeout)
    base, model = llm_endpoint()
    body = {"model": model, "temperature": 0.4, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    try:
        async with _sem:
            r = await _client.post(f"{base}/chat/completions", json=body,
                                   headers={"Authorization": f"Bearer {settings.llm_api_key}"})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


# ---- grounding checks ------------------------------------------------------------------------
_NUM = re.compile(r"\d+(?:\.\d+)?")
_CAP = re.compile(r"\b[A-Z][a-z]{2,}\b")
_OK_WORDS = {"The", "This", "That", "And", "But", "Not", "Out", "Wide", "Bye", "Leg", "Dot", "Four", "Six",
             "One", "Two", "Three", "No", "Ball", "Over", "Overs", "Run", "Runs", "Wicket", "Wickets",
             "Innings", "Game", "Match", "Who", "For", "Off", "With", "From", "Both", "Here"}


def grounded(text: str, data: str) -> bool:
    """True if every number and every capitalised name in `text` already appears in `data`."""
    allowed_nums = set(_NUM.findall(data))
    if any(n not in allowed_nums for n in _NUM.findall(text)):
        return False
    low = data.lower()
    words = _CAP.findall(text)
    for w in words:
        if w in _OK_WORDS or w.lower() in low:
            continue
        return False
    return True


# ---- commentary -------------------------------------------------------------------------------
def _short(name: str) -> str:
    return name.split(" ")[-1] if name else name


def template_commentary(b: dict) -> str:
    """Deterministic one-liner built purely from the ball record (also the LLM fallback)."""
    bt, bw, n = _short(b["batter"]), _short(b["bowler"]), b["seq"]
    pick = lambda opts: opts[n % len(opts)]  # noqa: E731
    if b["wicket"]:
        who = _short(b["dismissed"] or b["batter"])
        k = b["wicket_kind"]
        if k == "run out":
            return f"OUT! {who} is run out. {b['score']['runs']} for {b['score']['wickets']}."
        return pick([f"OUT! {bw} gets {who}, {k}.", f"Gone! {who} falls, {k}, and {bw} has the breakthrough.",
                     f"Wicket! {who} departs, {k}."]) + f" {b['score']['runs']} for {b['score']['wickets']}."
    et = b["extra_type"]
    if et == "wide":
        return pick([f"Wide from {bw}, {b['extras']} extra.", f"{bw} strays down the leg side, wide called."])
    if et == "noball":
        return f"No-ball from {bw}! {b['runs']} run{'s' if b['runs'] != 1 else ''} added and a free hit is on the cards."
    if et in ("bye", "legbye"):
        label = "byes" if et == "bye" else "leg byes"
        return f"{b['extras']} {label} as {bt} and the keeper are beaten."
    r = b["batter_runs"]
    if r == 6:
        return pick([f"SIX! {bt} sends {bw} over the rope.", f"Maximum! {bt} clears the boundary off {bw}."])
    if r == 4:
        return pick([f"FOUR! {bt} finds the boundary off {bw}.", f"Cracked away by {bt}, four runs."])
    if r == 0:
        return pick([f"Dot ball. {bw} beats {bt}.", f"{bt} defends, no run.", f"Tidy from {bw}, nothing off that one."])
    return f"{bt} takes {r} run{'s' if r != 1 else ''} off {bw}."


async def commentary_for(b: dict) -> str:
    """One line from the ball data only. Falls back to the template on any problem."""
    facts = {k: b[k] for k in ("over", "ball", "batter", "bowler", "batter_runs", "extras", "extra_type",
                               "runs", "wicket", "wicket_kind", "dismissed", "batting_team")}
    facts["score"] = f"{b['score']['runs']}/{b['score']['wickets']}"
    sys = ("You write ONE line (max 20 words) of live cricket commentary for a single delivery. "
           "Use ONLY the facts in the JSON. Do not invent shot direction, fielders, weather, history, "
           "milestones or any number or name that is not in the JSON. Plain text, no quotes.")
    data = json.dumps(facts)
    text = await _chat(sys, data, max_tokens=60)
    if text:
        text = text.strip().strip('"').split("\n")[0]
        if 0 < len(text) <= 160 and grounded(text, data):
            return text
    return template_commentary(b)


# ---- moderation ------------------------------------------------------------------------------
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
_BLOCK_WORDS = {
    "idiot", "idiots", "moron", "morons", "imbecile", "dumbass", "asshole", "bastard", "bitch", "slut", "whore",
    "fuck", "fucker", "fucking", "motherfucker", "shit", "bullshit", "cunt", "dick", "prick", "retard", "retarded",
    "scumbag", "nigger", "nigga", "faggot", "chutiya", "chutiye",
    "madarchod", "behenchod", "bhosdike", "bhosdika", "gandu", "harami", "haramkhor", "kutta", "kamina",
    "randi", "bhenchod", "mc", "bc", "lund", "gaandu",
}
_BLOCK_PHRASES = ["kill yourself", "go die", "kill you", "i will kill", "hope you die",
                  "piece of shit", "son of a", "go back to", "rape you", "burn in hell"]


def _normalise(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().translate(_LEET)
    t = re.sub(r"(.)\1{2,}", r"\1\1", t)  # "fuuuuck" -> "fuuck"
    return t


def keyword_abuse(text: str) -> bool:
    t = _normalise(text)
    squashed = re.sub(r"[^a-z]", "", t)
    words = set(re.findall(r"[a-z]+", t))
    # also collapse doubled letters so "fuuck" and "fuck" compare equal
    dedup = {re.sub(r"(.)\1", r"\1", w) for w in words}
    block_dedup = {re.sub(r"(.)\1", r"\1", w) for w in _BLOCK_WORDS}
    if words & _BLOCK_WORDS or dedup & block_dedup:
        return True
    if any(p in t for p in _BLOCK_PHRASES):
        return True
    # spaced-out obfuscation such as "f u c k" or "f.u.c.k"
    return any(w in squashed for w in ("fuck", "bitch", "bastard", "asshole", "madarchod", "chutiya", "behenchod"))


async def is_abusive(text: str) -> bool:
    """Fast keyword pass first; the LLM catches what keywords miss. Fails open to keywords only."""
    if keyword_abuse(text):
        return True
    if not llm_enabled():
        return False
    sys = ("You moderate a live cricket fan chat. Reply with JSON {\"abusive\": true|false}. abusive=true for "
           "insults aimed at people, slurs, hate, threats, sexual harassment or self-harm encouragement. "
           "Passionate criticism of a shot, team or umpire decision without abuse is NOT abusive.")
    out = await _chat(sys, text[:300], max_tokens=15, json_mode=True)
    if not out:
        return False
    try:
        return bool(json.loads(out).get("abusive"))
    except (ValueError, AttributeError):
        return False


# ---- Ask the match ----------------------------------------------------------------------------
REFUSAL = ("I can only answer from this match's recorded deliveries, and that isn't in them. "
           "Try the top scorer, wickets, run rate, boundaries, the last over or the target.")


def _inn_label(f: dict, i: int) -> str:
    inn = next((x for x in f["innings"] if x["innings"] == i), None)
    return inn["batting_team"] if inn else f"innings {i}"


def rule_answer(question: str, f: dict) -> str | None:
    """Deterministic answers computed straight from the facts. None = the data can't answer."""
    q = question.lower()
    cur = f["current"]
    inns = f["innings"]
    if not inns:
        return "The match hasn't started, so there are no deliveries to answer from yet."
    which = 1 if re.search(r"\b(first|1st)\b", q) else 2 if re.search(r"\b(second|2nd)\b", q) else None
    scope = [x for x in inns if which is None or x["innings"] == which] or inns
    has = lambda *w: any(re.search(rf"\b{x}\b", q) for x in w)  # noqa: E731

    if has("top scorer", "highest scorer", "most runs", "best batter", "best batsman", "top batter", "top batsman") \
            or ("top" in q and has("scorer", "batter", "batsman")) or re.search(r"who (has )?scored (the )?most", q):
        pool = [dict(b, team=x["batting_team"]) for x in scope for b in x["batters"] if b["balls"]]
        if not pool:
            return None
        b = max(pool, key=lambda s: s["runs"])
        return f"{b['name']} ({b['team']}) is the top scorer with {b['runs']} off {b['balls']} balls, including {b['fours']} fours and {b['sixes']} sixes."
    if has("top bowler", "best bowler", "most wickets") or re.search(r"who (has )?(taken|took) (the )?most", q):
        pool = [dict(b, team=x["bowling_team"]) for x in scope for b in x["bowlers"]]
        if not pool:
            return None
        b = max(pool, key=lambda s: (s["wickets"], -s["runs"]))
        return f"{b['name']} ({b['team']}) leads the bowlers with {b['wickets']} wickets for {b['runs']} runs in {b['overs']} overs."
    if has("sixes", "six"):
        n = sum(b["sixes"] for x in scope for b in x["batters"])
        return f"{n} sixes have been hit {'in innings ' + str(which) if which else 'in this match'}."
    if has("fours", "four"):
        n = sum(b["fours"] for x in scope for b in x["batters"])
        return f"{n} fours have been hit {'in innings ' + str(which) if which else 'in this match'}."
    if has("boundaries", "boundary"):
        n = sum(b["fours"] + b["sixes"] for x in scope for b in x["batters"])
        return f"{n} boundaries so far {'in innings ' + str(which) if which else 'in this match'}."
    if has("extras", "wides", "wide", "byes"):
        parts = [f"{x['batting_team']} {x['extras']}" for x in scope]
        return "Extras: " + ", ".join(parts) + "."
    if has("last over", "this over", "previous over"):
        lo = f.get("last_over")
        if not lo:
            return None
        return f"Over {lo['over'] + 1} ({lo['bowler']}): {lo['runs']} runs and {lo['wickets']} wickets; deliveries: {' '.join(lo['balls'])}."
    if has("target", "need", "required", "chase", "chasing", "equation"):
        t = cur.get("target")
        if t is None:
            return "There is no target yet: the first innings is still in progress."
        return (f"{cur['batting_team']} need {max(t - cur['runs'], 0)} more runs from {cur['balls_left']} balls "
                f"to reach {t}. Required rate {cur['required_rate']}.")
    if has("run rate", "rr", "scoring rate", "economy"):
        return f"{cur['batting_team']} are scoring at {cur['run_rate']} runs per over ({cur['runs']}/{cur['wickets']} after {cur['overs']} overs)."
    if has("wickets", "wicket", "down", "fallen", "out") and not has("who"):
        return f"{cur['batting_team']} are {cur['runs']}/{cur['wickets']} after {cur['overs']} overs: {cur['wickets']} wickets have fallen."
    if re.search(r"last wicket|who got out|who was out|who is out|dismiss", q):
        fw = cur.get("last_wicket")
        return (f"The last wicket was {fw['batter']}, out {fw['how']}, at {fw['runs']} runs ({fw['over']} overs)."
                if fw else "No wicket has fallen in this innings yet.")
    if has("score", "scores", "scoreboard", "runs", "total"):
        return f"{cur['batting_team']} are {cur['runs']}/{cur['wickets']} after {cur['overs']} overs (run rate {cur['run_rate']})."
    if re.search(r"who('s| is) (batting|at the crease|on strike)|batters? (are )?(at the )?crease", q):
        names = ", ".join(cur["at_crease"]) or "nobody yet"
        return f"At the crease: {names}."
    if re.search(r"who('s| is) bowling|current bowler", q):
        return f"{cur['bowler']} is bowling." if cur.get("bowler") else None
    if has("overs", "balls") and has("how many", "bowled", "left", "remaining"):
        return f"{cur['overs']} overs bowled by {cur['bowling_team']}, {cur['balls_left']} balls left in the innings."
    return None


async def ask_llm(question: str, facts: dict) -> dict | None:
    sys = ("You answer questions about ONE live cricket match using ONLY the JSON facts provided. "
           "Never use outside knowledge, never estimate or invent numbers or names. "
           "If the facts cannot answer the question, set answerable to false. "
           "Reply as JSON: {\"answerable\": true|false, \"answer\": \"one or two sentences\"}.")
    data = json.dumps(facts)
    out = await _chat(sys, f"FACTS: {data}\n\nQUESTION: {question[:300]}", max_tokens=160, json_mode=True)
    if not out:
        return None
    try:
        j = json.loads(out)
        return {"answerable": bool(j.get("answerable")), "answer": str(j.get("answer", "")), "data": data}
    except (ValueError, AttributeError):
        return None


async def ask_match(question: str, facts: dict) -> dict:
    rule = rule_answer(question, facts)
    llm = await ask_llm(question, facts)
    if llm and llm["answerable"] and llm["answer"] and grounded(llm["answer"], llm["data"] + " " + question):
        return {"answer": llm["answer"], "grounded": True, "source": "llm"}
    if rule:
        return {"answer": rule, "grounded": True, "source": "data"}
    return {"answer": REFUSAL, "grounded": False, "source": "refusal"}


# ---- innings summary (G2) ---------------------------------------------------------------------
def template_summary(s: dict) -> tuple[str, list[str]]:
    team, runs, wk, ov = s["batting_team"], s["runs"], s["wickets"], s["overs"]
    head = f"{team} finished on {runs}/{wk} from {ov} overs."
    hl: list[str] = []
    tb = max(s["batters"], key=lambda b: b["runs"]) if s["batters"] else None
    if tb:
        hl.append(f"{tb['name']} top-scored with {tb['runs']} off {tb['balls']} balls ({tb['fours']} fours, {tb['sixes']} sixes).")
    bw = max(s["bowlers"], key=lambda b: (b["wickets"], -b["runs"])) if s["bowlers"] else None
    if bw:
        hl.append(f"{bw['name']} was the pick of the bowlers: {bw['wickets']} wickets for {bw['runs']} in {bw['overs']} overs.")
    fours = sum(b["fours"] for b in s["batters"])
    sixes = sum(b["sixes"] for b in s["batters"])
    hl.append(f"{fours} fours and {sixes} sixes, with {s['extras']} extras and a run rate of {s['run_rate']}.")
    return head, hl[:3]


async def summarise_innings(s: dict) -> tuple[str, list[str]]:
    data = json.dumps(s)
    sys = ("Summarise one finished cricket innings using ONLY the JSON. Reply as JSON "
           "{\"headline\": \"one sentence\", \"highlights\": [\"...\", \"...\", \"...\"]} with exactly 3 highlights. "
           "Never invent numbers or names.")
    out = await _chat(sys, data, max_tokens=260, json_mode=True)
    if out:
        try:
            j = json.loads(out)
            hl = [str(x) for x in j.get("highlights", [])][:3]
            head = str(j.get("headline", ""))
            if len(hl) == 3 and head and grounded(head + " " + " ".join(hl), data):
                return head, hl
        except (ValueError, AttributeError):
            pass
    return template_summary(s)
