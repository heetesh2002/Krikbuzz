"""Ball-by-ball match generator. Pure Python: give it a seeded RNG and it is fully deterministic."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

TEAMS = {
    "Kalinga Kings": ["A. Mohanty", "R. Das", "S. Patnaik", "V. Rao", "K. Behera", "M. Sahu",
                      "T. Nayak", "P. Swain", "D. Jena", "H. Mishra", "N. Panda"],
    "Deccan Dynamos": ["I. Kulkarni", "S. Reddy", "A. Menon", "J. Iyer", "B. Shetty", "C. Naidu",
                       "L. Pillai", "G. Joshi", "R. Bhat", "U. Khan", "Z. Shaikh"],
    "Malabar Mavericks": ["R. Nair", "A. Varma", "K. Thomas", "S. Joseph", "N. Krishnan", "D. Kurian",
                          "V. Pillai", "P. Mathew", "J. Abraham", "M. Nambiar", "F. Ali"],
    "Konkan Knights": ["Y. Sawant", "S. Deshmukh", "P. Kamat", "A. Naik", "R. Parab", "T. Gawde",
                       "N. Shirodkar", "K. Borkar", "M. Rane", "V. Phadke", "D. Tendulkar"],
}

# (outcome, weight)
OUTCOMES = [
    ("dot", 30), ("1", 27), ("2", 8), ("3", 1), ("4", 12), ("6", 6),
    ("wicket", 4.5), ("wide", 3.5), ("noball", 1.5), ("bye", 1), ("legbye", 1.5),
]
WICKET_KINDS = ["bowled", "caught", "caught", "lbw", "run out", "stumped"]


@dataclass
class Delivery:
    game: int
    innings: int
    over: int
    ball: int  # legal balls bowled in this over after this delivery
    batting_team: str
    batter: str
    non_striker: str
    bowler: str
    batter_runs: int
    extras: int
    extra_type: str | None
    is_legal: bool
    is_wicket: bool
    wicket_kind: str | None
    dismissed: str | None

    @property
    def runs(self) -> int:
        return self.batter_runs + self.extras


@dataclass
class MatchSim:
    team_a: str = "Kalinga Kings"
    team_b: str = "Deccan Dynamos"
    overs: int = 10
    game: int = 1
    rng: random.Random = field(default_factory=random.Random)

    innings: int = 1
    runs: int = 0
    wickets: int = 0
    legal: int = 0
    target: int | None = None
    finished: bool = False
    _striker: int = 0
    _non_striker: int = 1
    _next_in: int = 2
    _first_innings_runs: int = 0

    # ---- helpers -------------------------------------------------------------
    @property
    def batting(self) -> str:
        return self.team_a if self.innings == 1 else self.team_b

    @property
    def bowling(self) -> str:
        return self.team_b if self.innings == 1 else self.team_a

    def _players(self, team: str) -> list[str]:
        return TEAMS.get(team) or [f"{team} {i}" for i in range(1, 12)]

    def start_innings(self, innings: int, target: int | None = None) -> None:
        self.innings, self.runs, self.wickets, self.legal = innings, 0, 0, 0
        self.target = target
        self._striker, self._non_striker, self._next_in = 0, 1, 2

    def _bowler_for(self, over: int) -> str:
        pool = self._players(self.bowling)[-5:]  # the five "bowlers"
        return pool[over % len(pool)]

    # ---- the one public method -----------------------------------------------
    def next_delivery(self) -> Delivery:
        bat, over = self._players(self.batting), self.legal // 6
        outcome = self.rng.choices([o for o, _ in OUTCOMES], [w for _, w in OUTCOMES])[0]
        striker, non_striker = bat[self._striker], bat[self._non_striker]
        batter_runs = extras = 0
        extra_type: str | None = None
        legal, wicket, kind, dismissed = True, False, None, None

        if outcome in ("dot", "1", "2", "3", "4", "6"):
            batter_runs = 0 if outcome == "dot" else int(outcome)
        elif outcome == "wide":
            legal, extras, extra_type = False, 1 + (1 if self.rng.random() < 0.1 else 0), "wide"
        elif outcome == "noball":
            legal, extras, extra_type = False, 1, "noball"
            batter_runs = self.rng.choice([0, 0, 1, 4, 6])
        elif outcome in ("bye", "legbye"):
            extras, extra_type = self.rng.choice([1, 1, 2, 4]), outcome
        elif outcome == "wicket":
            wicket, kind = True, self.rng.choice(WICKET_KINDS)
            dismissed = striker
            if kind == "run out":
                batter_runs = self.rng.choice([0, 1])
                if self.rng.random() < 0.4:
                    dismissed = non_striker
        if legal:
            self.legal += 1
        # legal balls bowled in this over AFTER this delivery (0 for a wide that opens an over)
        d = Delivery(self.game, self.innings, over, self.legal - over * 6, self.batting, striker,
                     non_striker, self._bowler_for(over), batter_runs, extras, extra_type, legal,
                     wicket, kind, dismissed)

        self.runs += d.runs
        if wicket:
            self.wickets += 1
            if self.wickets < 10:
                nxt = bat[self._next_in]
                self._next_in += 1
                if dismissed == non_striker:
                    self._non_striker = bat.index(nxt)
                else:
                    self._striker = bat.index(nxt)
        # strike rotation: odd runs run between the wickets (byes/leg byes included), and at over end
        run_between = batter_runs if extra_type in (None, "noball") else (extras if extra_type in ("bye", "legbye") else 0)
        if not wicket and run_between % 2 == 1:
            self._striker, self._non_striker = self._non_striker, self._striker
        if legal and self.legal % 6 == 0:
            self._striker, self._non_striker = self._non_striker, self._striker
        return d

    def innings_over(self) -> bool:
        return (self.wickets >= 10 or self.legal >= self.overs * 6
                or (self.target is not None and self.runs >= self.target))

    def advance(self) -> str | None:
        """Call after an innings-ending delivery. Returns 'innings' or 'game' for what just ended."""
        if not self.innings_over():
            return None
        if self.innings == 1:
            self._first_innings_runs = self.runs
            self.start_innings(2, target=self.runs + 1)
            return "innings"
        return "game"

    def new_game(self) -> None:
        self.game += 1
        self.start_innings(1)
