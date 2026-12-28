"""Les deux appels à Claude : traduire la question en mots-clés anglais, puis répondre en français."""

from __future__ import annotations

import base64
import os
import re
from typing import Iterator

import anthropic

import gwas
from recherche import Index, Morceau, est_code, nom_figure
from vecteurs import fusion_rrf

MODELE = "claude-opus-5-5"
# Prix de MODELE en dollars par million de tokens (entrée, sortie), pour afficher le coût.
PRIX_ENTREE, PRIX_SORTIE = 4.0, 20.0
# Titre du livre cité dans les réponses (réglable dans la page ou avec la variable RAG_TITRE).
TITRE_DEFAUT = os.environ.get("RAG_TITRE", "Janeway's Immunobiology, Tenth Edition, by Kenneth Murphy, Casey Weaver, Leslie Berg")
# Si Claude refuse une demande (filtres de sécurité), l'API réessaie toute seule avec un autre modèle.
BETAS = ["server-side-fallback-2026-07-01"]

CONSIGNE_REQUETE = (
    "You prepare searches in biology textbooks (immunology, cell biology) written in English. The question is often "
    "written in French. Reply with exactly TWO lines and nothing else:\n"
    "line 1: the question translated into natural English (for a semantic search engine);\n"
    "line 2: 5 to 20 English keywords (technical terms, synonyms, molecule names, "
    "abbreviations spelled out and abbreviated) for a keyword search engine."
)

CONSIGNE_REPONSE = """Tu es un assistant pédagogique en biologie. Tu réponds en {langue}, \
uniquement à partir des extraits {des_livres} fournis ci-dessous \
(en anglais). Quand tu parles d'un livre, nomme-le par son titre court (sans l'édition ni les auteurs), \
jamais « le manuel » ; donne la référence complète seulement si on te la demande.{plusieurs}

Les images de certaines figures sont jointes : lis-les (schémas, tableaux, graphiques) \
et sers-t'en pour répondre, en plus de leur légende.

Règles :
- Appuie chaque affirmation sur les extraits et cite la source entre crochets : \
[section 15-3] pour un paragraphe, [Fig. 16.7] pour une figure, [Table 1.1] pour un tableau, [Panel 2.1] pour un Panel, [Plot 2.91] pour un graphique, \
[Glossary: opsonization] \
pour une entrée du glossaire, en reprenant exactement \
le numéro indiqué dans l'attribut source de l'extrait (les extraits peuvent venir de plusieurs chapitres).{sigles}
- Si les extraits ne suffisent pas pour répondre, dis-le clairement plutôt que d'inventer.
{termes}- Réponse claire et structurée, sans introduction inutile.

Pour aller plus loin : à la toute fin, après ta réponse, écris une ligne contenant \
uniquement @@SUIVI@@, puis exactement 3 questions de suivi courtes, une par ligne, \
commençant par « - », dans la même langue que ta réponse. Elles prolongent la question \
(approfondir un mécanisme, comparer, voir une application) et le livre doit pouvoir y répondre. \
N'écris rien après ces 3 questions."""

MARQUEUR_SUIVI = "@@SUIVI@@"


def client(cle_api: str | None = None) -> anthropic.Anthropic:
    # Sans clé fournie, le SDK lit ANTHROPIC_API_KEY (ou la connexion « ant auth login »).
    return anthropic.Anthropic(api_key=cle_api) if cle_api else anthropic.Anthropic()


def _texte(reponse) -> str:
    return "".join(b.text for b in reponse.content if b.type == "text").strip()


def compter(usage: dict | None, u) -> None:
    """Ajoute les tokens d'un appel (u = reponse.usage) au total `usage` (entree, sortie).
    Avec le cache de prompt, les tokens relus du cache coûtent 10 % du prix normal et ceux
    écrits dans le cache 125 % : `entree_facturee` est l'équivalent en tokens au prix normal."""
    if usage is not None and u is not None:
        normal = u.input_tokens or 0
        ecrit = getattr(u, "cache_creation_input_tokens", 0) or 0
        lu = getattr(u, "cache_read_input_tokens", 0) or 0
        usage["entree"] = usage.get("entree", 0) + normal + ecrit + lu
        usage["entree_facturee"] = usage.get("entree_facturee", 0) + normal + 1.25 * ecrit + 0.1 * lu
        usage["sortie"] = usage.get("sortie", 0) + (u.output_tokens or 0)


