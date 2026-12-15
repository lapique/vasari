"""Lancer l'analyse SMR (rag/smr.py) sur une série de biomarqueurs, à partir de GWAS publiés.

Pour chaque biomarqueur, le script choisit dans le GWAS Catalog la plus grande étude européenne
avec statistiques complètes sur tout le génome (pas d'exome, de CNV ni d'interaction), la télécharge,
puis lance smr.py. Une analyse déjà faite n'est pas refaite.

    python rag/serie_smr.py montrer      # affiche les études choisies, sans rien télécharger
    python rag/serie_smr.py lancer       # télécharge et lance tout (plusieurs heures : utiliser nohup)
    python rag/serie_smr.py lancer --seulement hdl,uree
"""

from __future__ import annotations

import argparse
import fcntl
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import telecharger_gwas as tg  # noqa: E402

# nom court, traits EFO essayés dans l'ordre, description (bulle d'aide de l'appli)
BIOMARQUEURS = [
    ("tension", ["mean arterial pressure", "diastolic blood pressure", "systolic blood pressure"],
     "pression artérielle (moyenne si disponible, sinon diastolique ou systolique)"),
    ("vo2max", ["maximal oxygen uptake measurement", "cardiorespiratory fitness",
                "physical activity measurement"], "capacité aérobie (VO2max ou équivalent)"),
    ("cholesterol", ["total cholesterol measurement"], "cholestérol total"),
    ("triglycerides", ["triglyceride measurement"], "triglycérides"),
    ("hdl", ["high density lipoprotein cholesterol measurement"], "cholestérol HDL"),
    ("uree", ["urea measurement", "blood urea nitrogen measurement"], "urée sanguine"),
    ("globules_blancs", ["leukocyte count"], "nombre de globules blancs"),
]
EXCLURE = re.compile(r"gene-based|cnv|structural|interaction| x |exome|rare|burden|conditional|"
                     r"adjusted for|stratified|women|men only|female|male|pregnan|children|treated|medication|"
                     r"minimum|maximum|particle|minus|ratio|percentage|variabilit",
                     re.I)
# Études imposées quand le choix automatique n'est pas la mesure classique
# (vérifié avec Francis le 14/12/2026).
PREFERE = {"hdl": "GCST90451375"}  # HDL cholesterol levels, 599 249 Européens
DOSSIER_GWAS = Path("~/immuno-data/gwas-sumstats").expanduser()


def taille_europeenne(texte: str) -> int:
    """Nombre de participants européens/britanniques dans « initial_sample_size »."""
    total = 0
    for nombre, quoi in re.findall(r"([\d,]+)\s+([^,]*)", texte or ""):
        if re.search(r"European|British|white", quoi, re.I):
            total += int(nombre.replace(",", "") or 0)
    return total


def candidats(traits: list[str]) -> list[tuple[int, dict]]:
    for t in traits:
        try:
            etudes = tg.etudes_du_trait(t)
        except Exception as e:
            print(f"   (recherche « {t} » impossible : {e})")
            continue
        bons = []
        for e in etudes:
            nom = tg._champ(e, "disease_trait", "reported_trait")
            if tg._a_stats_completes(e) is not True or EXCLURE.search(nom):
                continue
            snps = e.get("snp_count")
            if isinstance(snps, int) and snps < 1_000_000:
                continue
            n = taille_europeenne(tg._champ(e, "initial_sample_size", "initialSampleSize"))
            if n:
                bons.append((n, e))
        if bons:
            return sorted(bons, key=lambda x: -x[0])
    return []


gzip_complet = tg.gzip_lisible


def fichier_telecharge(acc: str) -> Path | None:
    fichiers = sorted(DOSSIER_GWAS.glob(f"*{acc}*.tsv.gz")) + sorted(
        f for f in DOSSIER_GWAS.glob("*.gz") if acc in f.name)
    return fichiers[0] if fichiers else None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["montrer", "lancer"])
    p.add_argument("--seulement", default="", help="noms courts séparés par des virgules")
    p.add_argument("--etude", action="append", default=[], metavar="NOM=GCST…",
                   help="imposer une étude pour un biomarqueur (répétable)")
    a = p.parse_args()
    if a.action == "lancer":
        verrou = open(Path("~/immuno-data/.smr-serie.verrou").expanduser(), "w")
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("Une série tourne déjà (pgrep -fa serie_smr). Attendez qu'elle finisse.")
    prefere = dict(PREFERE)
    for x in a.etude:
        cle, _, acc = x.partition("=")
        prefere[cle.strip()] = acc.strip()
    choix = [b for b in BIOMARQUEURS if not a.seulement or b[0] in a.seulement.split(",")]
    for nom, traits, desc in choix:
        print(f"\n== {nom} ({desc})", flush=True)
        if (Path("~/immuno-data/.smr").expanduser() / nom / "resultats.csv").exists():
            print("   déjà analysé")
            continue
        c = candidats(traits)
        if not c:  # l'API répond parfois vide : on réessaie une fois
            time.sleep(30)
            c = candidats(traits)
        if not c:
            print("   aucune étude européenne avec statistiques complètes trouvée")
            continue
        voulu = prefere.get(nom)
        if voulu:
            c.sort(key=lambda x: tg._champ(x[1], "accession_id", "accessionId") != voulu)
        n, e = c[0]
        acc = tg._champ(e, "accession_id", "accessionId")
        trait = tg._champ(e, "disease_trait", "reported_trait")
        print(f"   choisi : {acc}  {trait}  ({n:,} Européens, PubMed {e.get('pubmed_id', '?')})".replace(",", " "))
        for n2, e2 in c[1:3]:
            print(f"   autre  : {tg._champ(e2, 'accession_id')}  {tg._champ(e2, 'disease_trait')}  "
                  f"({n2:,})".replace(",", " "))
        if a.action == "montrer":
            continue
        f = fichier_telecharge(acc)
        if f and not gzip_complet(f):
            print(f"   {f.name} est incomplet (téléchargement coupé) : on le retélécharge")
            f.unlink()
            f = None
        if not f:
            try:
                tg.telecharger(acc, DOSSIER_GWAS)
            except Exception as err:
                print(f"   {err}", flush=True)
            f = fichier_telecharge(acc)
        if not f:
            print("   téléchargement impossible, on passe au suivant")
            continue
        tg.telecharger_meta(acc, DOSSIER_GWAS)
        description = f"{desc} : {trait}, {n:,} Européens ({acc})".replace(",", " ")
        sys.stdout.flush()
        subprocess.run([sys.executable, str(Path(__file__).parent / "smr.py"), str(f), "--nom", nom,
                        "--type", "quant", "--description", description])


if __name__ == "__main__":
    main()
