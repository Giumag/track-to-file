from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")

ids = re.findall(r'\bid="([^"]+)"', html)
assert len(ids) == len(set(ids)), "Duplicate HTML ids found"

js_ids = set(re.findall(r"\$\('([^']+)'\)", js))
missing = sorted(js_ids - set(ids))
assert not missing, f"JS references missing HTML ids: {missing}"

layouts = set(re.findall(r'name="outputLayout" value="([^"]+)"', html))
assert layouts == {
    "content",
    "flat",
    "album",
    "artist",
    "artist_album",
    "content_artist_album",
}

assert 'id="destinationStatus"' in html
assert 'id="filenameRuleText"' in html
assert 'Usa Downloads' in html
assert 'spotifyMp3.lastDestination.v341' in js
assert 'spotifyMp3.lastLayout.v341' in js
assert 'Apro selettore…' in js
assert 'Automatico: con un solo disco' in js
assert "data.version || '3.7'" in js
assert 'Deno ✓' in js and 'Deno ⚠' in js
assert 'Copertura Spotify' in html
assert css.count("{") == css.count("}"), "Unbalanced CSS braces"

print(f"PASS: frontend static checks ({len(ids)} unique IDs, {len(js_ids)} JS DOM refs, 6 layouts)")
