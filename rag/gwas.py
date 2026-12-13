"""Outils GWAS Catalog pour Claude (API REST v2 de l'EBI, gratuite, sans compte).

Claude choisit lui-même quand les appeler (tool use) : gène, variant rs…, maladie ou trait.
Les réponses sont gardées sur le disque (~/immuno-data/.gwas/) pendant 30 jours :
reposer la même question ne refait pas l'appel.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://www.ebi.ac.uk/gwas/rest/api/v2"
LIEN_ETUDE = "https://www.ebi.ac.uk/gwas/studies/{}"
LIEN_VARIANT = "https://www.ebi.ac.uk/gwas/variants/{}"
DUREE_CACHE = 30 * 24 * 3600
MAX_RESULTATS = 25
# Longueur maximale du texte renvoyé à Claude par appel (≈ 2 500 tokens), pour limiter le coût.
MAX_CARACTERES = 9000

OUTILS = [
    {
        "name": "gwas_find_trait",
        "description": (
            "Search the GWAS Catalog list of EFO traits (diseases and measurements) by free text, "
            "to get the exact EFO label and id to use in gwas_associations or gwas_studies. "
            "Example: 'IgA' -> 'IgA measurement' (EFO_...)."),
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Trait or disease in English, e.g. 'celiac disease', 'IgA'."}},
            "required": ["text"],
        },
    },
    {
        "name": "gwas_associations",
        "description": (
            "Top genome-wide associations from the GWAS Catalog, sorted by p-value (strongest first). "
            "Give exactly one filter: rs_id (variant), mapped_gene (HGNC gene symbol), efo_trait "
            "(exact EFO label, see gwas_find_trait), efo_id, or accession_id (study GCST...). "
            "Returns variant, risk allele, p-value, effect (OR or beta), genes, trait and study accession."),
        "input_schema": {
            "type": "object",
            "properties": {
                "rs_id": {"type": "string", "description": "e.g. rs3135388"},
                "mapped_gene": {"type": "string", "description": "HGNC symbol, e.g. IL7R"},
                "efo_trait": {"type": "string", "description": "exact EFO label, e.g. 'celiac disease'"},
                "efo_id": {"type": "string", "description": "e.g. EFO_0001060"},
                "accession_id": {"type": "string", "description": "study accession, e.g. GCST90002344"},
                "max_results": {"type": "integer", "description": "1 to 25, default 10"},
            },
        },
    },
    {
        "name": "gwas_studies",
        "description": (
            "GWAS Catalog studies for a trait, or one study by accession: accession (GCST...), reported trait, "
            "sample size and ancestry, publication (PubMed id, first author, year), "
            "and whether full summary statistics are available."),
        "input_schema": {
            "type": "object",
            "properties": {
                "efo_trait": {"type": "string", "description": "exact EFO label"},
                "disease_trait": {"type": "string", "description": "reported trait, free text"},
                "accession_id": {"type": "string", "description": "e.g. GCST90002344"},
                "max_results": {"type": "integer", "description": "1 to 25, default 10"},
            },
        },
    },
]

CONSIGNE = """
GWAS Catalog : tu disposes aussi d'outils qui interrogent le GWAS Catalog (associations génétiques \
humaines publiées). Utilise-les quand la question porte sur un gène, un variant (rs…), une maladie \
ou un trait mesurable (ex. taux d'IgA sérique) et que des données d'association aident à répondre ; \
pas pour une question de pur mécanisme. Pour une maladie ou un trait, trouve d'abord le libellé EFO \
exact avec gwas_find_trait. Deux à quatre appels suffisent en général. N'écris rien avant d'avoir \
fini d'appeler les outils.
- Cite chaque résultat GWAS par l'accession de son étude : [GWAS: GCST000000].
- Donne, quand c'est disponible : variant (rs…), allèle à risque, gène(s), p-valeur, effet (OR ou bêta).
- Sépare clairement ce qui vient du livre (mécanismes) et ce qui vient du GWAS Catalog (associations).
- Une association GWAS est statistique : ne conclus pas qu'un gène est causal sans le dire avec prudence.
- Si le GWAS Catalog ne renvoie rien d'utile, dis-le en une phrase.
"""


def _cache(dossier: str | Path | None) -> Path | None:
    if not dossier:
        return None
    d = Path(dossier).expanduser() / ".gwas"
    try:
        d.mkdir(parents=True, exist_ok=True)
        return d
    except OSError:
        return None


def _get(chemin: str, params: dict, dossier_cache: str | Path | None = None) -> dict:
    """GET sur l'API v2, avec cache disque."""
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = f"{BASE}/{chemin}?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"
    cache = _cache(dossier_cache)
    fichier = cache / (hashlib.sha1(url.encode()).hexdigest() + ".json") if cache else None
    if fichier and fichier.exists() and time.time() - fichier.stat().st_mtime < DUREE_CACHE:
        return json.loads(fichier.read_text(encoding="utf-8"))
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "vasari-rag/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        donnees = json.loads(r.read().decode("utf-8"))
    if fichier:
        fichier.write_text(json.dumps(donnees), encoding="utf-8")
    return donnees


