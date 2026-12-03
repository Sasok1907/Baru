#!/usr/bin/env python3
"""Barû : ajoute des entrées au fil (FEED) de index.html, calcule les notes, vérifie le résultat.

Usage :
  python3 tools/baru_add.py nouvelles.json              # simulation : affiche les notes, n'écrit rien
  python3 tools/baru_add.py nouvelles.json --write      # écrit dans index.html
  Options : --range "texte de dates"  --private-names chemin/vers/fichier_prive.txt
  Mode rafale : "live":true dans une entrée la marque « en cours » ;
    --maj             remplace la fiche « en cours » du même ev (elle remonte en tête) au lieu de la traiter en doublon
    --clore "ev1|ev2" retire la marque « en cours » des fiches dont l'ev est cité

nouvelles.json : liste d'entrées, la plus récente en premier. Une entrée :
  {"t":"29 nov. 20:54","terrain":"militaire","ev":"Estonie · Narva","claim":"...","by":[["R",3.5]],
   "relayOnly":true,"first":{"s":80,"at":"3 déc. 12:41"},"denied":{"at":"…","by":"…"},"type":"photo|officielle|fait|analyse","region":"ukraine|golfe|levant|afrique|asie|europe|monde (facultatif, sinon deviné)","actors":["..."],"against":[["A",4]],"why":"..."}
Types de sources : A=Agence, J=Journaliste à sources, C=Analyste, R=Relais. Jamais de noms de comptes.
Le fichier --private-names (hors dépôt) contient un nom de source par ligne : si l'un d'eux
apparaît dans index.html, le script refuse d'écrire.
"""
import json, re, subprocess, sys, tempfile, os

TYPES = {"A", "J", "C", "R"}

# Lieux : on cherche d'abord dans le champ « ev », dans cet ordre de priorité (le plus précis d'abord).
REGIONS = [
    ("afrique", ["libye", "sahel", "mali", "niger", "burkina", "soudan", "algérie", "maroc", "tunisie", "égypte", "éthiopie", "somalie", "tchad"]),
    ("monde", ["chine"]),
    ("asie", ["afghanistan", "kunar"]),
    ("levant", ["gaza", "israël", "liban", "syrie", "beyrouth", "palestin", "cisjordanie", "jabaliya", "khan younès", "irak"]),
    ("golfe", ["iran", "ormuz", "golfe", "koweït", "bahreïn", "émirats", "riyad", "arabie", "yémen", "qatar", "sirik", "qeshm", "bab el", "taëz", "turquie", "oman"]),
    ("europe", ["estonie", "pologne", "france", "paris", "baltique", "roumanie", "mer noire", "narva", "allemagne", "otan", "lituanie", "lettonie", "finlande"]),
    ("ukraine", ["ukraine", "kyiv", "kiev", "odessa", "russie", "belgorod", "samara", "lipetsk", "taganrog", "volgograd", "rostov", "crimée", "donbass"]),
]


def guess_region(ev, claim=""):
    """Propose un lieu (à relire) d'après l'événement, puis d'après le texte."""
    for text in (ev.lower(), claim.lower()):
        for rid, words in REGIONS:
            if any(w in text for w in words):
                return rid
    return "monde"

FLAGS = ["multi", "relayOnly", "contested", "partyOnly", "live"]
HTML = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "index.html")


def score(e):
    """Même formule que le site : meilleur score x20, +10 multi, -15 relais seuls, -15 contestée, 40 si une seule partie."""
    s = 40 if e.get("partyOnly") else max(b[1] for b in e["by"]) * 20
    if e.get("multi"): s += 10
    if e.get("relayOnly"): s -= 15
    if e.get("contested"): s -= 15
    return round(max(5, min(95, s)))


def status(s):
    return "Confirmé" if s >= 85 else "Probable" if s >= 60 else "À confirmer" if s >= 40 else "Peu fiable"


def js_str(x):
    return json.dumps(x, ensure_ascii=False)


