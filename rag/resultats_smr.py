"""Lecture des résultats de rag/smr.py (~/immuno-data/.smr/<nom>/) pour l'appli et pour Claude."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

SEUIL_PP_H4 = 0.8

# Réplication dans la cohorte de l'utilisateur : sortie du notebook 06c_smr_dans_mes_cellules.ipynb
# (expression pseudobulk des gènes SMR dans ses propres cellules ~ biomarqueur à 26 ans).
COHORTE_DEFAUT = os.environ.get(
    "RAG_COHORTE", "/mnt/disque2to/Allen/notebooks/cours_sc/results/smr_cohorte.csv")
AJUSTEMENT_COHORTE = "sexe + lot"
# Types TenK10K (Azimuth) → types de l'annotation single-cell de la cohorte (celltype_fine).
TYPES_COHORTE = {
    "B_memory": "B mémoires", "B_intermediate": "B mémoires", "B_naive": "B naïves",
    "CD4_TCM": "CD4 Active", "CD4_TEM": "CD4 Active", "CD4_CTL": "CD4 Active", "Treg": "CD4 Active",
    "CD4_Proliferating": "CD4 Active", "CD8_TEM": "CD8 Active", "CD8_TCM": "CD8 Active",
    "CD8_Proliferating": "CD8 Active", "CD4_Naive": "Naive T cells", "CD8_Naive": "Naive T cells",
    "NK": "NK cells", "NK_CD56bright": "NK cells", "NK_Proliferating": "NK cells", "MAIT": "MAIT cells",
    "CD14_Mono": "Classical Monocytes", "CD16_Mono": "Non-classical Monocytes", "Plasmablast": "Plasmocytes",
}


def dossier(racine: str | Path) -> Path:
    return Path(racine).expanduser() / ".smr"


def analyses(racine: str | Path) -> list[str]:
    """Noms des analyses terminées (celles qui ont un resultats.csv)."""
    d = dossier(racine)
    return sorted(p.parent.name for p in d.glob("*/resultats.csv")) if d.is_dir() else []


def charger(racine: str | Path, nom: str) -> pd.DataFrame:
    df = pd.read_csv(dossier(racine) / nom / "resultats.csv")
    testes = df["p_smr"].notna().sum()
    df["seuil_smr"] = 0.05 / max(testes, 1)
    df["smr_sig"] = df["p_smr"] < df["seuil_smr"]
    df["coloc"] = df["pp_h4"] >= SEUIL_PP_H4
    return df


def meilleurs(df: pd.DataFrame, pp_h4: float = SEUIL_PP_H4) -> pd.DataFrame:
    """Gène × type cellulaire avec SMR significatif (Bonferroni) et PP.H4 ≥ seuil, du plus fort au plus faible."""
    return df[df["smr_sig"] & (df["pp_h4"] >= pp_h4)].sort_values("p_smr")


def par_gene(df: pd.DataFrame, pp_h4: float = SEUIL_PP_H4) -> pd.DataFrame:
    """Un gène par ligne : types cellulaires où il ressort, meilleur p SMR, sens de l'effet."""
    m = meilleurs(df, pp_h4)
    if m.empty:
        return pd.DataFrame(columns=["symbol", "n_cell_types", "cell_types", "best_p_smr", "direction", "top_snp"])
    g = m.groupby("symbol", sort=False)
    res = pd.DataFrame({
        "n_cell_types": g["cell_type"].nunique(),
        "cell_types": g["cell_type"].agg(lambda s: ", ".join(dict.fromkeys(s))),
        "best_p_smr": g["p_smr"].min(),
        "direction": g["b_smr"].agg(lambda b: "↑ risk if ↑ expression" if (b > 0).mean() > 0.5
                                    else "↑ risk if ↓ expression"),
        "top_snp": g["top_snp"].first(),
    })
    return res.sort_values("best_p_smr").reset_index()


# ---------- Réplication dans la cohorte (notebook 06c) ----------

