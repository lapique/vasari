"""Appli de chargement des articles du livre d'immunobiologie.

Lancer :  streamlit run app.py
"""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from articles import TYPES, Depot, lire_fichier, normaliser, valider

st.set_page_config(page_title="RAG immunobiologie : chargement", layout="wide")
depot = Depot(Path(__file__).parent / "data")

st.title("Chargement des articles")

# Message affiché après un rechargement de la page (st.rerun efface les messages).
if "message" in st.session_state:
    st.success(st.session_state.pop("message"))

articles = depot.tous()
nb_p = sum(a["type"] == "paragraphe" for a in articles)
c1, c2, c3 = st.columns(3)
c1.metric("Articles", len(articles))
c2.metric("Paragraphes", nb_p)
c3.metric("Figures", len(articles) - nb_p)

t_import, t_saisie, t_liste, t_export = st.tabs(
    ["Importer un fichier", "Saisir un article", "Parcourir", "Exporter"])

# --- Import -----------------------------------------------------------------
with t_import:
    st.write("Fichier **.json**, **.jsonl** ou **.csv** (voir les exemples dans `exemples/`).")
    fichier = st.file_uploader("Fichier d'articles", type=["json", "jsonl", "csv"])
    images = st.file_uploader("Images des figures (facultatif)", type=["png", "jpg", "jpeg", "gif", "webp"],
                              accept_multiple_files=True)
    remplacer = st.checkbox("Remplacer les articles qui ont le même id", value=True)
    if fichier:
        try:
            lus = lire_fichier(fichier.name, fichier.getvalue())
        except Exception as e:  # noqa: BLE001
            st.error(f"Lecture impossible : {e}")
            lus = []
        if lus:
            erreurs = {i: valider(a) for i, a in enumerate(lus)}
            valides = [a for i, a in enumerate(lus) if not erreurs[i]]
            df = pd.DataFrame(lus)
            df.insert(0, "erreurs", ["; ".join(erreurs[i]) for i in range(len(lus))])
            st.write(f"{len(lus)} articles lus, **{len(valides)} valides**, {len(lus) - len(valides)} en erreur.")
            st.dataframe(df, width="stretch", hide_index=True)
            if st.button(f"Charger les {len(valides)} articles valides", type="primary",
                         disabled=not valides):
                for img in images or []:
                    depot.enregistrer_image(img.name, img.getvalue())
                stats = depot.ajouter(valides, remplacer=remplacer)
                st.session_state["message"] = (f"{stats['ajoutes']} ajoutés, {stats['remplaces']} remplacés, "
                                               f"{stats['ignores']} ignorés.")
                st.rerun()

# --- Saisie manuelle ------------------------------------------------------------
with t_saisie:
    type_ = st.radio("Type d'article", TYPES, horizontal=True)
    with st.form("saisie", clear_on_submit=True):
        col1, col2, col3 = st.columns(3)
        chapitre = col1.text_input("Chapitre *", placeholder="1")
        section = col2.text_input("Section", placeholder="1-3")
        page = col3.text_input("Page(s)", placeholder="12 ou 12-14",
                               help="Une page (12) ou une plage si l'article s'étend sur plusieurs pages (12-14).")
        figure = image = None
        if type_ == "figure":
            figure = st.text_input("Nom de la figure *", placeholder="Figure 1.3")
            texte = st.text_area("Légende *", height=150)
            image = st.file_uploader("Image (facultatif)", type=["png", "jpg", "jpeg", "gif", "webp"])
            figures_citees = ""
        else:
            texte = st.text_area("Texte du paragraphe *", height=250)
            figures_citees = st.text_input("Figures citées (séparées par ;)", placeholder="Figure 1.3; Figure 1.4")
        id_ = st.text_input("Id (laisser vide pour le générer)")
        if st.form_submit_button("Enregistrer", type="primary"):
            a = normaliser({"id": id_, "type": type_, "chapitre": chapitre, "section": section,
                            "page": page or None, "figure": figure, "texte": texte,
                            "figures_citees": figures_citees})
            err = valider(a)
            if err:
                st.error(" ; ".join(err))
            else:
                if image is not None:
                    a["image"] = depot.enregistrer_image(image.name, image.getvalue())
                depot.ajouter([a])
                # Recharger la page pour que les compteurs et l'onglet Parcourir
                # voient le nouvel article (ils sont calculés au début du script).
                st.session_state["message"] = f"Article enregistré ({a['id']}). Il est visible dans l'onglet Parcourir."
                st.rerun()

