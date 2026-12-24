#!/usr/bin/env python3
"""External uptime check for kayanpanel.com. Runs on GitHub Actions every 5 minutes.
Appends one line per check to history/checks.csv and rebuilds index.html + status.json."""
import csv, datetime, os, time, urllib.request, json, sys

TARGETS = [
    ("home", "https://kayanpanel.com/", "كيان"),
    ("health", "https://kayanpanel.com/healthz", '"ok":true'),
]
OUT = "history/checks.csv"

def probe(url, needle):
    start = time.time()
    code, body, ok = 0, "", False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "kayan-uptime/1.0"})
        with urllib.request.urlopen(req, timeout=25) as r:
            code = r.status
            body = r.read(200000).decode("utf-8", "ignore")
        ok = (code == 200 and needle in body)
    except Exception as e:
        body = str(e)
    ms = int((time.time() - start) * 1000)
    return code, ms, ok

def main():
    os.makedirs("history", exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for name, url, needle in TARGETS:
        code, ms, ok = probe(url, needle)
        rows.append((now, name, url, code, ms, "up" if ok else "down"))
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts", "target", "url", "code", "ms", "state"])
        w.writerows(rows)

    hist = []
    with open(OUT) as f:
        for r in csv.DictReader(f):
            hist.append(r)

    def window(days):
        cut = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        out = {}
        for t in [t[0] for t in TARGETS]:
            sel = [r for r in hist if r["target"] == t and datetime.datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc) >= cut]
            up = sum(1 for r in sel if r["state"] == "up")
            out[t] = {"checks": len(sel), "up": up, "uptime": (round(100.0 * up / len(sel), 3) if sel else None)}
        return out

    status = {
        "generated": now,
        "targets": {t[0]: t[1] for t in TARGETS},
        "last": [{"ts": r[0], "target": r[1], "code": r[3], "ms": r[4], "state": r[5]} for r in rows],
        "w7": window(7),
        "w30": window(30),
        "total_checks": len(hist),
    }
    with open("status.json", "w") as f:
        json.dump(status, f, indent=2)

    def cell(t, w):
        d = status[w][t]
        if d["uptime"] is None:
            return "no data"
        return f'{d["uptime"]}% of {d["checks"]} checks'

    html = """<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>حالة كيان بانل</title>
<style>body{font:16px/1.7 system-ui;max-width:760px;margin:40px auto;padding:0 16px;background:#0b0f14;color:#e6edf3}
h1{font-size:24px}.ok{color:#3fb950}.bad{color:#f85149}.muted{color:#8b949e}
table{width:100%;border-collapse:collapse;margin:16px 0}td,th{border-bottom:1px solid #21262d;padding:8px;text-align:right}
code{background:#161b22;padding:2px 6px;border-radius:6px}</style>
<h1>حالة كيان بانل</h1>
<p class="muted">فحص خارجي كل ٥ دقايق من GitHub Actions. آخر تحديث: <code>__GEN__</code></p>
<table><tr><th>الخدمة</th><th>آخر فحص</th><th>٧ أيام</th><th>٣٠ يوم</th></tr>__ROWS__</table>
<p class="muted">السجل الكامل: <code>history/checks.csv</code> — ملخص آلي: <code>status.json</code></p>
</html>"""
    trs = []
    for t in [t[0] for t in TARGETS]:
        last = [r for r in rows if r[1] == t][-1]
        cls = "ok" if last[5] == "up" else "bad"
        trs.append(f'<tr><td>{t} — <code>{last[2]}</code></td><td class="{cls}">{last[5]} ({last[3]}, {last[4]}ms)</td><td>{cell(t,"w7")}</td><td>{cell(t,"w30")}</td></tr>')
    html = html.replace("__GEN__", now).replace("__ROWS__", "".join(trs))
    with open("index.html", "w") as f:
        f.write(html)

    down = [r for r in rows if r[5] == "down"]
    if down:
        print("DOWN: " + ", ".join(f"{r[1]} code={r[3]}" for r in down))
        sys.exit(1)
    print("all up")

main()
