"""Découpage du chapitre en morceaux et recherche (BM25) — sans dépendance externe.

Fichiers attendus dans le dossier d'un chapitre (ex. chapitre16/) :
  rag-ch16.txt            le texte, un paragraphe par ligne
  rag-legendes-ch16.txt   une légende par ligne, commençant par « Fig. 16.X »
  fig16-1.png …           les images des figures
  table1-1.png / Tab-1-1.png       un tableau en image (légende « Table 1.1 … »)
  Panel2-1-A.png, Panel2-1-B.png…  les captures d'un Panel (encadré illustré d'Alberts), dans l'ordre
                                   des lettres ; légende facultative « Panel 2.1 titre »
  plot2-91-A.png…         un graphique sans numéro dans le livre, produit par du code (Single-cell best practices) :
                                   « Plot 2.91 » = chapitre 2, page 91 ; plusieurs images si la page en a plusieurs

Dans rag-chXX.txt, un bloc de code est entouré de deux lignes « ~~~ » (ses lignes et retraits sont gardés),
et une ligne courte qui commence par « ¶ » est un paragraphe, pas un titre.

Plusieurs livres : les chapitres du livre principal (Janeway) sont directement dans la racine
(~/immuno-data/chapitre16/…) ; chaque autre livre a son propre sous-dossier avec un fichier livre.txt
(ex. ~/immuno-data/alberts/livre.txt + alberts/molecular-ch12/…). Ses identifiants commencent par
son sigle (« MBoC 12-3#1 », « MBoC Fig. 12.3 ») pour ne pas se mélanger avec ceux de Janeway.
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
# Légende d'une figure (« Fig. 16.7 … ») ou d'un tableau en image (« Table 1.1 … » ou « Table 1–1 … »).
RE_LEGENDE = re.compile(r"^(Fig\.|Table|Panel|Plot)\s*(\d+)[.–-](\d+)[.:]?\s*(.*)$")
# Figures et tableaux cités dans le texte : « Fig. 16.7 », « Table 1–1 », « Tables 1.2 ».
RE_FIG_CITEE = re.compile(r"(Figs?\.|Tables?|Panels?|Plots?)\s*(\d+)[.–](\d+)")


def nom_figure(genre: str, chap: str, num: str) -> str:
    """« Fig. 16.7 », « Table 1.1 » ou « Panel 2.1 » (genre = « Fig. », « Figs. », « Table(s) », « Panel(s) »)."""
    if genre.startswith("Table"):
        return f"Table {chap}.{num}"
    if genre.startswith("Panel"):
        return f"Panel {chap}.{num}"
    if genre.startswith("Plot"):
        return f"Plot {chap}.{num}"
    return f"Fig. {chap}.{num}"


def images_de(dossier: Path, genre: str, chap: str, num: str) -> list[Path]:
    """Les images d'une figure, d'un tableau ou d'un Panel (majuscules/minuscules indifférentes).

    Figure : fig2-7.png. Tableau : table2-1.png, Tab-2-1.png, tab2-1.png, ou en plusieurs captures Table4-1A.png…
    Panel : Panel2-1-A.png, Panel2-1-B.png… (triées par lettre) ou panel2-1.png.
    """
    if genre.startswith("Table"):
        motif = rf"tab(?:le)?-?{chap}-{num}(?:-?([a-z]+))?"   # Table4-1A.png, Table4-1B.png…
    elif genre.startswith("Panel"):
        motif = rf"panel-?{chap}-{num}(?:-?([a-z]+))?"
    elif genre.startswith("Plot"):
        motif = rf"plot-?{chap}-{num}(?:-?([a-z]+))?"
    else:
        motif = rf"fig-?{chap}-{num}"
    trouves = []
    for f in dossier.iterdir():
        m = re.fullmatch(motif + r"\.png", f.name, re.IGNORECASE)
        if m:
            trouves.append(((m.group(1) or "") .lower() if m.groups() else "", f))
    return [f for _, f in sorted(trouves)]


@dataclass
class Morceau:
    id: str                 # ex. « 16-7#2 » ou « Fig. 16.7 »
    type: str               # « texte » ou « figure »
    chapitre: str
    section: str            # ex. « 16-7 Conjugate vaccines rely on … »
    texte: str
    figure: str | None = None        # ex. « Fig. 16.7 » pour une légende
    image: Path | None = None        # chemin de l'image pour une légende (la première)
    images: list[Path] = field(default_factory=list)   # toutes les images (plusieurs pour un Panel)
    figures_citees: list[str] = field(default_factory=list)
    livre: str = ""                  # sigle du livre (« MBoC »), "" pour le livre principal


@dataclass
class Livre:
    """Un livre autre que le livre principal, décrit par son fichier livre.txt :
        titre: Molecular Biology of the Cell, Seventh Edition, by Bruce Alberts et al.
        court: Molecular Biology of the Cell
        sigle: MBoC
        exemple: How are proteins imported into mitochondria?   (facultatif : question donnée en exemple)
    """
    titre: str
    court: str
    sigle: str
    dossier: Path
    exemple: str = ""


def lire_livre(dossier: str | Path) -> Livre:
    dossier = Path(dossier).expanduser()
    infos: dict[str, str] = {}
    fichier = dossier / "livre.txt"
    if fichier.exists():
        for ligne in fichier.read_text(encoding="utf-8").splitlines():
            cle, _, valeur = ligne.partition(":")
            if valeur.strip():
                infos[cle.strip().lower()] = valeur.strip()
    titre = infos.get("titre") or infos.get("title") or dossier.name
    sigle = re.sub(r"\s+", "", infos.get("sigle") or infos.get("abbreviation") or dossier.name)
    court = infos.get("court") or infos.get("short") or titre.split(",")[0]
    return Livre(titre=titre, court=court, sigle=sigle, dossier=dossier, exemple=infos.get("exemple", ""))


@dataclass
class Chapitre:
    cle: str            # identifiant unique : « 16 » (livre principal) ou « MBoC 12 »
    numero: int
    dossier: Path
    livre: Livre | None = None       # None = livre principal

    @property
    def sigle(self) -> str:
        return self.livre.sigle if self.livre else ""


CLOTURE_CODE = "~~~"      # ligne qui ouvre et ferme un bloc de code


def est_code(paragraphe: str) -> bool:
    return paragraphe.startswith(CLOTURE_CODE)


def code_de(paragraphe: str) -> str:
    """Le code d'un paragraphe « ~~~ … ~~~ », sans ses clôtures."""
    return paragraphe.removeprefix(CLOTURE_CODE).removesuffix(CLOTURE_CODE).strip("\n")