def requete_anglaise(cl: anthropic.Anthropic, question: str, usage: dict | None = None) -> str:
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
    compter(usage, r.usage)
    if r.stop_reason == "refusal":
        return question
    return _texte(r) or question


def contexte(trouves: list[Morceau], langue: str = "Français", titres: dict[str, str] | None = None) -> str:
    """titres : sigle → titre court de chaque livre (""= livre principal). Si les extraits viennent
    de plusieurs livres, chaque extrait porte un attribut livre."""
    plusieurs = titres is not None and len({m.livre for m in trouves if m.type != "glossaire"}) > 1
    blocs = []
    for m in trouves:
        livre = f" livre=\"{titres.get(m.livre, m.livre)}\"" if plusieurs and m.type != "glossaire" else ""
        if m.type == "figure":
            blocs.append(f"<extrait source=\"{m.figure}\"{livre}>\n{m.texte}\n</extrait>")
        elif m.type == "glossaire":
            blocs.append(f"<extrait source=\"{m.id}\">\n{m.texte}\n</extrait>")
        else:
            p = f"{m.livre} " if m.livre else ""
            num = m.id.rsplit("#", 1)[0][len(p):]
            # Étiquette de citation dans la langue de la réponse : [chapitre 16] / [Chapter 16].
            mot_chapitre = "Chapter" if langue == "English" else "chapitre"
            src = f"{p}section {num}" if "-" in num else f"{p}{mot_chapitre} {m.chapitre}"
            blocs.append(f"<extrait source=\"{src}\"{livre} titre=\"{m.section}\">\n{m.texte}\n</extrait>")
    return "\n\n".join(blocs)


# Nombre de passages relus par le reranker (les premiers de la recherche hybride).
CANDIDATS_RERANKER = 40


def _chercher(index: Index, vect, requete: str, k: int, reranker=None) -> list[Morceau]:
    """BM25 seul, ou BM25 + vecteurs fusionnés (RRF) si l'index vectoriel est là,
    puis, si un reranker est donné, reclassement fin des 40 premiers.
    La 1re ligne de la requête (traduction anglaise) sert aux vecteurs et au reranker, tout sert à BM25."""
    bm25 = [m for m, _ in index.chercher(requete, max(k, 30))]
    phrase = requete.splitlines()[0] if requete.strip() else requete
    if vect is None:
        candidats = bm25
    else:
        sens = [m for m, _ in vect.chercher(phrase, max(k, 30))]
        candidats = fusion_rrf(bm25, sens, k=CANDIDATS_RERANKER if reranker else k)
    if reranker is not None:
        return reranker.reclasser(phrase, candidats[:CANDIDATS_RERANKER], k)
    return candidats[:k]


def comparer(index: Index, vect, requete: str, k: int = 8, reranker=None) -> dict[str, list[Morceau]]:
    """Mode « Comparer » (sans appel à Claude) : les k meilleurs morceaux trouvés par BM25 seul,
    par les vecteurs seuls, par la recherche hybride et (si reranker) après reranker."""
    bm25 = [m for m, _ in index.chercher(requete, max(k, 30))]
    phrase = requete.splitlines()[0] if requete.strip() else requete
    sens = [m for m, _ in vect.chercher(phrase, max(k, 30))] if vect is not None else []
    res = {"bm25": bm25[:k], "vecteurs": sens[:k],
           "hybride": fusion_rrf(bm25, sens, k=k) if sens else bm25[:k]}
    if reranker is not None:
        candidats = fusion_rrf(bm25, sens, k=CANDIDATS_RERANKER) if sens else bm25
        res["reranker"] = reranker.reclasser(phrase, candidats[:CANDIDATS_RERANKER], k)
    return res


