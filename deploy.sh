#!/usr/bin/env bash
# Deploy Second Shift to a Fly.io Sprite. Run from this directory.
# Prereqs: flyctl >= 0.5.34, logged in (`fly auth login`), a Fly.io org.
# Usage: ORG=your-org ./deploy.sh
# This script never adds a payment card and never buys anything.
set -euo pipefail

ORG="${ORG:?Set ORG to your Fly.io organization slug}"
SPRITE="${SPRITE:-second-shift}"
cd "$(dirname "$0")"

fly version
fly auth whoami

# 1. Create the Sprite (skip if it already exists).
if fly sprites info -o "$ORG" "$SPRITE" >/dev/null 2>&1; then
  echo "Sprite $SPRITE already exists, reusing it."
else
  fly sprites create -o "$ORG" "$SPRITE" --skip-console --label hackmas:true
fi

# 2. Ship the code as one tarball (no dependencies to install: stdlib only).
tar --exclude=data --exclude=__pycache__ -czf /tmp/second-shift.tar.gz \
  app.py agent.py connectors.py seed.json README.md SUBMISSION.md
fly sprites file push -o "$ORG" -s "$SPRITE" /tmp/second-shift.tar.gz /home/sprite/second-shift.tar.gz
fly sprites exec -o "$ORG" -s "$SPRITE" -- sh -lc \
  'sudo chown sprite:sprite /home/sprite/second-shift.tar.gz && mkdir -p /home/sprite/second-shift && tar -xzf /home/sprite/second-shift.tar.gz -C /home/sprite/second-shift && cd /home/sprite/second-shift && python3 -m py_compile app.py agent.py connectors.py && echo code-ok'

# 3. Register the web service on port 8080 (the Sprite's main URL).
fly sprites services register -o "$ORG" "$SPRITE" http --port 8080 --protocol http \
  --restart always --cwd /home/sprite/second-shift \
  --env DATA_DIR=/home/sprite/second-shift/data \
  -- python3 app.py

# 4. Make the demo URL public so judges can open it signed-out.
fly sprites config update -o "$ORG" "$SPRITE" --url-auth public
echo "Demo URL:"
fly sprites url -o "$ORG" "$SPRITE"
echo
echo "Next: in the Fly dashboard, open your org -> Connectors, add the GitHub"
echo "connector (OAuth) and grant access to Sprites named '$SPRITE'"
echo "(name-prefix rule), then press 'Scan GitHub via Sprites connector' in the UI."
