"""Écrit public/index.html à partir de la base."""
import json, os
from datetime import datetime, timezone
from collecte import sql
from cotes import creer

creer()

CLES = "date ligue dom ext p1 pn p2 btts o25 o35 fiable bd be statut termine did eid".split()
lignes = sql("""SELECT m.coup_envoi, m.ligue, d.nom, e.nom, p.p1, p.pn, p.p2, p.btts, p.o25, p.o35,
    p.fiable, m.buts_dom, m.buts_ext, m.statut, m.termine, m.dom_id, m.ext_id
    FROM ia_pronos p JOIN ia_matchs m ON m.id = p.id
    JOIN ia_equipes d ON d.id = m.dom_id JOIN ia_equipes e ON e.id = m.ext_id
    ORDER BY m.coup_envoi""").fetchall()
tous = [dict(zip(CLES, l)) for l in lignes]
donnees = {
    "maj": datetime.now(timezone.utc).isoformat(),
    "venir": [m for m in tous if not m["termine"] and m["statut"] == "STATUS_SCHEDULED"],
    "joues": [m for m in tous if m["termine"] and "AET" not in m["statut"] and "PEN" not in m["statut"]],
}
paris = sql("""SELECT m.coup_envoi, d.nom, e.nom, c.c1, c.cn, c.c2, c.p1, c.pn, c.p2,
    m.buts_dom, m.buts_ext, m.statut, m.termine
    FROM ia_paris c JOIN ia_matchs m ON m.id = c.id
    JOIN ia_equipes d ON d.id = m.dom_id JOIN ia_equipes e ON e.id = m.ext_id
    WHERE c.fiable = 1 ORDER BY m.coup_envoi""").fetchall()
donnees["paris"] = [dict(zip("date dom ext c1 cn c2 p1 pn p2 bd be statut termine".split(), l)) for l in paris]

PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>IA Foot</title><style>
:root{color-scheme:dark;--or:#ffc522}*{box-sizing:border-box}
body{margin:0 auto;max-width:600px;min-height:100vh;padding:10px 10px 90px;color:#fff;font-family:system-ui,sans-serif;
background:linear-gradient(215deg,#ffb30066 0,#3a2800 6%,transparent 18%),linear-gradient(35deg,transparent 80%,#4a340088),#070707}
.titre{text-align:center;font:italic 800 1.7rem system-ui;padding:4px 0 8px;border-bottom:1px solid #b8860b}.titre span{color:var(--or)}
.tete{display:flex;gap:12px;align-items:center;margin-top:10px}.logo{font-size:2rem;border:2px solid var(--or);border-radius:14px;padding:2px 8px;box-shadow:0 0 10px #ffb30066}
h1{font-size:1.3rem;margin:0}small{color:#ccc}nav{display:flex;gap:8px;margin:10px 0}
button{flex:1;padding:10px 4px;border:1px solid #6b5420;border-radius:12px;background:linear-gradient(#262626,#0c0c0c);color:#fff;font-size:.95rem;font-weight:600}
button.on{background:linear-gradient(#ffd54a,#e9a400);color:#111}button.on small{color:#111}
h2{font-size:1rem;color:var(--or)}.c{background:linear-gradient(215deg,#3b2a05,#0d0d0d 35%);border:1.5px solid #d9a210;box-shadow:0 0 8px #ffb30055;border-radius:16px;padding:12px;margin-bottom:10px}
.c>small:first-child{color:var(--or)}
.g{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:8px;text-align:center}
.g div{background:linear-gradient(#2b2b2b,#101010);border:1px solid #555;border-radius:11px;padding:6px;font-size:.8rem}.g b{display:block;font-size:1.2rem}
.g .top{background:linear-gradient(#ffd54a,#d99400);color:#111;border-color:#ffd54a}.g .fort{background:linear-gradient(#f31212,#850000);border-color:#ff3b3b}.w{color:#ffb84d}
.eq{display:grid;grid-template-columns:30px 1fr auto 1fr 30px;gap:6px;align-items:center;margin-top:6px;font-size:.9rem}.eq b:nth-of-type(3){text-align:right}.l{width:30px;height:30px;object-fit:contain}
.t{display:flex;align-items:center;gap:8px;text-align:center}.t b,.t .d{flex:3}.t button{border-color:#d9a210}
.cal{display:grid;grid-template-columns:repeat(7,1fr);gap:4px;margin-top:8px;text-align:center}
.cal button{padding:2px 0;border:0;background:none;font-size:.85rem;line-height:1.1}.cal button small{display:block;font-size:.65rem}.cal button.plein{background:#2b2410}.cal button.on{background:var(--or)}
.tb{width:100%;margin:6px 0;border-collapse:collapse}.tb td{padding:3px 0;border-bottom:1px solid #3a2f10}.tb td:last-child{text-align:right}
footer{position:fixed;bottom:0;left:0;right:0;max-width:600px;margin:auto;display:flex;gap:10px;padding:8px 14px calc(8px + env(safe-area-inset-bottom));background:#0b0b0b;border-top:1.5px solid #d9a210;border-radius:22px 22px 0 0}
footer button{border:0;background:none;color:var(--or);padding:2px}footer .plus{flex:0 0 52px;height:52px;border:2px solid #d9a210;border-radius:50%;font-size:1.6rem}
</style></head><body>
<div class="titre">IA <span>FOOT</span></div>
<div class="tete"><div class="logo">⚽</div><div><small id="maj"></small></div></div>
<nav><button id="b0">📅 Matchs</button><button id="b2">📊 Désaccords</button><button id="b1">Σ Bilan</button></nav><div id="v"></div>
<footer><button onclick="accueil()">🏠<br>Accueil</button><button class="plus" onclick="voir(0);ouvrir()">+</button><button onclick="voir(1);scrollTo(0,0)">📈<br>Suivi</button></footer>
<script>
const D=__DONNEES__;
const L={"fra.1":"Ligue 1","fra.2":"Ligue 2","eng.1":"Premier League","eng.2":"Championship","esp.1":"LaLiga","esp.2":"LaLiga 2","ita.1":"Serie A","ita.2":"Serie B","ger.1":"Bundesliga","ger.2":"Bundesliga 2","bel.1":"Pro League (Belgique)","por.1":"Portugal","ned.1":"Eredivisie","sco.1":"Écosse","tur.1":"Süper Lig","aut.1":"Autriche","gre.1":"Grèce","den.1":"Danemark","nor.1":"Norvège","swe.1":"Suède","sui.1":"Suisse","cyp.1":"Chypre","uefa.champions":"Ligue des champions","uefa.europa":"Ligue Europa","uefa.europa.conf":"Ligue Conférence","ksa.1":"Saudi Pro League","aus.1":"A-League","usa.1":"MLS","mex.1":"Mexique","bra.1":"Brésil","arg.1":"Argentine","col.1":"Colombie","jpn.1":"Japon","chn.1":"Chine","rsa.1":"Afrique du Sud","rou.1":"Roumanie"};
const e=s=>String(s).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
const pc=p=>Math.round(p*100)+" %";
const q=(d,o)=>new Date(d).toLocaleString("fr-FR",o);
const cas=(t,p,top,fort)=>`<div class="${fort?'fort':top?'top':''}">${t}<b>${pc(p)}</b></div>`;
const cle=d=>{const x=new Date(d);return x.getFullYear()+"-"+String(x.getMonth()+1).padStart(2,"0")+"-"+String(x.getDate()).padStart(2,"0")};
const J_={};for(const m of [...D.joues,...D.venir])(J_[cle(m.date)]=J_[cle(m.date)]||[]).push(m);
let sel=cle(new Date());if(!J_[sel])sel=Object.keys(J_).sort().find(k=>k>sel)||sel;
let mois=new Date(sel+"T12:00");mois.setDate(1);
function changer(n){mois.setMonth(mois.getMonth()+n);voir(0)}
let ouvert=false;
function choisir(k){sel=k;ouvert=false;voir(0)}
function ouvrir(){ouvert=!ouvert;mois=new Date(sel+"T12:00");mois.setDate(1);voir(0)}
function sauter(n){const k=Object.keys(J_).sort(),l=n>0?k.filter(x=>x>sel):k.filter(x=>x<sel).reverse();if(l.length)choisir(l[0])}
function barre(){return `<div class="t"><button onclick="sauter(-1)">‹</button><button class="d" onclick="ouvrir()">📅 ${q(sel+"T12:00",{weekday:"short",day:"numeric",month:"short"})} (${(J_[sel]||[]).length})</button><button onclick="sauter(1)">›</button></div>`}
function calendrier(){const a=mois.getFullYear(),m=mois.getMonth();
 let h=`<div class="c"><div class="t"><button onclick="changer(-1)">‹</button><b>${q(mois,{month:"long",year:"numeric"})}</b><button onclick="changer(1)">›</button></div><div class="cal">`;
 for(const j of "LMMJVSD")h+=`<small>${j}</small>`;
 h+="<span></span>".repeat((new Date(a,m,1).getDay()+6)%7);
 for(let j=1;j<=new Date(a,m+1,0).getDate();j++){const k=cle(new Date(a,m,j)),n=(J_[k]||[]).length;
  h+=`<button class="${k==sel?'on':n?'plein':''}" onclick="choisir('${k}')">${j}<small>${n||"&nbsp;"}</small></button>`}
 return h+"</div></div>"}
const logo=i=>`<img class="l" alt="" loading="lazy" src="https://a.espncdn.com/i/teamlogos/soccer/500/${encodeURIComponent(i)}.png" onerror="this.style.visibility='hidden'">`;
function carte(m){const x=Math.max(m.p1,m.pn,m.p2),f=Math.max(x,m.btts,m.o25,m.o35);
 return `<div class="c"><small>${L[m.ligue]||e(m.ligue)} - ${q(m.date,{hour:"2-digit",minute:"2-digit"})}</small><div class="eq">${logo(m.did)}<b>${e(m.dom)}</b><b class="s">${m.termine?m.bd+"-"+m.be:"–"}</b><b>${e(m.ext)}</b>${logo(m.eid)}</div>
 ${m.fiable?"":'<small class="w">⚠ peu fiable</small>'}
 <div class="g">${cas("1",m.p1,m.p1==x,m.p1==f)}${cas("Nul",m.pn,m.pn==x,m.pn==f)}${cas("2",m.p2,m.p2==x,m.p2==f)}${cas("BTTS",m.btts,0,m.btts==f)}${cas("+2,5",m.o25,0,m.o25==f)}${cas("+3,5",m.o35,0,m.o35==f)}</div></div>`}
function matchs(){const l=(J_[sel]||[]).slice().sort((a,b)=>a.date.localeCompare(b.date));
 return barre()+(ouvert?calendrier():"")+"<br>"+(l.map(carte).join("")||"<p>Aucun pronostic ce jour-là.</p>")}
const SEUIL=0.10;
function choix(m){const c=[m.c1,m.cn,m.c2],p=[m.p1,m.pn,m.p2],v=c.map((x,i)=>x*p[i]-1),i=v.indexOf(Math.max(...v));
 const marge=c.reduce((s,x)=>s+1/x,0);return {i,v:v[i],p:p[i],c:c[i],marche:1/c[i]/marge,nom:["1","Nul","2"][i]}}
const desaccords=()=>D.paris.map(m=>({...m,k:choix(m)})).filter(m=>m.k.v>=SEUIL);
function ecarts(){const l=desaccords().filter(m=>!m.termine&&new Date(m.date)>new Date());
 return "<p><small>L'IA donne au moins 10 % de valeur. C'est souvent elle qui se trompe : à observer, pas à suivre les yeux fermés.</small></p>"+(l.map(m=>`<div class="c"><small>${q(m.date,{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})}</small><div><b>${e(m.dom)} – ${e(m.ext)}</b></div>Choix IA : <b>${m.k.nom}</b> · cote ${m.k.c.toFixed(2)}<br><small>IA ${pc(m.k.p)} · marché ${pc(m.k.marche)}</small></div>`).join("")||"<p>Aucun désaccord pour l'instant.</p>")}
function fictif(){const l=desaccords().filter(m=>m.termine);if(!l.length)return '<div class="c">Désaccords : aucun terminé.</div>';
 let g=0,n=0;for(const m of l){const r=/AET|PEN/.test(m.statut)?1:m.bd>m.be?0:m.bd==m.be?1:2;if(r==m.k.i){g+=m.k.c-1;n++}else g-=1}
 return `<div class="c"><b>Désaccords (mises fictives de 1)</b><br>${n} gagnés sur ${l.length} · résultat ${g>=0?"+":""}${g.toFixed(2)}</div>`}
const NOMS=["1","Nul","2","BTTS","+2,5","+3,5"];
function pg(m){const p=[m.p1,m.pn,m.p2,m.btts,m.o25,m.o35],i=p.indexOf(Math.max(...p)),t=m.bd+m.be;
 return {i,p:p[i],ok:[m.bd>m.be,m.bd==m.be,m.bd<m.be,m.bd>0&&m.be>0,t>2,t>3][i]}}
function gros(J){const r=J.map(m=>{const p=[m.p1,m.pn,m.p2,m.btts,m.o25,m.o35],i=p.indexOf(Math.max(...p)),s=m.bd+m.be;
  return {i,p:p[i],ok:[m.bd>m.be,m.bd==m.be,m.bd<m.be,m.bd>0&&m.be>0,s>2,s>3][i]}});
 const ligne=(t,l)=>l.length?`<tr><td>${t}</td><td>${l.filter(x=>x.ok).length}/${l.length}</td><td><b>${pc(l.filter(x=>x.ok).length/l.length)}</b></td></tr>`:"";
 const T=[[.5,.6,"50–60 %"],[.6,.7,"60–70 %"],[.7,1.01,"70 % et +"]];
 let h=`<div class="c"><b>Plus gros pronostic de chaque match</b><br><small>Celui en rouge : le % le plus élevé parmi 1, Nul, 2, BTTS, +2,5 et +3,5.</small><table class="tb">${ligne("Tous",r)}`;
 for(const [a,b,t] of T)h+=ligne(t,r.filter(x=>x.p>=a&&x.p<b));
 h+="</table>";
 const par=NOMS.map((n,i)=>ligne(n,r.filter(x=>x.i==i))).join("");
 return h+`<small>Selon le type de pronostic :</small><table class="tb">${par}</table></div>`}
function bilan(){const J=D.joues;if(!J.length)return fictif()+ "<p>Aucun pronostic noté pour l'instant. Reviens après les prochains matchs.</p>";
 const fav=m=>{const p=[m.p1,m.pn,m.p2];return p.indexOf(Math.max(...p))};
 const res=m=>m.bd>m.be?0:m.bd==m.be?1:2;
 const taux=f=>J.filter(f).length/J.length;
 let h=`<div class="c"><b>${J.length} matchs notés</b><div class="g">${cas("1N2",taux(m=>fav(m)==res(m)))}${cas("BTTS",taux(m=>(m.btts>=.5)==(m.bd>0&&m.be>0)))}${cas("+2,5",taux(m=>(m.o25>=.5)==(m.bd+m.be>2)))}${cas("+3,5",taux(m=>(m.o35>=.5)==(m.bd+m.be>3)))}</div><small>Taux de bons pronostics</small></div>`;
 h+=gros(J)+fictif();
 for(const m of J.slice(-30).reverse()){const g=pg(m),f1=fav(m)==res(m);
  h+=`<div class="c"><small>${L[m.ligue]||e(m.ligue)}</small><div><b>${e(m.dom)} ${m.bd}-${m.be} ${e(m.ext)}</b></div>
  <div>${g.ok?"✅":"❌"} Plus gros : <b>${NOMS[g.i]}</b> à ${pc(g.p)}</div>
  <small>${f1?"✅":"❌"} Favori 1N2 : ${["1","Nul","2"][fav(m)]} à ${pc([m.p1,m.pn,m.p2][fav(m)])}</small></div>`}
 return h}
function voir(i){v.innerHTML=[matchs,bilan,ecarts][i]();[b0,b1,b2].forEach((b,n)=>b.className=n==i?"on":"")}
function accueil(){const k=cle(new Date());if(J_[k])sel=k;ouvert=false;voir(0);scrollTo(0,0)}
b0.onclick=()=>voir(0);b1.onclick=()=>voir(1);b2.onclick=()=>voir(2);
maj.textContent="Mis à jour le "+q(D.maj,{dateStyle:"short",timeStyle:"short"});voir(0);
</script></body></html>"""

os.makedirs("public", exist_ok=True)
with open("public/index.html", "w", encoding="utf-8") as f:
    f.write(PAGE.replace("__DONNEES__", json.dumps(donnees).replace("<", "\\u003c")))
print(f"Page : {len(donnees['venir'])} à venir, {len(donnees['joues'])} notés")