def rechercher(index: Index, requete: str, k: int = 8,
               glossaire: Index | None = None, k_glossaire: int = 3,
               vect=None, vect_glossaire=None, reranker=None) -> list[Morceau]:
    """Les k meilleurs morceaux, + la légende des figures citées dans les paragraphes retenus,
    + les k_glossaire meilleures entrées du glossaire (cherchées à part : ces entrées courtes
    prendraient sinon la place des paragraphes du livre)."""
    trouves = _chercher(index, vect, requete, k, reranker)
    if glossaire is not None:
        trouves += _chercher(glossaire, vect_glossaire, requete, k_glossaire)
    deja = {m.id for m in trouves}
    legendes = {m.figure: m for m in index.morceaux if m.type == "figure"}
    for m in list(trouves):
        for fig in m.figures_citees:
            if fig in legendes and fig not in deja:
                trouves.append(legendes[fig])
                deja.add(fig)
    return trouves


LANGUES = {"Français": "français", "English": "anglais"}


def consigne_reponse(langue: str = "Français", titre: str = TITRE_DEFAUT,
                     autres_livres: dict[str, str] | None = None) -> str:
    """autres_livres : sigle → titre complet des autres livres présents dans les extraits."""
    autres = autres_livres or {}
    titres = [titre] + list(autres.values())
    if len(titres) == 1:
        des_livres = f"du livre « {titre} »"
    else:
        des_livres = "des livres " + ", ".join(f"« {t} »" for t in titres[:-1]) + f" et « {titres[-1]} »"
    plusieurs = ("\nChaque extrait indique son livre (attribut livre) : quand tu croises plusieurs livres, "
                 "dis de quel livre vient chaque information.") if autres else ""
    sigles = "".join(
        f"\n- Les extraits de « {t} » ont une source qui commence par « {s} » : garde ce préfixe dans "
        f"la citation, ex. [{s} section 12-3] ou [{s} Fig. 12.3]." for s, t in autres.items())
    commun = dict(titre=titre, des_livres=des_livres, plusieurs=plusieurs, sigles=sigles)
    if langue == "English":
        return CONSIGNE_REPONSE.format(
            **commun,
            langue="anglais (write the whole answer in English, whatever the language of the question)",
            termes="")
    return CONSIGNE_REPONSE.format(
        **commun,
        langue="français",
        termes="- Garde les termes techniques anglais entre parenthèses quand c'est utile "
               "(ex. « vaccins conjugués (conjugate vaccines) »).\n")


def figures_a_joindre(trouves: list[Morceau], nb_images: int) -> list[Morceau]:
    """Les figures dont on envoie les images à Claude, dans l'ordre de pertinence : au plus nb_images
    images en tout (un Panel en a plusieurs ; il passe quand même s'il est le premier retenu)."""
    choisies, total = [], 0
    for m in trouves:
        if m.type != "figure" or not m.images:
            continue
        if choisies and total + len(m.images) > nb_images:
            continue
        if total >= nb_images:
            break
        choisies.append(m)
        total += len(m.images)
    return choisies


# Nombre maximal d'allers-retours avec les outils GWAS avant d'obliger Claude à répondre.
MAX_TOURS_OUTILS = 5


