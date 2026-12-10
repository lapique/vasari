"""Découpage d'un long texte collé (copié d'un ebook) en articles.

- Les paragraphes sont séparés par des lignes vides.
- Une légende de figure est une ligne qui commence par « Fig. 1.1 » (ou « Figure 1.1 »),
  souvent précédée d'un caractère ￼ (U+FFFC) ou � (U+FFFD) laissé par l'image dans l'ebook.
  Elle devient un article figure et est retirée du paragraphe.
- Le texte qui suit une légende commence un nouveau paragraphe.
- Un numéro de section seul sur sa ligne (« 1-8 ») suivi d'un titre sur la ligne suivante
  change la section des articles qui suivent ; le titre est gardé dans « titre_section »
  et n'est pas un paragraphe.
- Les figures citées (« Fig. 1.1 », « Figs. 1.3 and 1.4 ») sont détectées dans chaque paragraphe.
"""
from __future__ import annotations

import re

MARQUEURS = "￼�"  # caractères laissés à la place d'une image (￼ ou �)
_M = "[" + MARQUEURS + "]"
_LEGENDE = re.compile(r"^\s*(?:" + _M + r"\s*)?(Fig(?:ure)?s?\.?\s*(\d+\.\d+[a-z]?))\s*[.:—–-]?\s+(.+)$",
                      re.IGNORECASE)
# Numéro de figure seul sur sa ligne : la légende est sur la ligne suivante.
_LEGENDE_SEULE = re.compile(r"^\s*(?:" + _M + r"\s*)?Fig(?:ure)?s?\.?\s*(\d+\.\d+[a-z]?)\s*[.:—–-]?\s*$",
                            re.IGNORECASE)
_SECTION = re.compile(r"^\s*(\d+-\d+)\s*$")
_CITATION = re.compile(r"Fig(?:ure)?s?\.?\s*(\d+\.\d+[a-z]?(?:\s*(?:,|and|et|&|to|à|[-–—])\s*\d+\.\d+[a-z]?)*)",
                       re.IGNORECASE)
_NUMERO = re.compile(r"\d+\.\d+[a-z]?")
_TITRE_MAX = 250  # un titre de section est une ligne courte


def nom_figure(numero: str) -> str:
    return f"Fig. {numero}"


def figures_citees(texte: str) -> list[str]:
    vus: list[str] = []
    for m in _CITATION.finditer(texte):
        for n in _NUMERO.findall(m.group(1)):
            if nom_figure(n) not in vus:
                vus.append(nom_figure(n))
    return vus


def decouper_articles(texte: str) -> list[dict]:
    """Renvoie les éléments dans l'ordre de lecture.

    Chaque élément : {"type": "paragraphe"|"figure", "texte", "figure" (figures),
    "section" et "titre_section" (si un en-tête de section a été trouvé avant)}.
    """
    elements: list[dict] = []
    courant: list[str] = []
    section: dict = {}
    attendre_titre = False
    legende_en_attente: str | None = None  # « Fig. 1.25 » seul : la légende suit

    def fermer():
        if courant:
            p = re.sub(r"\s+", " ", " ".join(courant)).strip()
            if p:
                elements.append({"type": "paragraphe", "texte": p, **section})
            courant.clear()

    # splitlines() reconnaît aussi les sauts de ligne « exotiques » des ebooks
    # (U+2028, U+2029, \x0b, \x0c, \x85…), pas seulement \n.
    def ajouter_figure(numero: str, legende: str):
        nom = nom_figure(numero)
        if not any(e["type"] == "figure" and e["figure"] == nom for e in elements):
            elements.append({"type": "figure", "figure": nom, "texte": legende.strip(), **section})

    for ligne in texte.splitlines():
        if legende_en_attente is not None:
            propre = re.sub(_M, "", ligne).strip()
            if not propre:
                continue
            ajouter_figure(legende_en_attente, propre)
            legende_en_attente = None
            continue
        seule = _LEGENDE_SEULE.match(ligne)
        if seule:
            fermer()
            attendre_titre = False
            legende_en_attente = seule.group(1)
            continue
        m = _LEGENDE.match(ligne)
        if m:
            fermer()
            attendre_titre = False
            ajouter_figure(m.group(2), m.group(3))
            continue
        ligne = re.sub(_M, "", ligne).strip()
        s = _SECTION.match(ligne)
        if s:
            fermer()
            section = {"section": s.group(1)}
            attendre_titre = True
            continue
        if attendre_titre:
            if not ligne:
                continue
            attendre_titre = False
            if len(ligne) <= _TITRE_MAX:
                section["titre_section"] = ligne
                continue
        if not ligne:
            fermer()
        else:
            courant.append(ligne)
    fermer()
    return elements


def decouper(texte: str) -> tuple[list[str], list[dict]]:
    """Ancienne interface : (paragraphes, figures)."""
    el = decouper_articles(texte)
    return ([e["texte"] for e in el if e["type"] == "paragraphe"],
            [{"figure": e["figure"], "texte": e["texte"]} for e in el if e["type"] == "figure"])
