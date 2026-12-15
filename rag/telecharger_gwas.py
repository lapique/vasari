"""Trouver et télécharger des statistiques GWAS complètes (harmonisées GRCh38) du GWAS Catalog.

Exemples :
    python rag/telecharger_gwas.py chercher "Crohn's disease"
    python rag/telecharger_gwas.py chercher 32888494        (toutes les études d'un article PubMed)
    python rag/telecharger_gwas.py telecharger GCST004132

Les fichiers vont dans ~/immuno-data/gwas-sumstats/ (réglable avec --dossier).
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import time
import urllib.request
import zlib
from pathlib import Path

API = "https://www.ebi.ac.uk/gwas/rest/api/v2"
# En http : chez Francis, le https de ftp.ebi.ac.uk refuse parfois les connexions.
FTP = "http://ftp.ebi.ac.uk/pub/databases/gwas/summary_statistics"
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


def _a_stats_completes(e: dict) -> bool | None:
    """Vrai/faux si un champ de l'étude dit si les statistiques complètes existent, None sinon."""
    for k, v in e.items():
        n = k.lower().replace("_", "")
        if ("fullpvalue" in n or "fullsummary" in n or "summarystat" in n) and isinstance(v, (bool, str)):
            return v is True or str(v).lower() in ("true", "yes", "1")
    return None


def _etudes(params: dict, brut: bool) -> list:
    # quote_via=quote : espaces codés %20 (et non +), plus sûr pour cette API.
    url = f"{API}/studies?{urllib.parse.urlencode({**params, 'size': 200}, quote_via=urllib.parse.quote)}"
    try:
        d = _json(url)
    except Exception as e:
        if brut:
            print("URL :", url, "→ erreur", e)
        return []
    el = _elements(d)
    if brut:
        print("URL :", url, "→", len(el), "étude(s)")
        if el:
            print(json.dumps(el[0], indent=1)[:1500])
    return el


def chercher_article(pmid: str, brut: bool = False) -> None:
    """Toutes les études d'un article (numéro PubMed), ex. 32888494 (Vuckovic 2020, formule sanguine)."""
    lignes = []
    for e in _etudes({"pubmed_id": pmid}, brut):
        complet = {True: "OUI", False: "non", None: "?"}[_a_stats_completes(e)]
        lignes.append(f"{_champ(e, 'accession_id', 'accessionId')}\tstats complètes: {complet}\t"
                      f"{_champ(e, 'disease_trait', 'reported_trait')[:60]}\t"
                      f"{_champ(e, 'initial_sample_size', 'initialSampleSize')[:70]}")
    print("\n".join(sorted(lignes)) or "Aucune étude trouvée pour cet article.")


def etudes_du_trait(texte: str) -> list[dict]:
    """Toutes les études (brutes) d'un trait EFO, trouvé par son nom (exact si possible)."""
    url_t = f"{API}/efo-traits?{urllib.parse.urlencode({'trait': texte, 'size': 10}, quote_via=urllib.parse.quote)}"
    traits = _elements(_json(url_t))
    exacts = [t for t in traits if _champ(t, "efo_trait", "trait", "label").lower() == texte.strip().lower()]
    traits = exacts or traits[:3]
    res, vus = [], set()
    for t in traits:
        i = _champ(t, "efo_id", "short_form", "shortForm", "id")
        for e in (_etudes({"efo_id": i}, False) if i else []):
            acc = _champ(e, "accession_id", "accessionId")
            if acc and acc not in vus:
                vus.add(acc)
                res.append(e)
    return res


