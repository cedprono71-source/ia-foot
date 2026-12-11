"""Dixon-Coles sans aucune cote : test sur matchs non vus, pronostics, bilan."""
from datetime import datetime, timedelta, timezone
from collections import Counter, defaultdict
import numpy as np
from scipy.optimize import minimize, minimize_scalar
from collecte import db, sql, upsert, AFFICHEES

DEMI_VIE, RIDGE_EQUIPE, RIDGE_LIGUE = 150, 3.0, 0.5
MARCHES = ["1N2", "BTTS", "+2,5", "+3,5"]

def charger():
    lignes = sql("SELECT id, ligue, coup_envoi, dom_id, ext_id, buts_dom, buts_ext, "
                 "statut, termine, neutre FROM ia_matchs ORDER BY coup_envoi").fetchall()
    cles = "id ligue date dom ext bd be statut termine neutre".split()
    matchs = [dict(zip(cles, l)) for l in lignes]
    for m in matchs:
        m["date"] = datetime.strptime(m["date"][:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
    return matchs

def temps_reglementaire(m):
    s = m["statut"] or ""
    return bool(m["termine"]) and "AET" not in s and "PEN" not in s

def entrainer(matchs, jusqua):
    h = [m for m in matchs if m["date"] < jusqua and temps_reglementaire(m)]
    # division ACTUELLE de chaque club (gère montées et descentes)
    actuelle = {}
    for m in matchs:  # triés par date
        if not m["ligue"].startswith("uefa.") and m["date"] < jusqua + timedelta(days=30):
            actuelle[m["dom"]] = actuelle[m["ext"]] = m["ligue"]
    equipes = sorted({m[c] for m in h for c in ("dom", "ext")})
    pays = {e: actuelle.get(e, "autre") for e in equipes}
    ie = {e: i for i, e in enumerate(equipes)}
    il = {l: i for i, l in enumerate(sorted(set(pays.values())))}
    ic = {c: i for i, c in enumerate(sorted({m["ligue"] for m in h}))}
    D = np.array([ie[m["dom"]] for m in h]); E = np.array([ie[m["ext"]] for m in h])
    LD = np.array([il[pays[m["dom"]]] for m in h]); LE = np.array([il[pays[m["ext"]]] for m in h])
    C = np.array([ic[m["ligue"]] for m in h])
    terrain = np.array([0.0 if m["neutre"] else 1.0 for m in h])
    x = np.array([m["bd"] for m in h], float); y = np.array([m["be"] for m in h], float)
    w = 0.5 ** (np.array([(jusqua - m["date"]).days for m in h]) / DEMI_VIE)
    ne, nl, nc = len(ie), len(il), len(ic)
    coupes = np.cumsum([ne, ne, nl, nl, nc])

    def cout(p):
        a, d, A, B, mu, dom = np.split(p, coupes)
        l1 = np.exp(np.clip(mu[C] + dom[0] * terrain + a[D] + A[LD] - d[E] - B[LE], -4, 3))
        l2 = np.exp(np.clip(mu[C] + a[E] + A[LE] - d[D] - B[LD], -4, 3))
        f = np.sum(w * (l1 - x * np.log(l1) + l2 - y * np.log(l2)))
        f += RIDGE_EQUIPE * (a @ a + d @ d) / 2 + RIDGE_LIGUE * (A @ A + B @ B) / 2
        r1, r2 = w * (l1 - x), w * (l2 - y)
        somme = lambda i, v, n: np.bincount(i, v, n)
        g = np.concatenate([
            somme(D, r1, ne) + somme(E, r2, ne) + RIDGE_EQUIPE * a,
            -somme(E, r1, ne) - somme(D, r2, ne) + RIDGE_EQUIPE * d,
            somme(LD, r1, nl) + somme(LE, r2, nl) + RIDGE_LIGUE * A,
            -somme(LE, r1, nl) - somme(LD, r2, nl) + RIDGE_LIGUE * B,
            somme(C, r1 + r2, nc), [np.sum(r1 * terrain)]])
        return f, g

    p = minimize(cout, np.zeros(2 * ne + 2 * nl + nc + 1), jac=True,
                 method="L-BFGS-B", options={"maxiter": 500}).x
    a, d, A, B, mu, dom = np.split(p, coupes)
    mod = dict(a=a, d=d, A=A, B=B, mu=mu, dom=dom[0], ie=ie, il=il, ic=ic, pays=pays,
               n=Counter(m[c] for m in h for c in ("dom", "ext")))
    # rho : correction Dixon-Coles des petits scores
    L = np.array([lambdas(mod, m) for m in h])
    def perte(rho):
        l1, l2 = L[:, 0], L[:, 1]
        t = np.select([(x == 0) & (y == 0), (x == 0) & (y == 1), (x == 1) & (y == 0), (x == 1) & (y == 1)],
                      [1 - l1 * l2 * rho, 1 + l1 * rho, 1 + l2 * rho, 1 - rho], 1.0)
        return -np.sum(w * np.log(np.clip(t, 1e-9, None)))
    mod["rho"] = minimize_scalar(perte, bounds=(-0.2, 0.2), method="bounded").x
    return mod

def lambdas(mod, m):
    h, e = m["dom"], m["ext"]
    i, j = mod["ie"][h], mod["ie"][e]
    li, lj = mod["il"][mod["pays"][h]], mod["il"][mod["pays"][e]]
    mu = mod["mu"][mod["ic"][m["ligue"]]]
    l1 = mu + (0 if m["neutre"] else mod["dom"]) + mod["a"][i] + mod["A"][li] - mod["d"][j] - mod["B"][lj]
    l2 = mu + mod["a"][j] + mod["A"][lj] - mod["d"][i] - mod["B"][li]
    return np.exp(np.clip([l1, l2], -4, 3))

def predire(mod, m):
    if m["dom"] not in mod["ie"] or m["ext"] not in mod["ie"] or m["ligue"] not in mod["ic"]:
        return None
    l1, l2 = lambdas(mod, m)
    k = np.arange(11)
    fact = np.cumprod(np.r_[1, k[1:]]).astype(float)
    g = np.outer(l1 ** k * np.exp(-l1) / fact, l2 ** k * np.exp(-l2) / fact)
    r = mod["rho"]
    g[:2, :2] *= np.clip([[1 - l1 * l2 * r, 1 + l1 * r], [1 + l2 * r, 1 - r]], 0, None)
    g /= g.sum()
    total = k[:, None] + k[None, :]
    return [float(v) for v in (np.tril(g, -1).sum(), np.trace(g), np.triu(g, 1).sum(),
            g[1:, 1:].sum(), g[total > 2].sum(), g[total > 3].sum())]

def reel(m):
    x, y = m["bd"], m["be"]
    return [x > y, x == y, x < y, x > 0 and y > 0, x + y > 2, x + y > 3]

def brier(paires):
    """Plus bas = meilleur. 1N2 : somme des 3 issues."""
    p = np.array([a for a, _ in paires]); r = np.array([b for _, b in paires], float)
    e = ((p - r) ** 2).mean(axis=0)
    return [e[:3].sum(), e[3], e[4], e[5]]

def tester(matchs, maintenant):
    ia, naif = [], []
    for k in range(12, 0, -1):
        debut = maintenant - timedelta(days=30 * k)
        bloc = [m for m in matchs if debut <= m["date"] < debut + timedelta(days=30)
                and m["ligue"] in AFFICHEES and temps_reglementaire(m)]
        if not bloc:
            continue
        mod = entrainer(matchs, debut)
        freq = defaultdict(list)
        for m in matchs:
            if m["date"] < debut and temps_reglementaire(m):
                freq[m["ligue"]].append(reel(m))
        freq = {l: np.mean(v, axis=0) for l, v in freq.items()}
        for m in bloc:
            p = predire(mod, m)
            if p:
                ia.append((p, reel(m))); naif.append((freq[m["ligue"]], reel(m)))
    if ia:
        print(f"\nTEST sur {len(ia)} matchs non vus (Brier, plus bas = meilleur)")
        for nom, i, n in zip(MARCHES, brier(ia), brier(naif)):
            print(f"  {nom}: IA {i:.4f} | naïf {n:.4f} | {'mieux' if i < n else 'PAS MIEUX'}")

def charger_reglages():
    """Réglages choisis par apprendre.py (sinon ceux par défaut)."""
    global DEMI_VIE, RIDGE_EQUIPE
    sql("CREATE TABLE IF NOT EXISTS ia_reglages (id TEXT PRIMARY KEY, demi_vie REAL, ridge REAL, cree TEXT)")
    l = sql("SELECT demi_vie, ridge FROM ia_reglages WHERE id='actuel'").fetchone()
    if l:
        DEMI_VIE, RIDGE_EQUIPE = l
    db.commit()
    print(f"Réglage : demi-vie {DEMI_VIE:g} jours, ridge {RIDGE_EQUIPE:g}")

def main():
    charger_reglages()
    matchs = charger()
    maintenant = datetime.now(timezone.utc)
    print("Matchs terminés en base :")
    for ligue, n in sorted(Counter(m["ligue"] for m in matchs if m["termine"]).items()):
        print(f"  {ligue}: {n}")
    tester(matchs, maintenant)

    sql("""CREATE TABLE IF NOT EXISTS ia_pronos (id TEXT PRIMARY KEY, p1 REAL, pn REAL,
        p2 REAL, btts REAL, o25 REAL, o35 REAL, fiable INTEGER, cree TEXT)""")
    mod = entrainer(matchs, maintenant)
    noms = dict(sql("SELECT id, nom FROM ia_equipes").fetchall())
    pronos = []
    print("\nPRONOSTICS (7 jours) : 1 / N / 2 | BTTS | +2,5 | +3,5")
    for m in matchs:
        if (m["termine"] or m["ligue"] not in AFFICHEES or m["statut"] != "STATUS_SCHEDULED"
                or not maintenant < m["date"] < maintenant + timedelta(days=14)):
            continue
        p = predire(mod, m)
        if not p:
            continue
        fiable = min(mod["n"][m["dom"]], mod["n"][m["ext"]]) >= 20
        pronos.append(dict(zip("id p1 pn p2 btts o25 o35 fiable cree".split(),
                      [m["id"], *p, int(fiable), maintenant.isoformat()])))
        if m["date"] < maintenant + timedelta(days=7):
            v = [round(100 * q) for q in p]
            print(f"  {m['date']:%d/%m} {noms.get(m['dom'])} - {noms.get(m['ext'])} : "
                  f"{v[0]}/{v[1]}/{v[2]} | {v[3]} | {v[4]} | {v[5]}" + ("" if fiable else "  (peu fiable)"))
    upsert("ia_pronos", pronos)  # figés dès le coup d'envoi
    db.commit()

    par_id = {m["id"]: m for m in matchs if temps_reglementaire(m)}
    bilan = [(list(l[1:]), reel(par_id[l[0]])) for l in
             sql("SELECT id, p1, pn, p2, btts, o25, o35 FROM ia_pronos").fetchall() if l[0] in par_id]
    print(f"\nBILAN réel : {len(bilan)} pronostics notés")
    if bilan:
        for nom, v in zip(MARCHES, brier(bilan)):
            print(f"  {nom}: {v:.4f}")

if __name__ == "__main__":
    main()