def cohorte(chemin: str | Path = COHORTE_DEFAUT) -> pd.DataFrame | None:
    """Résultats du notebook 06c (une ligne par biomarqueur × gène × type local), ou None s'ils sont absents."""
    f = Path(chemin).expanduser()
    if not f.is_file():
        return None
    df = pd.read_csv(f)
    if "ajustement" in df:
        df = df[df["ajustement"] == AJUSTEMENT_COHORTE]
    return df


def verdict(coef: float, p: float, b_smr: float) -> str:
    """✓ même sens que le SMR (p < 0,05), ✗ sens opposé (p < 0,05), ~ pas net, vide = non testé."""
    if pd.isna(coef) or pd.isna(p):
        return ""
    if p >= 0.05:
        return "~"
    return "✓" if (coef > 0) == (b_smr > 0) else "✗"


def avec_cohorte(lignes: pd.DataFrame, nom: str, coh: pd.DataFrame | None) -> pd.DataFrame:
    """Ajoute à des lignes gène × type TenK10K les colonnes de la cohorte : cohort, cohort_coef, cohort_p."""
    out = lignes.copy()
    if coh is None or coh.empty:
        return out
    c = coh[coh["marqueur"] == nom][["symbol", "type", "coef_cohorte", "p"]]
    c = c.rename(columns={"type": "type_cohorte", "coef_cohorte": "cohort_coef", "p": "cohort_p"})
    out["type_cohorte"] = out["cell_type"].map(TYPES_COHORTE)
    out = out.merge(c, on=["symbol", "type_cohorte"], how="left").drop(columns="type_cohorte")
    out["cohort"] = [verdict(a, b, s) for a, b, s in zip(out["cohort_coef"], out["cohort_p"], out["b_smr"])]
    return out


def resume_cohorte(nom: str, coh: pd.DataFrame | None) -> dict | None:
    """Pour une analyse : paires testées, paires nettes (p < 0,05), part dans le même sens que le SMR."""
    if coh is None:
        return None
    c = coh[coh["marqueur"] == nom]
    if c.empty:
        return None
    nets = c[c["p"] < 0.05]
    meme = (nets["coef_cohorte"] > 0) == (nets["b_smr"] > 0)
    return {"testees": len(c), "nettes": len(nets), "meme_sens": int(meme.sum()),
            "part": float(meme.mean()) if len(nets) else float("nan")}


# ---------- Description de chaque analyse (bulle d'aide « ? ») ----------

# Études connues, par accession GWAS Catalog. Les nouvelles analyses ont aussi un description.json
# écrit par smr.py (fichier GWAS, accession, type, description facultative).
ETUDES = {
    "GCST004132": {
        "Français": "**maladie de Crohn**, une maladie inflammatoire chronique de l'intestin "
                    "(de Lange 2017, plusieurs dizaines de milliers de malades et témoins européens, GCST004132)",
        "English": "**Crohn's disease**, a chronic inflammatory bowel disease "
                   "(de Lange 2017, tens of thousands of European cases and controls, GCST004132)",
    },
    "GCST90002388": {
        "Français": "**nombre de lymphocytes dans le sang**, mesuré chez 408 000 Britanniques de l'UK Biobank "
                    "(Vuckovic 2020, GCST90002388)",
        "English": "**blood lymphocyte count**, measured in 408,000 British UK Biobank participants "
                   "(Vuckovic 2020, GCST90002388)",
    },
}
NOMS_CONNUS = {"crohn": "GCST004132", "lymphocytes": "GCST90002388"}
INTRO = {
    "Français": "croise les eQTL de 28 types de cellules immunitaires (TenK10K) avec un GWAS : ",
    "English": "crosses eQTLs of 28 immune cell types (TenK10K) with a GWAS: ",
}


