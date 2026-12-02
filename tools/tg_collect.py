#!/usr/bin/env python3
"""Barû : collecte les derniers posts de chaînes Telegram PUBLIQUES (aperçu web t.me/s/<chaîne>).

Aucune clé, aucun compte. La liste des chaînes n'est PAS dans ce fichier (le dépôt est public) :
elle vient de la variable d'environnement BARU_CHANNELS (noms séparés par des virgules).

  BARU_CHANNELS="chaine1,chaine2" python3 tools/tg_collect.py sortie.json [--days 7]
  python3 tools/tg_collect.py sortie.json --from-file page.html --channel chaine1   # test hors ligne

sortie.json : {"posts":{"chaine/123":{"channel","id","t"(ISO UTC),"text","media","fwd","reply"}}}
Les posts déjà connus sont gardés, les nouveaux ajoutés, ceux de plus de --days jours supprimés.
"""
import json, os, re, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.posts, self.cur, self.depth_text = [], None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs); c = a.get("class", "") or ""
        if tag == "div" and "tgme_widget_message" in c.split() and a.get("data-post"):
            self.cur = {"post": a["data-post"], "t": None, "text": [], "media": False, "fwd": False, "reply": False}
            self.posts.append(self.cur); self.depth_text = 0
        if self.cur is None: return
        if tag == "time" and a.get("datetime") and self.cur["t"] is None: self.cur["t"] = a["datetime"]
        if "tgme_widget_message_photo_wrap" in c or "tgme_widget_message_video" in c or "tgme_widget_message_roundvideo" in c or "tgme_widget_message_document" in c:
            self.cur["media"] = True
        if "tgme_widget_message_forwarded_from" in c: self.cur["fwd"] = True
        if "tgme_widget_message_reply" in c: self.cur["reply"] = True
        if tag == "div" and "tgme_widget_message_text" in c.split():
            self.depth_text = 1
        elif self.depth_text and tag == "div":
            self.depth_text += 1
        if self.depth_text and tag == "br": self.cur["text"].append("\n")

    def handle_endtag(self, tag):
        if self.cur is not None and self.depth_text and tag == "div":
            self.depth_text -= 1

    def handle_data(self, d):
        if self.cur is not None and self.depth_text: self.cur["text"].append(d)


def parse(html):
    p = Page(); p.feed(html); out = {}
    for m in p.posts:
        ch, _, i = m["post"].partition("/")
        if not (m["t"] and i.isdigit()): continue
        t = datetime.fromisoformat(m["t"]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out[m["post"]] = {"channel": ch, "id": int(i), "t": t, "text": re.sub(r"\n{3,}", "\n\n", "".join(m["text"])).strip(),
                          "media": m["media"], "fwd": m["fwd"], "reply": m["reply"]}
    return out


def fetch(ch):
    req = urllib.request.Request(f"https://t.me/s/{ch}", headers={"User-Agent": "Mozilla/5.0 (compatible; BaruReader/1.0)"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")


def main():
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    path = a[0]; days = int(a[a.index("--days") + 1]) if "--days" in a else 7
    store = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"posts": {}}
    new = 0; errors = []
    if "--from-file" in a:
        jobs = [(a[a.index("--channel") + 1], open(a[a.index("--from-file") + 1], encoding="utf-8").read())]
    else:
        names = [c.strip() for c in os.environ.get("BARU_CHANNELS", "").split(",") if c.strip()]
        if not names: sys.exit("BARU_CHANNELS est vide.")
        jobs = []
        for c in names:
            try: jobs.append((c, fetch(c)))
            except Exception as e: errors.append(f"{c}: {type(e).__name__}")
            time.sleep(1.5)
    for ch, html in jobs:
        got = parse(html)
        if not got: errors.append(f"{ch}: aucun post lu"); continue
        for k, v in got.items():
            if k not in store["posts"]: new += 1
            store["posts"][k] = v
    cut = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    store["posts"] = {k: v for k, v in store["posts"].items() if v["t"] >= cut}
    store["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    json.dump(store, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    print(f"{new} nouveau(x) post(s), {len(store['posts'])} en stock.")
    for e in errors: print("Erreur :", e)
    if errors and not new and len(errors) == len(jobs): sys.exit(1)


main()