def chercher(texte: str, brut: bool = False) -> None:
    """Études d'un trait, celles avec statistiques complètes d'abord.
    Essaie plusieurs façons d'interroger l'API (identifiant EFO, libellé EFO, trait publié).
    Un nombre seul (ex. 32888494) est pris comme numéro PubMed d'un article."""
    if texte.strip().isdigit():
        return chercher_article(texte.strip(), brut)
    url_t = f"{API}/efo-traits?{urllib.parse.urlencode({'trait': texte, 'size': 5}, quote_via=urllib.parse.quote)}"
    d_t = _json(url_t)
    traits = _elements(d_t)
    if brut:
        print("URL :", url_t)
        print(json.dumps(d_t, indent=1)[:1500])
    # Si un trait EFO a exactement le nom cherché (ex. « lymphocyte count »), on ne garde que lui :
    # sinon « CD19-positive B-lymphocyte count » passerait avant.
    exacts = [t for t in traits if _champ(t, "efo_trait", "trait", "label").lower() == texte.strip().lower()]
    traits = exacts or traits
    libelles = [l for l in (_champ(t, "trait", "efo_trait", "label") for t in traits) if l] or [texte]
    ids = [i for i in (_champ(t, "short_form", "efo_id", "shortForm", "id") for t in traits) if i]
    print("Traits EFO trouvés :", ", ".join(libelles), ("(" + ", ".join(ids) + ")") if ids else "")
    essais = ([{"efo_id": i} for i in ids[:3]] + [{"short_form": i} for i in ids[:1]]
              + [{"efo_trait": l} for l in libelles[:3]] + [{"disease_trait": texte}])
    lignes, vus = [], set()
    for params in essais:
        for e in _etudes(params, brut):
            acc = _champ(e, "accession_id", "accessionId")
            if not acc or acc in vus:
                continue
            vus.add(acc)
            complet = _a_stats_completes(e)
            marque = {True: "OUI", False: "non", None: "?"}[complet]
            lignes.append((complet is not True, f"{acc}\tstats complètes: {marque}\t"
                           f"{_champ(e, 'disease_trait', 'reported_trait')[:50]}\t"
                           f"{_champ(e, 'initial_sample_size', 'initialSampleSize')[:70]}\t"
                           f"{_champ(e, 'first_author', 'author')} {_champ(e, 'publication_date', 'pubmed_id')}"))
        if vus and not brut:
            break
    if not lignes:
        print("Aucune étude trouvée. Relancez avec --brut et envoyez la sortie à Claude.")
        return
    for _, l in sorted(lignes, key=lambda x: x[0])[:40]:
        print(l)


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
    """Noms des fichiers et dossiers listés dans une page de dossier FTP (en HTTPS)."""
    req = urllib.request.Request(url.rstrip("/") + "/", headers={"User-Agent": "vasari-rag/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        page = r.read().decode("utf-8", errors="replace")
    noms = []
    for h in re.findall(r'href="([^"?]+)"', page):
        nom = h.rstrip("/").split("/")[-1] + ("/" if h.endswith("/") else "")
        if nom and not nom.startswith(".") and nom not in noms and not url.rstrip("/").endswith(nom.rstrip("/")):
            noms.append(nom)
    return noms


def _choisir(noms: list[str]) -> list[str]:
    """Le fichier de statistiques : .h.tsv.gz (harmonisé) en priorité, sinon un .tsv.gz GRCh38."""
    for test in (lambda n: n.endswith((".h.tsv.gz", ".h.tsv")),
                 lambda n: n.endswith(".tsv.gz") and re.search(r"grch38|hg38|b38", n, re.I),
                 lambda n: n.endswith((".tsv.gz", ".txt.gz", ".tsv"))):
        choix = [n for n in noms if test(n)]
        if choix:
            return choix[:1]
    return []


def gzip_lisible(f: Path) -> bool:
    """Vrai si le fichier gzip se décompresse jusqu'au bout."""
    print(f"\n  vérification de {f.name}…", flush=True)
    try:
        with gzip.open(f, "rb") as g:
            while g.read(1 << 24):
                pass
        return True
    except (EOFError, OSError, zlib.error):
        return False


def _telecharger_complet(url: str, partiel: Path, essais: int = 8) -> None:
    """Télécharge url dans partiel, en reprenant là où la connexion a coupé.

    Lève une erreur si le fichier n'est pas complet après tous les essais.
    """
    total = 0
    for essai in range(essais):
        deja = partiel.stat().st_size if partiel.exists() else 0
        if total and deja >= total:
            break
        entetes = {"User-Agent": "vasari-rag/1.0"}
        if deja:
            entetes["Range"] = f"bytes={deja}-"
            print(f"\n  reprise à {deja / 1e6:.0f} Mo (essai {essai + 1})", flush=True)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=entetes), timeout=120) as r:
                reprise = deja and r.status == 206
                if reprise:
                    m = re.match(r"bytes (\d+)-", r.headers.get("Content-Range") or "")
                    if not m or int(m.group(1)) != deja:
                        print("\n  reprise incohérente : on repart de zéro", flush=True)
                        partiel.unlink()
                        continue
                longueur = int(r.headers.get("Content-Length") or 0)
                total = (deja + longueur) if reprise else longueur
                lu = deja if reprise else 0
                with open(partiel, "ab" if reprise else "wb") as sortie:
                    while bloc := r.read(1 << 20):
                        sortie.write(bloc)
                        lu += len(bloc)
                        if total:
                            print(f"\r  {lu / 1e6:.0f} / {total / 1e6:.0f} Mo", end="", flush=True)
        except urllib.error.HTTPError as e:
            if e.code == 416 and deja:  # rien à reprendre : le fichier est déjà complet
                return
            print(f"\n  erreur du serveur : {e}", flush=True)
            time.sleep(min(60, 5 * (essai + 1)))
            continue
        except OSError as e:
            print(f"\n  connexion coupée : {e}", flush=True)
            time.sleep(min(60, 5 * (essai + 1)))
            continue
        if not total or partiel.stat().st_size >= total:
            return
        time.sleep(5)
    taille = partiel.stat().st_size if partiel.exists() else 0
    if not total or taille < total:
        raise OSError(f"téléchargement incomplet ({taille / 1e6:.0f} / {total / 1e6:.0f} Mo) : relancez la commande")