# --- Parcourir ------------------------------------------------------------------
with t_liste:
    if not articles:
        st.info("Aucun article chargé pour l'instant.")
    else:
        df = pd.DataFrame(articles)
        f1, f2, f3 = st.columns(3)
        ftype = f1.multiselect("Type", TYPES, default=list(TYPES))
        chapitres = sorted(df["chapitre"].dropna().unique(), key=lambda c: (len(c), c))
        fchap = f2.multiselect("Chapitre", chapitres)
        recherche = f3.text_input("Rechercher dans le texte")
        vue = df[df["type"].isin(ftype)]
        if fchap:
            vue = vue[vue["chapitre"].isin(fchap)]
        if recherche:
            vue = vue[vue["texte"].str.contains(recherche, case=False, na=False)]
        st.write(f"{len(vue)} articles")
        st.dataframe(vue, width="stretch", hide_index=True)

        st.subheader("Voir ou supprimer un article")
        # Résumés construits à partir des articles d'origine, pas des lignes pandas :
        # pandas remplace les champs vides par NaN (un nombre), ce qui faisait planter.
        par_id = {x["id"]: x for x in articles}

        def resume(x: dict) -> str:
            libelle = x.get("figure") or x.get("texte") or ""
            return f"{x['id']} : {str(libelle)[:70]}"

        resumes = {i: resume(par_id[i]) for i in vue["id"] if i in par_id}
        choix = st.selectbox("Choisir un article", list(resumes), format_func=resumes.get)
        if choix:
            a = par_id[choix]
            st.json(a)
            if a.get("image") and (depot.dossier / a["image"]).exists():
                st.image(str(depot.dossier / a["image"]), caption=a.get("figure"))
            if st.session_state.get("a_confirmer") != choix:
                if st.button("🗑️ Supprimer cet article", key="suppr"):
                    st.session_state["a_confirmer"] = choix
                    st.rerun()
            else:
                st.warning(f"Supprimer définitivement l'article **{choix}** ?")
                oui, non = st.columns(2)
                if oui.button("Oui, supprimer", type="primary", key="suppr_oui"):
                    depot.supprimer([choix])
                    st.session_state.pop("a_confirmer", None)
                    st.session_state["message"] = f"Article {choix} supprimé."
                    st.rerun()
                if non.button("Annuler", key="suppr_non"):
                    st.session_state.pop("a_confirmer", None)
                    st.rerun()

        with st.expander("Supprimer plusieurs articles d'un coup"):
            a_suppr = st.multiselect("Cocher les articles à supprimer", list(resumes),
                                     format_func=resumes.get)
            confirme = st.checkbox("Je confirme la suppression", disabled=not a_suppr)
            if st.button(f"Supprimer les {len(a_suppr)} articles cochés",
                         disabled=not (a_suppr and confirme), key="suppr_plusieurs"):
                n = depot.supprimer(a_suppr)
                st.session_state["message"] = f"{n} articles supprimés."
                st.rerun()

# --- Export ---------------------------------------------------------------------
with t_export:
    st.write("Le fichier `data/articles.jsonl` est la source pour l'étape d'indexation du RAG.")
    jsonl = "".join(json.dumps(a, ensure_ascii=False) + "\n" for a in articles)
    st.download_button("Télécharger articles.jsonl", jsonl, "articles.jsonl", "application/jsonl",
                       disabled=not articles)
