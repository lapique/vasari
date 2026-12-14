"""SMR et colocalisation entre les eQTL TenK10K (28 types de cellules immunitaires) et un GWAS.

Pour chaque gène et chaque type cellulaire :
- SMR (Zhu et al. 2016) : on prend le variant qui règle le plus l'expression du gène (top cis-eQTL)
  et on teste si ce même variant est associé au trait. Effet b_SMR = b_GWAS / b_eQTL.
  Le test HEIDI (qui distingue causalité et simple liaison génétique) n'est pas fait : il demande
  un panel de référence (LD). Un SMR significatif reste donc une piste, pas une preuve.
- coloc.abf (Giambartolomei et al. 2014), sur tous les variants communs du gène :
  PP.H4 = probabilité que l'eQTL et le trait partagent le même variant causal.

Lancement (sur Legion, quelques minutes par type cellulaire, ~1 h pour les 28) :
    python rag/smr.py ~/immuno-data/gwas-sumstats/28067908-GCST004132-EFO_0000384.h.tsv.gz --nom crohn
    python rag/smr.py FICHIER_GWAS --nom crohn --cellules CD14_Mono,B_naive     (quelques types seulement)

Résultats : ~/immuno-data/.smr/<nom>/<type cellulaire>.csv, puis resultats.csv (tout) et resume.csv
(nombre de gènes significatifs par type cellulaire).
"""

from __future__ import annotations

import argparse
import re
import io
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ZIP_DEFAUT = "~/immuno-data/tenk10k/common_100kb.zip"
SUFFIXE = "_common_all_cis_raw_pvalues.tsv"
P_EQTL = 5e-8          # seuil du top cis-eQTL, comme dans SMR
# Priors de coloc.abf (valeurs par défaut du paquet R coloc).
P1, P2, P12 = 1e-4, 1e-4, 1e-5


# ---------- GWAS ----------

COLONNES_GWAS = {
    "chrom": ["hm_chrom", "chromosome", "chr", "chrom", "CHR"],
    "pos": ["hm_pos", "base_pair_location", "pos", "position", "bp", "BP", "POS"],
    "ea": ["hm_effect_allele", "effect_allele", "Tested_Allele", "a1", "A1", "alt"],
    "oa": ["hm_other_allele", "other_allele", "Other_Allele", "a2", "A2", "ref"],
    "beta": ["hm_beta", "beta", "BETA", "b"],
    "odds_ratio": ["hm_odds_ratio", "odds_ratio", "OR"],
    "se": ["standard_error", "se", "SE"],
    "p": ["p_value", "pval", "p", "P"],
    "mlog10p": ["neg_log_10_p_value", "LOG10P", "mlog10p"],
}


def _trouver(colonnes: list[str], noms: list[str]) -> str | None:
    for n in noms:
        if n in colonnes:
            return n
    return None


URL_CHAINE = "http://hgdownload.soe.ucsc.edu/goldenPath/hg19/liftOver/hg19ToHg38.over.chain.gz"


def build_du_fichier(chemin: Path, entete: list[str]) -> int:
    """Version du génome (37 ou 38) des positions du fichier GWAS.

    1) colonnes hm_… (harmonisé par le GWAS Catalog) → 38 ;
    2) fichier de métadonnées du GWAS Catalog à côté (…-meta.yaml, « genome_assembly ») ;
    3) GRCh38 / hg38 / b38 dans le nom → 38 ; sinon 37.
    """
    if any(c.startswith("hm_") for c in entete):
        return 38
    acc = re.search(r"GCST\d+", chemin.name)
    if acc:
        for meta in sorted(chemin.parent.glob(f"*{acc.group()}*.y*ml")):
            m = re.search(r"genome_assembly\s*:\s*['\"]?(\w+)", meta.read_text(errors="ignore"))
            if m:
                version = 38 if re.search(r"38", m.group(1)) else 37
                print(f"Génome d'après {meta.name} : {m.group(1)} → GRCh{version}", flush=True)
                return version
    if re.search(r"grch38|hg38|b38", chemin.name, re.I):
        return 38
    return 37