def description(racine: str | Path, nom: str, langue: str = "English") -> str:
    """Une phrase qui dit ce que croise l'analyse `nom`, dans la langue de l'interface."""
    import json
    import re
    langue = langue if langue in INTRO else "English"
    infos = {}
    f = dossier(racine) / nom / "description.json"
    if f.exists():
        try:
            infos = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            infos = {}
    if infos.get("description"):
        return f"**{nom}** : {infos['description']}"
    acc = infos.get("accession") or NOMS_CONNUS.get(nom)
    if acc in ETUDES:
        return f"**{nom}** {INTRO[langue]}{ETUDES[acc][langue]}."
    gwas = infos.get("gwas", "")
    acc = acc or (re.search(r"GCST\d+", gwas).group(0) if re.search(r"GCST\d+", gwas) else "")
    return f"**{nom}** {INTRO[langue]}{acc or Path(gwas).name or '?'}."


# ---------- Outil pour Claude ----------

def outil(noms: list[str]) -> dict:
    return {
        "name": "smr_results",
        "description": (
            "Results of the user's own SMR + colocalisation analyses (TenK10K single-cell eQTLs in 28 immune "
            "cell types × a GWAS). Available analyses: " + ", ".join(noms) + ". Give 'analysis'; optionally "
            "'gene' (symbol) or 'cell_type'. Without gene/cell_type, returns the top genes. "
            "b_smr < 0 means lower expression of the gene goes with higher trait value / disease risk."),
        "input_schema": {
            "type": "object",
            "properties": {
                "analysis": {"type": "string", "enum": noms},
                "gene": {"type": "string"},
                "cell_type": {"type": "string"},
            },
            "required": ["analysis"],
        },
    }


CONSIGNE = """
Analyses SMR de l'utilisateur : l'outil smr_results donne les résultats de ses propres analyses \
SMR + colocalisation (eQTL TenK10K de 28 types de cellules immunitaires × un GWAS). Cite-les ainsi : \
[SMR: <analyse>]. Rappelle si utile que sans test HEIDI un SMR significatif peut venir de deux \
variants voisins, et que plusieurs gènes voisins peuvent partager le même variant.
"""


def executer(racine: str | Path, entree: dict, max_lignes: int = 30) -> str:
    nom = str(entree.get("analysis") or "")
    if nom not in analyses(racine):
        return f"Unknown analysis '{nom}'. Available: {', '.join(analyses(racine))}"
    df = charger(racine, nom)
    gene = str(entree.get("gene") or "").strip().lower()
    cell = str(entree.get("cell_type") or "").strip().lower()
    cols = ["cell_type", "symbol", "top_snp", "b_smr", "p_smr", "pp_h4", "p_eqtl", "p_gwas"]
    if gene or cell:
        d = df
        if gene:
            d = d[(d["symbol"].str.lower() == gene) | (d["gene"].str.lower() == gene)]
        if cell:
            d = d[d["cell_type"].str.lower().str.contains(cell, regex=False)]
        d = d.sort_values("p_smr").head(max_lignes)
        if d.empty:
            return "No result for this gene / cell type in this analysis."
        coh = cohorte()
        note = ""
        if coh is not None and (coh["marqueur"] == nom).any():
            d = avec_cohorte(d, nom, coh)
            cols = cols + ["cohort", "cohort_coef", "cohort_p"]
            note = ("cohort columns: replication in the user's own cohort (~800 people, single-nucleus RNA of blood "
                    "at age 26, pseudobulk expression of the gene in the matching cell type ~ biomarker at 26, "
                    "adjusted for sex and batch). ✓ = p < 0.05 and same direction as the SMR, ✗ = opposite "
                    "direction, ~ = not significant, empty = not tested.\n")
        return (f"Bonferroni SMR threshold: {df['seuil_smr'].iloc[0]:.1e}\n" + note
                + d[cols].to_csv(index=False, float_format="%.3g"))
    resume = par_gene(df).head(max_lignes)
    return (f"Top genes (SMR significant after Bonferroni and PP.H4 >= {SEUIL_PP_H4}):\n"
            + resume.to_csv(index=False, float_format="%.3g"))
