"""Appli de chargement des articles du livre d'immunobiologie.

Lancer :  streamlit run app.py
"""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from articles import TYPES, Depot, lire_fichier, normaliser, valider
from decoupage import decouper_articles, figures_citees

st.set_page_config(page_title="RAG immunobiologie : chargement", layout="wide")
depot = Depot(Path(__file__).parent / "data")

st.title("Chargement des articles")


def afficher_image(zone, chemin, **kw):
    """Affiche une image sans faire planter la page si le fichier est illisible."""
    try:
        zone.image(str(chemin), **kw)
    except Exception:  # noqa: BLE001
        zone.warning(f"Image illisible : {Path(chemin).name}")


# Message affiché après un rechargement de la page (st.rerun efface les messages).
if "message" in st.session_state:
    st.success(st.session_state.pop("message"))

articles = depot.tous()
nb_p = sum(a["type"] == "paragraphe" for a in articles)
c1, c2, c3 = st.columns(3)
c1.metric("Articles", len(articles))
c2.metric("Paragraphes", nb_p)
c3.metric("Figures", len(articles) - nb_p)

t_import, t_decoupe, t_saisie, t_images, t_liste, t_export = st.tabs(
    ["Importer un fichier", "Coller un long texte", "Saisir un article", "Ajouter les images",
     "Parcourir", "Exporter"])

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