def vers_grch38(d: pd.DataFrame, dossier_chaine: Path) -> pd.DataFrame:
    """Convertit les positions GRCh37 → GRCh38 (fichier de correspondance UCSC, téléchargé une fois)."""
    from pyliftover import LiftOver
    import urllib.request
    chaine = dossier_chaine / "hg19ToHg38.over.chain.gz"
    if not chaine.exists():
        dossier_chaine.mkdir(parents=True, exist_ok=True)
        print("Téléchargement du fichier de conversion GRCh37 → GRCh38 (UCSC)…", flush=True)
        urllib.request.urlretrieve(URL_CHAINE, chaine)
    lo = LiftOver(str(chaine))
    print(f"Conversion des positions GRCh37 → GRCh38 ({len(d):,} variants)…".replace(",", " "), flush=True)
    nouvelles = []
    for c, p in zip(d["chrom"].to_numpy(), d["pos"].to_numpy()):
        r = lo.convert_coordinate(f"chr{'X' if c == '23' else c}", int(p) - 1)
        nouvelles.append(r[0][1] + 1 if r and r[0][0] == f"chr{'X' if c == '23' else c}" else np.nan)
    d = d.assign(pos=nouvelles).dropna(subset=["pos"])
    print(f"  {len(d):,} variants convertis".replace(",", " "), flush=True)
    return d


def lire_gwas(chemin: str | Path, build: int | None = None) -> pd.DataFrame:
    """GWAS ramené à : cle (chrom*1e9+pos), ea, oa, beta, se (allèles en majuscules)."""
    entete = pd.read_csv(chemin, sep="\t", nrows=0).columns.tolist()
    cols = {k: _trouver(entete, v) for k, v in COLONNES_GWAS.items()}
    manque = [k for k in ("chrom", "pos", "ea", "oa") if cols[k] is None]
    if cols["p"] is None and cols["mlog10p"] is None:
        manque.append("p")
    if manque or (cols["beta"] is None and cols["odds_ratio"] is None):
        raise SystemExit(f"Colonnes introuvables dans le GWAS : {manque or 'beta/odds_ratio'}. En-tête : {entete}")
    utiles = [c for c in cols.values() if c]
    print(f"Lecture du GWAS {Path(chemin).name}…", flush=True)
    g = pd.read_csv(chemin, sep="\t", usecols=utiles, dtype=str, low_memory=False)
    d = pd.DataFrame({
        "chrom": g[cols["chrom"]].str.replace("chr", "", regex=False),
        "pos": pd.to_numeric(g[cols["pos"]], errors="coerce"),
        "ea": g[cols["ea"]].str.upper(),
        "oa": g[cols["oa"]].str.upper(),
        "p": (pd.to_numeric(g[cols["p"]], errors="coerce") if cols["p"]
              else 10.0 ** -pd.to_numeric(g[cols["mlog10p"]], errors="coerce")),
    })
    beta = pd.to_numeric(g[cols["beta"]], errors="coerce") if cols["beta"] else pd.Series(np.nan, index=g.index)
    if cols["odds_ratio"]:
        beta = beta.fillna(np.log(pd.to_numeric(g[cols["odds_ratio"]], errors="coerce")))
    d["beta"] = beta
    se = pd.to_numeric(g[cols["se"]], errors="coerce") if cols["se"] else pd.Series(np.nan, index=g.index)
    # Écart-type manquant : on le retrouve à partir de beta et de la p-valeur.
    z_abs = stats.norm.isf(d["p"].clip(lower=1e-300) / 2)
    d["se"] = se.fillna(d["beta"].abs() / z_abs)
    d["chrom"] = d["chrom"].replace({"X": "23", "Y": "24"})
    d = d[d["chrom"].str.fullmatch(r"\d+", na=False)].dropna(subset=["pos", "beta", "se", "p"])
    build = build or build_du_fichier(Path(chemin), entete)
    if build == 37:
        print("Positions en GRCh37 (fichier non harmonisé) : conversion vers GRCh38 comme TenK10K.", flush=True)
        d = vers_grch38(d, Path("~/immuno-data/.liftover").expanduser())
    d = d[(d["se"] > 0)]
    d["cle"] = d["chrom"].astype(np.int64) * 1_000_000_000 + d["pos"].astype(np.int64)
    d = d.drop_duplicates("cle", keep=False)  # positions multialléliques : ambiguës, on les retire
    print(f"  {len(d):,} variants utilisables".replace(",", " "), flush=True)
    return d[["cle", "ea", "oa", "beta", "se", "p"]].set_index("cle")


