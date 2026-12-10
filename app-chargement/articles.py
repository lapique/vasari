"""Modèle, validation et stockage des articles (paragraphes et figures).

Stockage : un fichier JSONL (un article par ligne) + un dossier d'images.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path

TYPES = ("paragraphe", "figure")
CHAMPS = ["id", "type", "chapitre", "section", "page", "figure", "texte",
          "figures_citees", "image"]


def _slug(s: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", "-", str(s)).strip("-").lower()


def normaliser(brut: dict) -> dict:
    """Nettoie un article venu d'un JSON, d'un CSV ou du formulaire."""
    a = {k: brut.get(k) for k in CHAMPS}
    for k, v in list(a.items()):
        if isinstance(v, str):
            v = v.strip()
            a[k] = v or None
    a["type"] = (a["type"] or "").lower()
    if a["type"] in ("paragraph", "texte", "p"):
        a["type"] = "paragraphe"
    if a["type"] in ("fig", "legende", "légende"):
        a["type"] = "figure"
    fc = a.get("figures_citees")
    if isinstance(fc, str):
        fc = [x.strip() for x in fc.split(";") if x.strip()]
    a["figures_citees"] = fc or []
    if a.get("page") is not None:
        try:
            a["page"] = int(a["page"])
        except (TypeError, ValueError):
            pass
    if a.get("chapitre") is not None:
        a["chapitre"] = str(a["chapitre"])
    return a


def valider(a: dict) -> list[str]:
    """Renvoie la liste des erreurs (vide si l'article est valide)."""
    err = []
    if a.get("type") not in TYPES:
        err.append(f"type invalide : {a.get('type')!r} (attendu : paragraphe ou figure)")
    if not a.get("chapitre"):
        err.append("chapitre manquant")
    if not a.get("texte"):
        err.append("texte manquant (texte du paragraphe ou légende de la figure)")
    if a.get("type") == "figure" and not a.get("figure"):
        err.append("nom de figure manquant (ex. « Figure 1.3 »)")
    if a.get("page") is not None and not isinstance(a["page"], int):
        err.append(f"page non numérique : {a['page']!r}")
    return err


def lire_fichier(nom: str, contenu: bytes) -> list[dict]:
    """Lit un fichier .json (liste), .jsonl ou .csv et renvoie des articles normalisés."""
    texte = contenu.decode("utf-8-sig")
    nom = nom.lower()
    if nom.endswith(".jsonl"):
        bruts = [json.loads(l) for l in texte.splitlines() if l.strip()]
    elif nom.endswith(".json"):
        data = json.loads(texte)
        bruts = data["articles"] if isinstance(data, dict) else data
    elif nom.endswith(".csv"):
        dialecte = csv.Sniffer().sniff(texte[:4096], delimiters=",;\t")
        bruts = list(csv.DictReader(io.StringIO(texte), dialect=dialecte))
    else:
        raise ValueError("Format non reconnu : utiliser .json, .jsonl ou .csv")
    return [normaliser(b) for b in bruts]


class Depot:
    """Dépôt local : data/articles.jsonl + data/images/."""

    def __init__(self, dossier: str | Path = "data"):
        self.dossier = Path(dossier)
        self.fichier = self.dossier / "articles.jsonl"
        self.images = self.dossier / "images"
        self.images.mkdir(parents=True, exist_ok=True)

    def tous(self) -> list[dict]:
        if not self.fichier.exists():
            return []
        with self.fichier.open(encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]

    def _ecrire(self, articles: list[dict]) -> None:
        tmp = self.fichier.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for a in articles:
                f.write(json.dumps(a, ensure_ascii=False) + "\n")
        tmp.replace(self.fichier)

    @staticmethod
    def nouvel_id(a: dict) -> str:
        """Id déterministe : réimporter le même fichier remplace au lieu de dupliquer."""
        base = f"ch{_slug(a.get('chapitre') or 'x')}-"
        if a["type"] == "figure" and a.get("figure"):
            return base + "fig-" + _slug(re.sub(r"(?i)^fig(ure)?\.?\s*", "", a["figure"]))
        empreinte = hashlib.sha1((a.get("texte") or "").encode("utf-8")).hexdigest()[:10]
        return base + "p-" + empreinte

    def ajouter(self, nouveaux: list[dict], remplacer: bool = True) -> dict:
        """Ajoute des articles valides. Même id : remplacé (ou ignoré si remplacer=False)."""
        articles = self.tous()
        index = {a["id"]: i for i, a in enumerate(articles)}
        stats = {"ajoutes": 0, "remplaces": 0, "ignores": 0}
        for a in nouveaux:
            if not a.get("id"):
                a["id"] = self.nouvel_id(a)
            if a["id"] in index:
                if remplacer:
                    articles[index[a["id"]]] = a
                    stats["remplaces"] += 1
                else:
                    stats["ignores"] += 1
                continue
            index[a["id"]] = len(articles)
            articles.append(a)
            stats["ajoutes"] += 1
        self._ecrire(articles)
        return stats

    def supprimer(self, ids: list[str]) -> int:
        articles = self.tous()
        restants = [a for a in articles if a["id"] not in set(ids)]
        self._ecrire(restants)
        return len(articles) - len(restants)

    def enregistrer_image(self, nom: str, contenu: bytes) -> str:
        chemin = self.images / Path(nom).name
        chemin.write_bytes(contenu)
        return f"images/{chemin.name}"
