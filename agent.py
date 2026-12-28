"""Second Shift core: scoring, ledger, approval queue, brief.

Stdlib only. The agent never submits, posts, or spends on its own:
every outward action becomes an approval-queue item for the human.
"""
from __future__ import annotations

import json
import math
import os
import threading
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE / "data"))
STATE_FILE = DATA_DIR / "state.json"
SEED_FILE = BASE / "seed.json"
_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Opportunity:
    id: str
    title: str
    payer: str
    prize_usd: float
    win_probability: float  # 0..1, an estimate, labelled as such in the UI
    agent_hours: float
    human_minutes: float
    deadline: str  # ISO date
    url: str = ""
    source: str = "seed"
    notes: str = ""
    status: str = "open"  # open | prepared | approved | submitted | won | lost | skipped

    @property
    def expected_value(self) -> float:
        return round(self.prize_usd * self.win_probability, 2)

    @property
    def ev_per_agent_hour(self) -> float:
        return round(self.expected_value / max(self.agent_hours, 0.1), 2)

    def days_left(self, today=None) -> int:
        today = today or datetime.now(timezone.utc).date()
        try:
            d = datetime.fromisoformat(self.deadline).date()
        except ValueError:
            return 999
        return (d - today).days

    def score(self, today=None) -> float:
        """Rank: EV per agent-hour, urgency bonus, human-time penalty."""
        days = self.days_left(today)
        if days < 0:
            return -1.0
        urgency = 1.0 + (0.6 if days <= 3 else 0.3 if days <= 7 else 0.0)
        human_penalty = 1.0 / (1.0 + self.human_minutes / 120.0)
        return round(self.ev_per_agent_hour * urgency * human_penalty, 2)

    def verdict(self, today=None) -> str:
        if self.days_left(today) < 0:
            return "expired"
        s = self.score(today)
        if s >= 8:
            return "do it"
        if s >= 3:
            return "worth a shot"
        if s >= 1:
            return "only if idle"
        return "skip"


@dataclass
class Approval:
    id: str
    kind: str  # submit | post | spend | account
    title: str
    detail: str
    opportunity_id: str = ""
    amount_usd: float = 0.0
    status: str = "pending"  # pending | approved | rejected
    created_at: str = field(default_factory=now_iso)
    decided_at: str = ""


class Ledger:
    """Net-result scoreboard. Only withdrawable money counts."""

    def __init__(self, entries=None):
        self.entries = entries or []  # {kind: earned|spent, amount_usd, label, at}

    @property
    def earned(self) -> float:
        return round(sum(e["amount_usd"] for e in self.entries if e["kind"] == "earned"), 2)

    @property
    def spent(self) -> float:
        return round(sum(e["amount_usd"] for e in self.entries if e["kind"] == "spent"), 2)

    @property
    def net(self) -> float:
        return round(self.earned - self.spent, 2)

    def can_spend(self, amount: float) -> bool:
        """Reinvestment rule: only earned capital may be risked."""
        return amount <= max(self.net, 0.0)


