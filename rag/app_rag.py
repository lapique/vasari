"""Page Streamlit : poser une question sur un chapitre du manuel.

Lancement :  streamlit run rag/app_rag.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import anthropic
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))
from claude_rag import client, figures_citees, repondre, requete_anglaise, rechercher  # noqa: E402
from recherche import Index, charger_chapitre  # noqa: E402

DOSSIER_DEFAUT = os.environ.get("RAG_DONNEES", "~/vasari-donnees/chapitre16")

st.set_page_config(page_title="Questions sur le manuel", page_icon="🧬", layout="wide")
st.title("🧬 Poser une question sur le chapitre")


@st.cache_resource(show_spinner="Construction de l'index…")
def index_du(dossier: str) -> Index:
    return Index(charger_chapitre(dossier))


with st.sidebar:
    st.header("Réglages")
    dossier = st.text_input("Dossier du chapitre", DOSSIER_DEFAUT,
                            help="Le dossier qui contient rag-ch16.txt, rag-legendes-ch16.txt et les images.")
    cle = st.text_input("Clé API Anthropic (facultatif)", type="password",
                        help="Inutile si la variable ANTHROPIC_API_KEY est déjà définie.")
    langue = st.radio("Langue de la réponse", ["Français", "English"], horizontal=True)
    k = st.slider("Nombre d'extraits envoyés à Claude", 3, 15, 8)

try:
    index = index_du(dossier)
except FileNotFoundError as e:
    st.error(f"{e}\n\nVérifiez le chemin du dossier dans la barre de gauche.")
    st.stop()

nb_txt = sum(m.type == "texte" for m in index.morceaux)
nb_fig = sum(m.type == "figure" for m in index.morceaux)
st.caption(f"Index : {nb_txt} morceaux de texte et {nb_fig} légendes de figures.")

question = st.text_input("Votre question (en français ou en anglais)",
                         placeholder="Ex. : Comment fonctionnent les vaccins conjugués ?")

if st.button("Demander", type="primary") and question.strip():
    cl = client(cle or None)
    try:
        with st.spinner("Recherche des passages utiles…"):
            requete = requete_anglaise(cl, question)
            trouves = rechercher(index, requete, k)
        st.caption(f"Recherche effectuée avec : *{requete}*")

        st.subheader("Réponse")
        reponse = st.write_stream(repondre(cl, question, trouves, langue))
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

    # Images des figures citées dans la réponse
    par_nom = {m.figure: m for m in index.morceaux if m.type == "figure"}
    citees = [par_nom[f] for f in figures_citees(reponse) if f in par_nom]
    if citees:
        st.subheader("Figures citées")
        for m in citees:
            if m.image:
                st.image(str(m.image), caption=m.texte)
            else:
                st.markdown(f"**{m.figure}** (image introuvable) : {m.texte}")

    with st.expander("Voir les extraits envoyés à Claude"):
        for m in trouves:
            st.markdown(f"**{m.section if m.type == 'texte' else m.figure}**")
            st.write(m.texte)