def to_js(e):
    parts = [f't:{js_str(e["t"])}', f'terrain:{js_str(e["terrain"])}', f'ev:{js_str(e["ev"])}', f'claim:{js_str(e["claim"])}',
             "by:[" + ",".join(f"[{b[0]},{b[1]}]" for b in e["by"]) + "]"]
    parts += [f"{f}:true" for f in FLAGS if e.get(f)]
    if e.get("first"):
        parts.append("first:{s:%d,at:%s}" % (e["first"]["s"], js_str(e["first"]["at"])))
    if e.get("denied"):
        parts.append("denied:{at:%s,by:%s}" % (js_str(e["denied"]["at"]), js_str(e["denied"].get("by", ""))))
    if e.get("type"):
        parts.append("k:" + js_str(e["type"]))
    parts.append("r:" + js_str(e.get("region") or guess_region(e["ev"], e["claim"])))
    parts.append("actors:" + js_str(e.get("actors", [])))
    if e.get("against"):
        parts.append("against:[" + ",".join(f"[{b[0]},{b[1]}]" for b in e["against"]) + "]")
    return " {" + ",".join(parts) + ",\n  why:" + js_str(e["why"]) + "},\n"


def entree_rx(ev):
    """Repère une entrée « en cours » (live:true) du FEED par son champ ev, sur deux lignes : l'entrée et son why."""
    return re.compile(r'\n? *\{t:"[^"\n]*",terrain:"[^"\n]*",ev:' + re.escape(js_str(ev)) + r',[^\n]*live:true[^\n]*\n *why:"(?:[^"\\]|\\.)*"\},\n')


def check(e):
    for k in ("t", "terrain", "ev", "claim", "why", "by"):
        if k not in e: sys.exit(f"Entrée incomplète, champ manquant : {k}")
    if e["terrain"] not in ("militaire", "diplomatique"): sys.exit("terrain doit être militaire ou diplomatique")
    for b in e["by"] + e.get("against", []):
        if b[0] not in TYPES: sys.exit(f"Type de source inconnu : {b[0]}")
        if not 0 < b[1] <= 5: sys.exit("Score de source hors de 0-5")
    if not e["by"] and not e.get("partyOnly"): sys.exit("by vide : mets partyOnly pour une info venant d'une seule partie")


def main():
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    write = "--write" in a
    opt = lambda n: a[a.index(n) + 1] if n in a else None
    entries = json.load(open(a[0], encoding="utf-8"))
    html = open(HTML, encoding="utf-8").read()
    new = []
    if opt("--clore"):
        for ev in opt("--clore").split("|"):
            rx = re.compile(r'(\{t:"[^"\n]*",terrain:"[^"\n]*",ev:' + re.escape(js_str(ev)) + r',[^\n]*?),live:true')
            html, n = rx.subn(r"\1", html)
            print(f"clôture « {ev} » : {n} fiche(s)")
        if not entries:
            out = html
            if write:
                open(HTML, "w", encoding="utf-8").write(out); print("Clôture écrite.")
            return
    for e in entries:
        check(e)
        if "--maj" in a and e.get("live"):
            html, n = entree_rx(e["ev"]).subn("\n", html, count=1)
            if n: print(f'(mise à jour de la fiche en cours) {e["ev"]}')
        dup = (e["claim"] in html) or (f'{js_str(e["t"])}' in html and e["ev"] in html and e["claim"][:40] in html)
        s = score(e)
        print(f'{"(déjà publiée) " if dup else ""}{s:>3}/100 {status(s):<12} {e["t"]} · {e["ev"]}')
        if not dup: new.append(e)
    if not new:
        print("Rien de nouveau à ajouter."); return
    out = html.replace("const FEED=[\n", "const FEED=[\n" + "".join(to_js(e) for e in new), 1)
    if opt("--range"):
        out = re.sub(r"(<div class=\"brand\"><h1>Barû</h1><small>).*?(</small>)", lambda m: m.group(1) + opt("--range") + m.group(2), out, 1)
    js = re.findall(r"<script>(.*?)</script>", out, re.S)[-1]
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f: f.write(js)
    if subprocess.run(["node", "--check", f.name]).returncode: sys.exit("JavaScript invalide : rien écrit.")
    if opt("--private-names"):
        for n in [l.strip() for l in open(opt("--private-names"), encoding="utf-8") if l.strip()]:
            if n.lower() in out.lower(): sys.exit("Un nom de source apparaît dans le site : rien écrit.")
    if write:
        open(HTML, "w", encoding="utf-8").write(out); print(f"{len(new)} entrée(s) écrite(s) dans index.html.")
    else:
        print(f"Simulation OK : {len(new)} entrée(s) seraient ajoutées. Relance avec --write.")


main()