# ---------- eQTL TenK10K ----------

def types_cellulaires(zip_eqtl: Path) -> list[str]:
    with zipfile.ZipFile(zip_eqtl) as z:
        return sorted(n[: -len(SUFFIXE)] for n in z.namelist() if n.endswith(SUFFIXE))


def lire_eqtl(zip_eqtl: Path, cellule: str, gwas: pd.DataFrame, taille_bloc: int = 2_000_000) -> pd.DataFrame:
    """Les eQTL d'un type cellulaire présents dans le GWAS, allèles alignés (effet = Allele2)."""
    morceaux = []
    with zipfile.ZipFile(zip_eqtl) as z, z.open(cellule + SUFFIXE) as brut:
        flux = io.TextIOWrapper(brut, encoding="utf-8")
        # La 1re colonne (numéro de ligne) n'a pas de nom dans l'en-tête.
        noms = ["_idx"] + flux.readline().split()
        utiles = ["CHR", "POS", "Allele1", "Allele2", "AF_Allele2", "BETA", "p.value", "N", "gene"]
        for bloc in pd.read_csv(flux, sep="\t", names=noms, usecols=utiles, chunksize=taille_bloc,
                                dtype={"CHR": str, "Allele1": str, "Allele2": str, "gene": str}):
            bloc = bloc.dropna(subset=["POS", "BETA", "p.value"])
            chrom = bloc["CHR"].str.replace("chr", "", regex=False).replace({"X": "23", "Y": "24"})
            ok = chrom.str.fullmatch(r"\d+", na=False)
            bloc = bloc[ok].copy()
            bloc["cle"] = chrom[ok].astype(np.int64) * 1_000_000_000 + bloc["POS"].astype(np.int64)
            m = bloc.join(gwas, on="cle", how="inner")
            a1, a2 = m["Allele1"].str.upper(), m["Allele2"].str.upper()
            meme = (m["ea"] == a2) & (m["oa"] == a1)
            inverse = (m["ea"] == a1) & (m["oa"] == a2)
            m = m[meme | inverse].copy()
            m.loc[inverse[meme | inverse].values, "beta"] *= -1
            morceaux.append(pd.DataFrame({
                "gene": m["gene"].values, "cle": m["cle"].values,
                "maf": np.minimum(m["AF_Allele2"], 1 - m["AF_Allele2"]).astype("float32").values,
                "b_e": m["BETA"].astype("float32").values, "p_e": m["p.value"].values,
                "n_e": m["N"].values,
                "b_g": m["beta"].astype("float32").values, "se_g": m["se"].astype("float32").values,
                "p_g": m["p"].values,
            }))
    e = pd.concat(morceaux, ignore_index=True) if morceaux else pd.DataFrame()
    if e.empty:
        return e
    # SAIGE-QTL ne donne pas l'écart-type : on le retrouve à partir de BETA et de la p-valeur.
    e["z_e"] = np.sign(e["b_e"]) * stats.norm.isf(e["p_e"].clip(lower=1e-300) / 2)
    e["se_e"] = (e["b_e"].abs() / e["z_e"].abs()).replace(0, np.nan)
    e["z_g"] = e["b_g"] / e["se_g"]
    return e.dropna(subset=["se_e"])


# ---------- Tests ----------

def _labf(z: np.ndarray, se: np.ndarray, w: float) -> np.ndarray:
    """log du facteur de Bayes approché de Wakefield (comme coloc.abf)."""
    v = se ** 2
    r = w / (w + v)
    return 0.5 * (np.log1p(-r) + r * z ** 2)


def _logsomme(x: np.ndarray) -> float:
    m = np.max(x)
    return float(m + np.log(np.sum(np.exp(x - m))))


