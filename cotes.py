"""Cotes 1N2 (The Odds API), pour COMPARER seulement. Chaque match est figé à la 1re cote vue."""
import os, re, unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from statistics import median
import requests
from collecte import db, sql, upsert

SPORTS = {"tur.1": "soccer_turkey_super_league", "fra.1": "soccer_france_ligue_one", "eng.1": "soccer_epl", "esp.1": "soccer_spain_la_liga",
    "ita.1": "soccer_italy_serie_a", "ger.1": "soccer_germany_bundesliga",
    "bel.1": "soccer_belgium_first_div", "ksa.1": "soccer_saudi_arabia_pro_league",
    "aus.1": "soccer_australia_aleague", "uefa.champions": "soccer_uefa_champs_league",
    "uefa.europa": "soccer_uefa_europa_league", "uefa.europa.conf": "soccer_uefa_europa_conference_league"}

def creer():
    sql("""CREATE TABLE IF NOT EXISTS ia_paris (id TEXT PRIMARY KEY, c1 REAL, cn REAL, c2 REAL,
        p1 REAL, pn REAL, p2 REAL, fiable INTEGER, cree TEXT)""")
    sql("CREATE TABLE IF NOT EXISTS ia_appels (id TEXT PRIMARY KEY, quand TEXT)")
    db.commit()

def date(s):
    return datetime.strptime(s[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)

def mots(nom):
    n = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return [{"cologne": "koln"}.get(m, m) for m in re.findall(r"[a-z]+", n) if m not in {"fc", "cf", "ac", "sc", "afc", "as", "club", "de"}]

def ressemble(a, b):
    x, y = mots(a), mots(b)
    if x and y and (set(x) <= set(y) or set(y) <= set(x)):
        return 1.0
    return SequenceMatcher(None, " ".join(x), " ".join(y)).ratio()

def main():
    creer()
    cle = os.getenv("ODDS_API_KEY")
    if not cle:
        return print("Pas de ODDS_API_KEY : cotes ignorées.")
    maintenant = datetime.now(timezone.utc)
    attente = sql("""SELECT m.id, m.ligue, m.coup_envoi, d.nom, e.nom, p.p1, p.pn, p.p2, p.fiable
        FROM ia_pronos p JOIN ia_matchs m ON m.id=p.id JOIN ia_equipes d ON d.id=m.dom_id
        JOIN ia_equipes e ON e.id=m.ext_id LEFT JOIN ia_paris c ON c.id=m.id
        WHERE m.termine=0 AND c.id IS NULL""").fetchall()
    attente = [a for a in attente if maintenant < date(a[2]) < maintenant + timedelta(hours=36)]
    appels = dict(sql("SELECT id, quand FROM ia_appels").fetchall())
    for ligue in sorted({a[1] for a in attente} & set(SPORTS)):
        # au plus un appel par ligue toutes les 20 h (quota gratuit)
        if ligue in appels and maintenant - datetime.fromisoformat(appels[ligue]) < timedelta(hours=20):
            continue
        try:
            r = requests.get(f"https://api.the-odds-api.com/v4/sports/{SPORTS[ligue]}/odds", timeout=30,
                             params={"apiKey": cle, "regions": "eu", "markets": "h2h"})
        except requests.RequestException as err:
            print(f"{ligue}: échec réseau ({type(err).__name__})")
            continue
        if r.status_code != 200:
            print(f"{ligue}: erreur {r.status_code}")
            continue
        upsert("ia_appels", [{"id": ligue, "quand": maintenant.isoformat()}])
        nouveaux = []
        for mid, _, quand, dom, ext, p1, pn, p2, fiable in (a for a in attente if a[1] == ligue):
            candidats = []
            for ev in r.json():
                if abs(date(ev["commence_time"]) - date(quand)) <= timedelta(hours=2):
                    s = (ressemble(dom, ev["home_team"]), ressemble(ext, ev["away_team"]))
                    if min(s) >= 0.6:
                        candidats.append((sum(s), ev["id"], ev))
            if not candidats:
                print(f"  non trouvé : {dom} - {ext}")
                continue
            ev = max(candidats)[2]
            prix = {ev["home_team"]: [], "Draw": [], ev["away_team"]: []}
            for livre in ev["bookmakers"]:
                for marche in livre["markets"]:
                    if marche["key"] == "h2h":
                        for o in marche["outcomes"]:
                            prix[o["name"]].append(o["price"])
            if all(prix.values()):
                c1, cn, c2 = (median(v) for v in prix.values())
                nouveaux.append(dict(id=mid, c1=c1, cn=cn, c2=c2, p1=p1, pn=pn, p2=p2,
                                     fiable=fiable, cree=maintenant.isoformat()))
        upsert("ia_paris", nouveaux)
        db.commit()
        print(f"{ligue}: {len(nouveaux)} cotes, crédits restants {r.headers.get('x-requests-remaining')}")

if __name__ == "__main__":
    main()
