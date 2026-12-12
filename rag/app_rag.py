"""Page Streamlit : poser une question sur un chapitre du manuel.

Lancement :  streamlit run rag/app_rag.py
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

import anthropic
import streamlit as st
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from claude_rag import client, figures_a_joindre, figures_citees, repondre, requete_anglaise, rechercher  # noqa: E402
from recherche import Index, charger_chapitres, dossiers_chapitres, numero_chapitre  # noqa: E402

DOSSIER_DEFAUT = os.environ.get("RAG_DONNEES", "~/vasari-donnees")

st.set_page_config(page_title="Questions sur le manuel", page_icon="🧬", layout="wide")
st.title("🧬 Poser une question sur le manuel")


@st.cache_resource(show_spinner="Construction de l'index…")
def index_des(dossiers: tuple[str, ...]) -> Index:
    return Index(charger_chapitres(list(dossiers)))


with st.sidebar:
    st.header("Réglages")
    dossier = st.text_input("Dossier des données", DOSSIER_DEFAUT,
                            help="Le dossier qui contient un sous-dossier par chapitre "
                                 "(chapitre15, chapitre16…), chacun avec rag-chXX.txt, "
                                 "rag-legendes-chXX.txt et les images.")
    try:
        disponibles = {f"Chapitre {numero_chapitre(d)}": str(d) for d in dossiers_chapitres(dossier)}
    except FileNotFoundError as e:
        st.error(f"{e}\n\nVérifiez le chemin du dossier.")
        st.stop()
    choisis = st.multiselect("Chapitres où chercher", list(disponibles), default=list(disponibles))
    cle = st.text_input("Clé API Anthropic (facultatif)", type="password",
                        help="Inutile si la variable ANTHROPIC_API_KEY est déjà définie.")
    langue = st.radio("Langue de la réponse", ["Français", "English"], horizontal=True)
    taille = st.slider("Taille des figures (%)", 30, 100, 60, step=10,
                       help="Une image affichée plus petite que sa taille réelle reste nette.")
    nb_images = st.slider("Figures montrées à Claude (images)", 0, 8, 4,
                          help="Claude lit l'image de ces figures en plus de leur légende. "
                               "Chaque image coûte environ 0,1 à 0,3 centime de plus par question.")
    k = st.slider("Nombre d'extraits envoyés à Claude", 3, 15, 8)

if not choisis:
    st.warning("Choisissez au moins un chapitre dans la barre de gauche.")
    st.stop()
index = index_des(tuple(disponibles[c] for c in choisis))

nb_txt = sum(m.type == "texte" for m in index.morceaux)
nb_fig = sum(m.type == "figure" for m in index.morceaux)
st.caption(f"Index ({', '.join(choisis)}) : {nb_txt} morceaux de texte et {nb_fig} légendes de figures.")

question = st.text_input("Votre question (en français ou en anglais)",
                         placeholder="Ex. : Comment fonctionnent les vaccins conjugués ?")

def afficher_image(chemin: Path, largeur: int) -> None:
    """Envoie l'image d'origine au navigateur, qui la réduit lui-même : elle reste nette,
    y compris sur un écran haute résolution (st.image la recompresserait à la taille demandée)."""
    donnees = base64.b64encode(Path(chemin).read_bytes()).decode()
    st.markdown(f'<img src="data:image/png;base64,{donnees}" '
                f'style="width:{largeur}px;max-width:100%;height:auto">', unsafe_allow_html=True)


resultat = st.session_state.get("resultat")

if st.button("Demander", type="primary") and question.strip():
    cl = client(cle or None)
    try:
        with st.spinner("Recherche des passages utiles…"):
            requete = requete_anglaise(cl, question)
            trouves = rechercher(index, requete, k)
        st.caption(f"Recherche effectuée avec : *{requete}*")

        st.subheader("Réponse")
        reponse = st.write_stream(repondre(cl, question, trouves, langue, nb_images))
    except anthropic.AuthenticationError:
        st.error("Clé API refusée. Vérifiez ANTHROPIC_API_KEY ou la clé saisie à gauche.")
        st.stop()
    except anthropic.APIConnectionError:
        st.error("Impossible de joindre l'API d'Anthropic (connexion internet ?).")
        st.stop()
    except anthropic.APIStatusError as e:
        st.error(f"Erreur de l'API ({e.status_code}) : {e.message}")
        st.stop()
    except TypeError:
        st.error("Aucune clé API trouvée. Saisissez-la à gauche ou définissez ANTHROPIC_API_KEY.")
        st.stop()
    # On garde la réponse : changer un réglage (ex. taille des figures) ne la fait pas disparaître.
    resultat = {"requete": requete, "trouves": trouves, "reponse": reponse,
                "images": [m.figure for m in figures_a_joindre(trouves, nb_images)]}
    st.session_state["resultat"] = resultat
elif resultat:
    st.caption(f"Recherche effectuée avec : *{resultat['requete']}*")
    st.subheader("Réponse")
    st.markdown(resultat["reponse"])

if resultat:
    trouves, reponse = resultat["trouves"], resultat["reponse"]

    # Images des figures citées dans la réponse, affichées sans agrandissement (plus nettes)
    par_nom = {m.figure: m for m in index.morceaux if m.type == "figure"}
    citees = [par_nom[f] for f in figures_citees(reponse) if f in par_nom]
    if citees:
        st.subheader("Figures citées")
        for m in citees:
            if m.image:
                largeur_reelle = Image.open(m.image).width
                afficher_image(m.image, max(150, largeur_reelle * taille // 100))
                st.caption(m.texte)
                with st.expander(f"Voir {m.figure} en taille réelle"):
                    st.image(str(m.image), width=largeur_reelle, output_format="PNG")
            else:
                st.markdown(f"**{m.figure}** (image introuvable) : {m.texte}")

    with st.expander("Voir les extraits envoyés à Claude"):
        images = resultat.get("images") or []
        st.caption("Images jointes : " + (", ".join(images) if images else "aucune"))
        for m in trouves:
            st.markdown(f"**{m.section if m.type == 'texte' else m.figure}**")
            st.write(m.texte)
