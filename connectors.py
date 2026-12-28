"""Sprites connector access. The Sprite never holds a provider token.

Discovery order:
1. Env override: GITHUB_GATEWAY_BASE_URL / OPENROUTER_GATEWAY_BASE_URL
   (the gateway_base_url shown by `sprite-env connectors find <provider> --json`)
2. Inside a Sprite: run `sprite-env connectors find <provider> --json`
   and read connector.gateway_base_url when match == "connected".
3. Local fallback (only if ALLOW_PUBLIC_GITHUB=1): unauthenticated public
   GitHub API, so the demo works on a laptop. On the Sprite the connector
   path is used and no token ever enters the box.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.parse
import urllib.request

from agent import Opportunity

TIMEOUT = 12


def _find_gateway_base_url(obj) -> str | None:
    if isinstance(obj, dict):
        if obj.get("match") == "connected":
            conn = obj.get("connector") or {}
            if isinstance(conn, dict) and conn.get("gateway_base_url"):
                return conn["gateway_base_url"]
        for v in obj.values():
            found = _find_gateway_base_url(v)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_gateway_base_url(v)
            if found:
                return found
    return None


def discover_gateway(provider: str) -> tuple[str | None, str]:
    env = os.environ.get(f"{provider.upper()}_GATEWAY_BASE_URL")
    if env:
        return env.rstrip("/"), "env"
    exe = shutil.which("sprite-env") or (
        "/.sprite/bin/sprite-env" if os.path.exists("/.sprite/bin/sprite-env") else None
    )
    if exe:
        try:
            out = subprocess.run(
                [exe, "connectors", "find", provider],
                capture_output=True, text=True, timeout=TIMEOUT,
            )
            if out.returncode == 0 and out.stdout.strip():
                url = _find_gateway_base_url(json.loads(out.stdout))
                if url:
                    return url.rstrip("/"), "sprite-env"
                return None, "connector not connected or restricted"
        except Exception as exc:  # discovery must never crash the agent
            return None, f"discovery failed: {exc.__class__.__name__}"
    return None, "not running on a Sprite (no sprite-env)"


def _get_json(url: str):
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "second-shift-agent"},
        # Deliberately no Authorization header: the Sprites gateway
        # identifies the calling Sprite and attaches the credential.
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


_PRIZE_RE = re.compile(r"\$\s?([0-9][0-9,]*)")


def _issue_to_opportunity(item: dict) -> Opportunity:
    title = item.get("title", "Untitled issue")
    match = _PRIZE_RE.search(title) or _PRIZE_RE.search(item.get("body") or "")
    prize = float(match.group(1).replace(",", "")) if match else 0.0
    repo = (item.get("repository_url") or "").rstrip("/").split("/repos/")[-1]
    return Opportunity(
        id=f"gh-{item.get('id')}",
        title=title[:120],
        payer=repo or "GitHub",
        prize_usd=prize,
        win_probability=0.25 if prize else 0.05,
        agent_hours=6.0,
        human_minutes=15,
        deadline="2027-12-31",
        url=item.get("html_url", ""),
        source="github-connector",
        notes="Found via GitHub connector scan. Prize parsed from issue text; verify funding before working."
        if prize else "Found via GitHub connector scan. No prize in text — verify before working.",
    )


def scan_github_bounties(limit: int = 10) -> tuple[list[Opportunity], str]:
    """Search open bounty-labelled issues through the connector gateway."""
    base, how = discover_gateway("github")
    query = urllib.parse.quote("label:bounty state:open")
    if base:
        url = f"{base}/search/issues?q={query}&per_page={limit}&sort=updated"
        via = f"Sprites connector ({how}), token never entered the Sprite"
    elif os.environ.get("ALLOW_PUBLIC_GITHUB") == "1":
        url = f"https://api.github.com/search/issues?q={query}&per_page={limit}&sort=updated"
        via = "public GitHub API fallback (local demo only)"
    else:
        return [], f"GitHub connector unavailable: {how}. Connect it in the Fly dashboard and grant this Sprite access."
    try:
        data = _get_json(url)
    except Exception as exc:
        return [], f"GitHub scan failed via {via}: {exc.__class__.__name__}"
    items = data.get("items", []) if isinstance(data, dict) else []
    return [_issue_to_opportunity(i) for i in items], via


def polish_brief_with_llm(brief: str) -> tuple[str, str]:
    """Optional: rewrite the brief via the OpenRouter connector.

    Off unless USE_LLM=1, because managed-connector usage is billed to the
    Sprites account. The deterministic brief is the default and is free.
    """
    if os.environ.get("USE_LLM") != "1":
        return brief, "deterministic (free)"
    base, how = discover_gateway("openrouter")
    if not base:
        return brief, f"deterministic (OpenRouter connector unavailable: {how})"
    model = os.environ.get("OPENROUTER_MODEL", "openrouter/free")
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "Rewrite this agent brief in 3 short, plain sentences. Keep every number exact."},
            {"role": "user", "content": brief},
        ],
    }).encode()
    req = urllib.request.Request(
        f"{base}/v1/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},  # no key: gateway attaches it
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"].strip()
        return text or brief, f"OpenRouter connector ({how}), model {model}"
    except Exception as exc:
        return brief, f"deterministic (LLM call failed: {exc.__class__.__name__})"
