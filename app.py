import os
import sqlite3
from html import escape

from flask import Flask, Response, abort, jsonify, redirect, request

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "artist_spotlight.db")

SEED_CAMPAIGN = {
    "id": "seanfundz-bleeding",
    "title": "Bleeding",
    "artist": "Seanfundz",
    "target_url": "https://www.youtube.com/playlist?list=PLbG2E256YAkM",
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS campaigns (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                target_url TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS impressions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id TEXT NOT NULL REFERENCES campaigns(id),
                referrer TEXT,
                user_agent TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS clicks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id TEXT NOT NULL REFERENCES campaigns(id),
                referrer TEXT,
                user_agent TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO campaigns (id, title, artist, target_url) VALUES (?, ?, ?, ?)",
            (SEED_CAMPAIGN["id"], SEED_CAMPAIGN["title"], SEED_CAMPAIGN["artist"], SEED_CAMPAIGN["target_url"]),
        )
        conn.commit()
    finally:
        conn.close()


def get_campaign(campaign_id=None):
    conn = get_db()
    try:
        if campaign_id:
            row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM campaigns ORDER BY created_at, id LIMIT 1").fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def record(table, campaign_id):
    conn = get_db()
    try:
        conn.execute(
            f"INSERT INTO {table} (campaign_id, referrer, user_agent) VALUES (?, ?, ?)",
            (campaign_id, request.referrer, request.headers.get("User-Agent", "")),
        )
        conn.commit()
    finally:
        conn.close()


def stats_rows():
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT c.id, c.title, c.artist, c.target_url,
                   (SELECT COUNT(*) FROM impressions i WHERE i.campaign_id = c.id) AS impressions,
                   (SELECT COUNT(*) FROM clicks k WHERE k.campaign_id = c.id) AS clicks
            FROM campaigns c ORDER BY c.created_at, c.id
            """
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["ctr"] = round((item["clicks"] / item["impressions"] * 100) if item["impressions"] else 0, 2)
            result.append(item)
        return result
    finally:
        conn.close()


def widget_card(campaign):
    title = escape(campaign["title"])
    artist = escape(campaign["artist"])
    click_url = escape(f"/click/{campaign['id']}", quote=True)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Artist Spotlight - {title} by {artist}</title>
<style>
body{{margin:0;font-family:Arial,Helvetica,sans-serif;background:transparent}}
.card{{max-width:400px;margin:16px auto;padding:24px;border-radius:16px;color:#fff;background:linear-gradient(135deg,#111,#3b0a2a);box-shadow:0 8px 30px rgba(0,0,0,.25);text-align:center}}
.kicker{{letter-spacing:.18em;text-transform:uppercase;font-size:12px;opacity:.8}}
h1{{margin:10px 0 4px;font-size:32px}}p{{margin:0 0 20px;font-size:18px;opacity:.9}}
a.button{{display:inline-block;padding:12px 24px;border-radius:999px;background:#ff0033;color:#fff;text-decoration:none;font-weight:700}}
a.button:hover{{background:#cc0029}}
</style></head><body>
<div class="card"><div class="kicker">Artist Spotlight</div>
<h1>{title}</h1><p>{artist}</p>
<a class="button" href="{click_url}" target="_blank" rel="noopener">Listen Now</a>
</div></body></html>"""


@app.route("/")
def index():
    campaign = get_campaign()
    if not campaign:
        abort(404)
    base = request.host_url.rstrip("/")
    embed = escape(f'<script src="{base}/embed.js" async></script>')
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Artist Spotlight</title>
<style>body{{font-family:Arial,Helvetica,sans-serif;margin:40px;line-height:1.5}}pre{{background:#111;color:#fff;padding:16px;overflow:auto;border-radius:8px}}iframe{{width:100%;max-width:440px;height:240px;border:0;display:block}}</style>
</head><body><h1>Artist Spotlight</h1>
<p>Ad server for <strong>{escape(campaign['title'])}</strong> by <strong>{escape(campaign['artist'])}</strong>.</p>
<p><a href="/widget">View widget</a> | <a href="/stats">View stats</a></p>
<h2>Embed</h2><pre>{embed}</pre>
<iframe src="/widget" title="Artist Spotlight"></iframe>
</body></html>"""


@app.route("/widget")
def widget():
    campaign = get_campaign(request.args.get("campaign"))
    if not campaign:
        abort(404)
    record("impressions", campaign["id"])
    return widget_card(campaign)


@app.route("/embed.js")
def embed_js():
    base = request.host_url.rstrip("/")
    js = f"""(function() {{
  var script = document.currentScript;
  var frame = document.createElement('iframe');
  frame.src = '{base}/widget';
  frame.title = 'Artist Spotlight';
  frame.loading = 'lazy';
  frame.style.width = '100%';
  frame.style.maxWidth = '440px';
  frame.style.height = '240px';
  frame.style.border = '0';
  frame.style.display = 'block';
  frame.style.margin = '0 auto';
  if (script && script.parentNode) {{
    script.parentNode.insertBefore(frame, script.nextSibling);
  }} else {{
    document.body.appendChild(frame);
  }}
}})();"""
    return Response(js, mimetype="application/javascript")


@app.route("/click/<campaign_id>")
def click(campaign_id):
    campaign = get_campaign(campaign_id)
    if not campaign:
        abort(404)
    record("clicks", campaign["id"])
    return redirect(campaign["target_url"])


@app.route("/stats")
def stats():
    rows = stats_rows()
    if request.args.get("format") == "json":
        return jsonify(rows)
    body_rows = "".join(
        f"<tr><td>{escape(r['id'])}</td><td>{escape(r['title'])}</td><td>{escape(r['artist'])}</td>"
        f"<td>{r['impressions']}</td><td>{r['clicks']}</td><td>{r['ctr']}%</td></tr>"
        for r in rows
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Artist Spotlight Stats</title>
<style>body{{font-family:Arial,Helvetica,sans-serif;margin:40px}}table{{border-collapse:collapse}}th,td{{border:1px solid #ccc;padding:8px 12px;text-align:left}}</style>
</head><body><h1>Artist Spotlight Stats</h1>
<table><thead><tr><th>Campaign</th><th>Title</th><th>Artist</th><th>Impressions</th><th>Clicks</th><th>CTR</th></tr></thead>
<tbody>{body_rows}</tbody></table>
<p><a href="/">Home</a> | <a href="/widget">Widget</a></p>
</body></html>"""


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