def repondre(cl: anthropic.Anthropic, question: str, trouves: list[Morceau],
             langue: str = "Français", nb_images: int = 4,
             titre: str = TITRE_DEFAUT, suivi: list[str] | None = None,
             usage: dict | None = None, appels_gwas: list | None = None,
             dossier_cache: str = "~/immuno-data", coloc=None,
             livres: dict | None = None) -> Iterator[str]:
    """Renvoie la réponse morceau par morceau (affichage progressif), en français ou en anglais.

    Les questions « pour aller plus loin », écrites par Claude après le marqueur @@SUIVI@@
    dans le même appel (pas de coût en plus), ne sont pas affichées : elles sont mises dans `suivi`.

    Si `appels_gwas` est une liste, Claude peut interroger le GWAS Catalog (outils de gwas.py) ;
    chaque appel y est noté. Si `coloc` (tableau TenK10K, voir tenk10k.py) est donné en plus,
    Claude peut aussi consulter les colocalisations eQTL × traits. Le début du message (images + extraits) est alors mis en cache,
    pour que les allers-retours avec les outils coûtent peu.

    `livres` : sigle → Livre (recherche.Livre) des autres livres que le livre principal.
    """
    livres = livres or {}
    presents = {m.livre for m in trouves if m.livre and m.livre in livres}
    autres = {s: livres[s].titre for s in sorted(presents)}
    titres_courts = {"": titre.split(",")[0], **{s: livres[s].court for s in presents}}
    avec_gwas = appels_gwas is not None
    contenu: list[dict] = []
    # Images des figures retrouvées (les plus pertinentes d'abord), dans la limite fixée.
    for m in figures_a_joindre(trouves, nb_images):
        for i, image in enumerate(m.images, 1):
            partie = f" ({i}/{len(m.images)})" if len(m.images) > 1 else ""
            contenu.append({"type": "text", "text": f"Image : {m.figure}{partie}"})
            contenu.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png",
                "data": base64.standard_b64encode(image.read_bytes()).decode()}})
    bloc = {"type": "text", "text":
            f"<extraits>\n{contexte(trouves, langue, titres_courts)}\n</extraits>\n\nQuestion : {question}"}
    if avec_gwas:
        bloc["cache_control"] = {"type": "ephemeral"}
    contenu.append(bloc)
    messages: list[dict] = [{"role": "user", "content": contenu}]
    outils = list(gwas.OUTILS) if avec_gwas else []
    systeme = consigne_reponse(langue, titre, autres) + (gwas.CONSIGNE if avec_gwas else "")
    if avec_gwas and coloc is not None:
        import tenk10k
        outils.append(tenk10k.OUTIL)
        systeme += tenk10k.CONSIGNE
    import resultats_smr
    noms_smr = resultats_smr.analyses(dossier_cache) if avec_gwas else []
    if noms_smr:
        outils.append(resultats_smr.outil(noms_smr))
        systeme += resultats_smr.CONSIGNE
    fin = {}

    def textes() -> Iterator[str]:
        for tour in range(MAX_TOURS_OUTILS + 1):
            options = {}
            if avec_gwas:
                options["tools"] = outils
                if tour == MAX_TOURS_OUTILS:
                    options["tool_choice"] = {"type": "none"}
            ecrit = False
            with cl.beta.messages.stream(
                model=MODELE,
                max_tokens=16000,
                betas=BETAS,
                fallbacks="default",
                output_config={"effort": "medium"},
                system=systeme,
                messages=messages,
                **options,
            ) as flux:
                for t in flux.text_stream:
                    ecrit = ecrit or bool(t.strip())
                    yield t
                final = flux.get_final_message()
            compter(usage, final.usage)
            fin["message"] = final
            if final.stop_reason != "tool_use":
                return
            # Claude demande des données GWAS : on les lui donne et on continue.
            messages.append({"role": "assistant", "content": final.content})
            resultats = []
            for b in final.content:
                if b.type == "tool_use":
                    if b.name == "smr_results":
                        texte, erreur = resultats_smr.executer(dossier_cache, b.input), False
                        appels_gwas.append({"outil": b.name, "entree": dict(b.input),
                                            "nb": max(0, len(texte.splitlines()) - 2)})
                    elif b.name == "tenk10k_coloc":
                        texte, erreur = tenk10k.executer(coloc, b.input), False
                        appels_gwas.append({"outil": b.name, "entree": dict(b.input),
                                            "nb": 0 if texte.startswith("No ") else len(texte.splitlines()) - 1})
                    else:
                        texte, erreur = gwas.executer(b.name, b.input, appels_gwas, dossier_cache)
                    resultats.append({"type": "tool_result", "tool_use_id": b.id,
                                      "content": texte, "is_error": erreur})
            messages.append({"role": "user", "content": resultats})
            if ecrit:
                yield "\n\n"

    yield from _sans_suivi(textes(), suivi if suivi is not None else [])
    final = fin.get("message")
    if final is not None and final.stop_reason == "refusal":
        yield ("\n\n_(Claude declined to answer this question.)_" if langue == "English"
               else "\n\n_(Claude a refusé de répondre à cette question.)_")


