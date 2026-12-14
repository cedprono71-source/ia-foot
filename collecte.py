"""Collecte ESPN -> base (Postgres si DATABASE_URL, sinon SQLite). Aucune cote."""
import csv, io, os, sys, time, sqlite3
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import requests

AFFICHEES = [
             "fra.1", "fra.2", "eng.1", "eng.2", "esp.1", "esp.2", "ita.1",
             "ita.2", "ger.1", "ger.2", "bel.1", "por.1", "ned.1", "sco.1",
             "tur.1", "aut.1", "gre.1", "den.1", "nor.1", "swe.1", "sui.1",
             "cyp.1", "uefa.champions", "uefa.europa", "uefa.europa.conf", "ksa.1", "aus.1", "usa.1",
             "mex.1", "bra.1", "arg.1", "col.1", "jpn.1", "chn.1", "rsa.1",
             "rou.1",  # source football-data.co.uk, pas ESPN
]
A_TESTER = []  # ligues à essayer : un échec ne bloque pas
SOUTIEN = []  # tout est affiché
URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard"
URL_ROUMANIE = "https://www.football-data.co.uk/new/ROU.csv"  # résultats
URL_A_VENIR = "https://www.football-data.co.uk/new_league_fixtures.csv"
ALIAS_ROUMANIE = {"Din. Bucuresti": "Dinamo Bucuresti"}  # nom du CSV -> nom voulu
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

def lire_csv(url):
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    texte = r.content.decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(texte)))

def match_roumain(l, connues, equipes):
    """Transforme une ligne CSV en match (avec ou sans score)."""
    jour = l["Date"].strip()
    fmt = "%d/%m/%Y" if len(jour) == 10 else "%d/%m/%y"
    heure = (l.get("Time") or "").strip() or "12:00"
    quand = datetime.strptime(f"{jour} {heure}", fmt + " %H:%M")
    bruts = [l["Home"].strip(), l["Away"].strip()]
    ids = []
    for brut in bruts:
        nom = ALIAS_ROUMANIE.get(brut, brut)
        id_ = connues.get(nom, "fd:" + nom)
        equipes[id_] = {"id": id_, "nom": nom}
        ids.append(id_)
    utc = quand.replace(tzinfo=ZoneInfo("Europe/London")).astimezone(timezone.utc)
    fini = bool(l.get("HG") and l.get("AG"))
    return {
        "id": f"rou-{quand:%Y%m%d}-{bruts[0]}-{bruts[1]}", "ligue": "rou.1",
        "coup_envoi": f"{utc:%Y-%m-%dT%H:%MZ}",
        "dom_id": ids[0], "ext_id": ids[1],
        "buts_dom": int(float(l["HG"])) if fini else None,
        "buts_ext": int(float(l["AG"])) if fini else None,
        "statut": "STATUS_FULL_TIME" if fini else "STATUS_SCHEDULED",
        "termine": int(fini), "neutre": 0}

def collecter_roumanie():
    connues = {nom: id_ for id_, nom in sql("SELECT id, nom FROM ia_equipes").fetchall()}
    debut = f"{date.today() - timedelta(days=HISTORIQUE_JOURS):%Y-%m-%d}"
    equipes, matchs = {}, {}
    for l in lire_csv(URL_ROUMANIE):
        if l.get("Date") and l.get("HG") and l.get("AG"):
            m = match_roumain(l, connues, equipes)
            if m["coup_envoi"] >= debut:
                matchs[m["id"]] = m
    if not matchs:
        raise ValueError("CSV vide ou colonnes inattendues")
    upsert("ia_equipes", list(equipes.values()))
    upsert("ia_matchs", list(matchs.values()))
    # retire un match "à venir" dont le résultat est arrivé sous un autre identifiant
    sql("""DELETE FROM ia_matchs WHERE ligue='rou.1' AND termine=0 AND EXISTS (
        SELECT 1 FROM ia_matchs r WHERE r.ligue='rou.1' AND r.termine=1
        AND r.dom_id=ia_matchs.dom_id AND r.ext_id=ia_matchs.ext_id
        AND substr(r.coup_envoi,1,10)=substr(ia_matchs.coup_envoi,1,10))""")
    db.commit()
    dernier = max(m["coup_envoi"] for m in matchs.values())[:10]
    print(f"rou.1: {len(matchs)} matchs joués, dernier le {dernier}", flush=True)

def collecter_roumanie_a_venir():
    lignes = lire_csv(URL_A_VENIR)
    if lignes and not {"Country", "Date", "Home", "Away"} <= set(lignes[0]):
        raise ValueError("colonnes inattendues : " + ", ".join(map(str, lignes[0])))
    connues = {nom: id_ for id_, nom in sql("SELECT id, nom FROM ia_equipes").fetchall()}
    maintenant = f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%MZ}"
    equipes, matchs = {}, {}
    for l in lignes:
        if l.get("Country") == "Romania" and l.get("Date"):
            m = match_roumain({**l, "HG": "", "AG": ""}, connues, equipes)
            if m["coup_envoi"] > maintenant:
                matchs[m["id"]] = m
    if matchs:  # on remplace les anciens matchs à venir (reports, changements)
        sql("DELETE FROM ia_matchs WHERE ligue=? AND termine=0", ("rou.1",))
        upsert("ia_equipes", list(equipes.values()))
        upsert("ia_matchs", list(matchs.values()))
        db.commit()
    print(f"rou.1 à venir: {len(matchs)} matchs" + ("  <-- AUCUN dans le fichier" if not matchs else ""), flush=True)

if __name__ == "__main__":
    creer_tables()
    echecs = []
    taches = [(l, lambda l=l: collecter(l)) for l in AFFICHEES + SOUTIEN + A_TESTER if l != "rou.1"]
    taches.append(("rou.1", collecter_roumanie))  # après l'Europe, pour relier les noms
    taches.append(("rou.1 à venir", collecter_roumanie_a_venir))
    for ligue, tache in taches:
        try:
            tache()
        except Exception as e:
            db.rollback()
            if ligue not in A_TESTER + ["rou.1 à venir"]:
                echecs.append(ligue)
            print(f"{ligue}: ECHEC ({type(e).__name__}: {e})", flush=True)
    if echecs:
        sys.exit("Ligues en échec : " + ", ".join(echecs))