def coloc_abf(l1: np.ndarray, l2: np.ndarray) -> float:
    """PP.H4 à partir des log-ABF des deux traits sur les mêmes variants."""
    s1, s2, s12 = _logsomme(l1), _logsomme(l2), _logsomme(l1 + l2)
    lh = np.array([0.0, np.log(P1) + s1, np.log(P2) + s2,
                   np.log(P1) + np.log(P2) + (_logdiff(s1 + s2, s12) if s1 + s2 > s12 else -np.inf),
                   np.log(P12) + s12])
    return float(np.exp(lh[4] - _logsomme(lh)))


def _logdiff(a: float, b: float) -> float:
    return a + np.log1p(-np.exp(b - a))


def analyser_cellule(e: pd.DataFrame, cellule: str, w_gwas: float, w_eqtl: float = 0.15 ** 2,
                     p_eqtl: float = P_EQTL) -> pd.DataFrame:
    lignes = []
    for gene, g in e.groupby("gene", sort=False):
        top = g.loc[g["p_e"].idxmin()]
        l_e = _labf(g["z_e"].to_numpy(float), g["se_e"].to_numpy(float), w_eqtl)
        l_g = _labf(g["z_g"].to_numpy(float), g["se_g"].to_numpy(float), w_gwas)
        pp_h4 = coloc_abf(l_e, l_g) if len(g) >= 5 else np.nan
        ligne = {"cell_type": cellule, "gene": gene, "n_snps": len(g),
                 "top_snp": f"{int(top['cle'] // 1_000_000_000)}:{int(top['cle'] % 1_000_000_000)}",
                 "p_eqtl": top["p_e"], "p_gwas": top["p_g"], "pp_h4": pp_h4,
                 "b_smr": np.nan, "se_smr": np.nan, "p_smr": np.nan}
        if top["p_e"] < p_eqtl:
            ze, zg = top["z_e"], top["z_g"]
            t = ze ** 2 * zg ** 2 / (ze ** 2 + zg ** 2)
            b = top["b_g"] / top["b_e"]
            ligne.update(b_smr=b, se_smr=abs(b) / np.sqrt(t) if t > 0 else np.nan,
                         p_smr=float(stats.chi2.sf(t, 1)))
        lignes.append(ligne)
    return pd.DataFrame(lignes)


