# Second Shift — the agent that earns its keep

A personal agent that lives on a Fly.io Sprite and works the night shift:
it hunts paid tasks, bounties and hackathons, prices each one by expected
value, prepares the submission packet — and then **stops**. Nothing is
submitted, posted or spent without the human.

It starts with **$0**, counts only money that can actually be withdrawn,
and may reinvest only what it has already earned. That rule is enforced in
code, not in a prompt: a spend approval larger than the net earned balance
is rejected by the ledger.

Built during [Fly.io Hack-mas 2026](https://fly.io/hackmas/) with AI tools,
as the rules explicitly allow.

## What it does

- **Hunts**: scans GitHub for open bounty-labelled issues through a
  **Sprites connector** — the gateway attaches the credential, so the
  Sprite never holds a token. Discovery uses
  `sprite-env connectors find github` inside the Sprite.

**Live demo:** https://second-shift-captq.sprites.app
- **Prices**: every opportunity gets EV = prize × estimated win chance,
  EV per agent-hour, deadline urgency and a human-minutes penalty.
  Estimates are labelled as estimates in the UI.
- **Prepares**: one click builds a submission packet and puts it in the
  approval queue. The agent has no code path that submits, posts or pays.
- **Reports**: a morning brief (deterministic and free by default;
  optionally polished via the OpenRouter connector when `USE_LLM=1`),
  a net-result scoreboard and a full audit log.
- **Persists**: state lives on the Sprite's disk (`data/state.json`), so
  the agent sleeps when idle and wakes up remembering the ledger.

## Run locally (no keys, no install)

```bash
python3 app.py            # http://127.0.0.1:8080
python3 -m unittest discover -s tests -v
```

Stdlib only. Without a connector it serves seed data (real opportunities
found by the agent's research, with estimates labelled). Set
`ALLOW_PUBLIC_GITHUB=1` to let the local demo scan the public GitHub API;
on the Sprite the connector path is used instead.

## Deploy to a Sprite

Prerequisites: a Fly.io account and `flyctl` ≥ 0.5.34
(`fly auth login`). The Free plan includes up to 3 Sprites; a new account
starts with $1 of welcome credit and no card, and this app's idle cost is
effectively storage only.

```bash
ORG=your-org ./deploy.sh
```

The script creates a Sprite named `second-shift`, ships the code as a
tarball with `fly sprites file push`, registers the `http` service on
port 8080, makes the demo URL public and prints it. It never adds a
payment card.

Then connect the connector (the Hack-mas requirement):

1. Fly dashboard → your organization → **Connectors** → **Add connection**
   → **GitHub** (OAuth).
2. Grant access to the Sprite: name-prefix rule `second-shift`.
3. Open the demo URL and press **Scan GitHub via Sprites connector**.

Optional second connector: **OpenRouter** (managed, one click) plus
`USE_LLM=1` in the service env to polish the morning brief. Managed
usage is billed to the Sprites account, so it is off by default.

## Design notes

- **Guardrails in code**: approval queue for every outward action;
  reinvestment cap enforced by the ledger; no provider token is read from
  the environment anywhere in the codebase (there is a test for that).
- **Honest math**: win probabilities are estimates and say so; expired
  opportunities score below zero; the scoreboard starts at $0.00.
- **Boring on purpose**: Python stdlib, one JSON state file, no build
  step — the whole agent is auditable in an afternoon.

## Layout

| File | What |
| --- | --- |
| `app.py` | Web UI + JSON API (port 8080) |
| `agent.py` | Scoring, ledger, approval queue, brief |
| `connectors.py` | Sprites connector discovery + GitHub/OpenRouter calls |
| `seed.json` | Seed opportunities from the agent's research |
| `tests/test_agent.py` | 12 unit tests |
| `deploy.sh` | One-command Sprite deployment |
| `SUBMISSION.md` | Hack-mas submission text and social post drafts |
