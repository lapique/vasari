"""Découpage du chapitre en morceaux et recherche (BM25) — sans dépendance externe.

Fichiers attendus dans le dossier d'un chapitre (ex. chapitre16/) :
  rag-ch16.txt            le texte, un paragraphe par ligne
  rag-legendes-ch16.txt   une légende par ligne, commençant par « Fig. 16.X »
  fig16-1.png …           les images des figures
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# Nombre de mots visé par morceau de texte (on regroupe 1 à 2 paragraphes).
MOTS_PAR_MORCEAU = 300

RE_SECTION = re.compile(r"^(\d+)-(\d+)$")          # ligne « 16-7 »
RE_LEGENDE = re.compile(r"^Fig\.\s*(\d+)\.(\d+)\s*(.*)$")
RE_FIG_CITEE = re.compile(r"Figs?\.\s*(\d+)\.(\d+)")


@dataclass
class Morceau:
    id: str                 # ex. « 16-7#2 » ou « Fig. 16.7 »
    type: str               # « texte » ou « figure »
    chapitre: str
    section: str            # ex. « 16-7 Conjugate vaccines rely on … »
    texte: str
    figure: str | None = None        # ex. « Fig. 16.7 » pour une légende
    image: Path | None = None        # chemin de l'image pour une légende
    figures_citees: list[str] = field(default_factory=list)


def _est_titre(ligne: str) -> bool:
    """Une ligne courte sans phrase complète = un titre (ex. « Summary. »)."""
    mots = ligne.split()
    return len(mots) <= 14 and ligne.count(". ") == 0


def _figures_citees(texte: str) -> list[str]:
    vues = []
    for chap, num in RE_FIG_CITEE.findall(texte):
        nom = f"Fig. {chap}.{num}"
        if nom not in vues:
            vues.append(nom)
    return vues


def charger_chapitre(dossier: str | Path) -> list[Morceau]:
    dossier = Path(dossier).expanduser()
    fichiers_texte = sorted(dossier.glob("rag-ch*.txt"))
    if not fichiers_texte:
        raise FileNotFoundError(f"Aucun fichier rag-chXX.txt dans {dossier}")
    fichier_texte = fichiers_texte[0]
    chapitre = re.search(r"rag-ch(\d+)", fichier_texte.name).group(1)

    morceaux: list[Morceau] = []

    # --- Texte : on parcourt ligne par ligne en suivant la section courante.
    section = f"{chapitre} (introduction)"
    attente_titre = False
    tampon: list[str] = []
    compteur: Counter[str] = Counter()

    def vider():
        if not tampon:
            return
        texte = "\n\n".join(tampon)
        cle = section.split(" ")[0]
        compteur[cle] += 1
        morceaux.append(Morceau(
            id=f"{cle}#{compteur[cle]}", type="texte", chapitre=chapitre,
            section=section, texte=texte, figures_citees=_figures_citees(texte),
        ))
        tampon.clear()

    lignes = fichier_texte.read_text(encoding="utf-8").splitlines()
    for brute in lignes:
        ligne = brute.strip()
        if not ligne:
            continue
        m = RE_SECTION.match(ligne)
        if m:
            vider()
            section = ligne
            attente_titre = True
            continue
        if attente_titre:
            section = f"{section} {ligne}"
            attente_titre = False
            continue
        if _est_titre(ligne):
            vider()
            section = f"{chapitre} – {ligne.rstrip('.')}"
            continue
        # Paragraphe : on l'ajoute, et on coupe si le morceau devient trop long.
        if tampon and sum(len(p.split()) for p in tampon) + len(ligne.split()) > MOTS_PAR_MORCEAU:
            vider()
        tampon.append(ligne)
    vider()

    # --- Légendes : un morceau par figure, relié à son image.
    fichier_leg = dossier / f"rag-legendes-ch{chapitre}.txt"
    if fichier_leg.exists():
        for brute in fichier_leg.read_text(encoding="utf-8").splitlines():
            m = RE_LEGENDE.match(brute.strip())
            if not m:
                continue
            chap, num, texte = m.groups()
            nom = f"Fig. {chap}.{num}"
            image = dossier / f"fig{chap}-{num}.png"
            morceaux.append(Morceau(
                id=nom, type="figure", chapitre=chapitre, section=nom,
                texte=f"{nom} {texte}", figure=nom,
                image=image if image.exists() else None,
            ))
    return morceaux


def dossiers_chapitres(racine: str | Path) -> list[Path]:
    """Les dossiers de chapitre trouvés dans racine (ex. ~/immuno-data/chapitre15, chapitre16…).

    Si racine est elle-même un dossier de chapitre (elle contient rag-chXX.txt), on la renvoie seule.
    """
    racine = Path(racine).expanduser()
    if not racine.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {racine}")
    if any(racine.glob("rag-ch*.txt")):
        return [racine]
    trouves = [d for d in racine.iterdir() if d.is_dir() and any(d.glob("rag-ch*.txt"))]
    if not trouves:
        raise FileNotFoundError(f"Aucun dossier de chapitre (avec un fichier rag-chXX.txt) dans {racine}")
    return sorted(trouves, key=numero_chapitre)


def numero_chapitre(dossier: str | Path) -> int:
    """Le numéro du chapitre, lu dans le nom du fichier rag-chXX.txt."""
    fichier = next(Path(dossier).expanduser().glob("rag-ch*.txt"))
    return int(re.search(r"rag-ch(\d+)", fichier.name).group(1))


def charger_chapitres(dossiers: list[str | Path]) -> list[Morceau]:
    morceaux: list[Morceau] = []
    for d in dossiers:
        morceaux += charger_chapitre(d)
    return morceaux


# ---------------------------------------------------------------- glossaire

RE_CHAPITRES_GLOSSAIRE = re.compile(r"\((?:Chapters?|Appendix|Appendices)\s[^()]*\)\s*$")


def separer_terme(entree: str) -> tuple[str, str]:
    """Sépare « terme définition » : la définition commence au premier mot en majuscule
    suivi de minuscules (« Suffix », « Phenomenon », « A », « An »…), hors parenthèses.
    Les sigles (IgM, MHC, TRA…) ne comptent pas. Sans coupure trouvée, renvoie (entrée, "")."""
    profondeur = 0
    for i, c in enumerate(entree):
        if c == "(":
            profondeur += 1
        elif c == ")":
            profondeur = max(0, profondeur - 1)
        elif profondeur == 0 and i > 0 and c.isupper() and entree[i - 1] in " )":
            mot = re.match(r"[^\W\d_]+", entree[i:])
            mot = mot.group(0) if mot else c
            if mot in ("A", "An") and entree[i + len(mot):i + len(mot) + 1] == " " \
                    or (len(mot) >= 2 and mot[1:].islower()):
                return entree[:i].strip(), entree[i:].strip()
    # Cas « αβ T cells T cells whose… » : la définition reprend la fin du terme.
    mots_ = entree.split()
    for fin in range(2, min(len(mots_), 10)):
        for n in (3, 2, 1):
            if fin - n >= 0 and mots_[fin - n:fin] == mots_[fin:fin + n]:
                return " ".join(mots_[:fin]), " ".join(mots_[fin:])
    return entree.strip(), ""


def charger_glossaire(dossier: str | Path) -> list[Morceau]:
    """Le glossaire : rag-glossaire.txt (celui du livre), une entrée par paragraphe (terme puis définition,
    puis les chapitres entre parenthèses, ex. « (Chapters 9, 11, 16) »), plus tous les autres fichiers
    .txt du même dossier (vos propres définitions, ex. mes-definitions.txt), au même format."""
    d = Path(dossier).expanduser()
    fichiers = sorted(d.glob("*.txt"), key=lambda f: (f.name != "rag-glossaire.txt", f.name))
    morceaux = []
    for fichier in fichiers:
        morceaux += _entrees_glossaire(fichier.read_text(encoding="utf-8"))
    return morceaux


def _entrees_glossaire(contenu: str) -> list[Morceau]:
    morceaux = []
    for bloc in re.split(r"\n\s*\n", contenu):
        lignes = [l for l in bloc.strip().splitlines() if l.strip().lower() not in ("glossary", "glossaire")]
        entree = " ".join(" ".join(lignes).split())
        if not entree or entree.lower() in ("glossary", "glossaire"):
            continue
        terme, definition = separer_terme(entree)
        m = RE_CHAPITRES_GLOSSAIRE.search(definition)
        chapitres = m.group(0).strip("() ") if m else ""
        morceaux.append(Morceau(
            id=f"Glossary: {terme}", type="glossaire", chapitre=chapitres, section=terme,
            texte=entree, figures_citees=_figures_citees(entree),
        ))
    return morceaux


def dossier_glossaire(racine: str | Path) -> Path | None:
    d = Path(racine).expanduser() / "glossaire"
    return d if d.is_dir() and any(d.glob("*.txt")) else None


# ---------------------------------------------------------------- recherche

MOTS_VIDES = set("""a an and are as at be been but by can could do does for from has have
how in into is it its may more most of on or other such than that the their them these they
this those to was we were what when which while who will with within without also both each
not only can some many much very there then thus here our one two""".split())


def _racine(mot: str) -> str:
    """Racinisation très simple (anglais) : enlève quelques terminaisons."""
    for fin in ("ations", "ation", "ings", "ing", "ies", "es", "s"):
        if len(mot) > len(fin) + 3 and mot.endswith(fin):
            return mot[: -len(fin)] + ("y" if fin == "ies" else "")
    return mot


def mots(texte: str) -> list[str]:
    return [_racine(m) for m in re.findall(r"[a-z0-9]+", texte.lower()) if m not in MOTS_VIDES]


class Index:
    """Index BM25 : retrouve les morceaux qui partagent le plus de mots rares avec la question."""

    def __init__(self, morceaux: list[Morceau], k1: float = 1.5, b: float = 0.75):
        self.morceaux = morceaux
        self.k1, self.b = k1, b
        self.docs = [Counter(mots(m.section + " " + m.texte)) for m in morceaux]
        self.longueurs = [sum(d.values()) for d in self.docs]
        self.longueur_moy = sum(self.longueurs) / max(len(self.docs), 1)
        n = len(self.docs)
        df = Counter(t for d in self.docs for t in d)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def chercher(self, requete: str, k: int = 8) -> list[tuple[Morceau, float]]:
        termes = mots(requete)
        scores = []
        for i, d in enumerate(self.docs):
            s = 0.0
            for t in termes:
                f = d.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * self.longueurs[i] / self.longueur_moy))
            if s > 0:
                scores.append((s, i))
        scores.sort(reverse=True)
        return [(self.morceaux[i], s) for s, i in scores[:k]]


def texte_complet_chapitre(dossier: str | Path) -> str:
    """Tout le chapitre en un seul texte (sections dans l'ordre, puis les légendes des figures),
    pour l'envoyer en entier à Claude (résumé de chapitre)."""
    parties: list[str] = []
    section_courante = None
    legendes: list[str] = []
    for m in charger_chapitre(dossier):
        if m.type == "figure":
            legendes.append(m.texte)
            continue
        if m.section != section_courante:
            section_courante = m.section
            parties.append(f"## {m.section}")
        parties.append(m.texte)
    if legendes:
        parties.append("## Figure legends")
        parties.extend(legendes)
    return "\n\n".join(parties)


# ---------------------------------------------------------------- références

RE_TETE_SECTION = re.compile(r"^(\d+)-(\d+)\s*$")


@dataclass
class Rubrique:
    """Les références d'un paragraphe du livre (ex. « 16-33 ») ou d'une rubrique générale."""
    cle: str                 # « 16-33 », ou « général » pour les références générales
    titre: str
    references: list[str] = field(default_factory=list)


def _lire_references(contenu: str, rubriques: dict[str, Rubrique]) -> None:
    """Format : paragraphes séparés par une ligne vide. Une ligne « 16-33 » suivie du titre
    ouvre la rubrique du paragraphe 16-33 ; une ligne courte seule (ex. « Biological background »)
    est un intertitre des références générales ; tout le reste est une référence."""
    courante = rubriques.setdefault("général", Rubrique("général", "General references"))
    for bloc in re.split(r"\n\s*\n", contenu):
        lignes = [l.strip() for l in bloc.strip().splitlines() if l.strip()]
        if not lignes:
            continue
        if RE_TETE_SECTION.match(lignes[0]):
            cle = lignes[0].strip()
            titre = " ".join(lignes[1:])
            courante = rubriques.setdefault(cle, Rubrique(cle, titre))
            courante.titre = courante.titre or titre
            continue
        texte = " ".join(lignes)
        if courante.cle == "général" and len(texte) < 120 and not re.search(r"\b(1[89]|20)\d\d\b", texte):
            courante.references.append(f"### {texte}")      # intertitre
            continue
        courante.references.append(texte)


def charger_references(racine: str | Path) -> dict[str, Rubrique]:
    """Les références du livre, classées par paragraphe (« 16-33 » → Rubrique).
    Lit ~/immuno-data/references/*.txt et chapitreNN/rag-references*.txt s'ils existent."""
    racine = Path(racine).expanduser()
    fichiers = sorted((racine / "references").glob("*.txt")) if (racine / "references").is_dir() else []
    fichiers += sorted(racine.glob("chapitre*/rag-references*.txt"))
    fichiers += sorted(racine.glob("rag-references*.txt"))
    rubriques: dict[str, Rubrique] = {}
    for f in fichiers:
        _lire_references(f.read_text(encoding="utf-8"), rubriques)
    if "général" in rubriques and not rubriques["général"].references:
        del rubriques["général"]
    return rubriques


RE_SECTION_CITEE = re.compile(r"(?<![\d.])(\d{1,2}-\d{1,2})(?![\d])")


def sections_citees(texte: str) -> list[str]:
    """Les numéros de paragraphe cités entre crochets dans une réponse, ex. [section 16-7]."""
    vues: list[str] = []
    for crochet in re.findall(r"\[([^\]]*)\]", texte):
        for s in RE_SECTION_CITEE.findall(crochet):
            if s not in vues:
                vues.append(s)
    return vues
