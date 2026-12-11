"""Les deux appels à Claude : traduire la question en mots-clés anglais, puis répondre en français."""

from __future__ import annotations

import re
from typing import Iterator

import anthropic

from recherche import Index, Morceau

MODELE = "claude-opus-5-5"
# Si Claude refuse une demande (filtres de sécurité), l'API réessaie toute seule avec un autre modèle.
BETAS = ["server-side-fallback-2026-07-01"]

CONSIGNE_REQUETE = (
    "You turn a question about an immunology textbook (often written in French) into an English "
    "search query for a keyword search engine. Reply with ONE line of 5 to 20 English keywords "
    "(technical terms, synonyms, molecule names, abbreviations spelled out and abbreviated). "
    "No sentence, no explanation."
)

CONSIGNE_REPONSE = """Tu es un assistant pédagogique en immunologie. Tu réponds en français, \
uniquement à partir des extraits du manuel Janeway's Immunobiology fournis ci-dessous \
(le manuel est en anglais).

Règles :
- Appuie chaque affirmation sur les extraits et cite la source entre crochets : \
[section 16-7] pour un paragraphe, [Fig. 16.7] pour une figure.
- Si les extraits ne suffisent pas pour répondre, dis-le clairement plutôt que d'inventer.
- Garde les termes techniques anglais entre parenthèses quand c'est utile (ex. « vaccins conjugués (conjugate vaccines) »).
- Réponse claire et structurée, sans introduction inutile."""


def client(cle_api: str | None = None) -> anthropic.Anthropic:
    # Sans clé fournie, le SDK lit ANTHROPIC_API_KEY (ou la connexion « ant auth login »).
    return anthropic.Anthropic(api_key=cle_api) if cle_api else anthropic.Anthropic()


def _texte(reponse) -> str:
    return "".join(b.text for b in reponse.content if b.type == "text").strip()


def requete_anglaise(cl: anthropic.Anthropic, question: str) -> str:
    """Le texte est en anglais : on traduit la question en mots-clés pour la recherche."""
    r = cl.beta.messages.create(
        model=MODELE,
        max_tokens=1000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "low"},
        system=CONSIGNE_REQUETE,
        messages=[{"role": "user", "content": question}],
    )
    if r.stop_reason == "refusal":
        return question
    return _texte(r) or question


def contexte(trouves: list[Morceau]) -> str:
    blocs = []
    for m in trouves:
        if m.type == "figure":
            blocs.append(f"<extrait source=\"{m.figure}\">\n{m.texte}\n</extrait>")
        else:
            num = m.section.split(" ")[0]
            src = f"section {num}" if "-" in num else f"chapitre {m.chapitre}"
            blocs.append(f"<extrait source=\"{src}\" titre=\"{m.section}\">\n{m.texte}\n</extrait>")
    return "\n\n".join(blocs)


def rechercher(index: Index, requete: str, k: int = 8) -> list[Morceau]:
    """Les k meilleurs morceaux, + la légende des figures citées dans les paragraphes retenus."""
    trouves = [m for m, _ in index.chercher(requete, k)]
    deja = {m.id for m in trouves}
    legendes = {m.figure: m for m in index.morceaux if m.type == "figure"}
    for m in list(trouves):
        for fig in m.figures_citees:
            if fig in legendes and fig not in deja:
                trouves.append(legendes[fig])
                deja.add(fig)
    return trouves


def repondre(cl: anthropic.Anthropic, question: str, trouves: list[Morceau]) -> Iterator[str]:
    """Renvoie la réponse morceau par morceau (affichage progressif)."""
    message = f"<extraits>\n{contexte(trouves)}\n</extraits>\n\nQuestion : {question}"
    with cl.beta.messages.stream(
        model=MODELE,
        max_tokens=16000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "medium"},
        system=CONSIGNE_REPONSE,
        messages=[{"role": "user", "content": message}],
    ) as flux:
        yield from flux.text_stream
        final = flux.get_final_message()
    if final.stop_reason == "refusal":
        yield "\n\n_(Claude a refusé de répondre à cette question.)_"


def figures_citees(reponse: str) -> list[str]:
    vues = []
    for chap, num in re.findall(r"Figs?\.\s*(\d+)\.(\d+)", reponse):
        nom = f"Fig. {chap}.{num}"
        if nom not in vues:
            vues.append(nom)
    return vues