def _liste(donnees) -> list:
    """Les éléments renvoyés, quelle que soit l'enveloppe (_embedded, liste ou objet seul)."""
    if isinstance(donnees, list):
        return donnees
    if isinstance(donnees, dict):
        emb = donnees.get("_embedded")
        if isinstance(emb, dict):
            for v in emb.values():
                if isinstance(v, list):
                    return v
        if isinstance(donnees.get("content"), list):
            return donnees["content"]
        return [donnees]
    return []


def _total(donnees) -> int | None:
    page = donnees.get("page") if isinstance(donnees, dict) else None
    return page.get("totalElements") if isinstance(page, dict) else None


def _alleger(x, profondeur: int = 0):
    """Retire les liens et les champs vides, raccourcit les longues listes : moins de tokens."""
    if isinstance(x, dict):
        res = {}
        for k, v in x.items():
            if k.startswith("_") or k in ("links", "self") or v in (None, "", [], {}):
                continue
            v = _alleger(v, profondeur + 1)
            if v not in (None, "", [], {}):
                res[k] = v
        return res
    if isinstance(x, list):
        return [_alleger(v, profondeur + 1) for v in x[:8]] + (["…"] if len(x) > 8 else [])
    if isinstance(x, str) and len(x) > 300:
        return x[:300] + "…"
    return x


def _nombre(n, defaut: int = 10) -> int:
    try:
        return max(1, min(MAX_RESULTATS, int(n)))
    except (TypeError, ValueError):
        return defaut


def _appel(nom: str, entree: dict, dossier_cache) -> tuple[dict, list]:
    """Fait la requête correspondant à l'outil ; renvoie (réponse brute, éléments)."""
    n = _nombre(entree.get("max_results"))
    if nom == "gwas_find_trait":
        d = _get("efo-traits", {"trait": entree.get("text"), "size": 15}, dossier_cache)
        return d, _liste(d)[:15]
    if nom == "gwas_associations":
        filtres = {k: (entree.get(k) or "").strip() for k in
                   ("rs_id", "mapped_gene", "efo_trait", "efo_id", "accession_id")}
        filtres = {k: v for k, v in filtres.items() if v}
        if not filtres:
            raise ValueError("Give one filter: rs_id, mapped_gene, efo_trait, efo_id or accession_id.")
        d = _get("associations", {**filtres, "sort": "p_value", "direction": "asc", "size": n}, dossier_cache)
        return d, _liste(d)[:n]
    if nom == "gwas_studies":
        acc = (entree.get("accession_id") or "").strip()
        if acc:
            d = _get(f"studies/{urllib.parse.quote(acc)}", {}, dossier_cache)
            return d, _liste(d)[:1]
        params = {"efo_trait": entree.get("efo_trait"), "disease_trait": entree.get("disease_trait"), "size": n}
        if not params["efo_trait"] and not params["disease_trait"]:
            raise ValueError("Give efo_trait, disease_trait or accession_id.")
        d = _get("studies", params, dossier_cache)
        return d, _liste(d)[:n]
    raise ValueError(f"Unknown tool {nom}")


def executer(nom: str, entree: dict, journal: list | None = None,
             dossier_cache: str | Path | None = "~/immuno-data") -> tuple[str, bool]:
    """Exécute un outil demandé par Claude. Renvoie (texte JSON pour Claude, erreur ?).
    Chaque appel est noté dans `journal` pour l'afficher sous la réponse."""
    note = {"outil": nom, "entree": dict(entree)}
    try:
        brut, elements = _appel(nom, entree or {}, dossier_cache)
        resultat = {"total_in_catalog": _total(brut), "returned": len(elements),
                    "results": [_alleger(e) for e in elements]}
        texte = json.dumps(resultat, ensure_ascii=False, separators=(",", ":"))
        if len(texte) > MAX_CARACTERES:
            texte = texte[:MAX_CARACTERES] + " …(truncated)"
        note.update(nb=len(elements), total=_total(brut))
        erreur = False
    except urllib.error.HTTPError as e:
        texte, erreur = f"GWAS Catalog HTTP error {e.code}: {e.reason}", True
        note["erreur"] = texte
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        texte, erreur = f"GWAS Catalog unreachable: {e}", True
        note["erreur"] = texte
    except (ValueError, json.JSONDecodeError) as e:
        texte, erreur = str(e), True
        note["erreur"] = texte
    if journal is not None:
        journal.append(note)
    return texte, erreur


def etudes_citees(texte: str) -> list[str]:
    """Accessions GCST citées dans la réponse, dans l'ordre, sans doublon."""
    vues: list[str] = []
    for acc in re.findall(r"GCST\d+", texte):
        if acc not in vues:
            vues.append(acc)
    return vues
