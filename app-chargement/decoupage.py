"""Découpage d'un long texte collé (copié d'un ebook) en articles.

- Les paragraphes sont séparés par des lignes vides.
- Une légende de figure est une ligne qui commence par « Fig. 1.1 » (ou « Figure 1.1 »),
  souvent précédée du caractère ￼ (U+FFFC) laissé par l'image dans l'ebook.
  Elle devient un article figure et est retirée du paragraphe.
- Le texte qui suit une légende commence un nouveau paragraphe.
- Les figures citées (« Fig. 1.1 », « Figs. 1.3 and 1.4 ») sont détectées dans chaque paragraphe.
"""
from __future__ import annotations

import re

OBJET = "￼"  # caractère ￼ laissé à la place d'une image
_LEGENDE = re.compile(r"^\s*(?:" + OBJET + r"\s*)?(Fig(?:ure)?s?\.?\s*(\d+\.\d+[a-z]?))\s*[.:—–-]?\s+(.+)$",
                      re.IGNORECASE)
_CITATION = re.compile(r"Fig(?:ure)?s?\.?\s*(\d+\.\d+[a-z]?(?:\s*(?:,|and|et|&|to|à|[-–—])\s*\d+\.\d+[a-z]?)*)",
                       re.IGNORECASE)
_NUMERO = re.compile(r"\d+\.\d+[a-z]?")


def nom_figure(numero: str) -> str:
    return f"Fig. {numero}"


def figures_citees(texte: str) -> list[str]:
    vus: list[str] = []
    for m in _CITATION.finditer(texte):
        for n in _NUMERO.findall(m.group(1)):
            if nom_figure(n) not in vus:
                vus.append(nom_figure(n))
    return vus


def decouper(texte: str) -> tuple[list[str], list[dict]]:
    """Renvoie (paragraphes, figures) ; figures = [{"figure": "Fig. 1.1", "texte": légende}]."""
    # splitlines() reconnaît aussi les sauts de ligne « exotiques » des ebooks
    # (U+2028, U+2029, \x0b, \x0c, \x85…), pas seulement \n.
    paragraphes: list[str] = []
    figures: list[dict] = []
    courant: list[str] = []

    def fermer():
        if courant:
            p = re.sub(r"\s+", " ", " ".join(courant)).strip()
            if p:
                paragraphes.append(p)
            courant.clear()

    for ligne in texte.splitlines():
        m = _LEGENDE.match(ligne)
        if m:
            fermer()
            if not any(f["figure"] == nom_figure(m.group(2)) for f in figures):
                figures.append({"figure": nom_figure(m.group(2)), "texte": m.group(3).strip()})
            continue
        ligne = ligne.replace(OBJET, "").strip()
        if not ligne:
            fermer()
        else:
            courant.append(ligne)
    fermer()
    return paragraphes, figures
