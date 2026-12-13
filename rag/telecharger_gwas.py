"""Trouver et télécharger des statistiques GWAS complètes (harmonisées GRCh38) du GWAS Catalog.

Exemples :
    python rag/telecharger_gwas.py chercher "Crohn's disease"
    python rag/telecharger_gwas.py telecharger GCST004132

Les fichiers vont dans ~/immuno-data/gwas-sumstats/ (réglable avec --dossier).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://www.ebi.ac.uk/gwas/rest/api/v2"
FTP = "https://ftp.ebi.ac.uk/pub/databases/gwas/summary_statistics"
ENTETE = {"User-Agent": "vasari-rag/1.0", "Accept": "application/json"}


def _json(url: str) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=ENTETE), timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def _elements(d) -> list:
    if isinstance(d, dict) and isinstance(d.get("_embedded"), dict):
        for v in d["_embedded"].values():
            if isinstance(v, list):
                return v
    return d if isinstance(d, list) else []


def _champ(e: dict, *noms) -> str:
    for n in noms:
        v = e.get(n)
        if v not in (None, "", []):
            if isinstance(v, list):
                v = ", ".join(str(x.get("efo_trait", x) if isinstance(x, dict) else x) for x in v[:3])
            return str(v)
    return ""


def chercher(texte: str) -> None:
    """Études avec statistiques complètes pour un trait (libellé EFO trouvé automatiquement)."""
    traits = _elements(_json(f"{API}/efo-traits?{urllib.parse.urlencode({'trait': texte, 'size': 5})}"))
    libelles = [_champ(t, "trait", "efo_trait", "label") for t in traits] or [texte]
    print("Traits EFO trouvés :", ", ".join(l for l in libelles if l))
    vus = set()
    for lib in [l for l in libelles if l][:3]:
        q = urllib.parse.urlencode({"efo_trait": lib, "full_pvalue_set": "true", "size": 25})
        for e in _elements(_json(f"{API}/studies?{q}")):
            acc = _champ(e, "accession_id", "accessionId")
            if not acc or acc in vus:
                continue
            vus.add(acc)
            print(f"{acc}\t{_champ(e, 'disease_trait', 'reported_trait')[:60]}\t"
                  f"{_champ(e, 'initial_sample_size', 'initialSampleSize')[:70]}\t"
                  f"{_champ(e, 'first_author', 'author')} {_champ(e, 'publication_date', 'pubmed_id')}")
    if not vus:
        print("Aucune étude avec statistiques complètes trouvée.")


def dossier_ftp(acc: str) -> str:
    """GCST90002388 → …/GCST90002001-GCST90003000/GCST90002388"""
    chiffres = re.fullmatch(r"GCST(\d+)", acc.strip().upper())
    if not chiffres:
        raise SystemExit(f"Accession invalide : {acc}")
    d = chiffres.group(1)
    n = int(d)
    bas = (n - 1) // 1000 * 1000 + 1
    largeur = len(d)
    return f"{FTP}/GCST{bas:0{largeur}d}-GCST{bas + 999:0{largeur}d}/GCST{d}"


def _liens(url: str) -> list[str]:
    req = urllib.request.Request(url + "/", headers={"User-Agent": "vasari-rag/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        page = r.read().decode("utf-8", errors="replace")
    return [h for h in re.findall(r'href="([^"?/][^"]*)"', page)]


def telecharger(acc: str, dossier: Path) -> None:
    base = dossier_ftp(acc)
    try:
        fichiers = [f for f in _liens(base + "/harmonised") if f.endswith((".h.tsv.gz", ".h.tsv"))]
        base += "/harmonised"
    except Exception:
        fichiers = []
    if not fichiers:
        print("Pas de fichier harmonisé ; fichiers disponibles :")
        for f in _liens(base):
            print("  ", base + "/" + f)
        return
    dossier.mkdir(parents=True, exist_ok=True)
    for f in fichiers:
        cible = dossier / f
        print(f"Téléchargement de {base}/{f}\n  → {cible}")
        req = urllib.request.Request(f"{base}/{f}", headers={"User-Agent": "vasari-rag/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(cible, "wb") as sortie:
            total = int(r.headers.get("Content-Length") or 0)
            lu = 0
            while bloc := r.read(1 << 20):
                sortie.write(bloc)
                lu += len(bloc)
                if total:
                    print(f"\r  {lu / 1e6:.0f} / {total / 1e6:.0f} Mo", end="", flush=True)
        print("\n  terminé.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["chercher", "telecharger"])
    p.add_argument("quoi", help="trait (pour chercher) ou accession GCST… (pour télécharger)")
    p.add_argument("--dossier", default="~/immuno-data/gwas-sumstats")
    a = p.parse_args()
    if a.action == "chercher":
        chercher(a.quoi)
    else:
        telecharger(a.quoi, Path(a.dossier).expanduser())


if __name__ == "__main__":
    sys.exit(main())
