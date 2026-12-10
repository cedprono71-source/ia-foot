"""Collecte ESPN -> base (Postgres si DATABASE_URL, sinon SQLite). Aucune cote."""
import os, sys, time, sqlite3
from datetime import date, timedelta
import requests

AFFICHEES = ["fra.1", "eng.1", "esp.1", "ita.1", "ger.1",
             "uefa.champions", "uefa.europa", "uefa.europa.conf"]
# Collectées seulement pour connaître le niveau des clubs européens
SOUTIEN = ["por.1", "ned.1", "bel.1", "sco.1", "tur.1", "aut.1", "gre.1",
           "den.1", "nor.1", "swe.1", "sui.1", "cyp.1"]
URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard"
HISTORIQUE_JOURS, MAJ_JOURS, A_VENIR_JOURS = 4 * 365, 21, 14

PG = os.getenv("DATABASE_URL")
if PG:
    import psycopg2
    db, P = psycopg2.connect(PG), "%s"
else:
    db, P = sqlite3.connect("ia_foot.db"), "?"

def sql(requete, valeurs=()):
    cur = db.cursor()
    cur.execute(requete.replace("?", P), valeurs)
    return cur

def creer_tables():
    sql("CREATE TABLE IF NOT EXISTS ia_equipes (id TEXT PRIMARY KEY, nom TEXT)")
    sql("""CREATE TABLE IF NOT EXISTS ia_matchs (
        id TEXT PRIMARY KEY, ligue TEXT, coup_envoi TEXT,
        dom_id TEXT, ext_id TEXT, buts_dom INTEGER, buts_ext INTEGER,
        statut TEXT, termine INTEGER, neutre INTEGER)""")
    db.commit()

def upsert(table, ligne):
    cols = list(ligne)
    maj = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "id")
    sql(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT (id) DO UPDATE SET {maj}", list(ligne.values()))

def telecharger(ligue, mois):
    for essai in range(3):
        try:
            r = requests.get(URL.format(ligue), timeout=30, params={
                "dates": mois, "limit": 500})
            r.raise_for_status()
            return r.json().get("events", [])
        except (requests.RequestException, ValueError):
            if essai == 2:
                raise
            time.sleep(3 * (essai + 1))

def enregistrer(ligue, ev):
    comp = ev["competitions"][0]
    camps = {c["homeAway"]: c for c in comp["competitors"]}
    dom, ext = camps["home"], camps["away"]
    statut = ev["status"]["type"]
    fini = bool(statut.get("completed"))
    for c in (dom, ext):
        upsert("ia_equipes", {"id": c["team"]["id"], "nom": c["team"].get("displayName", "?")})
    upsert("ia_matchs", {
        "id": ev["id"], "ligue": ligue, "coup_envoi": ev["date"],
        "dom_id": dom["team"]["id"], "ext_id": ext["team"]["id"],
        "buts_dom": int(dom["score"]) if fini else None,
        "buts_ext": int(ext["score"]) if fini else None,
        "statut": statut.get("name"), "termine": int(fini),
        "neutre": int(bool(comp.get("neutralSite")))})

def collecter(ligue):
    deja = sql("SELECT COUNT(*) FROM ia_matchs WHERE ligue=?", (ligue,)).fetchone()[0]
    debut = date.today() - timedelta(days=MAJ_JOURS if deja else HISTORIQUE_JOURS)
    limite = date.today() + timedelta(days=A_VENIR_JOURS)
    total = 0
    mois = debut.replace(day=1)
    while mois <= limite:  # un mois à la fois : ESPN refuse les plages
        for ev in telecharger(ligue, f"{mois:%Y%m}"):
            enregistrer(ligue, ev)
            total += 1
        mois = (mois + timedelta(days=32)).replace(day=1)
        time.sleep(0.3)
    db.commit()  # validé seulement si toute la ligue a réussi
    print(f"{ligue}: {total} matchs" + ("  <-- AUCUN, à vérifier" if not total else ""))

if __name__ == "__main__":
    creer_tables()
    echecs = []
    for ligue in AFFICHEES + SOUTIEN:
        try:
            collecter(ligue)
        except Exception as e:
            db.rollback()
            echecs.append(ligue)
            print(f"{ligue}: ECHEC ({type(e).__name__}: {e})")
    if echecs:
        sys.exit("Ligues en échec : " + ", ".join(echecs))