def resumer(res: pd.DataFrame) -> pd.DataFrame:
    """Par type cellulaire : gènes testés, SMR significatifs (Bonferroni), colocalisations PP.H4 ≥ 0,8."""
    testes = res["p_smr"].notna().sum()
    seuil = 0.05 / max(testes, 1)
    res = res.assign(smr_sig=res["p_smr"] < seuil, coloc=res["pp_h4"] >= 0.8)
    r = res.groupby("cell_type").agg(genes_testes_smr=("p_smr", "count"), smr_significatifs=("smr_sig", "sum"),
                                     colocalisations=("coloc", "sum"),
                                     smr_et_coloc=("smr_sig", lambda s: int((s & res.loc[s.index, "coloc"]).sum())))
    return r.sort_values(["smr_et_coloc", "smr_significatifs"], ascending=False).reset_index()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("gwas", help="fichier GWAS (.tsv.gz du GWAS Catalog)")
    p.add_argument("--nom", required=True, help="nom court du trait, ex. crohn")
    p.add_argument("--zip", default=ZIP_DEFAUT, help="zip des eQTL TenK10K (common_all_cis_pvalues_100kb)")
    p.add_argument("--cellules", default="", help="types cellulaires séparés par des virgules (défaut : tous)")
    p.add_argument("--type", choices=["auto", "cc", "quant"], default="auto",
                   help="cc = maladie (cas/témoins), quant = mesure ; auto : cc si le GWAS donne des odds ratios")
    p.add_argument("--sortie", default="~/immuno-data/.smr")
    p.add_argument("--build", type=int, choices=[37, 38], default=None,
                   help="version du génome du GWAS (défaut : 38 si harmonisé ou « 38 » dans le nom, sinon 37)")
    p.add_argument("--description", default="",
                   help="phrase affichée dans la bulle d'aide de l'appli, ex. \"taux d'IgA sérique (Liu 2019)\"")
    a = p.parse_args()

    zip_eqtl = Path(a.zip).expanduser()
    if not zip_eqtl.exists():
        raise SystemExit(f"Zip TenK10K introuvable : {zip_eqtl}")
    gwas = lire_gwas(Path(a.gwas).expanduser(), a.build)
    type_trait = a.type
    if type_trait == "auto":
        entete = pd.read_csv(Path(a.gwas).expanduser(), sep="\t", nrows=200)
        orc = _trouver(entete.columns.tolist(), COLONNES_GWAS["odds_ratio"])
        type_trait = "cc" if orc and pd.to_numeric(entete[orc], errors="coerce").notna().any() else "quant"
        if a.nom.lower() in ("crohn", "ibd", "sle", "lupus", "ra", "ms") or "disease" in Path(a.gwas).name.lower():
            type_trait = "cc"
    w_gwas = 0.2 ** 2 if type_trait == "cc" else 0.15 ** 2
    print(f"Trait de type {'maladie' if type_trait == 'cc' else 'mesure'} (prior W = {w_gwas})", flush=True)

    cellules = [c for c in a.cellules.split(",") if c] or types_cellulaires(zip_eqtl)
    dossier = Path(a.sortie).expanduser() / a.nom
    dossier.mkdir(parents=True, exist_ok=True)
    import json
    import re
    acc = re.search(r"GCST\d+", Path(a.gwas).name)
    (dossier / "description.json").write_text(json.dumps({
        "gwas": str(Path(a.gwas).expanduser()), "accession": acc.group(0) if acc else "",
        "type": type_trait, "description": a.description}, ensure_ascii=False, indent=1), encoding="utf-8")
    for i, c in enumerate(cellules, 1):
        fichier = dossier / f"{c}.csv"
        if fichier.exists():
            print(f"[{i}/{len(cellules)}] {c} : déjà fait", flush=True)
            continue
        t0 = time.time()
        print(f"[{i}/{len(cellules)}] {c} : lecture des eQTL…", flush=True)
        e = lire_eqtl(zip_eqtl, c, gwas)
        res = analyser_cellule(e, c, w_gwas) if not e.empty else pd.DataFrame()
        res.to_csv(fichier, index=False)
        n_sig = int((res["p_smr"] < 0.05 / max(res["p_smr"].notna().sum(), 1)).sum()) if not res.empty else 0
        print(f"    {len(e):,} variants communs, {len(res)} gènes, {n_sig} SMR significatifs, "
              f"{int((res.get('pp_h4', pd.Series(dtype=float)) >= 0.8).sum())} colocalisations "
              f"({time.time() - t0:.0f} s)".replace(",", " "), flush=True)

    tout = pd.concat([pd.read_csv(dossier / f"{c}.csv") for c in cellules
                      if (dossier / f"{c}.csv").stat().st_size > 1], ignore_index=True)
    try:
        import tenk10k
        noms = tenk10k.symboles(Path("~/immuno-data").expanduser())
        tout.insert(2, "symbol", tout["gene"].map(noms).fillna(tout["gene"]))
    except Exception:
        tout.insert(2, "symbol", tout["gene"])
    tout = tout.sort_values("p_smr")
    tout.to_csv(dossier / "resultats.csv", index=False)
    resume = resumer(tout)
    resume.to_csv(dossier / "resume.csv", index=False)
    print("\nRésumé par type cellulaire :")
    print(resume.to_string(index=False))
    seuil = 0.05 / max(tout["p_smr"].notna().sum(), 1)
    meilleurs = tout[(tout["p_smr"] < seuil) & (tout["pp_h4"] >= 0.8)].head(20)
    print(f"\nMeilleurs gènes (SMR significatif et PP.H4 ≥ 0,8), seuil SMR {seuil:.1e} :")
    print(meilleurs[["cell_type", "symbol", "top_snp", "b_smr", "p_smr", "pp_h4"]].to_string(index=False))
    print(f"\nFichiers : {dossier}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    sys.exit(main())