class State:
    def __init__(self):
        self.opportunities: list[Opportunity] = []
        self.approvals: list[Approval] = []
        self.ledger = Ledger()
        self.audit: list[dict] = []
        self.load()

    # ---------- persistence ----------
    def load(self):
        if STATE_FILE.exists():
            raw = json.loads(STATE_FILE.read_text())
            self.opportunities = [Opportunity(**o) for o in raw.get("opportunities", [])]
            self.approvals = [Approval(**a) for a in raw.get("approvals", [])]
            self.ledger = Ledger(raw.get("ledger", []))
            self.audit = raw.get("audit", [])
        else:
            self.reset()

    def save(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "opportunities": [asdict(o) for o in self.opportunities],
            "approvals": [asdict(a) for a in self.approvals],
            "ledger": self.ledger.entries,
            "audit": self.audit[-200:],
        }
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        tmp.replace(STATE_FILE)

    def reset(self):
        seed = json.loads(SEED_FILE.read_text())
        self.opportunities = [Opportunity(**o) for o in seed["opportunities"]]
        self.approvals = []
        self.ledger = Ledger()
        self.audit = []
        self.log("seed", "Loaded seed opportunities (estimates labelled as estimates).")
        self.save()

    def log(self, kind: str, message: str):
        self.audit.append({"at": now_iso(), "kind": kind, "message": message})

    # ---------- agent actions ----------
    def ranked(self):
        return sorted(self.opportunities, key=lambda o: o.score(), reverse=True)

    def get(self, opp_id: str):
        return next((o for o in self.opportunities if o.id == opp_id), None)

    def add_opportunities(self, new: list[Opportunity]) -> int:
        known = {o.id for o in self.opportunities}
        added = [o for o in new if o.id not in known]
        self.opportunities.extend(added)
        if added:
            self.log("scan", f"Added {len(added)} opportunities from connector scan.")
            self.save()
        return len(added)

    def prepare_submission(self, opp_id: str) -> Approval:
        """Prepare a packet. Never submits: creates a human approval item."""
        opp = self.get(opp_id)
        if opp is None:
            raise KeyError(opp_id)
        opp.status = "prepared"
        approval = Approval(
            id=f"ap-{len(self.approvals) + 1:03d}",
            kind="submit",
            title=f"Submit: {opp.title}",
            detail=(
                f"Packet ready. Prize ${opp.prize_usd:,.0f}, estimated win chance "
                f"{opp.win_probability:.0%}, EV ${opp.expected_value:,.2f}, "
                f"deadline {opp.deadline}. Human time needed: ~{opp.human_minutes:.0f} min. "
                "The agent will not submit this itself."
            ),
            opportunity_id=opp.id,
        )
        self.approvals.append(approval)
        self.log("prepare", f"Prepared submission packet for {opp.title}; waiting for human.")
        self.save()
        return approval

    def decide(self, approval_id: str, approve: bool) -> Approval:
        approval = next((a for a in self.approvals if a.id == approval_id), None)
        if approval is None:
            raise KeyError(approval_id)
        if approval.kind == "spend" and approve and not self.ledger.can_spend(approval.amount_usd):
            raise ValueError(
                "Blocked by reinvestment rule: spending may not exceed net earned capital "
                f"(${self.ledger.net:,.2f})."
            )
        approval.status = "approved" if approve else "rejected"
        approval.decided_at = now_iso()
        if approval.opportunity_id:
            opp = self.get(approval.opportunity_id)
            if opp:
                opp.status = "approved" if approve else "skipped"
        self.log("decision", f"Human {'approved' if approve else 'rejected'}: {approval.title}")
        self.save()
        return approval

    def record_earned(self, amount: float, label: str):
        self.ledger.entries.append(
            {"kind": "earned", "amount_usd": float(amount), "label": label, "at": now_iso()}
        )
        self.log("ledger", f"Earned ${amount:,.2f}: {label}")
        self.save()

    def record_spent(self, amount: float, label: str):
        if not self.ledger.can_spend(amount):
            raise ValueError("Reinvestment rule: cannot spend more than net earned capital.")
        self.ledger.entries.append(
            {"kind": "spent", "amount_usd": float(amount), "label": label, "at": now_iso()}
        )
        self.log("ledger", f"Reinvested ${amount:,.2f}: {label}")
        self.save()

    def morning_brief(self) -> str:
        ranked = [o for o in self.ranked() if o.days_left() >= 0]
        pending = [a for a in self.approvals if a.status == "pending"]
        lines = [
            f"Second Shift brief — net result so far: ${self.ledger.net:,.2f} "
            f"(earned ${self.ledger.earned:,.2f}, reinvested ${self.ledger.spent:,.2f}).",
        ]
        if ranked:
            top = ranked[0]
            lines.append(
                f"Best next move: {top.title} ({top.payer}) — EV ${top.expected_value:,.2f} "
                f"for ~{top.agent_hours:.0f} agent-hours and ~{top.human_minutes:.0f} of your minutes, "
                f"deadline {top.deadline} ({top.days_left()} days left). Verdict: {top.verdict()}."
            )
            urgent = [o for o in ranked if o.days_left() <= 3 and o.id != top.id]
            for o in urgent[:2]:
                lines.append(f"Urgent: {o.title} closes in {o.days_left()} day(s), EV ${o.expected_value:,.2f}.")
        if pending:
            lines.append(f"{len(pending)} item(s) waiting for your approval — nothing moves without you.")
        else:
            lines.append("Approval queue is empty. I will keep hunting.")
        return "\n".join(lines)

    def snapshot(self) -> dict:
        return {
            "opportunities": [
                {
                    **asdict(o),
                    "expected_value": o.expected_value,
                    "ev_per_agent_hour": o.ev_per_agent_hour,
                    "score": o.score(),
                    "verdict": o.verdict(),
                    "days_left": o.days_left(),
                }
                for o in self.ranked()
            ],
            "approvals": [asdict(a) for a in reversed(self.approvals)],
            "ledger": {
                "earned": self.ledger.earned,
                "spent": self.ledger.spent,
                "net": self.ledger.net,
                "entries": list(reversed(self.ledger.entries)),
            },
            "audit": list(reversed(self.audit[-30:])),
            "brief": self.morning_brief(),
        }


def get_state() -> State:
    with _LOCK:
        if not hasattr(get_state, "_instance"):
            get_state._instance = State()  # type: ignore[attr-defined]
        return get_state._instance  # type: ignore[attr-defined]