# --- Découpage d'un long texte ------------------------------------------------------
with t_decoupe:
    st.write("Collez une section entière du livre. L'appli la découpe en **un article par paragraphe** "
             "(paragraphes séparés par une ligne vide) et transforme chaque légende "
             "(ligne qui commence par « Fig. 1.1 ») en **article figure**.")
    d1, d2, d3 = st.columns(3)
    d_chap = d1.text_input("Chapitre *", placeholder="1", key="d_chap")
    d_sect = d2.text_input("Section", placeholder="1-0", key="d_sect")
    d_page = d3.text_input("Page(s)", placeholder="1-2", key="d_page")
    d_texte = st.text_area("Texte à découper", height=300, key="d_texte")
    decouper_clic = st.button("Découper", type="primary")
    if decouper_clic and not (d_texte.strip() and d_chap.strip()):
        st.error("Remplissez au moins le chapitre et le texte à découper.")
    elif decouper_clic:
        elements = decouper_articles(d_texte)
        paras = [e["texte"] for e in elements if e["type"] == "paragraphe"]
        par_id = {x["id"]: x for x in articles}
        lignes = []
        # Dans l'ordre de lecture : chaque figure apparaît là où était sa légende.
        for e in elements:
            a = normaliser({"type": e["type"], "chapitre": d_chap, "figure": e.get("figure"), "texte": e["texte"]})
            existe = Depot.nouvel_id(a) in par_id
            if e["type"] == "figure":
                remarque = "déjà présente : non dupliquée (image gardée)" if existe else "nouvelle figure"
            else:
                remarque = "déjà présent" if existe else "nouveau"
            lignes.append({"garder": not existe, "type": e["type"], "figure": e.get("figure") or "",
                           "section": e.get("section") or d_sect, "titre_section": e.get("titre_section") or "",
                           "texte": e["texte"],
                           "figures_citees": "; ".join(figures_citees(e["texte"])) if e["type"] == "paragraphe" else "",
                           "remarque": remarque})
        # Anciens articles qui contenaient déjà tout ce texte en un seul bloc.
        debut = paras[0][:80] if paras else None
        anciens = [x["id"] for x in articles if debut and x["type"] == "paragraphe"
                   and debut in " ".join((x.get("texte") or "").split()) and len(x["texte"]) > len(paras[0]) + 50]
        st.session_state["decoupe"] = {"lignes": lignes, "anciens": anciens,
                                       "n": st.session_state.get("decoupe_n", 0) + 1,
                                       "meta": {"chapitre": d_chap, "section": d_sect, "page": d_page}}

    dec = st.session_state.get("decoupe")
    if dec:
        st.session_state["decoupe_n"] = dec["n"]
        nb_p = sum(l["type"] == "paragraphe" for l in dec["lignes"])
        st.write(f"**Aperçu : {nb_p} paragraphes et {len(dec['lignes']) - nb_p} figures.** "
                 "Vous pouvez corriger le texte dans le tableau et décocher « garder » pour ignorer une ligne.")
        edite = st.data_editor(
            pd.DataFrame(dec["lignes"]), hide_index=True, width="stretch", key=f"d_editeur_{dec['n']}",
            disabled=["type", "remarque"],
            column_config={"garder": st.column_config.CheckboxColumn("garder", width="small"),
                           "texte": st.column_config.TextColumn("texte", width="large"),
                           "figures_citees": st.column_config.TextColumn("figures citées (séparées par ;)")})
        suppr_anciens = []
        if dec["anciens"]:
            if st.checkbox(f"Supprimer l'ancien article qui contenait tout ce texte en un seul bloc "
                           f"({', '.join(dec['anciens'])})", value=True, key="d_suppr_anciens"):
                suppr_anciens = dec["anciens"]
        a_garder = [r for r in edite.to_dict("records") if r.get("garder")]
        e1, e2 = st.columns(2)
        if e1.button(f"Enregistrer les {len(a_garder)} articles", type="primary", disabled=not a_garder):
            m = dec["meta"]
            nouveaux, erreurs = [], []
            for r in a_garder:
                a = normaliser({"type": r["type"], "chapitre": m["chapitre"],
                                "section": r.get("section") or m["section"],
                                "titre_section": r.get("titre_section") or None,
                                "page": m["page"] or None, "figure": r.get("figure") or None,
                                "texte": r.get("texte"), "figures_citees": r.get("figures_citees") or ""})
                err = valider(a)
                (erreurs.append(f"{(a['texte'] or '')[:40]}… : {'; '.join(err)}") if err else nouveaux.append(a))
            if erreurs:
                st.error("À corriger avant d'enregistrer :\n\n" + "\n\n".join(erreurs))
            else:
                # Une figure déjà présente garde son image : on ne remplace que le texte des nouvelles.
                existants = {x["id"] for x in depot.tous()}
                nouveaux = [a for a in nouveaux
                            if not (a["type"] == "figure" and Depot.nouvel_id(dict(a)) in existants)]
                stats = depot.ajouter(nouveaux)
                n_suppr = depot.supprimer(suppr_anciens) if suppr_anciens else 0
                st.session_state.pop("decoupe", None)
                st.session_state["message"] = (
                    f"{stats['ajoutes']} articles ajoutés, {stats['remplaces']} remplacés"
                    + (f", ancien article supprimé." if n_suppr else ".")
                    + " Ils sont visibles dans l'onglet Parcourir.")
                st.rerun()
        if e2.button("Annuler le découpage"):
            st.session_state.pop("decoupe", None)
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
            cites_txt = ""
        else:
            texte = st.text_area("Texte du paragraphe *", height=250)
            cites_txt = st.text_input("Figures citées (séparées par ;)", placeholder="Figure 1.3; Figure 1.4")
        id_ = st.text_input("Id (laisser vide pour le générer)")
        if st.form_submit_button("Enregistrer", type="primary"):
            base = {"chapitre": chapitre, "section": section, "page": page or None}
            a = normaliser({"id": id_, "type": type_, **base, "figure": figure, "texte": texte,
                            "figures_citees": cites_txt})
            err = valider(a)
            elements = decouper_articles(texte or "") if type_ == "paragraphe" else []
            figs = [e for e in elements if e["type"] == "figure"]
            paras = [e for e in elements if e["type"] == "paragraphe"]
            if err:
                st.error(" ; ".join(err))
            elif figs:
                # Le texte contient des légendes « Fig. X.Y … » : on les extrait en articles figure
                # et on enregistre le texte restant, un article par paragraphe.
                existants = {x["id"] for x in articles}
                def avec_section(e):
                    return {**base, **{k: e[k] for k in ("section", "titre_section") if e.get(k)}}
                nouvelles = [normaliser({"type": "figure", **avec_section(f), "figure": f["figure"],
                                         "texte": f["texte"]}) for f in figs]
                deja = [f["figure"] for f in nouvelles if Depot.nouvel_id(dict(f)) in existants]
                nouvelles = [f for f in nouvelles if f["figure"] not in deja]
                cites_saisies = a["figures_citees"]
                paragraphes = []
                for e in paras:
                    cites = figures_citees(e["texte"])
                    cites += [c for c in cites_saisies if c not in cites]
                    paragraphes.append(normaliser({"type": "paragraphe", **avec_section(e), "texte": e["texte"],
                                                   "figures_citees": "; ".join(cites)}))
                depot.ajouter(paragraphes + nouvelles)
                msg = (f"{len(paragraphes)} paragraphe(s) et {len(nouvelles)} figure(s) enregistrés "
                       f"({', '.join(f['figure'] for f in nouvelles) or 'aucune nouvelle'}).")
                if deja:
                    msg += f" Déjà présentes, non dupliquées : {', '.join(deja)}."
                if nouvelles:
                    msg += " Ajoutez leurs images dans l'onglet « Ajouter les images »."
                st.session_state["message"] = msg
                st.rerun()
            else:
                if type_ == "paragraphe" and not a["figures_citees"]:
                    a["figures_citees"] = figures_citees(a["texte"])
                if image is not None:
                    a["image"] = depot.enregistrer_image(image.name, image.getvalue())
                depot.ajouter([a])
                # Recharger la page pour que les compteurs et l'onglet Parcourir
                # voient le nouvel article (ils sont calculés au début du script).
                st.session_state["message"] = f"Article enregistré ({a['id']}). Il est visible dans l'onglet Parcourir."
                st.rerun()

