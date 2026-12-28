import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="second-shift-test-")

import agent
import connectors


class ScoringTests(unittest.TestCase):
    def opp(self, **kw):
        base = dict(
            id="x", title="t", payer="p", prize_usd=1000, win_probability=0.1,
            agent_hours=10, human_minutes=30, deadline="2027-01-10",
        )
        base.update(kw)
        return agent.Opportunity(**base)

    def test_expected_value(self):
        self.assertEqual(self.opp().expected_value, 100.0)
        self.assertEqual(self.opp().ev_per_agent_hour, 10.0)

    def test_expired_scores_negative(self):
        o = self.opp(deadline="2026-01-01")
        self.assertEqual(o.verdict(today=date(2026, 12, 28)), "expired")
        self.assertLess(o.score(today=date(2026, 12, 28)), 0)

    def test_urgency_boosts_score(self):
        soon = self.opp(deadline="2026-12-30")
        later = self.opp(deadline="2027-03-01")
        today = date(2026, 12, 28)
        self.assertGreater(soon.score(today), later.score(today))


class LedgerTests(unittest.TestCase):
    def test_reinvestment_rule(self):
        ledger = agent.Ledger()
        self.assertFalse(ledger.can_spend(1))
        ledger.entries.append({"kind": "earned", "amount_usd": 50, "label": "prize", "at": "t"})
        self.assertTrue(ledger.can_spend(50))
        self.assertFalse(ledger.can_spend(50.01))
        ledger.entries.append({"kind": "spent", "amount_usd": 20, "label": "listing", "at": "t"})
        self.assertEqual(ledger.net, 30)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.state = agent.State()
        self.state.reset()

    def test_seed_loads_and_ranks(self):
        ranked = self.state.ranked()
        self.assertGreaterEqual(len(ranked), 5)
        scores = [o.score() for o in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_prepare_creates_approval_not_submission(self):
        top = self.state.ranked()[0]
        approval = self.state.prepare_submission(top.id)
        self.assertEqual(approval.status, "pending")
        self.assertEqual(self.state.get(top.id).status, "prepared")

    def test_spend_approval_blocked_without_earnings(self):
        approval = agent.Approval(id="ap-x", kind="spend", title="Buy credits", detail="", amount_usd=10)
        self.state.approvals.append(approval)
        with self.assertRaises(ValueError):
            self.state.decide("ap-x", True)
        self.state.record_earned(25, "bounty")
        decided = self.state.decide("ap-x", True)
        self.assertEqual(decided.status, "approved")

    def test_brief_mentions_net_and_queue(self):
        brief = self.state.morning_brief()
        self.assertIn("net result", brief)
        self.assertIn("approval", brief.lower())


class ConnectorTests(unittest.TestCase):
    def test_gateway_discovery_parses_connected(self):
        payload = {"match": "connected", "connector": {"gateway_base_url": "http://sprite.internal/v1/gateway/github/conn_1"}}
        self.assertEqual(
            connectors._find_gateway_base_url(payload),
            "http://sprite.internal/v1/gateway/github/conn_1",
        )

    def test_gateway_discovery_ignores_restricted(self):
        payload = {"match": "restricted", "connector": {"gateway_base_url": "http://x"}}
        self.assertIsNone(connectors._find_gateway_base_url(payload))

    def test_no_token_env_reads_in_connector_code(self):
        source = Path(connectors.__file__).read_text()
        for forbidden in ("GITHUB_TOKEN", "OPENROUTER_API_KEY", "Authorization"):
            # "Authorization" may appear only in comments explaining its absence.
            if forbidden == "Authorization":
                code_lines = [l for l in source.splitlines() if "Authorization" in l and not l.strip().startswith("#")]
                self.assertEqual(code_lines, [])
            else:
                self.assertNotIn(forbidden, source)

    def test_scan_without_connector_is_graceful(self):
        os.environ.pop("ALLOW_PUBLIC_GITHUB", None)
        os.environ.pop("GITHUB_GATEWAY_BASE_URL", None)
        found, via = connectors.scan_github_bounties()
        self.assertEqual(found, [])
        self.assertIn("connector", via.lower())


if __name__ == "__main__":
    unittest.main()
