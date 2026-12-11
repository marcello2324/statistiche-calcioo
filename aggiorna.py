import json, os, urllib.request, urllib.parse
from datetime import datetime, timezone

NOW = datetime.now(timezone.utc)
TODAY = NOW.date().isoformat()
LEAGUES = [("Serie A", "Serie A", "Italy"), ("Premier League", "Premier League", "England"),
    ("La Liga", "La Liga", "Spain"), ("Bundesliga", "Bundesliga", "Germany"), ("Ligue 1", "Ligue 1", "France"),
    ("Champions League", "UEFA Champions League", None), ("Europa League", "UEFA Europa League", None),
    ("Conference League", "UEFA Europa Conference League", None), ("Conference League", "UEFA Conference League", None)]

try:
    db = json.load(open("data.json", encoding="utf-8"))
except (FileNotFoundError, ValueError):
    db = {}
if db.get("day") != TODAY:
    db = {"day": TODAY, "used": 0, "loaded": False, "matches": []}
before = db["used"]

def get(path, **query):
    if db["used"] >= 95:
        return None
    db["used"] += 1
    url = "https://soccer.highlightly.net/" + path + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"x-rapidapi-key": os.environ["KEY"], "User-Agent": "statistiche-calcio"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except Exception as e:
        print("Errore", path, query, e)

if not db["loaded"]:
    found = {}
    for label, league, country in LEAGUES:
        res = get("matches", leagueName=league, date=TODAY, timezone="Europe/Rome", limit=100)
        if res is None:
            continue
        db["loaded"] = True
        for m in res["data"]:
            if country and m["country"]["name"] != country:
                continue
            h, a = m["homeTeam"], m["awayTeam"]
            found[m["id"]] = {"id": m["id"], "comp": label, "date": m["date"],
                "home": h["name"], "away": a["name"], "hid": h["id"], "aid": a["id"]}
        print(label, len(res["data"]))
    if not db["loaded"]:
        raise SystemExit("Nessun dato ricevuto: controlla la chiave")
    db["matches"] = sorted(found.values(), key=lambda m: m["date"])

# 1) Formazioni: da 40 minuti prima a 2 ore dopo l'inizio, massimo 3 tentativi
for m in db["matches"]:
    start = datetime.fromisoformat(m["date"].replace("Z", "+00:00"))
    minutes = (start - NOW).total_seconds() / 60
    if "lineups" not in m and -120 <= minutes <= 40 and m.get("tries", 0) < 3:
        m["tries"] = m.get("tries", 0) + 1
        res = get(f"lineups/{m['id']}")
        if res and res.get("homeTeam", {}).get("initialLineup"):
            m["lineups"] = [{"formation": t["formation"],
                "rows": [[f"{p['number']} {p['name']}" for p in row] for row in t["initialLineup"]]}
                for t in (res["homeTeam"], res["awayTeam"])]

def results(games):
    out = []
    for g in sorted(games, key=lambda g: g["date"], reverse=True):
        try:
            h, a = (int(x) for x in g["state"]["score"]["current"].split("-"))
            out.append((g["homeTeam"]["id"], h, a))
        except (KeyError, ValueError, AttributeError):
            pass
    return out[:5]

def summary(games, team):
    rows = [(h, a) if home == team else (a, h) for home, h, a in results(games)]
    n = len(rows) or 1
    return {"form": ["V" if f > s else "N" if f == s else "P" for f, s in rows],
        "gf": sum(f for f, s in rows) / n, "gs": sum(s for f, s in rows) / n,
        "over": 100 * sum(f + s > 2 for f, s in rows) / n,
        "goal": 100 * sum(f > 0 and s > 0 for f, s in rows) / n}

# 2) Statistiche: 3 richieste a partita, tenendo da parte quelle per le formazioni
pending = sum("lineups" not in m for m in db["matches"])
for m in db["matches"]:
    if "stats" in m or db["used"] + 3 > 95 - pending:
        continue
    home = get("last-five-games", teamId=m["hid"])
    away = get("last-five-games", teamId=m["aid"])
    h2h = get("head-2-head", teamIdOne=m["hid"], teamIdTwo=m["aid"])
    if home is None or away is None or h2h is None:
        continue
    wins = [0, 0, 0]
    for team, h, a in results(h2h):
        diff = h - a if team == m["hid"] else a - h
        wins[0 if diff > 0 else 1 if diff == 0 else 2] += 1
    m["stats"] = [summary(home, m["hid"]), summary(away, m["aid"])]
    m["h2h"] = wins

if db["used"] > before:
    db["updated"] = NOW.isoformat()
json.dump(db, open("data.json", "w", encoding="utf-8"), ensure_ascii=False)
print("Richieste usate oggi:", db["used"])