# --- Images des figures -----------------------------------------------------------
with t_images:
    figures = [x for x in articles if x["type"] == "figure"]
    sans_image = [x for x in figures if not x.get("image") or not (depot.dossier / x["image"]).exists()]
    if not figures:
        st.info("Aucune figure pour l'instant. Les figures sont créées automatiquement quand le texte "
                "collé ou saisi contient des légendes « Fig. 1.1 … ».")
    elif not sans_image:
        st.success(f"Les {len(figures)} figures ont toutes une image.")
    else:
        st.write(f"**{len(sans_image)} figure(s) sans image.** Pour chacune, choisissez le fichier image "
                 "puis cliquez sur « Attacher l'image ».")
        for f in sans_image:
            with st.container(border=True):
                st.markdown(f"**{f.get('figure')}** (chapitre {f.get('chapitre')}) : {(f.get('texte') or '')[:200]}")
                img = st.file_uploader("Image", type=["png", "jpg", "jpeg", "gif", "webp"],
                                       key=f"img_{f['id']}", label_visibility="collapsed")
                if st.button("Attacher l'image", key=f"attacher_{f['id']}", disabled=img is None):
                    depot.attacher_image(f["id"], img.name, img.getvalue())
                    st.session_state["message"] = f"Image attachée à {f.get('figure')}."
                    st.rerun()
    # Figures citées dans un paragraphe (« Fig. 1.25 ») mais qui n'ont pas d'article figure :
    # leur légende n'a pas été reconnue au collage. On peut les créer ici.
    noms_existants = {Depot.nouvel_id({"type": "figure", "chapitre": x.get("chapitre"), "figure": x.get("figure")})
                      for x in figures}
    manquantes: dict[str, dict] = {}
    for x in articles:
        if x["type"] != "paragraphe":
            continue
        for nom in x.get("figures_citees") or []:
            fid = Depot.nouvel_id({"type": "figure", "chapitre": x.get("chapitre"), "figure": nom})
            if fid not in noms_existants and fid not in manquantes:
                manquantes[fid] = {"figure": nom, "chapitre": x.get("chapitre"), "section": x.get("section"),
                                   "page": x.get("page"), "page_fin": x.get("page_fin"), "cite_dans": x["id"]}
    if manquantes:
        st.subheader(f"Figures citées dans le texte mais pas encore créées ({len(manquantes)})")
        st.write("Leur légende n'a pas été reconnue au collage. Collez la légende, ajoutez l'image si vous "
                 "l'avez, puis cliquez sur « Créer la figure ».")
        for fid, m in manquantes.items():
            with st.container(border=True):
                st.markdown(f"**{m['figure']}** (chapitre {m['chapitre']}, citée dans `{m['cite_dans']}`)")
                legende = st.text_area("Légende", key=f"leg_{fid}", height=80)
                img = st.file_uploader("Image (facultatif)", type=["png", "jpg", "jpeg", "gif", "webp"],
                                       key=f"img3_{fid}")
                if st.button("Créer la figure", key=f"creer_{fid}"):
                    a = normaliser({"type": "figure", "chapitre": m["chapitre"], "section": m["section"],
                                    "page": m["page"], "page_fin": m["page_fin"], "figure": m["figure"],
                                    "texte": legende})
                    err = valider(a)
                    if err:
                        st.error(" ; ".join(err))
                    else:
                        depot.ajouter([a])
                        if img is not None:
                            depot.attacher_image(a["id"], img.name, img.getvalue())
                        st.session_state["message"] = f"{m['figure']} créée."
                        st.rerun()

    avec_image = [x for x in figures if x not in sans_image]
    if avec_image:
        with st.expander(f"Figures qui ont déjà une image ({len(avec_image)}) : changer l'image"):
            for f in avec_image:
                c_img, c_txt = st.columns([1, 3])
                afficher_image(c_img, depot.dossier / f["image"])
                c_txt.markdown(f"**{f.get('figure')}** : {(f.get('texte') or '')[:150]}")
                img = c_txt.file_uploader("Nouvelle image", type=["png", "jpg", "jpeg", "gif", "webp"],
                                          key=f"img2_{f['id']}")
                if c_txt.button("Remplacer l'image", key=f"remplacer_{f['id']}", disabled=img is None):
                    depot.attacher_image(f["id"], img.name, img.getvalue())
                    st.session_state["message"] = f"Image de {f.get('figure')} remplacée."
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
        if set(ftype) != set(TYPES):
            st.warning("Filtre actif : seuls les articles de type "
                       f"« {', '.join(ftype) or 'aucun'} » sont affichés. "
                       "Remettez « paragraphe » et « figure » dans le filtre Type pour tout voir.")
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
                afficher_image(st, depot.dossier / a["image"], caption=a.get("figure"))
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