def _est_titre(ligne: str) -> bool:
    """Une ligne courte sans phrase complète = un titre (ex. « Summary. »)."""
    mots = ligne.split()
    return len(mots) <= 14 and ligne.count(". ") == 0


def _figures_citees(texte: str) -> list[str]:
    vues = []
    for genre, chap, num in RE_FIG_CITEE.findall(texte):
        nom = nom_figure(genre, chap, num)
        if nom not in vues:
            vues.append(nom)
    return vues


def charger_chapitre(dossier: str | Path, sigle: str = "") -> list[Morceau]:
    """Les morceaux d'un chapitre. sigle (ex. « MBoC ») préfixe les identifiants d'un autre livre."""
    p = f"{sigle} " if sigle else ""
    dossier = Path(dossier).expanduser()
    fichiers_texte = sorted(dossier.glob("rag-ch*.txt"))
    if not fichiers_texte:
        raise FileNotFoundError(f"Aucun fichier rag-chXX.txt dans {dossier}")
    fichier_texte = fichiers_texte[0]
    chapitre = re.search(r"rag-ch(\d+)", fichier_texte.name).group(1)

    morceaux: list[Morceau] = []

    # --- Texte : on parcourt ligne par ligne en suivant la section courante.
    section = f"{p}{chapitre} (introduction)"
    cle = chapitre              # numéro de la section courante (« 16-7 ») ou du chapitre
    attente_titre = False
    tampon: list[str] = []
    compteur: Counter[str] = Counter()

    def vider():
        if not tampon:
            return
        texte = "\n\n".join(tampon)
        compteur[cle] += 1
        morceaux.append(Morceau(
            id=f"{p}{cle}#{compteur[cle]}", type="texte", chapitre=chapitre,
            section=section, texte=texte, figures_citees=[p + f for f in _figures_citees(texte)],
            livre=sigle,
        ))
        tampon.clear()

    def ajouter_paragraphe(paragraphe: str) -> None:
        # On coupe si le morceau devient trop long.
        if tampon and sum(len(t.split()) for t in tampon) + len(paragraphe.split()) > MOTS_PAR_MORCEAU:
            vider()
        tampon.append(paragraphe)

    lignes = fichier_texte.read_text(encoding="utf-8").splitlines()
    code: list[str] | None = None        # lignes du bloc de code en cours
    for brute in lignes:
        ligne = brute.strip()
        if not ligne:
            continue
        if ligne == CLOTURE_CODE:
            if code is None:
                code = []
            else:
                if code:
                    ajouter_paragraphe("\n".join([CLOTURE_CODE, *code, CLOTURE_CODE]))
                code = None
            continue
        if code is not None:
            code.append(brute.rstrip())
            continue
        if ligne.startswith("¶"):
            ajouter_paragraphe(ligne[1:].strip())
            continue
        m = RE_SECTION.match(ligne)
        if m:
            vider()
            section = p + ligne
            cle = ligne
            attente_titre = True
            continue
        if attente_titre:
            section = f"{section} {ligne}"
            attente_titre = False
            continue
        if _est_titre(ligne):
            vider()
            section = f"{p}{chapitre} – {ligne.rstrip('.')}"
            cle = chapitre
            continue
        ajouter_paragraphe(ligne)
    vider()

    # --- Légendes : un morceau par figure (ou tableau, ou Panel), relié à son ou ses images.
    vus: set[tuple[str, str, str]] = set()

    def ajouter(genre: str, chap: str, num: str, texte: str) -> None:
        nom = p + nom_figure(genre, chap, num)
        images = images_de(dossier, genre, chap, num)
        morceaux.append(Morceau(
            id=nom, type="figure", chapitre=chapitre, section=nom,
            texte=f"{nom} {texte}".strip(), figure=nom,
            image=images[0] if images else None, images=images, livre=sigle,
        ))
        vus.add((nom_figure(genre, chap, num).split()[0], chap, num))

    fichier_leg = dossier / f"rag-legendes-ch{chapitre}.txt"
    if fichier_leg.exists():
        for brute in fichier_leg.read_text(encoding="utf-8").splitlines():
            m = RE_LEGENDE.match(brute.strip())
            if m:
                ajouter(*m.groups())

    # Panels et tableaux en image sans ligne de légende : on les ajoute quand même, sous leur nom seul.
    for f in sorted(dossier.glob("*.png")):
        m = re.fullmatch(r"(panel|tab(?:le)?)-?(\d+)-(\d+)(?:-?[a-z]+)?\.png", f.name, re.IGNORECASE)
        if m and m.group(2) == chapitre:      # une image d'un autre chapitre rangée ici est ignorée
            genre = "Panel" if m.group(1).lower() == "panel" else "Table"
            if (nom_figure(genre, m.group(2), m.group(3)).split()[0], m.group(2), m.group(3)) not in vus:
                ajouter(genre, m.group(2), m.group(3), "")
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


