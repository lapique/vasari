"""Colocalisations publiées par TenK10K : eQTL de 28 types de cellules immunitaires × traits GWAS.

Données : Zenodo 17474113, fichier coloc_100kb.zip (626 Mo, licence CC-BY 4.0),
à décompresser dans ~/immuno-data/tenk10k/. Organisation annoncée : par trait, type cellulaire
et chromosome. Le code devine les colonnes (PP.H4, gène) et lit le trait et le type cellulaire
dans les colonnes du fichier si elles existent, sinon dans le chemin :
…/coloc_100kb/<catégorie, ex. DiseaseTraits>/<trait>/<type cellulaire>/chrN.csv
Les gènes sont des identifiants Ensembl (ENSG…) : ils sont traduits en symboles (IL7R…) avec la
table publique de l'HGNC, téléchargée une fois (17 Mo) et gardée en petit fichier dans le cache.

La première lecture parcourt tous les fichiers (quelques minutes, une seule fois) et garde
les colocalisations probables (PP.H4 ≥ 0,5) dans ~/immuno-data/.tenk10k/colocalisations.csv.
"""

from __future__ import annotations

import gzip
import re
import urllib.request
from pathlib import Path

import pandas as pd

SEUIL_GARDE = 0.5      # colocalisations gardées dans le cache
SEUIL_DEFAUT = 0.8     # seuil habituel d'une colocalisation « forte »
EXTENSIONS = (".tsv", ".csv", ".txt", ".tsv.gz", ".csv.gz", ".txt.gz")


URL_HGNC = "https://storage.googleapis.com/public-download-files/hgnc/tsv/tsv/hgnc_complete_set.txt"


