"""Recherche vectorielle (« par le sens »), en plus de BM25 (« par les mots »).

Deux modèles d'embedding locaux et gratuits (téléchargés une seule fois, puis tout tourne sur le PC) :
- avec une carte NVIDIA (PyTorch CUDA + sentence-transformers installés) : BAAI/bge-m3
  (multilingue, 1024 dimensions, ~2,3 Go), plus précis ;
- sinon : BAAI/bge-small-en-v1.5 (anglais, 67 Mo, 384 dimensions) via fastembed, sur le processeur.

Les vecteurs des morceaux sont calculés une fois puis gardés sur le disque
(dossier .vecteurs/ dans le dossier des données) pour que les lancements suivants soient rapides.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

try:
    import numpy as np
except ImportError:  # numpy vient avec fastembed ; sans lui, BM25 seul
    np = None

from recherche import Morceau

MODELE_EMBEDDING = "BAAI/bge-small-en-v1.5"   # petit modèle, sur le processeur (fastembed)
MODELE_GPU = "BAAI/bge-m3"                    # grand modèle multilingue, sur la carte graphique


def raison_sans_gpu() -> str:
    """Pourquoi la carte graphique n'est pas utilisable ("" si elle l'est)."""
    try:
        import torch
    except Exception as e:
        return f"PyTorch : {e}"
    try:
        import sentence_transformers  # noqa: F401
    except Exception as e:
        return f"sentence-transformers : {type(e).__name__}: {e}"
    if not torch.cuda.is_available():
        return f"torch {torch.__version__} ne voit pas de carte NVIDIA (CUDA)"
    return ""


def gpu_disponible() -> bool:
    """Vrai si PyTorch voit une carte NVIDIA et que sentence-transformers est installé."""
    return raison_sans_gpu() == ""


def nom_gpu() -> str:
    import torch
    return torch.cuda.get_device_name(0)


def fastembed_disponible() -> bool:
    try:
        from fastembed import TextEmbedding  # noqa: F401
    except ImportError:
        return False
    return True


def disponible() -> bool:
    return np is not None and (fastembed_disponible() or gpu_disponible())


@lru_cache(maxsize=None)
def _modele_fastembed(nom: str):
    from fastembed import TextEmbedding
    return TextEmbedding(nom)


@lru_cache(maxsize=None)
def _modele_gpu(nom: str):
    """Chargé une seule fois (même objet pour les chapitres et le glossaire), en demi-précision
    pour prendre moins de mémoire sur la carte (environ 1,2 Go pour BGE-M3)."""
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(nom, device="cuda").half()
    m.max_seq_length = 1024   # nos morceaux font ~300 mots : inutile d'aller jusqu'à 8192
    return m


class IndexVectoriel:
    """Index « par le sens ». Par défaut : BGE-M3 sur la carte graphique si elle est disponible,
    sinon (ou si son chargement échoue) le petit modèle bge-small sur le processeur.
    Après création : `self.modele_nom` = modèle utilisé, `self.sur_gpu`, `self.repli` = raison du repli."""

    def __init__(self, morceaux: list[Morceau], dossier_cache: str | Path | None = None,
                 modele: str | None = None):
        self.morceaux = morceaux
        self.repli = None
        textes = [f"{m.section}\n{m.texte}" for m in morceaux]
        essais = [modele] if modele else ([MODELE_GPU] if gpu_disponible() else []) + [MODELE_EMBEDDING]
        for i, nom in enumerate(essais):
            try:
                self._preparer(nom, textes, dossier_cache)
                return
            except Exception as e:
                if i == len(essais) - 1:
                    raise
                self.repli = f"{nom} : {e}"

    def _preparer(self, nom: str, textes: list[str], dossier_cache) -> None:
        self.modele_nom = nom
        self.sur_gpu = nom == MODELE_GPU
        cle = hashlib.sha256((nom + "\0" + "\0".join(textes)).encode()).hexdigest()[:16]
        cache = Path(dossier_cache).expanduser() / ".vecteurs" / f"{cle}.npy" if dossier_cache else None
        # Le modèle est chargé même si les vecteurs sont en cache : il sert aussi pour les questions.
        if self.sur_gpu:
            self.modele = _modele_gpu(nom)
        else:
            self.modele = _modele_fastembed(nom)
        if cache and cache.exists():
            self.vecteurs = np.load(cache)
            return
        if self.sur_gpu:
            v = self.modele.encode_document(textes, batch_size=16, convert_to_numpy=True)
        else:
            v = np.array(list(self.modele.passage_embed(textes)))
        self.vecteurs = self._normaliser(np.asarray(v, dtype=np.float32))
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            np.save(cache, self.vecteurs)

    @staticmethod
    def _normaliser(v: np.ndarray) -> np.ndarray:
        return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)

    def _vecteur_requete(self, requete: str) -> np.ndarray:
        if self.sur_gpu:
            # BGE-M3 n'a pas besoin de préfixe pour les questions, et comprend le français.
            v = self.modele.encode_query([requete], convert_to_numpy=True)[0]
        else:
            v = np.array(list(self.modele.query_embed([requete])))[0]
        return self._normaliser(np.asarray(v, dtype=np.float32))

    def chercher(self, requete: str, k: int = 8) -> list[tuple[Morceau, float]]:
        """Les k morceaux les plus proches de la requête (similarité cosinus)."""
        scores = self.vecteurs @ self._vecteur_requete(requete)
        ordre = np.argsort(-scores)[:k]
        return [(self.morceaux[i], float(scores[i])) for i in ordre]


MODELE_RERANKER = "BAAI/bge-reranker-v2-m3"


class Reranker:
    """Reclasse finement une courte liste de passages : le modèle lit la question ET chaque passage
    ensemble (« cross-encoder »), ce qui est plus précis que comparer deux vecteurs calculés à part,
    mais trop lent pour tout le livre. On l'applique donc aux ~40 premiers de la recherche hybride.
    Sur la carte graphique, en demi-précision (environ 1,2 Go)."""

    def __init__(self, modele: str = MODELE_RERANKER):
        from sentence_transformers import CrossEncoder
        self.modele_nom = modele
        self.modele = CrossEncoder(modele, device="cuda", max_length=1024).half()

    def reclasser(self, requete: str, morceaux: list[Morceau], k: int = 8) -> list[Morceau]:
        if not morceaux:
            return []
        paires = [(requete, f"{m.section}\n{m.texte}") for m in morceaux]
        scores = self.modele.predict(paires, batch_size=8, show_progress_bar=False)
        ordre = sorted(range(len(morceaux)), key=lambda i: -float(scores[i]))
        return [morceaux[i] for i in ordre[:k]]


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
