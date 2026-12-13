"""Recherche vectorielle (« par le sens »), en plus de BM25 (« par les mots »).

Modèle d'embedding local et gratuit : BAAI/bge-small-en-v1.5 (anglais, 67 Mo, 384 dimensions),
via la bibliothèque fastembed (pas besoin de PyTorch). Le modèle est téléchargé une seule fois
au premier lancement, puis tout tourne sur le PC : aucun coût.

Les vecteurs des morceaux sont calculés une fois puis gardés sur le disque
(dossier .vecteurs/ dans le dossier des données) pour que les lancements suivants soient rapides.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

try:
    import numpy as np
except ImportError:  # numpy vient avec fastembed ; sans lui, BM25 seul
    np = None

from recherche import Morceau

MODELE_EMBEDDING = "BAAI/bge-small-en-v1.5"


def disponible() -> bool:
    try:
        from fastembed import TextEmbedding  # noqa: F401
    except ImportError:
        return False
    return np is not None


class IndexVectoriel:
    def __init__(self, morceaux: list[Morceau], dossier_cache: str | Path | None = None,
                 modele: str = MODELE_EMBEDDING):
        from fastembed import TextEmbedding

        self.morceaux = morceaux
        self.modele = TextEmbedding(modele)
        textes = [f"{m.section}\n{m.texte}" for m in morceaux]
        cle = hashlib.sha256((modele + "\0" + "\0".join(textes)).encode()).hexdigest()[:16]
        cache = Path(dossier_cache).expanduser() / ".vecteurs" / f"{cle}.npy" if dossier_cache else None
        if cache and cache.exists():
            self.vecteurs = np.load(cache)
        else:
            self.vecteurs = self._normaliser(np.array(list(self.modele.passage_embed(textes))))
            if cache:
                cache.parent.mkdir(parents=True, exist_ok=True)
                np.save(cache, self.vecteurs)

    @staticmethod
    def _normaliser(v: np.ndarray) -> np.ndarray:
        return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)

    def chercher(self, requete: str, k: int = 8) -> list[tuple[Morceau, float]]:
        """Les k morceaux les plus proches de la requête (similarité cosinus)."""
        q = self._normaliser(np.array(list(self.modele.query_embed([requete])))[0])
        scores = self.vecteurs @ q
        ordre = np.argsort(-scores)[:k]
        return [(self.morceaux[i], float(scores[i])) for i in ordre]


def fusion_rrf(*classements: list[Morceau], k: int = 8, c: int = 60) -> list[Morceau]:
    """Reciprocal Rank Fusion : un morceau bien classé par BM25 ou par les vecteurs remonte,
    et encore plus s'il est bien classé par les deux. Score = somme de 1 / (c + rang)."""
    scores: dict[str, float] = {}
    par_id: dict[str, Morceau] = {}
    for classement in classements:
        for rang, m in enumerate(classement, start=1):
            scores[m.id] = scores.get(m.id, 0.0) + 1.0 / (c + rang)
            par_id[m.id] = m
    meilleurs = sorted(scores, key=scores.get, reverse=True)[:k]
    return [par_id[i] for i in meilleurs]