def symboles(racine: str | Path) -> dict[str, str]:
    """Table ENSG… → symbole HGNC (vide si le téléchargement échoue)."""
    petit = fichier_cache(racine).parent / "ensg_symbole.tsv"
    if not petit.exists():
        try:
            petit.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(URL_HGNC, headers={"User-Agent": "vasari-rag/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                hgnc = pd.read_csv(r, sep="\t", usecols=["symbol", "ensembl_gene_id"], dtype=str)
            hgnc.dropna().to_csv(petit, sep="\t", index=False)
        except Exception:
            return {}
    t = pd.read_csv(petit, sep="\t", dtype=str)
    return dict(zip(t["ensembl_gene_id"], t["symbol"]))


def dossier_donnees(racine: str | Path) -> Path:
    return Path(racine).expanduser() / "tenk10k"


def fichier_cache(racine: str | Path) -> Path:
    return Path(racine).expanduser() / ".tenk10k" / "colocalisations-v2.csv"


def disponible(racine: str | Path) -> bool:
    return fichier_cache(racine).exists() or any(_fichiers(dossier_donnees(racine)))


def _fichiers(dossier: Path):
    if not dossier.is_dir():
        return
    for f in sorted(dossier.rglob("*")):
        if f.is_file() and f.name.lower().endswith(EXTENSIONS):
            yield f


def _separateur(f: Path) -> str:
    ouvrir = gzip.open if f.name.endswith(".gz") else open
    with ouvrir(f, "rt", encoding="utf-8", errors="replace") as h:
        ligne = h.readline()
    return "\t" if "\t" in ligne else ("," if "," in ligne else r"\s+")


def _colonne(colonnes: list[str], motifs: list[str]) -> str | None:
    """Première colonne dont le nom (en minuscules, sans . ni _) correspond à un motif."""
    norm = {c: re.sub(r"[._\s-]", "", c.lower()) for c in colonnes}
    for m in motifs:
        for c, n in norm.items():
            if re.fullmatch(m, n):
                return c
    return None


MOTIFS_H4 = [r"pph4(abf)?", r"h4(abf)?", r".*pph4.*", r".*h4.*"]
MOTIFS_GENE = [r"genename", r"genesymbol", r"symbol", r"gene", r"geneid", r"phenotypeid", r"ensg.*", r".*gene.*"]
MOTIFS_TRAIT = [r"trait", r"gwas", r"phenotype", r"disease", r"gwastrait", r"traitname"]
MOTIFS_CELLULE = [r"celltype", r"cell", r"celltypename", r"ct"]


def lire_un_fichier(f: Path, dossier: Path) -> pd.DataFrame:
    """Les lignes d'un fichier coloc, ramenées à : trait, cell_type, gene, pp_h4, fichier."""
    df = pd.read_csv(f, sep=_separateur(f), engine="python" if _separateur(f) == r"\s+" else "c")
    cols = list(df.columns)
    c_h4 = _colonne(cols, MOTIFS_H4)
    c_gene = _colonne(cols, MOTIFS_GENE)
    if c_h4 is None or c_gene is None:
        return pd.DataFrame()
    df = df[pd.to_numeric(df[c_h4], errors="coerce") >= SEUIL_GARDE]
    # Chemin …/<catégorie>/<trait>/<type cellulaire>/chrN.csv : on part de la fin,
    # car le zip contient une longue arborescence avant (directflow/…/coloc_100kb/).
    parties = f.relative_to(dossier).parts[:-1]
    c_trait = _colonne(cols, MOTIFS_TRAIT)
    c_cell = _colonne(cols, MOTIFS_CELLULE)
    c_snp = _colonne(cols, [r"topsnp", r"leadsnp", r"snp"])
    res = pd.DataFrame({
        "gene": df[c_gene].astype(str).str.split(".").str[0],
        "pp_h4": pd.to_numeric(df[c_h4], errors="coerce"),
        "trait": df[c_trait].astype(str) if c_trait else (parties[-2] if len(parties) >= 2 else f.stem),
        "cell_type": df[c_cell].astype(str) if c_cell else (parties[-1] if parties else "?"),
        "category": parties[-3] if len(parties) >= 3 else "",
        "top_snp": df[c_snp].astype(str) if c_snp else "",
    })
    return res


def charger(racine: str | Path, progression=None) -> pd.DataFrame:
    """Toutes les colocalisations probables (PP.H4 ≥ 0,5), depuis le cache ou en lisant les fichiers.
    `progression(i, n)` est appelé pendant la première lecture (barre de progression)."""
    cache = fichier_cache(racine)
    if cache.exists():
        return pd.read_csv(cache)
    dossier = dossier_donnees(racine)
    fichiers = list(_fichiers(dossier))
    morceaux = []
    for i, f in enumerate(fichiers):
        try:
            morceaux.append(lire_un_fichier(f, dossier))
        except Exception:
            pass  # fichier illisible : on continue
        if progression:
            progression(i + 1, len(fichiers))
    df = (pd.concat(morceaux, ignore_index=True) if morceaux
          else pd.DataFrame(columns=["gene", "pp_h4", "trait", "cell_type", "category", "top_snp"]))
    noms = symboles(racine)
    df.insert(0, "symbol", df["gene"].map(noms).fillna(df["gene"]) if noms else df["gene"])
    # Un même gène peut apparaître plusieurs fois (plusieurs chromosomes/variants) : on garde le meilleur.
    df = (df.sort_values("pp_h4", ascending=False)
            .drop_duplicates(["trait", "cell_type", "gene"])
            .reset_index(drop=True))
    cache.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(cache, index=False)
    return df


def tableau(df: pd.DataFrame, seuil: float = SEUIL_DEFAUT) -> pd.DataFrame:
    """Nombre de gènes colocalisés (PP.H4 ≥ seuil) pour chaque trait et type cellulaire."""
    forts = df[df["pp_h4"] >= seuil]
    return (forts.groupby(["trait", "cell_type"]).size().rename("n_genes").reset_index())


def classement_traits(df: pd.DataFrame, seuil: float = SEUIL_DEFAUT) -> pd.DataFrame:
    """Traits classés par nombre de gènes colocalisés (tous types cellulaires confondus),
    avec les 3 types cellulaires où ils sont le plus nombreux."""
    forts = df[df["pp_h4"] >= seuil]
    if forts.empty:
        return pd.DataFrame(columns=["trait", "n_genes", "n_cell_types", "top_cell_types"])
    par_cell = forts.groupby(["trait", "cell_type"]).size().rename("n").reset_index()
    par_cell["texte"] = par_cell["cell_type"] + " (" + par_cell["n"].astype(str) + ")"
    top = (par_cell.sort_values("n", ascending=False).groupby("trait").head(3)
           .groupby("trait", sort=False)["texte"].agg(", ".join).rename("top_cell_types"))
    res = forts.groupby("trait").agg(n_genes=("gene", "nunique"), n_cell_types=("cell_type", "nunique"))
    return res.join(top).sort_values("n_genes", ascending=False).reset_index()


# ---------- Outil pour Claude ----------

OUTIL = {
    "name": "tenk10k_coloc",
    "description": (
        "Published colocalisations (coloc, PP.H4) between TenK10K single-cell cis-eQTLs in 28 immune "
        "cell types (1,925 individuals, PBMC) and ~100 GWAS traits. Filter by trait (substring), "
        "cell_type (substring) and/or gene (symbol or Ensembl id). With no filter, returns the list of "
        "traits ranked by number of colocalised genes. Use it to say in which immune cell types a gene "
        "or a trait's GWAS signal acts through gene expression."),
    "input_schema": {
        "type": "object",
        "properties": {
            "trait": {"type": "string"},
            "cell_type": {"type": "string"},
            "gene": {"type": "string"},
            "min_pp_h4": {"type": "number", "description": "default 0.8"},
        },
    },
}

CONSIGNE = """
TenK10K : l'outil tenk10k_coloc donne les colocalisations publiées entre les eQTL de 28 types de \
cellules immunitaires (TenK10K, single-cell) et environ 100 traits GWAS. Utilise-le pour dire dans \
quel type cellulaire un gène ou le signal GWAS d'un trait agit sur l'expression. Cite ces résultats \
ainsi : [TenK10K coloc]. Une colocalisation (PP.H4 élevée) suggère un variant partagé, pas une causalité prouvée.
"""


def executer(df: pd.DataFrame, entree: dict, max_lignes: int = 40) -> str:
    seuil = float(entree.get("min_pp_h4") or SEUIL_DEFAUT)
    trait, cell, gene = (str(entree.get(k) or "").strip().lower() for k in ("trait", "cell_type", "gene"))
    if not (trait or cell or gene):
        c = classement_traits(df, seuil).head(max_lignes)
        return "Traits ranked by colocalised genes:\n" + c.to_csv(index=False)
    d = df[df["pp_h4"] >= seuil]
    if trait:
        d = d[d["trait"].str.lower().str.contains(trait, regex=False)]
    if cell:
        d = d[d["cell_type"].str.lower().str.contains(cell, regex=False)]
    if gene:
        d = d[(d["gene"].str.lower() == gene) | (d["symbol"].str.lower() == gene)]
    if d.empty:
        noms = ", ".join(sorted(df["trait"].unique())[:120])
        return f"No colocalisation found with PP.H4 >= {seuil}. Available traits: {noms}"
    if gene or (trait and cell):
        lignes = d.sort_values("pp_h4", ascending=False).head(max_lignes)
        return (f"{len(d)} colocalisations (showing {len(lignes)}):\n"
                + lignes[["trait", "cell_type", "symbol", "gene", "pp_h4", "top_snp"]].round(3).to_csv(index=False))
    # Trait seul ou type cellulaire seul : résumé par type cellulaire / trait + meilleurs gènes.
    groupe = "cell_type" if trait else "trait"
    resume = (d.sort_values("pp_h4", ascending=False).groupby(groupe)
              .agg(n_genes=("gene", "nunique"), top_genes=("symbol", lambda g: ", ".join(list(g)[:8])))
              .sort_values("n_genes", ascending=False).head(max_lignes))
    return f"{len(d)} colocalisations, by {groupe}:\n" + resume.to_csv()
