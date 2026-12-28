"""Second Shift — a personal agent that earns its keep.

Runs on a Fly.io Sprite as the `http` service on port 8080.
Stdlib only: no pip install, no API keys, works offline with seed data.
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import connectors
from agent import get_state

PORT = int(os.environ.get("PORT", "8080"))

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Second Shift — the agent that earns its keep</title>
<style>
:root{--bg:#101820;--card:#182635;--ink:#f2ead8;--muted:#a9b8c6;--red:#c8433c;--green:#3f9d63;--gold:#e5b84c;--line:#2a3f55}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,Segoe UI,Roboto,sans-serif}
.sweater{height:26px;background:repeating-linear-gradient(45deg,var(--red) 0 14px,#f2ead8 14px 18px,var(--green) 18px 32px,#f2ead8 32px 36px)}
main{max-width:980px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:2.2rem;margin:.2em 0}.sub{color:var(--muted);max-width:70ch}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:20px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.big{font-size:1.9rem;font-weight:700}.label{color:var(--muted);font-size:.85rem;text-transform:uppercase;letter-spacing:.06em}
button{background:var(--gold);border:0;border-radius:10px;padding:10px 16px;font-weight:700;cursor:pointer}
button.ghost{background:transparent;color:var(--ink);border:1px solid var(--line)}
button:disabled{opacity:.5;cursor:wait}
.row{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
.opp{border-top:1px solid var(--line);padding:14px 0}
.opp h3{margin:.1em 0}.meta{color:var(--muted);font-size:.92rem}
.pill{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:1px 10px;font-size:.82rem;margin-right:6px}
.do{color:#7ee2a8}.shot{color:var(--gold)}.skip{color:#e08a84}
pre{white-space:pre-wrap;background:#0c1219;border:1px solid var(--line);border-radius:12px;padding:14px}
a{color:#8fc7ff}small{color:var(--muted)}
</style></head><body>
<div class="sweater" aria-hidden="true"></div>
<main>
<h1>🎄 Second Shift</h1>
<p class="sub">A personal agent that lives on a Fly.io Sprite and works the night shift:
it hunts paid tasks, bounties and hackathons, prices each one by expected value,
prepares the submission packet — and then <b>stops</b>. Nothing is submitted, posted
or spent without the human. It starts with $0 and may only reinvest what it has earned.</p>

<div class="grid">
 <div class="card"><div class="label">Net result</div><div class="big" id="net">$0.00</div><small>only withdrawable money counts</small></div>
 <div class="card"><div class="label">Earned</div><div class="big" id="earned">$0.00</div><small>from paid tasks &amp; prizes</small></div>
 <div class="card"><div class="label">Reinvested</div><div class="big" id="spent">$0.00</div><small>never more than earned</small></div>
 <div class="card"><div class="label">Waiting for human</div><div class="big" id="pending">0</div><small>approval queue</small></div>
</div>

<div class="row">
 <button id="demo">▶ Run 60-second demo</button>
 <button class="ghost" id="scan">Scan GitHub via Sprites connector</button>
 <button class="ghost" id="reset">Reset demo</button>
</div>
<p class="meta" id="status"></p>

<section class="card"><h2>Morning brief</h2><pre id="brief">…</pre></section>
<section class="card" style="margin-top:12px"><h2>Ranked opportunities</h2>
<p class="meta">Expected value = prize × estimated win chance. Estimates are labelled estimates;
the agent re-checks rules and deadlines at the source before any submission.</p>
<div id="opps"></div></section>
<section class="card" style="margin-top:12px"><h2>Approval queue</h2><div id="approvals"></div></section>
<section class="card" style="margin-top:12px"><h2>Audit log</h2><div id="audit" class="meta"></div></section>
<p><small>Built during Fly.io Hack-mas 2026 with AI tools, as the rules allow.
The GitHub/OpenRouter credentials live in Sprites connectors — this Sprite never holds a token.</small></p>
</main>
<script>
const $=id=>document.getElementById(id);
const money=n=>'$'+Number(n).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});return r.json()}
function verdictClass(v){return v==='do it'?'do':v==='worth a shot'?'shot':'skip'}
async function render(){
 const s=await api('/api/state');
 $('net').textContent=money(s.ledger.net);$('earned').textContent=money(s.ledger.earned);
 $('spent').textContent=money(s.ledger.spent);
 $('pending').textContent=s.approvals.filter(a=>a.status==='pending').length;
 $('brief').textContent=s.brief;
 $('opps').innerHTML=s.opportunities.map(o=>`<div class="opp">
   <h3>${o.url?`<a href="${o.url}">${o.title}</a>`:o.title}</h3>
   <div class="meta">${o.payer} · deadline ${o.deadline} (${o.days_left} days) · status ${o.status}</div>
   <div><span class="pill">prize ${money(o.prize_usd)}</span><span class="pill">win ~${Math.round(o.win_probability*100)}% (estimate)</span>
   <span class="pill">EV ${money(o.expected_value)}</span><span class="pill">${money(o.ev_per_agent_hour)}/agent-hour</span>
   <span class="pill">you: ~${o.human_minutes} min</span>
   <span class="pill ${verdictClass(o.verdict)}">${o.verdict}</span></div>
   <p class="meta">${o.notes||''}</p>
   <button class="ghost" onclick="prepare('${o.id}')">Prepare submission packet</button></div>`).join('');
 $('approvals').innerHTML=s.approvals.length?s.approvals.map(a=>`<div class="opp">
   <h3>${a.title}</h3><p class="meta">${a.detail}</p>
   <span class="pill">${a.kind}</span><span class="pill">${a.status}</span>
   ${a.status==='pending'?`<button onclick="decide('${a.id}',true)">Approve</button>
   <button class="ghost" onclick="decide('${a.id}',false)">Reject</button>`:''}</div>`).join('')
   :'<p class="meta">Empty. The agent prepares; the human decides.</p>';
 $('audit').innerHTML=s.audit.map(a=>`<div>${a.at} — ${a.message}</div>`).join('');
}
async function prepare(id){await api('/api/prepare',{id});render()}
async function decide(id,approve){const r=await api('/api/decide',{id,approve});if(r.error)$('status').textContent=r.error;render()}
$('scan').onclick=async()=>{$('scan').disabled=true;$('status').textContent='Scanning through the connector gateway…';
 const r=await api('/api/scan',{});$('status').textContent=`Scan via ${r.via}. Added ${r.added} new opportunities.`;$('scan').disabled=false;render()};
$('reset').onclick=async()=>{await api('/api/reset',{});$('status').textContent='Demo reset to seed data.';render()};
$('demo').onclick=async()=>{$('demo').disabled=true;
 const steps=['1/4 Hunting paid work and pricing it by expected value…',
 '2/4 Preparing the best submission packet…','3/4 Stopping at the approval queue — the human decides.',
 '4/4 Updating the scoreboard. Net result only counts withdrawable money.'];
 for(const [i,t] of steps.entries()){$('status').textContent=t;
   if(i===1){const s=await api('/api/state');const top=s.opportunities.find(o=>o.days_left>=0);
     if(top)await api('/api/prepare',{id:top.id});}
   await render();await new Promise(r=>setTimeout(r,900));}
 $('status').textContent='Demo done. Approve or reject the packet above — the agent itself never submits.';
 $('demo').disabled=false};
render();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/state":
            self._json(get_state().snapshot())
        elif path == "/healthz":
            self._json({"ok": True, "service": "second-shift"})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            payload = {}
        state = get_state()
        try:
            if path == "/api/prepare":
                approval = state.prepare_submission(payload["id"])
                self._json({"ok": True, "approval": approval.id})
            elif path == "/api/decide":
                approval = state.decide(payload["id"], bool(payload.get("approve")))
                self._json({"ok": True, "status": approval.status})
            elif path == "/api/scan":
                found, via = connectors.scan_github_bounties()
                added = state.add_opportunities(found)
                self._json({"ok": True, "added": added, "found": len(found), "via": via})
            elif path == "/api/reset":
                state.reset()
                self._json({"ok": True})
            else:
                self._json({"error": "not found"}, 404)
        except (KeyError, ValueError) as exc:
            self._json({"error": str(exc)}, 400)

    def log_message(self, *args):  # keep service logs clean
        pass


if __name__ == "__main__":
    print(f"Second Shift listening on 0.0.0.0:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