def _a_des_chapitres(d: Path) -> bool:
    return any(d.glob("rag-ch*.txt"))


def chapitres(racine: str | Path) -> list[Chapitre]:
    """Tous les chapitres : ceux du livre principal (racine/chapitreNN), puis ceux des autres livres
    (un sous-dossier par livre, reconnu à son fichier livre.txt ou à ses sous-dossiers de chapitres)."""
    racine = Path(racine).expanduser()
    if not racine.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {racine}")
    if _a_des_chapitres(racine):
        return [Chapitre(str(numero_chapitre(racine)), numero_chapitre(racine), racine)]
    liste: list[Chapitre] = []
    livres: list[Livre] = []
    for d in racine.iterdir():
        if not d.is_dir() or d.name.startswith("."):
            continue
        if _a_des_chapitres(d):
            n = numero_chapitre(d)
            liste.append(Chapitre(str(n), n, d))
        elif (d / "livre.txt").exists() or any(_a_des_chapitres(s) for s in d.iterdir() if s.is_dir()):
            livres.append(lire_livre(d))
    liste.sort(key=lambda c: c.numero)
    for livre in sorted(livres, key=lambda l: l.sigle.lower()):
        dans = [s for s in livre.dossier.iterdir() if s.is_dir() and _a_des_chapitres(s)]
        for s in sorted(dans, key=numero_chapitre):
            n = numero_chapitre(s)
            liste.append(Chapitre(f"{livre.sigle} {n}", n, s, livre))
    if not liste:
        raise FileNotFoundError(f"Aucun dossier de chapitre (avec un fichier rag-chXX.txt) dans {racine}")
    return liste


