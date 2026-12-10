"""Essaie des réglages ; n'en adopte un que s'il confirme sur une période non utilisée."""
from datetime import datetime, timedelta, timezone
import modele as M
from collecte import db, upsert, AFFICHEES

DEMI_VIES, RIDGES = [90, 150, 300, 500], [1.5, 3.0, 5.0]
MARGE = 0.001  # gain minimal exigé à la confirmation

def noter(matchs, reglage, debut, mois):
    M.DEMI_VIE, M.RIDGE_EQUIPE = reglage
    paires = []
    for k in range(mois):
        d = debut + timedelta(days=30 * k)
        bloc = [m for m in matchs if d <= m["date"] < d + timedelta(days=30)
                and m["ligue"] in AFFICHEES and M.temps_reglementaire(m)]
        if bloc:
            mod = M.entrainer(matchs, d)
            paires += [(p, M.reel(m)) for m in bloc if (p := M.predire(mod, m))]
    return sum(M.brier(paires))  # plus bas = meilleur

def main():
    M.charger_reglages()
    actuel = (float(M.DEMI_VIE), float(M.RIDGE_EQUIPE))
    matchs = M.charger()
    maintenant = datetime.now(timezone.utc)
    choix = maintenant - timedelta(days=30 * 18)   # 12 mois pour choisir
    verif = maintenant - timedelta(days=30 * 6)    # 6 derniers mois pour confirmer
    scores = {}
    for reglage in sorted({actuel} | {(float(h), r) for h in DEMI_VIES for r in RIDGES}):
        scores[reglage] = noter(matchs, reglage, choix, 12)
        print(f"  demi-vie {reglage[0]:g}, ridge {reglage[1]:g} : {scores[reglage]:.4f}", flush=True)
    meilleur = min(scores, key=scores.get)
    if meilleur == actuel:
        print("Le réglage actuel reste le meilleur.")
        return
    avant, apres = noter(matchs, actuel, verif, 6), noter(matchs, meilleur, verif, 6)
    print(f"Confirmation : actuel {avant:.4f} | candidat {meilleur} {apres:.4f}")
    if apres < avant - MARGE:
        upsert("ia_reglages", [dict(id="actuel", demi_vie=meilleur[0], ridge=meilleur[1],
                                    cree=maintenant.isoformat())])
        db.commit()
        print("ADOPTÉ")
    else:
        print("REJETÉ : gain non confirmé, on garde l'actuel.")

if __name__ == "__main__":
    main()