def _sans_suivi(textes: Iterator[str], suivi: list[str]) -> Iterator[str]:
    """Laisse passer le texte jusqu'au marqueur, puis range les questions de suivi dans `suivi`."""
    tampon, apres, vu = "", "", False
    for t in textes:
        if vu:
            apres += t
            continue
        tampon += t
        i = tampon.find(MARQUEUR_SUIVI)
        if i >= 0:
            vu = True
            yield tampon[:i].rstrip()
            apres = tampon[i + len(MARQUEUR_SUIVI):]
            tampon = ""
        elif len(tampon) > len(MARQUEUR_SUIVI):
            # On garde la fin en réserve au cas où le marqueur arrive coupé en deux.
            garde = len(MARQUEUR_SUIVI)
            yield tampon[:-garde]
            tampon = tampon[-garde:]
    if not vu:
        yield tampon
    for ligne in apres.splitlines():
        q = re.sub(r"^\s*(?:[-•*]|\d+[.)])\s*", "", ligne).strip()
        if q:
            suivi.append(q)
    del suivi[3:]


def figures_citees(reponse: str, sigles: list[str] | tuple = ()) -> list[str]:
    """Les figures citées dans la réponse : « Fig. 16.7 » (livre principal) ou « MBoC Fig. 12.3 »."""
    prefixe = r"(?:\b(" + "|".join(map(re.escape, sigles)) + r")\s+)?" if sigles else r"()"
    vues = []
    for sigle, genre, chap, num in re.findall(prefixe + r"(Figs?\.|Tables?|Panels?|Plots?)\s*(\d+)[.–](\d+)", reponse):
        nom = f"{sigle + ' ' if sigle else ''}{nom_figure(genre, chap, num)}"
        if nom not in vues:
            vues.append(nom)
    return vues


CONSIGNE_RESUME = """Tu es un assistant pédagogique en biologie. On te donne le texte complet \
d'un chapitre de {titre} (en anglais), avec les légendes de ses figures.
Écris un résumé complet et structuré du chapitre, en {langue} :
- commence par 2 ou 3 phrases qui donnent l'idée générale du chapitre ;
- puis une partie par grande section, avec des titres courts et des puces ;
- garde les notions, mécanismes, molécules et exemples importants, sans rien inventer ;
- cite les sections entre crochets, ex. [section 16-7], et les figures utiles, ex. [Fig. 16.7] ;
- termine par 5 à 8 « points clés » à retenir.
{termes}Ne dis jamais « le manuel » : quand tu parles du livre, cite son titre court \
({court})."""

# Nombre moyen de tokens par mot pour un texte scientifique anglais (estimation avant envoi).
TOKENS_PAR_MOT = 1.4
# Le code compte bien plus de tokens par mot (« sc.pp.neighbors(adata,n_pcs=40) ») : on part de ses caractères.
CARACTERES_PAR_TOKEN_CODE = 3
SORTIE_ESTIMEE = 3000


def estimer_tokens(texte: str) -> int:
    """Estimation du nombre de tokens d'un passage du livre, code compris."""
    parties = texte.split("\n\n")
    prose = sum(len(t.split()) for t in parties if not est_code(t))
    code = sum(len(t) for t in parties if est_code(t))
    return int(prose * TOKENS_PAR_MOT + code / CARACTERES_PAR_TOKEN_CODE)


def estimer_cout(texte: str) -> tuple[int, float]:
    """Estimation (tokens d'entrée, coût en dollars) d'un résumé, avant l'appel."""
    entree = int(len(texte.split()) * TOKENS_PAR_MOT) + 500
    return entree, cout(entree, SORTIE_ESTIMEE)


def cout(entree: int, sortie: int) -> float:
    return (entree * PRIX_ENTREE + sortie * PRIX_SORTIE) / 1_000_000


