"""Récupère le planning aespa de twicehub.com et l'écrit en texte lisible.

Sorties (dans data/) :
- aespa_schedule.md   : planning du mois en cours + 2 mois suivants, et les ajouts/modifs récents
- aespa_schedule.json : mêmes données en JSON
"""
import datetime as dt
import html
import json
import re
import time
from pathlib import Path

import requests

BASE = "https://twicehub.com"
GROUP = "aespa"
OUT = Path(__file__).resolve().parent.parent / "data"
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Origin": BASE,
    "Referer": f"{BASE}/{GROUP}",
}
KST = dt.timezone(dt.timedelta(hours=9))


def post(s, path, **kwargs):
    """POST avec nouvelles tentatives si le site est lent ou en erreur."""
    waits = [15, 45, 90]
    for i in range(len(waits) + 1):
        try:
            r = s.post(f"{BASE}{path}", timeout=60, **kwargs)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if i == len(waits):
                raise
            print(f"{path} : {type(e).__name__}, nouvel essai dans {waits[i]} s")
            time.sleep(waits[i])


def get_client_id(s):
    r = post(s, "/ajax", data="getID")
    return r.text.strip()


def get_month(s, cid, year, month):
    body = {"value_route": "emit", "value_message": [cid, str(year), f"{month:02d}", GROUP]}
    r = post(s, "/emit", json=body)
    data = r.json()
    return data.get("result", [])


def get_recent(s, cid):
    body = {"value_ID": cid, "value_route": "getRecentlyUpdatedEvents", "value_group": GROUP}
    r = post(s, "/getRecentlyUpdatedEvents", json=body)
    raw = r.json().get("lastUpdatedHTML", "")
    items = []
    # un bloc <table> par événement
    for block in re.split(r"<table ", raw)[1:]:
        title = re.search(r"<strong>\[(\d{4}-\d{2}-\d{2})\]</strong>\s*(.*?)\n", block, re.S)
        if not title:
            continue
        links = re.findall(r"<a href=([^ >]+)", block)
        edited = re.search(r"last edited on (\d{4}-\d{2}-\d{2})\s*by\s*([^\s<]+)", block)
        note = re.search(r"</a>\s*<br>(.*?)<br>", block, re.S)
        items.append({
            "date": title.group(1),
            "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(2))).strip(),
            "new": "eventNew'" in block or "eventNew\"" in block or "&nbsp;new&nbsp;" in block,
            "updated": "eventUpdated" in block,
            "links": links,
            "note": html.unescape(re.sub(r"<[^>]+>", "", note.group(1))).strip() if note else "",
            "last_edited": edited.group(1) if edited else "",
        })
    return items


def fmt_event(e):
    start = e.get("start", "")
    day = start[:10]
    hour = start[11:16] if "T" in start else ""
    level = "" if e.get("level") == "major" else " (mineur)"
    return f"- {day}{' ' + hour if hour else ''} — {e.get('title', '').strip()}{level} [ajouté {e.get('created_at', '')[:10]}, modifié {e.get('last_updated', '')[:10]}]"


def main():
    now = dt.datetime.now(KST)
    s = requests.Session()
    s.headers.update(HEADERS)
    cid = get_client_id(s)

    months = []
    y, m = now.year, now.month
    for _ in range(3):
        months.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1

    schedule = {}
    for (y, m) in months:
        events = get_month(s, cid, y, m)
        events.sort(key=lambda e: e.get("start", ""))
        schedule[f"{y}-{m:02d}"] = events
        time.sleep(1)

    recent = get_recent(s, cid)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "aespa_schedule.json").write_text(json.dumps(
        {"generated_at": now.isoformat(), "source": f"{BASE}/{GROUP}", "schedule": schedule, "recent_changes": recent},
        ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [
        "# Planning aespa (source : twicehub.com/aespa, planning tenu par des fans)",
        f"Mis à jour le {now:%Y-%m-%d %H:%M} (KST).",
        "",
        "## Ajouts et modifications des 7 derniers jours (Recent Changes)",
    ]
    if recent:
        for it in recent:
            tags = " ".join(t for t, ok in (("[nouveau]", it["new"]), ("[modifié]", it["updated"])) if ok)
            src = " | ".join(it["links"]) if it["links"] else "pas de source"
            extra = f" — {it['note']}" if it["note"] else ""
            lines.append(f"- {it['date']} — {it['title']} {tags} (édité le {it['last_edited']}) — {src}{extra}")
    else:
        lines.append("- (rien)")
    for key, events in schedule.items():
        lines += ["", f"## {key}"]
        lines += [fmt_event(e) for e in events] or ["- (aucun événement)"]
    (OUT / "aespa_schedule.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"OK: {sum(len(v) for v in schedule.values())} événements, {len(recent)} changements récents")


if __name__ == "__main__":
    main()
