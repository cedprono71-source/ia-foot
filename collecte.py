"""Collecte ESPN -> base (Postgres si DATABASE_URL, sinon SQLite). Aucune cote."""
import os, sys, time, sqlite3
from datetime import date, timedelta
import requests

AFFICHEES = [
             "fra.1", "fra.2", "eng.1", "eng.2", "esp.1", "esp.2", "ita.1",
             "ita.2", "ger.1", "ger.2", "bel.1", "por.1", "ned.1", "sco.1",
             "tur.1", "aut.1", "gre.1", "den.1", "nor.1", "swe.1", "sui.1",
             "cyp.1", "uefa.champions", "uefa.europa", "uefa.europa.conf", "ksa.1", "aus.1", "usa.1",
             "mex.1", "bra.1", "arg.1", "col.1", "jpn.1", "chn.1", "rsa.1",
]
SOUTIEN = []  # tout est affiché
URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard"
HISTORIQUE_JOURS, MAJ_JOURS, A_VENIR_JOURS = 4 * 365, 21, 14

PG = os.getenv("DATABASE_URL")
if PG:
    import psycopg2
    from psycopg2.extras import execute_batch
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

def upsert(table, lignes):
    if not lignes:
        return
    cols = list(lignes[0])
    maj = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "id")
    requete = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join([P] * len(cols))}) "
               f"ON CONFLICT (id) DO UPDATE SET {maj}")
    valeurs = [list(ligne.values()) for ligne in lignes]
    cur = db.cursor()
    if PG:
        execute_batch(cur, requete, valeurs, page_size=500)
    else:
        cur.executemany(requete, valeurs)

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

def preparer(ligue, ev, equipes, matchs):
    comp = ev["competitions"][0]
    camps = {c["homeAway"]: c for c in comp["competitors"]}
    dom, ext = camps["home"], camps["away"]
    statut = ev["status"]["type"]
    fini = bool(statut.get("completed"))
    for c in (dom, ext):
        equipes[c["team"]["id"]] = {"id": c["team"]["id"], "nom": c["team"].get("displayName", "?")}
    matchs[ev["id"]] = {
        "id": ev["id"], "ligue": ligue, "coup_envoi": ev["date"],
        "dom_id": dom["team"]["id"], "ext_id": ext["team"]["id"],
        "buts_dom": int(dom["score"]) if fini else None,
        "buts_ext": int(ext["score"]) if fini else None,
        "statut": statut.get("name"), "termine": int(fini),
        "neutre": int(bool(comp.get("neutralSite")))}

def collecter(ligue):
    deja = sql("SELECT COUNT(*) FROM ia_matchs WHERE ligue=?", (ligue,)).fetchone()[0]
    debut = date.today() - timedelta(days=MAJ_JOURS if deja else HISTORIQUE_JOURS)
    limite = date.today() + timedelta(days=A_VENIR_JOURS)
    equipes, matchs = {}, {}
    mois = debut.replace(day=1)
    while mois <= limite:  # un mois à la fois : ESPN refuse les plages
        for ev in telecharger(ligue, f"{mois:%Y%m}"):
            preparer(ligue, ev, equipes, matchs)
        mois = (mois + timedelta(days=32)).replace(day=1)
        time.sleep(0.3)
    upsert("ia_equipes", list(equipes.values()))
    upsert("ia_matchs", list(matchs.values()))
    total = len(matchs)
    db.commit()  # validé seulement si toute la ligue a réussi
    print(f"{ligue}: {total} matchs" + ("  <-- AUCUN, à vérifier" if not total else ""), flush=True)

if __name__ == "__main__":
    creer_tables()
    echecs = []
    for ligue in AFFICHEES + SOUTIEN:
        try:
            collecter(ligue)
        except Exception as e:
            db.rollback()
            echecs.append(ligue)
            print(f"{ligue}: ECHEC ({type(e).__name__}: {e})", flush=True)
    if echecs:
        sys.exit("Ligues en échec : " + ", ".join(echecs))