def resumer_chapitre(cl: anthropic.Anthropic, chapitre: str, texte: str,
                     langue: str = "Français", titre: str = TITRE_DEFAUT,
                     usage: dict | None = None) -> Iterator[str]:
    """Envoie le chapitre entier à Claude et renvoie le résumé morceau par morceau.
    Les tokens réellement utilisés sont mis dans `usage` (entree, sortie)."""
    if langue == "English":
        lang, termes = "anglais (write the whole summary in English)", ""
    else:
        lang = "français"
        termes = ("- Garde les termes techniques anglais entre parenthèses quand c'est utile "
                  "(ex. « vaccins conjugués (conjugate vaccines) »).\n")
    with cl.beta.messages.stream(
        model=MODELE,
        max_tokens=16000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "medium"},
        system=CONSIGNE_RESUME.format(titre=titre, court=titre.split(",")[0], langue=lang, termes=termes),
        messages=[{"role": "user", "content":
                   f"<chapitre numero=\"{chapitre}\">\n{texte}\n</chapitre>\n\n"
                   f"Résume ce chapitre {chapitre}."}],
    ) as flux:
        yield from flux.text_stream
        final = flux.get_final_message()
    compter(usage, final.usage)
    if final.stop_reason == "refusal":
        yield ("\n\n_(Claude declined to summarize this chapter.)_" if langue == "English"
               else "\n\n_(Claude a refusé de résumer ce chapitre.)_")


# ---------------------------------------------------------------------------
# Quiz : Claude pose des questions sur quelques sections, puis corrige les réponses de l'étudiant.

CONSIGNE_QUIZ = """Tu es un enseignant de biologie qui prépare un petit contrôle de révision. \
On te donne des sections de {titre} (en anglais), avec les légendes de leurs figures \
et parfois les images de ces figures.
Écris exactement {nb} questions en {langue}, tirées UNIQUEMENT de ces extraits :
- des questions qui vérifient la compréhension (mécanismes, rôles, comparaisons, « pourquoi »), \
pas seulement des définitions ; mélange les niveaux (facile → plus difficile) ;
- chaque question doit avoir une réponse courte (2 à 5 phrases) qu'on trouve dans les extraits ;
- si une figure s'y prête, pose une question sur la figure (ce qu'elle montre, comment la lire) et indique-la ;
{termes}Réponds UNIQUEMENT par un tableau JSON, sans texte autour, de la forme :
[{{"question": "…", "attendu": "les points clés de la bonne réponse, en {langue}", \
"sources": ["{p}section 1-3"], "figure": "{p}Fig. 1.12" ou null}}]
Dans "sources" et "figure", reprends exactement les numéros de l'attribut source des extraits."""

CONSIGNE_CORRECTION = """Tu es un enseignant de biologie bienveillant mais exigeant. Tu corriges \
les réponses d'un étudiant à un petit contrôle sur {titre}, en {langue}, \
uniquement à partir des extraits fournis (en anglais).
Pour chaque question, dans l'ordre :
- un titre « Question N » suivi d'une note : ✅ juste, 🟡 partielle, ❌ fausse ou absente ;
- ce qui est juste, ce qui manque ou est faux, en peu de mots ;
- la bonne réponse, courte, en citant la source entre crochets, en reprenant exactement l'attribut source \
de l'extrait, ex. [{p}section 1-3] ou [{p}Fig. 1.12].
{termes}Termine par une ligne « Score : X / {nb} » (une réponse partielle compte 0,5 ; écris 0.5 en anglais) \
et 2 ou 3 conseils de révision (sections ou figures à relire). \
Ne dis jamais « le manuel » : nomme le livre par son titre court ({court})."""


def _langue_quiz(langue: str) -> tuple[str, str]:
    if langue == "English":
        return "anglais (write everything in English)", ""
    return "français", ("- garde les termes techniques anglais entre parenthèses quand c'est utile "
                        "(ex. « vaccins conjugués (conjugate vaccines) »).\n")