def charger_chapitres(dossiers: list) -> list[Morceau]:
    """dossiers : des chemins (livre principal) ou des couples (chemin, sigle)."""
    morceaux: list[Morceau] = []
    for d in dossiers:
        morceaux += charger_chapitre(*d) if isinstance(d, (tuple, list)) else charger_chapitre(d)
    return morceaux


# ---------------------------------------------------------------- glossaire

# « (Chapters 9, 11) » en fin d'entrée, éventuellement suivi d'un renvoi « (Figure 11–16) » (Alberts).
RE_CHAPITRES_GLOSSAIRE = re.compile(r"\((?:Chapters?|Appendix|Appendices)\s[^()]*\)(?=(?:\s*\([^()]*\))*\s*$)")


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


def charger_glossaire(dossier: str | Path, sigle: str = "") -> list[Morceau]:
    """Le glossaire : rag-glossaire.txt (celui du livre), une entrée par paragraphe (terme puis définition,
    puis éventuellement les chapitres entre parenthèses, ex. « (Chapters 9, 11, 16) »), plus tous les autres
    fichiers .txt du même dossier (vos propres définitions, ex. mes-definitions.txt), au même format.
    sigle (ex. « MBoC ») : glossaire d'un autre livre, ses identifiants deviennent « MBoC Glossary: … »."""
    d = Path(dossier).expanduser()
    fichiers = sorted(d.glob("*.txt"), key=lambda f: (f.name != "rag-glossaire.txt", f.name))
    morceaux = []
    for fichier in fichiers:
        morceaux += _entrees_glossaire(fichier.read_text(encoding="utf-8"), sigle)
    return morceaux


def _entrees_glossaire(contenu: str, sigle: str = "") -> list[Morceau]:
    morceaux = []
    for bloc in re.split(r"\n\s*\n", contenu):
        lignes = [l for l in bloc.strip().splitlines() if l.strip().lower() not in ("glossary", "glossaire")]
        texte = " ".join(lignes)
        # « terme<TAB>définition » : la coupure est donnée (glossaire d'Alberts converti).
        terme_donne = texte.split("\t", 1)[0].strip() if "\t" in texte else None
        entree = " ".join(texte.split())
        # Lignes vides, titre « Glossary », lettres de l'alphabet (« A », « B »…) : pas des entrées.
        if not entree or entree.lower() in ("glossary", "glossaire") or len(entree) <= 2:
            continue
        if terme_donne:
            terme, definition = terme_donne, entree[len(" ".join(terme_donne.split())):].strip()
        else:
            terme, definition = separer_terme(entree)
        m = RE_CHAPITRES_GLOSSAIRE.search(definition)
        chapitres = m.group(0).strip("() ") if m else ""
        morceaux.append(Morceau(
            id=f"{sigle} Glossary: {terme}".strip(), type="glossaire", chapitre=chapitres, section=terme,
            texte=entree, figures_citees=[f"{sigle} {f}".strip() for f in _figures_citees(entree)], livre=sigle,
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


def texte_complet_chapitre(dossier: str | Path, sigle: str = "") -> str:
    """Tout le chapitre en un seul texte (sections dans l'ordre, puis les légendes des figures),
    pour l'envoyer en entier à Claude (résumé de chapitre). Les blocs de code sont laissés de côté :
    ils n'apportent rien à un résumé et représentent la plus grande partie du coût d'un livre de programmation."""
    parties: list[str] = []
    section_courante = None
    legendes: list[str] = []
    for m in charger_chapitre(dossier, sigle):
        if m.type == "figure":
            legendes.append(m.texte)
            continue
        if m.section != section_courante:
            section_courante = m.section
            parties.append(f"## {m.section}")
        prose = "\n\n".join(t for t in m.texte.split("\n\n") if not est_code(t))
        if prose:
            parties.append(prose)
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


def sections_citees(texte: str, sigles: list[str] | tuple = ()) -> list[str]:
    """Les numéros de paragraphe du livre principal cités entre crochets dans une réponse, ex. [section 16-7].
    Les citations d'un autre livre (« [MBoC section 12-3] ») sont ignorées."""
    vues: list[str] = []
    autre = re.compile(r"\b(?:" + "|".join(map(re.escape, sigles)) + r")\b") if sigles else None
    for crochet in re.findall(r"\[([^\]]*)\]", texte):
        parties = [x for x in re.split(r"[;,]", crochet) if not (autre and autre.search(x))]
        for s in RE_SECTION_CITEE.findall(";".join(parties)):
            if s not in vues:
                vues.append(s)
    return vues
