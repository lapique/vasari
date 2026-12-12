"""Tester la recherche seule, sans clé API (la question doit être en anglais).

  python rag/essai_recherche.py ~/vasari-donnees "conjugate vaccines"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from recherche import Index, charger_chapitres, dossiers_chapitres  # noqa: E402

dossier, question = sys.argv[1], " ".join(sys.argv[2:])
index = Index(charger_chapitres(dossiers_chapitres(dossier)))
for m, score in index.chercher(question, 8):
    print(f"{score:5.1f}  {m.id:12} {m.section[:70]}")