def telecharger_meta(acc: str, dossier: Path) -> None:
    """Fichiers de métadonnées (…-meta.yaml : version du génome, etc.), petits."""
    base = dossier_ftp(acc)
    for sous in ("", "/harmonised"):
        try:
            noms = _liens(base + sous)
        except Exception:
            continue
        for n in noms:
            if n.endswith((".yaml", ".yml")) and not (dossier / n).exists():
                try:
                    req = urllib.request.Request(f"{base}{sous}/{n}", headers=ENTETE)
                    with urllib.request.urlopen(req, timeout=60) as r:
                        contenu = r.read()
                    dossier.mkdir(parents=True, exist_ok=True)
                    (dossier / n).write_bytes(contenu)
                except Exception as e:
                    print(f"  (métadonnées {n} non téléchargées : {e})")


def telecharger(acc: str, dossier: Path) -> None:
    base = dossier_ftp(acc)
    try:
        noms_h = _liens(base + "/harmonised")
    except Exception:
        noms_h = []
    fichiers = _choisir(noms_h)
    if fichiers:
        base += "/harmonised"
    else:
        noms = _liens(base)
        fichiers = _choisir(noms)
        if not fichiers:
            print("Aucun fichier de statistiques reconnu. Contenu du dossier :")
            for f in noms + ["harmonised/" + n for n in noms_h]:
                print("  ", base + "/" + f)
            return
    dossier.mkdir(parents=True, exist_ok=True)
    telecharger_meta(acc, dossier)
    for f in fichiers:
        cible = dossier / f
        if cible.exists():
            print(f"Déjà téléchargé : {cible}")
            continue
        print(f"Téléchargement de {base}/{f}\n  → {cible}")
        partiel = cible.with_name(cible.name + ".partiel")
        for tentative in range(3):
            if shutil.which("wget"):
                subprocess.run(["wget", "-c", "-q", "--show-progress", "--tries=30", "--timeout=60",
                                "--waitretry=30", "-O", str(partiel), f"{base}/{f}"])
            _telecharger_complet(f"{base}/{f}", partiel)  # complète si wget n'a pas fini
            if not partiel.name.endswith(".gz.partiel") or gzip_lisible(partiel):
                break
            print("\n  fichier abîmé : on le supprime et on recommence", flush=True)
            partiel.unlink()
        else:
            raise OSError("fichier toujours abîmé après 3 téléchargements")
        partiel.rename(cible)
        print("\n  terminé.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["chercher", "telecharger"])
    p.add_argument("quoi", help="trait (pour chercher) ou accession GCST… (pour télécharger)")
    p.add_argument("--dossier", default="~/immuno-data/gwas-sumstats")
    p.add_argument("--brut", action="store_true", help="affiche la réponse brute de l'API (pour déboguer)")
    a = p.parse_args()
    if a.action == "chercher":
        chercher(a.quoi, a.brut)
    else:
        telecharger(a.quoi, Path(a.dossier).expanduser())


if __name__ == "__main__":
    sys.exit(main())