def _contenu_quiz(extraits: list[Morceau], langue: str, nb_images: int, fin: str) -> list[dict]:
    """Images des figures (au plus nb_images), puis les extraits, puis la demande."""
    contenu: list[dict] = []
    for m in figures_a_joindre(extraits, nb_images):
        for i, image in enumerate(m.images, 1):
            partie = f" ({i}/{len(m.images)})" if len(m.images) > 1 else ""
            contenu.append({"type": "text", "text": f"Image : {m.figure}{partie}"})
            contenu.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png",
                "data": base64.standard_b64encode(image.read_bytes()).decode()}})
    contenu.append({"type": "text", "text": f"<extraits>\n{contexte(extraits, langue)}\n</extraits>\n\n{fin}"})
    return contenu


def lire_questions(texte: str) -> list[dict]:
    """Le tableau JSON écrit par Claude (on tolère du texte ou des ``` autour)."""
    import json
    debut, fin = texte.find("["), texte.rfind("]")
    if debut < 0 or fin <= debut:
        return []
    try:
        brut = json.loads(texte[debut:fin + 1])
    except json.JSONDecodeError:
        return []
    questions = []
    for q in brut if isinstance(brut, list) else []:
        if isinstance(q, dict) and str(q.get("question", "")).strip():
            questions.append({"question": str(q["question"]).strip(),
                              "attendu": str(q.get("attendu") or "").strip(),
                              "sources": [str(s) for s in q.get("sources") or []],
                              "figure": str(q["figure"]).strip() if q.get("figure") else None})
    return questions


def poser_questions(cl: anthropic.Anthropic, extraits: list[Morceau], nb: int = 5,
                    langue: str = "Français", titre: str = TITRE_DEFAUT, sigle: str = "",
                    nb_images: int = 4, usage: dict | None = None) -> list[dict]:
    """Claude écrit `nb` questions sur les extraits (sections choisies + légendes de leurs figures).
    Chaque question : {question, attendu, sources, figure}. Liste vide si Claude refuse."""
    lang, termes = _langue_quiz(langue)
    p = f"{sigle} " if sigle else ""
    r = cl.beta.messages.create(
        model=MODELE,
        max_tokens=8000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "medium"},
        system=CONSIGNE_QUIZ.format(titre=titre, nb=nb, langue=lang, termes=termes, p=p),
        messages=[{"role": "user", "content": _contenu_quiz(
            extraits, langue, nb_images, f"Écris les {nb} questions du contrôle.")}],
    )
    compter(usage, r.usage)
    if r.stop_reason == "refusal":
        return []
    return lire_questions(_texte(r))[:nb]


def corriger_quiz(cl: anthropic.Anthropic, extraits: list[Morceau], questions: list[dict],
                  reponses: list[str], langue: str = "Français", titre: str = TITRE_DEFAUT,
                  sigle: str = "", usage: dict | None = None) -> Iterator[str]:
    """Corrige les réponses de l'étudiant, morceau par morceau (affichage progressif).
    Les images ne sont pas renvoyées (la réponse attendue, écrite avec elles, suffit) : ça coûte moins."""
    lang, termes = _langue_quiz(langue)
    p = f"{sigle} " if sigle else ""
    copie = "\n\n".join(
        f"<question numero=\"{i}\">\n{q['question']}\n"
        f"<reponse_attendue>{q.get('attendu', '')}</reponse_attendue>\n"
        f"<sources>{', '.join(q.get('sources') or [])}{', ' + q['figure'] if q.get('figure') else ''}</sources>\n"
        f"<reponse_etudiant>{(r or '').strip() or '(pas de réponse)'}</reponse_etudiant>\n</question>"
        for i, (q, r) in enumerate(zip(questions, reponses), 1))
    with cl.beta.messages.stream(
        model=MODELE,
        max_tokens=8000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "medium"},
        system=CONSIGNE_CORRECTION.format(titre=titre, court=titre.split(",")[0], langue=lang,
                                          termes=termes, p=p, nb=len(questions)),
        messages=[{"role": "user", "content": _contenu_quiz(
            extraits, langue, 0, f"<copie>\n{copie}\n</copie>\n\nCorrige cette copie.")}],
    ) as flux:
        yield from flux.text_stream
        final = flux.get_final_message()
    compter(usage, final.usage)
    if final.stop_reason == "refusal":
        yield ("\n\n_(Claude declined to grade these answers.)_" if langue == "English"
               else "\n\n_(Claude a refusé de corriger ces réponses.)_")


