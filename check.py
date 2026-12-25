#!/usr/bin/env python3
"""External uptime check for kayanpanel.com. Runs on GitHub Actions every 5 minutes.
Appends one line per check to history/checks.csv and rebuilds index.html + status.json."""
import csv, datetime, os, time, urllib.request, json, sys

TARGETS = [
    ("home", "https://kayanpanel.com/", "كيان"),
    ("health", "https://kayanpanel.com/healthz", '"ok":true'),
]
OUT = "history/checks.csv"

# Outages the checker did not see, written by hand with the date they are known by.
# Everything the checker sees is derived from history/checks.csv; this list only
# covers what happened before the first check ran, and says so.
CURATED = [
    {
        "at": "قبل بدء الفحص",
        "title": "انقطاع 502 على kayanpanel.com",
        "detail": "الموقع رجّع 502. حصل قبل أول فحص (2026-12-24T16:16Z) فمفيش توقيت مسجّل له من الفحص نفسه — وهو السبب إن الفحص الخارجي اتعمل.",
    },
]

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

def parse(ts):
    return datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)

def down_runs(hist):
    """Every stretch where a target answered down, taken from the checks themselves."""
    out = []
    by = {}
    for r in sorted(hist, key=lambda r: r["ts"]):
        by.setdefault(r["target"], []).append(r)
    for target, rows in by.items():
        start = None
        for r in rows:
            if r["state"] == "down" and start is None:
                start = r
            elif r["state"] == "up" and start is not None:
                mins = int((parse(r["ts"]) - parse(start["ts"])).total_seconds() // 60)
                n = len([x for x in rows if start["ts"] <= x["ts"] < r["ts"] and x["state"] == "down"])
                out.append({"target": target, "start": start["ts"], "end": r["ts"],
                            "minutes": mins, "code": start["code"], "checks": n})
                start = None
        if start is not None:
            n = len([x for x in rows if x["ts"] >= start["ts"] and x["state"] == "down"])
            out.append({"target": target, "start": start["ts"], "end": None,
                        "minutes": None, "code": start["code"], "checks": n})
    return out

def trailing_downs(hist):
    """How many checks in a row each target has failed, counting back from the newest."""
    out = {}
    for r in sorted(hist, key=lambda r: r["ts"]):
        out[r["target"]] = (out.get(r["target"], 0) + 1) if r["state"] == "down" else 0
    return out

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
            sel = [r for r in hist if r["target"] == t and parse(r["ts"]) >= cut]
            up = sum(1 for r in sel if r["state"] == "up")
            out[t] = {"checks": len(sel), "up": up, "uptime": (round(100.0 * up / len(sel), 3) if sel else None)}
        return out

    # What the schedule says and what GitHub delivers are two different numbers. The
    # cron is */5; the runs land 33-65 minutes apart because GitHub delays scheduled
    # workflows on a quiet repository. The page states the interval it actually keeps,
    # measured from the log, instead of the one the cron asks for.
    def real_interval(hist_rows, keep=20):
        ts = sorted({r["ts"] for r in hist_rows if r["target"] == "home"})
        gaps = []
        for a, b in zip(ts, ts[1:]):
            g = int((parse(b) - parse(a)).total_seconds() // 60)
            if g > 0:
                gaps.append(g)
        gaps = gaps[-keep:]
        if not gaps:
            return None, 0
        gaps.sort()
        return gaps[len(gaps) // 2], len(gaps)

    iv, iv_n = real_interval(hist)
    incidents = down_runs(hist)
    first_check = min((r["ts"] for r in hist), default=None)
    status = {
        "generated": now,
        "interval_minutes": iv,
        "interval_note": "the cron asks for 5 minutes; GitHub runs it about every %s minutes" % (iv if iv else "?"),
        "interval_samples": iv_n,
        "first_check": first_check,
        "targets": {t[0]: t[1] for t in TARGETS},
        "last": [{"ts": r[0], "target": r[1], "code": r[3], "ms": r[4], "state": r[5]} for r in rows],
        "w7": window(7),
        "w30": window(30),
        "total_checks": len(hist),
        "incidents_seen": incidents,
        "incidents_before_monitoring": CURATED,
    }
    with open("status.json", "w") as f:
        json.dump(status, f, indent=2, ensure_ascii=False)

    def cell(t, w):
        d = status[w][t]
        if d["uptime"] is None:
            return "no data"
        return f'{d["uptime"]}% of {d["checks"]} checks'

    html = """<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">
<title>حالة كيان بانل</title>
<style>
body{font:16px/1.7 system-ui;max-width:760px;margin:40px auto;padding:0 16px;background:#0b0f14;color:#e6edf3}
h1{font-size:24px}h2{font-size:18px;margin-top:32px}.ok{color:#3fb950}.bad{color:#f85149}.muted{color:#8b949e}
table{width:100%;border-collapse:collapse;margin:16px 0}td,th{border-bottom:1px solid #21262d;padding:8px;text-align:right}
code{background:#161b22;padding:2px 6px;border-radius:6px}
</style>
<h1>حالة كيان بانل</h1>
<p class="muted">فحص خارجي من GitHub Actions. الجدول كل ٥ دقايق، والتنفيذ الفعلي كل ~__IV__ دقيقة (وسيط آخر __IVN__ فحص) — GitHub بيأخّر الجدولة على الريبو الهادئ، فالرقم المكتوب هنا هو ما يحصل فعلًا. آخر تحديث: <code>__GEN__</code></p>
<table><tr><th>الخدمة</th><th>آخر فحص</th><th>٧ أيام</th><th>٣٠ يوم</th></tr>__ROWS__</table>
<h2>سجل الحوادث</h2>
__INCIDENTS__
<p class="muted">فحص واحد فاشل يتسجّل هنا كبلب ومش بينبّه حد؛ التنبيه بيتبعت بس بعد فحصين فاشلين ورا بعض.</p>
<p class="muted">السجل الكامل: <code>history/checks.csv</code> — ملخص آلي: <code>status.json</code>. أول فحص: <code>__FIRST__</code>.</p>
</html>"""
    trs = []
    for t in [t[0] for t in TARGETS]:
        last = [r for r in rows if r[1] == t][-1]
        cls = "ok" if last[5] == "up" else "bad"
        trs.append(f'<tr><td>{t} — <code>{last[2]}</code></td><td class="{cls}">{last[5]} ({last[3]}, {last[4]}ms)</td><td>{cell(t,"w7")}</td><td>{cell(t,"w30")}</td></tr>')
    inc = []
    for i in incidents:
        span = f'{i["start"]} → {i["end"] or "لسه واقف"}'
        mins = f'{i["minutes"]} دقيقة' if i["minutes"] is not None else "مدة غير معروفة"
        if i.get("checks") == 1:
            mins = "بلب واحد (فحص واحد فاشل) — " + mins
        inc.append(f'<tr><td>{span}</td><td class="bad">{i["target"]} وقع (HTTP {i["code"]})</td><td>{mins}</td></tr>')
    for c in CURATED:
        inc.append(f'<tr><td>{c["at"]}</td><td>{c["title"]}</td><td class="muted">{c["detail"]}</td></tr>')
    if not inc:
        inc.append('<tr><td>—</td><td class="ok">مفيش انقطاع مسجّل</td><td>من أول فحص</td></tr>')
    html = html.replace("__GEN__", now).replace("__ROWS__", "".join(trs))
    html = html.replace("__IV__", str(iv) if iv else "?").replace("__IVN__", str(iv_n))
    html = html.replace("__INCIDENTS__", "<table><tr><th>الوقت</th><th>الحادثة</th><th>المدة / التفاصيل</th></tr>" + "".join(inc) + "</table>")
    html = html.replace("__FIRST__", first_check or "—")
    with open("index.html", "w") as f:
        f.write(html)

    # One failed check is a blip, not an outage. A monitor that wakes him on a single
    # failure is worse than no monitor, so the job only fails (which is what can email)
    # when a target has failed twice in a row.
    down = [r for r in rows if r[5] == "down"]
    trail = trailing_downs(hist)
    alarm = [r for r in down if trail.get(r[1], 0) >= 2]
    if alarm:
        print("DOWN (2+ in a row): " + ", ".join(f"{r[1]} code={r[3]}" for r in alarm))
        sys.exit(1)
    if down:
        print("blip, not alarming: " + ", ".join(f"{r[1]} code={r[3]}" for r in down))
    print("all up")

main()