# ---------------------------------------------------------------------------
# Traduction d'une section dans l'onglet Lire : seulement ce qu'on demande, enregistrée ensuite.

CONSIGNE_TRADUCTION = """Tu es un traducteur scientifique spécialisé en biologie (immunologie, biologie cellulaire). \
Tu traduis en français une section de {titre}.
- Traduis TOUT, fidèlement, paragraphe par paragraphe : ne résume pas, n'ajoute rien, ne commente pas.
- Garde les noms de gènes, de protéines, de molécules et les sigles tels quels (CD4, MHC class II, IL-7R…), \
ou leur forme française usuelle quand elle existe (CMH de classe II).
- À la première apparition d'un terme technique, mets le terme anglais entre parenthèses quand c'est utile \
(ex. « vaccins conjugués (conjugate vaccines) »).
- Garde les renvois tels quels : « Fig. 16.7 », « Section 16-7 », numéros, unités.
Réponds UNIQUEMENT avec les balises reçues, dans le même ordre, chacune avec sa traduction :
<titre>…</titre>, puis un <p n="…">…</p> par paragraphe, puis un <legende fig="…">…</legende> par légende."""

# Le français est un peu plus long que l'anglais : ~1,3 token écrit par token lu.
RAPPORT_SORTIE_TRADUCTION = 1.3


def estimer_traduction(textes: list[str]) -> tuple[int, int, float]:
    """Estimation (tokens envoyés, tokens écrits, coût en dollars) de la traduction de ces textes."""
    mots = sum(len(t.split()) for t in textes)
    lus = int(mots * TOKENS_PAR_MOT)
    sortie = int(lus * RAPPORT_SORTIE_TRADUCTION) + 50
    return lus + 400, sortie, cout(lus + 400, sortie)


def traduire_section(cl: anthropic.Anthropic, section: str, paragraphes: list[str], legendes: dict[str, str],
                     titre: str = TITRE_DEFAUT, usage: dict | None = None) -> dict | None:
    """Traduit en français le titre, les paragraphes et les légendes d'une section.
    Renvoie {titre, paragraphes, legendes}, ou None si Claude refuse ou ne renvoie rien d'utilisable.
    Un paragraphe ou une légende manquant dans la réponse reste en anglais."""
    contenu = (f"<titre>{section}</titre>\n"
               + "".join(f'<p n="{i}">{p}</p>\n' for i, p in enumerate(paragraphes, 1))
               + "".join(f'<legende fig="{f}">{t}</legende>\n' for f, t in legendes.items()))
    with cl.beta.messages.stream(
        model=MODELE,
        max_tokens=32000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "low"},
        system=CONSIGNE_TRADUCTION.format(titre=titre),
        messages=[{"role": "user", "content": f"{contenu}\nTraduis cette section en français."}],
    ) as flux:
        final = flux.get_final_message()
    compter(usage, final.usage)
    if final.stop_reason == "refusal":
        return None
    texte = _texte(final)
    trad_p = {int(n): t.strip() for n, t in re.findall(r'<p n="(\d+)">(.*?)</p>', texte, re.S)}
    trad_l = {f: t.strip() for f, t in re.findall(r'<legende fig="([^"]+)">(.*?)</legende>', texte, re.S)}
    if paragraphes and not trad_p:
        return None
    m = re.search(r"<titre>(.*?)</titre>", texte, re.S)
    return {"titre": m.group(1).strip() if m else section,
            "paragraphes": [trad_p.get(i, p) for i, p in enumerate(paragraphes, 1)],
            "legendes": {f: trad_l.get(f, t) for f, t in legendes.items()}}
