"""Page Streamlit : poser une question sur le livre (interface en anglais ou en français).

Lancement :  streamlit run rag/app_rag.py
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import ipaddress
import json
import os
import re
import sys
import time
import unicodedata
import zipfile
from pathlib import Path

import anthropic
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from claude_rag import (TITRE_DEFAUT, client, comparer, corriger_quiz, cout, estimer_cout, estimer_tokens,  # noqa: E402
                        estimer_traduction,
                        traduire_section, figures_a_joindre,  # noqa: E402
                        figures_citees, poser_questions, repondre, requete_anglaise, rechercher, resumer_chapitre)
from gwas import LIEN_ETUDE, etudes_citees  # noqa: E402
import resultats_smr  # noqa: E402
import tenk10k  # noqa: E402
from vecteurs import disponible as vecteurs_disponibles, gpu_disponible, nom_gpu, raison_sans_gpu
from recherche import (Index, chapitres, charger_chapitre, charger_chapitres, charger_glossaire, charger_references,  # noqa: E402
                       code_de, dossier_glossaire, est_code, sections_citees, texte_complet_chapitre)

DOSSIER_DEFAUT = os.environ.get("RAG_DONNEES", "~/immuno-data")

TEXTES = {
    "Français": {
        "titre": "🧬 Questions-réponses en immunobiologie",
        "manuel": "Manuel d'utilisation (PDF)",
        "sous_titre": "Réponses tirées du texte et des figures du livre",
        "source": "Source : {titre}",
        "livre": "Titre de Janeway (livre principal)",
        "livre_aide": "Titre du livre dont les chapitres sont directement dans le dossier des données "
                      "(chapitre15, chapitre16…). Utilisé dans les réponses de Claude. "
                      "Les autres livres (ex. Alberts) prennent leur titre dans leur fichier livre.txt. "
                      "Pour garder ce titre, lancez avec RAG_TITRE=\"…\".",
        "choix_livre": "Livre",
        "tous_livres": "Tous les livres",
        "lire_page": "Page (sélection longue, affichée en {n} parties)",
        "lire_suite": "Suite : page {n}, à choisir en haut.",
        "titre_livre": "🔬 Questions-réponses : {court}",
        "titre_tous": "🔬 Questions-réponses en biologie",
        "sous_titre_tous": "Réponses tirées du texte et des figures des livres",
        "exemple_livre": "Ex. : {q}",
        "exemple_autre": "Ex. : Comment les protéines entrent-elles dans les mitochondries ?",
        "index_en_cours": "Construction de l'index…",
        "reglages": "Réglages",
        "dossier": "Dossier des données",
        "dossier_aide": "Le dossier qui contient un sous-dossier par chapitre (chapitre15, chapitre16…), "
                        "chacun avec rag-chXX.txt, rag-legendes-chXX.txt et les images. "
                        "Un autre livre va dans son propre sous-dossier (ex. alberts/, avec un fichier livre.txt).",
        "dossier_erreur": "Aucun chapitre trouvé. Vérifiez le chemin du dossier.",
        "chapitre": "Chapitre",
        "chapitres": "Chapitres où chercher",
        "cle": "Clé API Anthropic (facultatif)",
        "cle_aide": "Inutile si la variable ANTHROPIC_API_KEY est déjà définie.",
        "taille": "Taille des figures (%)",
        "taille_aide": "Une image affichée plus petite que sa taille réelle reste nette.",
        "nb_images": "Figures montrées à Claude (images)",
        "nb_images_aide": "Claude lit l'image de ces figures en plus de leur légende. "
                          "Chaque image coûte environ 0,1 à 0,3 centime de plus par question.",
        "k": "Nombre d'extraits envoyés à Claude",
        "aucun_chapitre": "Choisissez au moins un chapitre dans la barre de gauche.",
        "index": "Index ({chap}) : {txt} morceaux de texte et {fig} légendes de figures.",
        "question": "Votre question (en français ou en anglais)",
        "exemple": "Ex. : Comment fonctionnent les vaccins conjugués ?",
        "demander": "Demander",
        "recherche": "Recherche des passages utiles…",
        "requete": "Recherche effectuée avec : *{q}*",
        "reponse": "Réponse",
        "err_cle": "Clé API refusée. Vérifiez ANTHROPIC_API_KEY ou la clé saisie à gauche.",
        "err_connexion": "Impossible de joindre l'API d'Anthropic (connexion internet ?).",
        "err_api": "Erreur de l'API ({code}) : {msg}",
        "err_sans_cle": "Aucune clé API trouvée. Saisissez-la à gauche ou définissez ANTHROPIC_API_KEY.",
        "figures": "Figures citées",
        "taille_reelle": "Voir {fig} en taille réelle",
        "introuvable": "(image introuvable)",
        "extraits": "Voir les extraits envoyés à Claude",
        "images_jointes": "Images jointes : ",
        "aucune": "aucune",
        "suivi": "Pour aller plus loin",
        "vecteurs": "Recherche aussi par le sens (vecteurs)",
        "vecteurs_aide": "En plus de la recherche par mots-clés (BM25), compare le sens de la question "
                         "et des passages avec un modèle installé sur ce PC (gratuit) : BGE-M3 sur la carte graphique "
                         "si elle est disponible, sinon un petit modèle sur le processeur.",
        "vecteurs_absent": "Recherche par le sens indisponible : installez-la avec "
                           "« pip install -r rag/requirements.txt ».",
        "vecteurs_calcul": "Calcul des vecteurs (une seule fois, peut prendre une minute)…",
        "vecteurs_erreur": "Recherche par le sens indisponible ({e}). Recherche par mots-clés seulement.",
        "vecteurs_gpu": "Recherche par le sens : {m} sur la carte graphique ({g}).",
        "reranker": "Reclasser les passages (reranker)",
        "reranker_aide": "Un modèle relit la question avec chacun des 40 premiers passages trouvés et les reclasse "
                         "finement avant l'envoi à Claude. Gratuit, sur la carte graphique.",
        "reranker_calcul": "Chargement du reranker (téléchargé une seule fois, environ 2,3 Go)…",
        "reranker_erreur": "Reranker indisponible ({e}). Recherche sans reclassement.",
        "reranker_absent": "Reranker masqué : la carte graphique n'est pas utilisable ({e}).",
        "comp_reranker": "Après reranker (utilisée pour les réponses)",
        "vecteurs_cpu": "Recherche par le sens : {m} sur le processeur.",
        "vecteurs_repli": "La carte graphique n'a pas pu être utilisée ({e}). Petit modèle sur le processeur à la place.",
        "definitions": "Définitions utilisées (glossaire)",
        "references": "📚 Références du livre pour les paragraphes cités",
        "references_trouves": "📚 Références du livre pour les paragraphes retrouvés",
        "nb_refs": "{n} référence(s)",
        "inclure_glossaire": "Chercher aussi dans le glossaire",
        "gwas": "Consulter aussi le GWAS Catalog (internet)",
        "gwas_aide": "Pour une question sur un gène, un variant (rs…), une maladie ou un trait, Claude peut "
                     "interroger le GWAS Catalog (EBI, gratuit) et combiner ces associations avec le livre. "
                     "Environ 1 à 3 centimes de plus par question qui l'utilise.",
        "gwas_titre": "Données GWAS Catalog utilisées",
        "gwas_aucun": "Claude n'a pas interrogé le GWAS Catalog pour cette question.",
        "gwas_resultats": "{n} résultat(s)",
        "gwas_etudes": "Études citées : ",
        "onglet_question": "Question",
        "cout_question": "Coût de cette question : {entree} tokens envoyés + {sortie} tokens écrits = **{cout} $** "
                         "(≈ {cents} centime(s)).",
        "cout_traduction": "Coût de la traduction : **{cout} $** (≈ {cents} centime(s)).",
        "onglet_comparer": "Comparer les recherches",
        "comp_intro": "Pour juger si la recherche par le sens aide : les passages trouvés par chaque méthode, "
                      "côte à côte, avec leur rang. Claude n'écrit pas de réponse, c'est gratuit.",
        "comp_question": "Question à tester",
        "comp_traduire": "Traduire d'abord en anglais avec Claude (moins d'un centime)",
        "comp_traduire_aide": "Le livre est en anglais : sans traduction, une question en français ne trouve "
                              "presque rien par mots-clés (BM25). La recherche par le sens, elle, comprend le français "
                              "avec BGE-M3. Décochez pour tester une question écrite en anglais, gratuitement.",
        "comp_bouton": "Comparer",
        "comp_sans_vecteurs": "Activez « Recherche aussi par le sens (vecteurs) » dans la barre de gauche pour comparer.",
        "comp_bm25": "Mots-clés seuls (BM25)",
        "comp_vecteurs": "Sens seul (vecteurs)",
        "comp_hybride": "Hybride (utilisée pour les réponses)",
        "comp_communs": "{n} passages sur {k} trouvés à la fois par les mots-clés et par le sens. "
                        "🟢 = trouvé par les deux méthodes ; 🔵 = trouvé seulement par le sens ; "
                        "🟠 = trouvé seulement par les mots-clés.",
        "onglet_resume": "Résumé de chapitre",
        "onglet_lire": "Lire",
        "lire_intro": "Le texte du livre (en anglais), section par section, avec les figures. Gratuit, "
                      "sauf si vous faites traduire une section par Claude.",
        "trad_intro": "Sous chaque titre de section, **Traduire cette section** la fait traduire en français par "
                      "Claude (texte et légendes de ses figures). Le coût estimé est écrit sur le bouton. "
                      "La traduction est enregistrée : la relire ensuite est gratuit, pour tout le monde.",
        "trad_afficher": "Afficher les traductions enregistrées",
        "trad_bouton": "Traduire cette section (≈ {cents} centimes)",
        "trad_tout": "Traduire les {n} sections affichées pas encore traduites (≈ {cents} centimes)",
        "trad_en_cours": "Claude traduit « {s} »…",
        "trad_cout": "Traduction faite et enregistrée : {entree} tokens envoyés + {sortie} tokens écrits "
                     "= **{cout} $** (soit {cents} centimes).",
        "trad_enregistree": "Traduction enregistrée le {date} (coût d'origine : {cents} centimes). Relecture gratuite.",
        "trad_original": "Texte original (anglais)",
        "trad_echec": "Claude n'a pas pu traduire « {s} ». Réessayez plus tard.",
        "lire_chapitre": "Chapitre",
        "lire_sections": "Sections à afficher (de … à …)",
        "onglet_notes": "Notes",
        "notes_zone": "📝 Mes notes",
        "notes_label": "Votre note sur cette section",
        "notes_enregistrer": "Enregistrer la note",
        "notes_enregistree": "Note enregistrée.",
        "notes_supprimee": "Note supprimée.",
        "notes_intro": "Toutes les notes écrites sous les sections de l'onglet « Lire » (livre choisi dans la barre "
                       "de gauche). Pour modifier une note, retournez à sa section dans « Lire ».",
        "notes_chercher": "Chercher dans les notes (mot de la note ou du titre de section)",
        "notes_aucune": "Aucune note pour l'instant. Écrivez-en une sous une section, dans l'onglet « Lire ».",
        "notes_nb": "{n} note(s) sur {total}.",
        "notes_le": "modifiée le {date}",
        "notes_telecharger": "Télécharger ces notes (.md)",
        "notes_telecharger_zip": "Télécharger ces notes avec leurs images (.zip)",
        "notes_modifier": "✏️ Modifier",
        "notes_inserer_capture": "Mes dernières captures : ➕ sous une image l'insère dans le texte",
        "notes_actualiser": "Relire la liste des captures (après une nouvelle capture)",
        "notes_sans_captures": "Ajouter une capture d'écran : aucune capture trouvée (dossiers ~/captures-* de Legion "
                               "vides ou plus branchés : relancez la commande sshfs).",
        "onglet_quiz": "Quiz",
        "quiz_intro": "Révisez comme un étudiant : choisissez des sections, Claude vous pose des questions "
                      "(parfois sur une figure), vous répondez, puis Claude corrige en citant le livre.",
        "quiz_nb": "Nombre de questions",
        "quiz_generer": "Poser les questions",
        "quiz_nouveau": "Nouvelles questions",
        "quiz_en_cours": "Claude prépare les questions…",
        "quiz_vide": "Claude n'a pas pu écrire de questions. Réessayez (ou choisissez d'autres sections).",
        "quiz_question": "Question {n}",
        "quiz_reponse": "Votre réponse",
        "quiz_corriger": "Corriger mes réponses",
        "quiz_correction": "Correction",
        "quiz_attendu": "Voir la réponse attendue",
        "quiz_sources": "Sources : {s}",
        "quiz_estimation": "Ces sections : {mots} mots, environ {tokens} tokens à chaque appel "
                           "(questions puis correction), soit environ {cout} $ ({cents} centimes) pour le tout.",
        "resume_intro": "Le chapitre entier (texte et légendes, sans les images) est envoyé à Claude, "
                        "qui en fait un résumé complet. Le résumé est enregistré : le relire ensuite est gratuit.",
        "resume_choix": "Chapitre à résumer",
        "resume_estimation": "Environ {mots} mots, soit à peu près {tokens} tokens envoyés. "
                             "Coût estimé : **{cout} $** (≈ {cents} centimes).",
        "resume_bouton": "Résumer ce chapitre",
        "resume_refaire": "Refaire le résumé (payant)",
        "resume_en_cours": "Claude lit le chapitre…",
        "resume_cout": "Coût réel : {entree} tokens envoyés + {sortie} tokens écrits = **{cout} $** "
                       "(≈ {cents} centimes).",
        "resume_enregistre": "Résumé enregistré le {date} (coût d'origine : {cout} $). Le relire est gratuit.",
        "onglet_glossaire": "Glossaire",
        "onglet_cellules": "Cellules immunitaires × traits",
        "onglet_smr": "Analyses génétiques (SMR)",
        "onglet_manuel": "📘 Manuel",
        "manuel_absent": "Manuel introuvable : lancez python rag/docs/generer_manuels.py.",
        "smr_intro": "Vos analyses SMR + colocalisation (eQTL TenK10K de 28 types de cellules immunitaires × un GWAS), "
                     "faites avec rag/smr.py. Un gène retenu a un SMR significatif (Bonferroni) et une colocalisation "
                     "PP.H4 ≥ 0,8. Sans test HEIDI, deux variants voisins restent possibles.",
        "smr_aucune": "Aucune analyse trouvée dans {d}. Lancez par exemple : python rag/smr.py FICHIER_GWAS --nom crohn --type cc",
        "smr_choix": "Analyse",
        "smr_resume": "Par type cellulaire",
        "smr_graphe": "Gènes retenus (SMR + colocalisation) par type cellulaire",
        "smr_genes": "Gènes retenus",
        "smr_gene": "Détail d'un gène",
        "aide_graphe": "Chaque barre est un type de cellule immunitaire. Sa longueur = nombre de gènes dont "
                       "l'expression dans ce type de cellule semble expliquer le trait, c'est-à-dire qui passent "
                       "les deux tests : SMR significatif (p_smr sous le seuil de Bonferroni) ET colocalisation "
                       "PP.H4 ≥ 0,8. Plus la barre est longue, plus ce type de cellule paraît important pour le "
                       "trait. Survolez une barre pour voir aussi le nombre de gènes qui passent un seul des tests.",
        "aide_genes": "Les gènes qui passent les deux tests (SMR + colocalisation) dans au moins un type de "
                      "cellule. « Un gène par ligne » regroupe les cellules dans la colonne cell_types ; "
                      "« Gène × type cellulaire » donne une ligne par paire.",
        "aide_detail": "Choisissez un gène pour voir ses résultats dans chaque type de cellule où il ressort, "
                       "puis demandez à Claude de l'expliquer avec le livre.",
        "col_symbol": "Nom du gène.",
        "col_gene": "Identifiant Ensembl du gène (ENSG…).",
        "col_cell_type": "Type de cellule immunitaire (TenK10K).",
        "col_cell_types": "Types de cellules où le gène passe les deux tests.",
        "col_top_snp": "Variant (chromosome:position, GRCh38) qui règle le plus l'expression du gène ; c'est lui qui sert au test SMR.",
        "col_b_smr": "Effet estimé du niveau d'expression du gène sur le trait. Négatif : moins le gène est exprimé, "
                     "plus le risque (ou la valeur) est élevé. Positif : l'inverse.",
        "col_p_smr": "p-valeur du test SMR. Plus elle est petite, plus le lien gène → trait est solide. "
                     "Seuil retenu : 0,05 divisé par le nombre de tests (Bonferroni).",
        "col_pp_h4": "Probabilité (0 à 1) que l'expression du gène et le trait soient dus au MÊME variant. "
                     "≥ 0,8 : colocalisation forte.",
        "col_p_eqtl": "p-valeur de l'effet du variant sur l'expression du gène (eQTL).",
        "col_p_gwas": "p-valeur de l'effet du même variant sur le trait (GWAS).",
        "col_best_p_smr": "Meilleure p-valeur SMR du gène, tous types de cellules confondus.",
        "col_n_cell_types": "Nombre de types de cellules où le gène passe les deux tests.",
        "col_direction": "Sens de l'effet : le risque monte quand l'expression monte (↑) ou quand elle baisse (↓).",
        "smr_filtre": "Filtrer (gène ou type cellulaire, ex. IL7 ou CD4_TCM)",
        "smr_vue": "Affichage",
        "smr_vue_gene": "Un gène par ligne",
        "smr_vue_ligne": "Gène × type cellulaire",
        "smr_expliquer": "Expliquer avec le livre",
        "smr_explique": "Question envoyée : la réponse s'affiche dans l'onglet « Question ».",
        "smr_question": "Dans mon analyse génétique (SMR + colocalisation entre les eQTL TenK10K et le GWAS « {trait} »), "
                        "le gène {gene} ressort dans ces cellules : {cellules}. {sens} (b_SMR = {b:.2f}, p = {p:.1e}, "
                        "PP.H4 = {pp:.2f}). À partir du livre, explique le rôle de {gene} et de ces cellules, et comment "
                        "cela pourrait contribuer à « {trait} ».",
        "col_cohort": "Réplication dans votre cohorte (notebook 06c) : ✓ = l'expression du gène dans ce type de "
                      "cellule suit le biomarqueur à 26 ans (p < 0,05) dans le même sens que le SMR ; ✗ = sens "
                      "opposé ; ~ = pas net ; vide = non testé (type absent de votre annotation ou gène trop peu détecté).",
        "col_cohort_coef": "Effet dans votre cohorte : écarts-types d'expression par écart-type du biomarqueur "
                           "(ajusté sur le sexe et le lot).",
        "col_cohort_p": "p-valeur de cet effet dans votre cohorte (non corrigée).",
        "smr_cohorte": "Dans votre cohorte : {testees} paires gène × cellule testées, {nettes} nettes (p < 0,05), "
                       "dont {meme} ({part}) dans le même sens que le SMR (50 % attendu par hasard).",
        "smr_cohorte_absente": "Réplication dans votre cohorte : lancez le notebook 06c_smr_dans_mes_cellules.ipynb "
                               "(fichier attendu : {f}, ou variable RAG_COHORTE).",
        "smr_question_cohorte": " Dans ma propre cohorte (sang à 26 ans, single-cell), l'expression de {gene} dans "
                                "{cellule} suit ce biomarqueur avec un effet de {coef:+.2f} écart-type (p = {p:.1e}), "
                                "{accord} le SMR.",
        "smr_accord": "dans le même sens que",
        "smr_desaccord": "dans le sens opposé à",
        "smr_sens_moins": "Une expression plus faible du gène va avec un risque (ou une valeur) plus élevé",
        "smr_sens_plus": "Une expression plus forte du gène va avec un risque (ou une valeur) plus élevé",
        "cel_intro": "Colocalisations publiées par TenK10K entre les eQTL de 28 types de cellules immunitaires "
                     "(1 925 personnes) et des traits GWAS. Plus un trait a de gènes colocalisés, plus son signal "
                     "génétique passe par l'expression des gènes dans les cellules immunitaires. Gratuit, sans Claude.",
        "cel_absent": "Données TenK10K absentes. Téléchargez coloc_100kb.zip (Zenodo 17474113) et "
                      "décompressez-le dans {d}.",
        "cel_lecture": "Première lecture des fichiers TenK10K (une seule fois)…",
        "cel_seuil": "Seuil PP.H4 (probabilité d'un variant partagé)",
        "cel_vide": "Aucune colocalisation lue. Le format des fichiers n'a pas été reconnu : envoyez à Claude "
                    "le résultat de « head -5 » sur un fichier.",
        "cel_resume": "{n} colocalisations lues ({t} traits, {c} types cellulaires).",
        "cel_classement": "Traits classés par nombre de gènes colocalisés",
        "cel_carte": "Nombre de gènes colocalisés par trait et type cellulaire",
        "cel_gene": "Chercher un gène (ex. IL7R)",
        "cel_relire": "Relire les fichiers (après une mise à jour des données)",
        "chercher_terme": "Chercher un terme (ou un mot de la définition)",
        "nb_termes": "{n} entrées affichées sur {total}.",
        "pas_glossaire": "Aucun glossaire trouvé. Mettez le fichier rag-glossaire.txt dans {d}.",
    },
    "English": {
        "titre": "🧬 Immunobiology Q&A",
        "manuel": "User guide (PDF)",
        "sous_titre": "Answers drawn from the book's text and figures",
        "source": "Source: {titre}",
        "livre": "Janeway title (main book)",
        "livre_aide": "Title of the book whose chapters sit directly in the data folder "
                      "(chapitre15, chapitre16…). Used in Claude's answers. "
                      "Other books (e.g. Alberts) take their title from their livre.txt file. "
                      "To keep this title, start the app with RAG_TITRE=\"…\".",
        "choix_livre": "Book",
        "tous_livres": "All books",
        "lire_page": "Page (long selection, shown in {n} parts)",
        "lire_suite": "Continued on page {n}: choose it at the top.",
        "titre_livre": "🔬 {court} Q&A",
        "titre_tous": "🔬 Biology Q&A",
        "sous_titre_tous": "Answers drawn from the books' text and figures",
        "exemple_livre": "E.g.: {q}",
        "exemple_autre": "E.g.: How are proteins imported into mitochondria?",
        "index_en_cours": "Building the index…",
        "reglages": "Settings",
        "dossier": "Data folder",
        "dossier_aide": "The folder with one subfolder per chapter (chapitre15, chapitre16…), "
                        "plus one subfolder per other book (e.g. alberts/, with a livre.txt file), "
                        "each containing rag-chXX.txt, rag-legendes-chXX.txt and the images.",
        "dossier_erreur": "No chapter found. Check the folder path.",
        "chapitre": "Chapter",
        "chapitres": "Chapters to search",
        "cle": "Anthropic API key (optional)",
        "cle_aide": "Not needed if the ANTHROPIC_API_KEY variable is already set.",
        "taille": "Figure size (%)",
        "taille_aide": "An image shown smaller than its real size stays sharp.",
        "nb_images": "Figures shown to Claude (images)",
        "nb_images_aide": "Claude reads these figures' images as well as their legends. "
                          "Each image adds about 0.1 to 0.3 cents per question.",
        "k": "Number of excerpts sent to Claude",
        "aucun_chapitre": "Select at least one chapter in the sidebar.",
        "index": "Index ({chap}): {txt} text chunks and {fig} figure legends.",
        "question": "Your question (in English or French)",
        "exemple": "E.g.: How do conjugate vaccines work?",
        "demander": "Ask",
        "recherche": "Searching for relevant passages…",
        "requete": "Search query: *{q}*",
        "reponse": "Answer",
        "err_cle": "API key rejected. Check ANTHROPIC_API_KEY or the key entered in the sidebar.",
        "err_connexion": "Cannot reach the Anthropic API (internet connection?).",
        "err_api": "API error ({code}): {msg}",
        "err_sans_cle": "No API key found. Enter it in the sidebar or set ANTHROPIC_API_KEY.",
        "figures": "Cited figures",
        "taille_reelle": "Show {fig} at full size",
        "introuvable": "(image not found)",
        "extraits": "Show the excerpts sent to Claude",
        "images_jointes": "Images attached: ",
        "aucune": "none",
        "suivi": "Go further",
        "vecteurs": "Also search by meaning (vectors)",
        "vecteurs_aide": "On top of keyword search (BM25), compares the meaning of the question "
                         "and the passages with a model installed on this PC (free): BGE-M3 on the graphics card "
                         "when available, otherwise a small model on the CPU.",
        "vecteurs_absent": "Search by meaning unavailable: install it with "
                           "\"pip install -r rag/requirements.txt\".",
        "vecteurs_calcul": "Computing vectors (only once, may take a minute)…",
        "vecteurs_erreur": "Search by meaning unavailable ({e}). Keyword search only.",
        "vecteurs_gpu": "Search by meaning: {m} on the graphics card ({g}).",
        "reranker": "Re-rank passages (reranker)",
        "reranker_aide": "A model reads the question together with each of the top 40 passages found and "
                         "re-ranks them finely before sending them to Claude. Free, on the graphics card.",
        "reranker_calcul": "Loading the reranker (downloaded only once, about 2.3 GB)…",
        "reranker_erreur": "Reranker unavailable ({e}). Search without re-ranking.",
        "reranker_absent": "Reranker hidden: the graphics card cannot be used ({e}).",
        "comp_reranker": "After reranker (used for answers)",
        "vecteurs_cpu": "Search by meaning: {m} on the CPU.",
        "vecteurs_repli": "The graphics card could not be used ({e}). Small model on the CPU instead.",
        "definitions": "Definitions used (glossary)",
        "references": "📚 Book references for the cited sections",
        "references_trouves": "📚 Book references for the sections found",
        "nb_refs": "{n} reference(s)",
        "inclure_glossaire": "Also search the glossary",
        "gwas": "Also consult the GWAS Catalog (internet)",
        "gwas_aide": "For a question about a gene, a variant (rs…), a disease or a trait, Claude can query "
                     "the GWAS Catalog (EBI, free) and combine these associations with the book. "
                     "About 1 to 3 cents more per question that uses it.",
        "gwas_titre": "GWAS Catalog data used",
        "gwas_aucun": "Claude did not query the GWAS Catalog for this question.",
        "gwas_resultats": "{n} result(s)",
        "gwas_etudes": "Studies cited: ",
        "onglet_question": "Question",
        "cout_question": "Cost of this question: {entree} tokens sent + {sortie} tokens written = **${cout}** "
                         "(≈ {cents} cent(s)).",
        "cout_traduction": "Translation cost: **${cout}** (≈ {cents} cent(s)).",
        "onglet_comparer": "Compare searches",
        "comp_intro": "To judge whether search by meaning helps: the passages found by each method, "
                      "side by side, with their rank. Claude writes no answer, so it is free.",
        "comp_question": "Question to test",
        "comp_traduire": "Translate into English with Claude first (less than one cent)",
        "comp_traduire_aide": "The book is in English: without translation, a French question finds almost "
                              "nothing by keywords (BM25). Search by meaning understands French with BGE-M3. "
                              "Untick to test a question written in English, for free.",
        "comp_bouton": "Compare",
        "comp_sans_vecteurs": "Turn on \"Also search by meaning (vectors)\" in the sidebar to compare.",
        "comp_bm25": "Keywords only (BM25)",
        "comp_vecteurs": "Meaning only (vectors)",
        "comp_hybride": "Hybrid (used for answers)",
        "comp_communs": "{n} of {k} passages found by both keywords and meaning. "
                        "🟢 = found by both methods; 🔵 = found only by meaning; 🟠 = found only by keywords.",
        "onglet_resume": "Chapter summary",
        "onglet_lire": "Read",
        "lire_intro": "The book's text, section by section, with its figures. Free: no Claude call.",
        "lire_chapitre": "Chapter",
        "lire_sections": "Sections to show (from … to …)",
        "onglet_notes": "Notes",
        "notes_zone": "📝 My notes",
        "notes_label": "Your note on this section",
        "notes_enregistrer": "Save note",
        "notes_enregistree": "Note saved.",
        "notes_supprimee": "Note deleted.",
        "notes_intro": "All the notes written under sections in the \"Read\" tab (for the book chosen in the "
                       "sidebar). To edit a note, go back to its section in \"Read\".",
        "notes_chercher": "Search notes (word in the note or in the section title)",
        "notes_aucune": "No notes yet. Write one under a section, in the \"Read\" tab.",
        "notes_nb": "{n} note(s) out of {total}.",
        "notes_le": "edited on {date}",
        "notes_telecharger": "Download these notes (.md)",
        "notes_telecharger_zip": "Download these notes with their images (.zip)",
        "notes_modifier": "✏️ Edit",
        "notes_inserer_capture": "My latest screenshots: ➕ under an image inserts it into the text",
        "notes_actualiser": "Read the list of screenshots again (after a new screenshot)",
        "notes_sans_captures": "Add a screenshot: no screenshot found (Legion's ~/captures-* folders are empty or "
                               "no longer mounted: run the sshfs command again).",
        "onglet_quiz": "Quiz",
        "quiz_intro": "Study like a student: pick some sections, Claude asks you questions "
                      "(sometimes about a figure), you answer, then Claude grades your answers citing the book.",
        "quiz_nb": "Number of questions",
        "quiz_generer": "Ask me questions",
        "quiz_nouveau": "New questions",
        "quiz_en_cours": "Claude is writing the questions…",
        "quiz_vide": "Claude could not write questions. Try again (or choose other sections).",
        "quiz_question": "Question {n}",
        "quiz_reponse": "Your answer",
        "quiz_corriger": "Grade my answers",
        "quiz_correction": "Grading",
        "quiz_attendu": "Show the expected answer",
        "quiz_sources": "Sources: {s}",
        "quiz_estimation": "These sections: {mots} words, about {tokens} tokens per call "
                           "(questions then grading), about ${cout} ({cents} cents) in all.",
        "resume_intro": "The whole chapter (text and legends, without images) is sent to Claude, "
                        "which writes a full summary. The summary is saved, so reading it again is free.",
        "resume_choix": "Chapter to summarize",
        "resume_estimation": "About {mots} words, i.e. roughly {tokens} tokens sent. "
                             "Estimated cost: **${cout}** (≈ {cents} cents).",
        "resume_bouton": "Summarize this chapter",
        "resume_refaire": "Summarize again (paid)",
        "resume_en_cours": "Claude is reading the chapter…",
        "resume_cout": "Actual cost: {entree} tokens sent + {sortie} tokens written = **${cout}** "
                       "(≈ {cents} cents).",
        "resume_enregistre": "Summary saved on {date} (original cost: ${cout}). Reading it again is free.",
        "onglet_glossaire": "Glossary",
        "onglet_cellules": "Immune cells × traits",
        "onglet_smr": "Genetic analyses (SMR)",
        "onglet_manuel": "📘 User guide",
        "manuel_absent": "User guide not found: run python rag/docs/generer_manuels.py.",
        "smr_intro": "Your SMR + colocalisation analyses (TenK10K eQTLs in 28 immune cell types × a GWAS), "
                     "made with rag/smr.py. A gene is kept when its SMR test is significant (Bonferroni) and "
                     "colocalisation PP.H4 ≥ 0.8. Without the HEIDI test, two nearby variants remain possible.",
        "smr_aucune": "No analysis found in {d}. Run for example: python rag/smr.py GWAS_FILE --nom crohn --type cc",
        "smr_choix": "Analysis",
        "smr_resume": "By cell type",
        "smr_graphe": "Genes kept (SMR + colocalisation) per cell type",
        "smr_genes": "Genes kept",
        "smr_gene": "Gene details",
        "aide_graphe": "Each bar is an immune cell type. Its length = number of genes whose expression in that "
                       "cell type seems to explain the trait, i.e. that pass both tests: significant SMR "
                       "(p_smr below the Bonferroni threshold) AND colocalisation PP.H4 ≥ 0.8. The longer the bar, "
                       "the more important this cell type looks for the trait. Hover a bar to also see how many "
                       "genes pass only one of the tests.",
        "aide_genes": "Genes that pass both tests (SMR + colocalisation) in at least one cell type. "
                      "“One gene per row” groups the cells in the cell_types column; "
                      "“Gene × cell type” gives one row per pair.",
        "aide_detail": "Choose a gene to see its results in each cell type where it stands out, "
                       "then ask Claude to explain it with the book.",
        "col_symbol": "Gene name.",
        "col_gene": "Ensembl gene id (ENSG…).",
        "col_cell_type": "Immune cell type (TenK10K).",
        "col_cell_types": "Cell types where the gene passes both tests.",
        "col_top_snp": "Variant (chromosome:position, GRCh38) with the strongest effect on the gene's expression; it is used for the SMR test.",
        "col_b_smr": "Estimated effect of the gene's expression level on the trait. Negative: the lower the expression, "
                     "the higher the risk (or value). Positive: the opposite.",
        "col_p_smr": "SMR test p-value. The smaller, the stronger the gene → trait link. "
                     "Threshold used: 0.05 divided by the number of tests (Bonferroni).",
        "col_pp_h4": "Probability (0 to 1) that gene expression and the trait are driven by the SAME variant. "
                     "≥ 0.8: strong colocalisation.",
        "col_p_eqtl": "p-value of the variant's effect on gene expression (eQTL).",
        "col_p_gwas": "p-value of the same variant's effect on the trait (GWAS).",
        "col_best_p_smr": "Best SMR p-value of the gene, across all cell types.",
        "col_n_cell_types": "Number of cell types where the gene passes both tests.",
        "col_direction": "Direction: risk goes up when expression goes up (↑) or down (↓).",
        "smr_filtre": "Filter (gene or cell type, e.g. IL7 or CD4_TCM)",
        "smr_vue": "View",
        "smr_vue_gene": "One gene per row",
        "smr_vue_ligne": "Gene × cell type",
        "smr_expliquer": "Explain with the book",
        "smr_explique": "Question sent: the answer appears in the “Question” tab.",
        "smr_question": "In my genetic analysis (SMR + colocalisation between TenK10K eQTLs and the “{trait}” GWAS), "
                        "the gene {gene} stands out in these cells: {cellules}. {sens} (b_SMR = {b:.2f}, p = {p:.1e}, "
                        "PP.H4 = {pp:.2f}). Using the book, explain the role of {gene} and of these cells, and how "
                        "this could contribute to “{trait}”.",
        "col_cohort": "Replication in your cohort (notebook 06c): ✓ = the gene's expression in this cell type "
                      "follows the biomarker at age 26 (p < 0.05) in the same direction as the SMR; ✗ = opposite "
                      "direction; ~ = not significant; empty = not tested (cell type missing from your annotation "
                      "or gene too rarely detected).",
        "col_cohort_coef": "Effect in your cohort: SD of expression per SD of the biomarker (adjusted for sex and batch).",
        "col_cohort_p": "p-value of this effect in your cohort (uncorrected).",
        "smr_cohorte": "In your cohort: {testees} gene × cell pairs tested, {nettes} clear ones (p < 0.05), "
                       "of which {meme} ({part}) go in the same direction as the SMR (50% expected by chance).",
        "smr_cohorte_absente": "Replication in your cohort: run the notebook 06c_smr_dans_mes_cellules.ipynb "
                               "(expected file: {f}, or RAG_COHORTE variable).",
        "smr_question_cohorte": " In my own cohort (blood at age 26, single-cell), the expression of {gene} in "
                                "{cellule} follows this biomarker with an effect of {coef:+.2f} SD (p = {p:.1e}), "
                                "{accord} the SMR.",
        "smr_accord": "in the same direction as",
        "smr_desaccord": "in the opposite direction to",
        "smr_sens_moins": "Lower expression of the gene goes with higher risk (or a higher value)",
        "smr_sens_plus": "Higher expression of the gene goes with higher risk (or a higher value)",
        "cel_intro": "Colocalisations published by TenK10K between eQTLs of 28 immune cell types "
                     "(1,925 people) and GWAS traits. The more colocalised genes a trait has, the more its genetic "
                     "signal acts through gene expression in immune cells. Free, no Claude call.",
        "cel_absent": "TenK10K data not found. Download coloc_100kb.zip (Zenodo 17474113) and unzip it into {d}.",
        "cel_lecture": "First read of the TenK10K files (only once)…",
        "cel_seuil": "PP.H4 threshold (probability of a shared variant)",
        "cel_vide": "No colocalisation read. The file format was not recognised: send Claude "
                    "the output of “head -5” on one file.",
        "cel_resume": "{n} colocalisations read ({t} traits, {c} cell types).",
        "cel_classement": "Traits ranked by number of colocalised genes",
        "cel_carte": "Number of colocalised genes per trait and cell type",
        "cel_gene": "Look up a gene (e.g. IL7R)",
        "cel_relire": "Re-read the files (after a data update)",
        "chercher_terme": "Search a term (or a word in the definition)",
        "nb_termes": "Showing {n} of {total} entries.",
        "pas_glossaire": "No glossary found. Put the rag-glossaire.txt file in {d}.",
    },
}
LANGUE_DEFAUT = os.environ.get("RAG_LANGUE", "English")

st.set_page_config(page_title="Immunobiology Q&A", page_icon="🧬", layout="wide")
# Étiquettes des chapitres de même largeur, pour que les « x » soient alignés (« Chapter 9 » / « Chapter 11 »).
st.markdown("""<style>
section[data-testid="stSidebar"] [data-tag],
section[data-testid="stSidebar"] [data-baseweb="tag"] {
    display: inline-flex; justify-content: space-between; min-width: 7.5rem;
}
</style>""", unsafe_allow_html=True)

with st.sidebar:
    # Un seul choix : la langue de l'interface ET de la réponse de Claude.
    langue = st.radio("Language / Langue", list(TEXTES), horizontal=True,
                      index=list(TEXTES).index(LANGUE_DEFAUT) if LANGUE_DEFAUT in TEXTES else 1)
T = TEXTES[langue]

with st.sidebar:
    # Choix du livre en premier : titre, couverture, sources, chapitres et exemple suivent ce choix.
    # (Le dossier des données est réglé plus bas ; on reprend sa valeur du dernier affichage.)
    try:
        tous_chapitres = chapitres(st.session_state.get("dossier", DOSSIER_DEFAUT))
    except FileNotFoundError:
        tous_chapitres = []
    # Livres trouvés : "" = Janeway (chapitreNN à la racine), puis un sigle par autre livre.
    livres = {c.sigle: c.livre for c in tous_chapitres if c.livre}
    sigles = tuple(livres)
    options_livres = ([""] if any(not c.livre for c in tous_chapitres) else []) + list(livres)
    if len(options_livres) > 1:
        options_livres.append("*")

    def nom_livre(s: str) -> str:
        if s == "*":
            return T["tous_livres"]
        return livres[s].court if s else st.session_state.get("titre_janeway", TITRE_DEFAUT).split(",")[0]

    choix_livre = (st.radio(T["choix_livre"], options_livres, format_func=nom_livre, key="choix_livre")
                   if len(options_livres) > 1 else (options_livres[0] if options_livres else ""))
    avec_janeway = choix_livre in ("", "*")
    if avec_janeway:
        titre = st.text_input(T["livre"], TITRE_DEFAUT, help=T["livre_aide"], key="titre_janeway").strip() \
            or TITRE_DEFAUT
    else:
        titre = st.session_state.get("titre_janeway", TITRE_DEFAUT).strip() or TITRE_DEFAUT
    sigles_choisis = list(livres) if choix_livre == "*" else ([choix_livre] if choix_livre else [])
    # Manuel d'utilisation en PDF (celui de l'appli d'immunologie) : seulement avec Janeway.
    manuel = Path(__file__).parent / "docs" / ("manuel-fr.pdf" if langue == "Français" else "manual-en.pdf")
    if avec_janeway and manuel.exists():
        st.download_button(T["manuel"], manuel.read_bytes(), file_name=manuel.name, mime="application/pdf",
                           on_click="ignore", icon="📘", width="stretch")

# Titre de l'onglet du navigateur et icône selon le livre choisi.
if choix_livre and choix_livre != "*":
    st.set_page_config(page_title=f"{livres[choix_livre].court} Q&A", page_icon="🔬")
elif choix_livre == "*":
    st.set_page_config(page_title="Biology Q&A", page_icon="🔬")


def couverture_de(d: Path) -> Path | None:
    """Image couverture.png (ou .jpg) placée dans le dossier du livre (hors du dépôt)."""
    return next((c for c in (Path(d).expanduser() / f"couverture.{e}" for e in ("png", "jpg", "jpeg"))
                 if c.exists()), None)


# En-tête selon le livre choisi : titre, sous-titre, couverture(s) et source(s).
if choix_livre == "*":
    st.title(T["titre_tous"])
    st.markdown(f"*{T['sous_titre_tous']}*")
elif choix_livre:
    st.title(T["titre_livre"].format(court=livres[choix_livre].court))
    st.markdown(f"*{T['sous_titre']}*")
else:
    st.title(T["titre"])
    st.markdown(f"*{T['sous_titre']}*")
sources = ([(titre, couverture_de(st.session_state.get("dossier", DOSSIER_DEFAUT)))] if avec_janeway else []) \
    + [(livres[s].titre, couverture_de(livres[s].dossier)) for s in sigles_choisis]
for titre_source, couverture in sources:
    texte_source = T["source"].format(titre=titre_source)
    if couverture:
        type_img = "png" if couverture.suffix == ".png" else "jpeg"
        donnees_couv = base64.b64encode(couverture.read_bytes()).decode()
        st.markdown(f'<div style="display:flex;align-items:center;gap:0.8rem;margin-bottom:0.5rem">'
                    f'<img src="data:image/{type_img};base64,{donnees_couv}" style="height:76px">'
                    f'<span style="color:#808495;font-size:0.9rem">{html.escape(texte_source)}</span>'
                    f'</div>', unsafe_allow_html=True)
    else:
        st.caption(texte_source)


@st.cache_resource(show_spinner=False)
def index_des(dossiers: tuple[str, ...]) -> Index:
    return Index(charger_chapitres(list(dossiers)))


@st.cache_resource(show_spinner=False)
def vecteurs_de(_index: Index, cle: tuple, dossier_cache: str):
    """Index vectoriel des mêmes morceaux (cle sert seulement au cache de Streamlit).
    En cas d'échec (pas d'internet au 1er téléchargement du modèle…), renvoie le message
    d'erreur : il est gardé en cache lui aussi, pour ne pas réessayer à chaque clic."""
    from vecteurs import IndexVectoriel
    try:
        return IndexVectoriel(_index.morceaux, dossier_cache)
    except Exception as e:
        return str(e)


@st.cache_resource(show_spinner=False)
def reranker_charge():
    """Le reranker sur la carte graphique, ou le message d'erreur (gardé en cache aussi)."""
    from vecteurs import Reranker
    try:
        return Reranker()
    except Exception as e:
        return str(e)


@st.cache_data(show_spinner=False)
def references_de(racine: str) -> dict:
    """Les références du livre classées par paragraphe (fichier rag-references.txt)."""
    return charger_references(racine)


@st.cache_resource(show_spinner=False)
def glossaire_du(dossiers: tuple) -> Index | None:
    """dossiers : couples (dossier du glossaire, sigle du livre ; "" pour Janeway)."""
    entrees = [m for d, sigle in dossiers for m in charger_glossaire(d, sigle)]
    return Index(entrees) if entrees else None


exemple = (T["exemple"] if avec_janeway
           else T["exemple_livre"].format(q=livres[choix_livre].exemple) if livres[choix_livre].exemple
           else T["exemple_autre"])


def nom_chapitre(c: str) -> str:
    """« 16 » → « Chapter 16 » (livre principal) ; « MBoC 12 » reste tel quel (autre livre)."""
    return f"{T['chapitre']} {c}" if c.isdigit() else c


with st.sidebar:
    st.header(T["reglages"])
    dossier = st.text_input(T["dossier"], DOSSIER_DEFAUT, help=T["dossier_aide"], key="dossier")
    if not tous_chapitres:
        st.error(T["dossier_erreur"])
        st.stop()
    # Seulement les chapitres du livre choisi (ou de tous les livres).
    disponibles = {c.cle: c for c in tous_chapitres
                   if (avec_janeway and not c.livre) or (c.livre and c.sigle in sigles_choisis)}
    choisis = st.multiselect(T["chapitres"], list(disponibles), default=list(disponibles),
                             format_func=nom_chapitre, key=f"chapitres_{choix_livre}")
    # Chaque livre a son glossaire (sous-dossier glossaire/) : seulement ceux des livres choisis
    # (avec Alberts seul, aucune définition de Janeway).
    d_glossaires = tuple((str(d), s) for d, s in
                         ([(dossier_glossaire(dossier), "")] if avec_janeway else [])
                         + [(dossier_glossaire(livres[s].dossier), s) for s in sigles_choisis] if d)
    index_glossaire = glossaire_du(d_glossaires) if d_glossaires else None
    avec_glossaire = bool(index_glossaire) and st.checkbox(T["inclure_glossaire"], value=True)
    # Outils GWAS (immunologie/génétique) : seulement avec Janeway.
    avec_gwas = avec_janeway and st.checkbox(T["gwas"], value=False, help=T["gwas_aide"])
    if vecteurs_disponibles():
        avec_vecteurs = st.checkbox(T["vecteurs"], value=True, help=T["vecteurs_aide"])
    else:
        avec_vecteurs = False
        st.caption(T["vecteurs_absent"])
    avec_reranker = gpu_disponible() and st.checkbox(T["reranker"], value=True, help=T["reranker_aide"])
    if not gpu_disponible():
        # Avant, la case disparaissait sans explication : on dit pourquoi.
        st.caption(T["reranker_absent"].format(e=raison_sans_gpu()))
    cle = st.text_input(T["cle"], type="password", help=T["cle_aide"])
    taille = st.slider(T["taille"], 30, 100, 60, step=10, help=T["taille_aide"])
    nb_images = st.slider(T["nb_images"], 0, 8, 4, help=T["nb_images_aide"])
    k = st.slider(T["k"], 3, 15, 8)

if not choisis:
    st.warning(T["aucun_chapitre"])
    st.stop()
with st.spinner(T["index_en_cours"]):
    index = index_des(tuple((str(disponibles[c].dossier), disponibles[c].sigle) for c in choisis))

vect = vect_glossaire = None
if avec_vecteurs:
    with st.spinner(T["vecteurs_calcul"]):
        vect = vecteurs_de(index, tuple(sorted(choisis)), dossier)
        if avec_glossaire and not isinstance(vect, str):
            vect_glossaire = vecteurs_de(index_glossaire, ("glossaire",) + tuple(d for d, _ in d_glossaires), dossier)
    erreur = next((v for v in (vect, vect_glossaire) if isinstance(v, str)), None)
    if erreur:
        st.warning(T["vecteurs_erreur"].format(e=erreur))
        vect = vect_glossaire = None
    else:
        if vect.repli:
            st.warning(T["vecteurs_repli"].format(e=vect.repli))
        with st.sidebar:
            st.caption(T["vecteurs_gpu"].format(m=vect.modele_nom, g=nom_gpu()) if vect.sur_gpu
                       else T["vecteurs_cpu"].format(m=vect.modele_nom))

reranker = None
if avec_reranker:
    with st.spinner(T["reranker_calcul"]):
        reranker = reranker_charge()
    if isinstance(reranker, str):
        st.warning(T["reranker_erreur"].format(e=reranker))
        reranker = None

nb_txt = sum(m.type == "texte" for m in index.morceaux)
nb_fig = sum(m.type == "figure" for m in index.morceaux)
st.caption(T["index"].format(chap=", ".join(nom_chapitre(c) for c in choisis),
                             txt=nb_txt, fig=nb_fig))

def montant(dollars: float, decimales: int = 2) -> tuple[str, str]:
    """Montant en dollars et en centimes, avec la virgule en français."""
    d = f"{dollars:.{decimales}f}"
    c = f"{dollars * 100:.1f}" if dollars < 0.01 else f"{dollars * 100:.0f}"
    if langue != "English":
        d, c = d.replace(".", ","), c.replace(".", ",")
    return d, c


def texte_cout(usage: dict) -> str:
    """Ligne « Coût de cette question : … » à partir des tokens comptés."""
    d, c = montant(cout(usage.get("entree_facturee", usage.get("entree", 0)), usage.get("sortie", 0)), 3)
    nombre = lambda n: f"{n:,}".replace(",", " ")  # noqa: E731
    return T["cout_question"].format(entree=nombre(usage.get("entree", 0)),
                                     sortie=nombre(usage.get("sortie", 0)), cout=d, cents=c)


# Les onglets propres à l'immunologie (glossaire de Janeway, cellules immunitaires, SMR, guide)
# n'apparaissent que si Janeway est choisi.
# Le glossaire est celui du livre choisi : son onglet apparaît aussi pour un autre livre qui en a un.
noms_onglets = [T["onglet_question"], T["onglet_lire"], T["onglet_quiz"], T["onglet_notes"],
                T["onglet_comparer"], T["onglet_resume"]]
if avec_janeway or index_glossaire:
    noms_onglets.append(T["onglet_glossaire"])
if avec_janeway:
    noms_onglets += [T["onglet_cellules"], T["onglet_smr"], T["onglet_manuel"]]
onglets = list(st.tabs(noms_onglets)) + [None] * 4
tab_q, tab_l, tab_quiz, tab_notes, tab_c, tab_r, tab_g, tab_cel, tab_smr, tab_man = onglets[:10]

if tab_man is not None:
    with tab_man:
        # Le manuel affiché dans la page (même texte que le PDF, rag/docs/generer_manuels.py le refait).
        page_manuel = Path(__file__).parent / "docs" / ("manuel-fr.html" if langue == "Français" else "manual-en.html")
        if page_manuel.exists():
            if hasattr(st, "iframe"):  # Streamlit récent
                st.iframe(page_manuel, height="content")
            else:
                components.html(page_manuel.read_text(encoding="utf-8"), height=900, scrolling=True)
        else:
            st.info(T["manuel_absent"])


# Onglet Analyses génétiques : résultats de rag/smr.py, sans appel à Claude (sauf bouton « Expliquer »).
if tab_smr is not None:
    with tab_smr:
        st.caption(T["smr_intro"])
        noms_smr = resultats_smr.analyses(dossier)
        if not noms_smr:
            st.info(T["smr_aucune"].format(d=resultats_smr.dossier(dossier)))
        else:
            import altair as alt
            aide_smr = "\n\n".join(resultats_smr.description(dossier, n, langue) for n in noms_smr)
            nom_smr = st.selectbox(T["smr_choix"], noms_smr, help=aide_smr)
            st.caption(resultats_smr.description(dossier, nom_smr, langue))
            res_smr = resultats_smr.charger(dossier, nom_smr)
            coh = resultats_smr.cohorte()
            retenus = resultats_smr.avec_cohorte(resultats_smr.meilleurs(res_smr), nom_smr, coh)
            r_coh = resultats_smr.resume_cohorte(nom_smr, coh)
            if r_coh:
                part = "–" if r_coh["nettes"] == 0 else f"{r_coh['part']:.0%}"
                st.info(T["smr_cohorte"].format(testees=r_coh["testees"], nettes=r_coh["nettes"],
                                                meme=r_coh["meme_sens"], part=part))
            elif coh is None:
                st.caption(T["smr_cohorte_absente"].format(f=resultats_smr.COHORTE_DEFAUT))
            compte = (res_smr.assign(retenu=res_smr["smr_sig"] & res_smr["coloc"])
                      .groupby("cell_type").agg(smr=("smr_sig", "sum"), coloc=("coloc", "sum"),
                                                kept=("retenu", "sum"))
                      .sort_values("kept", ascending=False).reset_index())
            st.markdown(f"**{T['smr_graphe']}**", help=T["aide_graphe"])
            st.altair_chart(alt.Chart(compte).mark_bar().encode(
                x=alt.X("kept:Q", title=None), y=alt.Y("cell_type:N", sort="-x", title=None),
                tooltip=["cell_type", "kept", "smr", "coloc"]).properties(height=max(250, 18 * len(compte))),
                width="stretch")
            genes = resultats_smr.par_gene(res_smr)
            if "cohort" in retenus:
                # Meilleur verdict du gène dans la cohorte, tous types de cellules confondus.
                ordre_v = {"✓": 0, "✗": 1, "~": 2, "": 3}
                verdicts = retenus.groupby("symbol")["cohort"].agg(lambda v: min(v, key=lambda x: ordre_v.get(x, 3)))
                genes["cohort"] = genes["symbol"].map(verdicts).fillna("")
            st.markdown(f"**{T['smr_genes']}** ({len(genes)})", help=T["aide_genes"])

            def colonnes_aide(cols) -> dict:
                """Bulles d'aide des colonnes (survol du titre), et format des p-valeurs."""
                conf = {}
                for c in cols:
                    aide = T.get(f"col_{c}")
                    if c.startswith("p_") or c == "best_p_smr":
                        conf[c] = st.column_config.NumberColumn(c, help=aide, format="%.1e")
                    elif c == "cohort_p":
                        conf[c] = st.column_config.NumberColumn(c, help=aide, format="%.1e")
                    elif c in ("b_smr", "pp_h4", "cohort_coef"):
                        conf[c] = st.column_config.NumberColumn(c, help=aide, format="%.2f")
                    elif aide:
                        conf[c] = st.column_config.Column(c, help=aide)
                return conf
            c1, c2 = st.columns([2, 3])
            filtre_smr = c1.text_input(T["smr_filtre"], key="filtre_smr").strip().lower()
            vue = c2.radio(T["smr_vue"], [T["smr_vue_gene"], T["smr_vue_ligne"]], horizontal=True)
            if vue == T["smr_vue_gene"]:
                tableau = genes
                if filtre_smr:
                    tableau = genes[genes["symbol"].str.lower().str.contains(filtre_smr, regex=False)
                                    | genes["cell_types"].str.lower().str.contains(filtre_smr, regex=False)]
                st.dataframe(tableau, hide_index=True, width="stretch", column_config=colonnes_aide(tableau.columns))
            else:
                # Une ligne par gène × type cellulaire (comme dans le fichier de log).
                tableau = retenus[[c for c in ["cell_type", "symbol", "top_snp", "b_smr", "p_smr", "pp_h4",
                                               "cohort", "cohort_coef", "cohort_p"] if c in retenus]]
                if filtre_smr:
                    tableau = tableau[tableau["symbol"].str.lower().str.contains(filtre_smr, regex=False)
                                      | tableau["cell_type"].str.lower().str.contains(filtre_smr, regex=False)]
                st.dataframe(tableau, hide_index=True, width="stretch", column_config=colonnes_aide(tableau.columns))
            if not genes.empty:
                gene = st.selectbox(T["smr_gene"], list(genes["symbol"]), help=T["aide_detail"])
                lignes = retenus[retenus["symbol"] == gene]
                detail = lignes[[c for c in ["cell_type", "symbol", "gene", "top_snp", "b_smr", "p_smr", "pp_h4",
                                             "p_eqtl", "p_gwas", "cohort", "cohort_coef", "cohort_p"] if c in lignes]]
                st.dataframe(detail, hide_index=True, width="stretch", column_config=colonnes_aide(detail.columns))
                meilleur = lignes.iloc[0]
                q = T["smr_question"].format(
                    trait=nom_smr, gene=gene, cellules=", ".join(dict.fromkeys(lignes["cell_type"])),
                    sens=T["smr_sens_moins"] if meilleur["b_smr"] < 0 else T["smr_sens_plus"],
                    b=meilleur["b_smr"], p=meilleur["p_smr"], pp=meilleur["pp_h4"])
                if "cohort_p" in lignes and lignes["cohort_p"].notna().any():
                    # Ajoute à la question le résultat le plus net dans la cohorte de l'utilisateur.
                    rc = lignes.loc[lignes["cohort_p"].idxmin()]
                    q += T["smr_question_cohorte"].format(
                        gene=gene, cellule=resultats_smr.TYPES_COHORTE.get(rc["cell_type"], rc["cell_type"]),
                        coef=rc["cohort_coef"], p=rc["cohort_p"],
                        accord=T["smr_accord"] if (rc["cohort_coef"] > 0) == (rc["b_smr"] > 0) else T["smr_desaccord"])
                st.caption(q)
                # La réponse s'affiche ici même, sous le bouton (et reste affichée ensuite).
                cle_rep = f"smr_rep_{nom_smr}_{gene}"
                if st.button(T["smr_expliquer"], type="primary"):
                    cl = client(cle or None)
                    try:
                        with st.spinner(T["recherche"]):
                            usage_s: dict = {}
                            requete_s = requete_anglaise(cl, q, usage_s)
                            trouves_s = rechercher(index, requete_s, k,
                                                   index_glossaire if avec_glossaire else None,
                                                   vect=vect, vect_glossaire=vect_glossaire, reranker=reranker)
                        st.subheader(T["reponse"])
                        texte_s = st.write_stream(repondre(cl, q, trouves_s, langue, nb_images, titre, [], usage_s))
                        st.session_state[cle_rep] = (texte_s, usage_s)
                    except anthropic.AuthenticationError:
                        st.error(T["err_cle"])
                    except anthropic.APIConnectionError:
                        st.error(T["err_connexion"])
                    except anthropic.APIStatusError as e:
                        st.error(T["err_api"].format(code=e.status_code, msg=e.message))
                    except TypeError:
                        st.error(T["err_sans_cle"])
                elif cle_rep in st.session_state:
                    st.subheader(T["reponse"])
                    st.markdown(st.session_state[cle_rep][0])
                if cle_rep in st.session_state:
                    st.caption(texte_cout(st.session_state[cle_rep][1]))


@st.cache_data(show_spinner=False)
def coloc_de(racine: str):
    """Tableau des colocalisations TenK10K (None si les données sont absentes)."""
    if not tenk10k.disponible(racine):
        return None
    barre = st.progress(0.0, T["cel_lecture"])
    # 40 000 petits fichiers : on ne met la barre à jour que tous les 200 fichiers.
    df = tenk10k.charger(racine, lambda i, n: (i % 200 == 0 or i == n)
                         and barre.progress(i / n, T["cel_lecture"] + f" {i}/{n}"))
    barre.empty()
    return df


coloc = coloc_de(dossier) if avec_janeway else None

# Onglet Cellules immunitaires × traits : colocalisations TenK10K, sans appel à Claude.
if tab_cel is not None:
    with tab_cel:
        st.caption(T["cel_intro"])
        if coloc is None:
            st.info(T["cel_absent"].format(d=tenk10k.dossier_donnees(dossier)))
        elif coloc.empty:
            st.warning(T["cel_vide"])
        else:
            import altair as alt
            st.caption(T["cel_resume"].format(n=f"{len(coloc):,}".replace(",", " "),
                                              t=coloc["trait"].nunique(), c=coloc["cell_type"].nunique()))
            seuil = st.slider(T["cel_seuil"], 0.5, 0.99, tenk10k.SEUIL_DEFAUT, 0.01)
            classement = tenk10k.classement_traits(coloc, seuil)
            st.markdown(f"**{T['cel_classement']}**")
            st.dataframe(classement, hide_index=True, width="stretch")
            tab = tenk10k.tableau(coloc, seuil)
            if not tab.empty:
                st.markdown(f"**{T['cel_carte']}**")
                ordre = list(classement["trait"])
                carte = alt.Chart(tab).mark_rect().encode(
                    x=alt.X("cell_type:N", title=None, sort="-color"),
                    y=alt.Y("trait:N", title=None, sort=ordre),
                    color=alt.Color("n_genes:Q", scale=alt.Scale(scheme="blues"), title="n"),
                    tooltip=["trait", "cell_type", "n_genes"],
                ).properties(height=max(300, 14 * len(ordre)))
                st.altair_chart(carte, width="stretch")
            gene = st.text_input(T["cel_gene"]).strip()
            if gene:
                choix = (coloc["gene"].str.lower() == gene.lower()) | (coloc["symbol"].str.lower() == gene.lower())
                st.dataframe(coloc[choix & (coloc["pp_h4"] >= seuil)].sort_values("pp_h4", ascending=False)
                             [["trait", "category", "cell_type", "symbol", "gene", "pp_h4", "top_snp"]],
                             hide_index=True, width="stretch")
            if st.button(T["cel_relire"]):
                tenk10k.fichier_cache(dossier).unlink(missing_ok=True)
                coloc_de.clear()
                st.rerun()

# Onglet Comparer : les passages trouvés par BM25 seul, par les vecteurs seuls et par l'hybride,
# côte à côte. Pas de réponse de Claude (seulement la traduction, facultative).
with tab_c:
    st.caption(T["comp_intro"])
    if vect is None:
        st.info(T["comp_sans_vecteurs"])
    else:
        q_comp = st.text_input(T["comp_question"], placeholder=exemple, key="q_comp")
        traduire = st.checkbox(T["comp_traduire"], value=True, help=T["comp_traduire_aide"])
        if st.button(T["comp_bouton"], type="primary") and q_comp.strip():
            requete_c = q_comp
            if traduire:
                try:
                    with st.spinner(T["recherche"]):
                        usage_c: dict = {}
                        requete_c = requete_anglaise(client(cle or None), q_comp, usage_c)
                        d, c = montant(cout(usage_c.get("entree", 0), usage_c.get("sortie", 0)), 3)
                        st.session_state["cout_comparaison"] = T["cout_traduction"].format(cout=d, cents=c)
                except (anthropic.APIError, TypeError) as e:
                    st.error(T["err_api"].format(code=getattr(e, "status_code", "-"), msg=str(e)))
                    st.stop()
            if not traduire:
                st.session_state.pop("cout_comparaison", None)
            st.session_state["comparaison"] = (requete_c, comparer(index, vect, requete_c, k, reranker))
        if st.session_state.get("comparaison"):
            requete_c, res = st.session_state["comparaison"]
            st.caption(T["requete"].format(q=" · ".join(requete_c.splitlines())))
            if st.session_state.get("cout_comparaison"):
                st.caption(st.session_state["cout_comparaison"])
            ids_bm25 = {m.id for m in res["bm25"]}
            ids_sens = {m.id for m in res["vecteurs"]}
            st.markdown(T["comp_communs"].format(n=len(ids_bm25 & ids_sens), k=len(res["bm25"])))

            def pastille(m) -> str:
                return "🟢" if m.id in ids_bm25 and m.id in ids_sens else "🔵" if m.id in ids_sens else "🟠"

            colonnes = [("bm25", T["comp_bm25"]), ("vecteurs", T["comp_vecteurs"]), ("hybride", T["comp_hybride"])]
            if "reranker" in res:
                colonnes[2] = ("hybride", T["comp_hybride"].split(" (")[0])
                colonnes.append(("reranker", T["comp_reranker"]))
            for col, (cle_res, titre_col) in zip(st.columns(len(colonnes)), colonnes):
                with col:
                    st.markdown(f"**{titre_col}**")
                    for rang, m in enumerate(res[cle_res], start=1):
                        nom = m.figure if m.type == "figure" else m.section
                        with st.expander(f"{rang}. {pastille(m)} {nom}"):
                            st.write(m.texte)

# Onglet Résumé : le chapitre entier est envoyé à Claude (pas de recherche BM25/vecteurs).
# Le résumé est enregistré dans <dossier>/.resumes/ : le relire ensuite ne coûte rien.
with tab_r:
    st.caption(T["resume_intro"])
    chap = st.selectbox(T["resume_choix"], list(disponibles), format_func=nom_chapitre)
    ch = disponibles[chap]
    texte_chap = texte_complet_chapitre(ch.dossier, ch.sigle)
    titre_chap = ch.livre.titre if ch.livre else titre
    fichier_resume = (Path(dossier).expanduser() / ".resumes"
                      / f"{ch.sigle + '-' if ch.sigle else ''}chapitre{ch.numero}-{'en' if langue == 'English' else 'fr'}.json")
    deja = json.loads(fichier_resume.read_text(encoding="utf-8")) if fichier_resume.exists() else None

    tokens_estimes, cout_estime = estimer_cout(texte_chap)
    d, c = montant(cout_estime)
    st.markdown(T["resume_estimation"].format(mots=f"{len(texte_chap.split()):,}".replace(",", " "),
                                              tokens=f"{tokens_estimes:,}".replace(",", " "), cout=d, cents=c))
    if st.button(T["resume_refaire"] if deja else T["resume_bouton"], type="secondary" if deja else "primary"):
        cl = client(cle or None)
        usage: dict = {}
        try:
            with st.spinner(T["resume_en_cours"]):
                resume = st.write_stream(resumer_chapitre(cl, str(ch.numero), texte_chap, langue, titre_chap, usage))
        except anthropic.AuthenticationError:
            st.error(T["err_cle"])
            st.stop()
        except anthropic.APIConnectionError:
            st.error(T["err_connexion"])
            st.stop()
        except anthropic.APIStatusError as e:
            st.error(T["err_api"].format(code=e.status_code, msg=e.message))
            st.stop()
        except TypeError:
            st.error(T["err_sans_cle"])
            st.stop()
        reel = cout(usage.get("entree", 0), usage.get("sortie", 0))
        d, c = montant(reel)
        st.success(T["resume_cout"].format(entree=f"{usage.get('entree', 0):,}".replace(",", " "),
                                           sortie=f"{usage.get('sortie', 0):,}".replace(",", " "), cout=d, cents=c))
        fichier_resume.parent.mkdir(parents=True, exist_ok=True)
        fichier_resume.write_text(json.dumps({
            "resume": resume, "entree": usage.get("entree", 0), "sortie": usage.get("sortie", 0),
            "cout": reel, "date": time.strftime("%d/%m/%Y %H:%M")}, ensure_ascii=False), encoding="utf-8")
    elif deja:
        st.info(T["resume_enregistre"].format(date=deja["date"], cout=montant(deja["cout"])[0]))
        st.markdown(deja["resume"])

# Onglet Glossaire : consultation directe, sans appel à Claude (donc sans coût).
if tab_g is not None:
    with tab_g:
        if not index_glossaire:
            st.info(T["pas_glossaire"].format(d=Path(dossier).expanduser() / "glossaire"))
        else:
            entrees = sorted(index_glossaire.morceaux, key=lambda m: m.section.lstrip("-").lower())
            filtre = st.text_input(T["chercher_terme"], key="filtre_glossaire").strip().lower()
            if filtre:
                # D'abord les termes qui contiennent le mot cherché, puis les définitions.
                entrees = ([m for m in entrees if filtre in m.section.lower()]
                           + [m for m in entrees if filtre not in m.section.lower() and filtre in m.texte.lower()])
            st.caption(T["nb_termes"].format(n=min(len(entrees), 100), total=len(index_glossaire.morceaux)))
            deux_livres = len({m.livre for m in index_glossaire.morceaux}) > 1
            for m in entrees[:100]:
                definition = m.texte[len(m.section):].strip()
                # Avec plusieurs livres, on précise d'où vient la définition.
                origine = f" *({m.livre or titre.split(',')[0]})*" if deux_livres else ""
                st.markdown(f"**{m.section}**{origine} {definition}")

with tab_q:
    question = st.text_input(T["question"], placeholder=exemple, key="question")


    def poser_suivi(q: str) -> None:
        """Clic sur une question de suivi : elle remplace la question et part tout de suite."""
        st.session_state["question"] = q
        st.session_state["poser"] = True


    def afficher_image(chemin: Path, largeur: int) -> None:
        """Envoie l'image d'origine au navigateur, qui la réduit lui-même : elle reste nette,
        y compris sur un écran haute résolution (st.image la recompresserait à la taille demandée)."""
        donnees = base64.b64encode(Path(chemin).read_bytes()).decode()
        st.markdown(f'<img src="data:image/png;base64,{donnees}" '
                    f'style="width:{largeur}px;max-width:100%;height:auto">', unsafe_allow_html=True)


    resultat = st.session_state.get("resultat")

    demande = st.button(T["demander"], type="primary") or st.session_state.pop("poser", False)
    if demande and question.strip():
        cl = client(cle or None)
        try:
            with st.spinner(T["recherche"]):
                usage: dict = {}
                requete = requete_anglaise(cl, question, usage)
                trouves = rechercher(index, requete, k,
                                      index_glossaire if avec_glossaire else None,
                                      vect=vect, vect_glossaire=vect_glossaire, reranker=reranker)
            st.caption(T["requete"].format(q=" · ".join(requete.splitlines())))

            st.subheader(T["reponse"])
            suivi: list[str] = []
            appels_gwas: list | None = [] if avec_gwas else None
            reponse = st.write_stream(repondre(cl, question, trouves, langue, nb_images, titre, suivi, usage,
                                               appels_gwas, dossier,
                                               coloc if coloc is not None and not coloc.empty else None,
                                               livres))
        except anthropic.AuthenticationError:
            st.error(T["err_cle"])
            st.stop()
        except anthropic.APIConnectionError:
            st.error(T["err_connexion"])
            st.stop()
        except anthropic.APIStatusError as e:
            st.error(T["err_api"].format(code=e.status_code, msg=e.message))
            st.stop()
        except TypeError:
            st.error(T["err_sans_cle"])
            st.stop()
        # On garde la réponse : changer un réglage (ex. taille des figures) ne la fait pas disparaître.
        resultat = {"requete": requete, "trouves": trouves, "reponse": reponse, "suivi": suivi, "usage": usage,
                    "gwas": appels_gwas,
                    "images": [m.figure for m in figures_a_joindre(trouves, nb_images)]}
        st.session_state["resultat"] = resultat
    elif resultat:
        st.caption(T["requete"].format(q=" · ".join(resultat["requete"].splitlines())))
        st.subheader(T["reponse"])
        st.markdown(resultat["reponse"])

    if resultat:
        trouves, reponse = resultat["trouves"], resultat["reponse"]
        if resultat.get("usage"):
            st.caption(texte_cout(resultat["usage"]))

        # Questions de suivi proposées par Claude : un clic les pose directement.
        if resultat.get("suivi"):
            st.markdown(f"**{T['suivi']}**")
            for i, q in enumerate(resultat["suivi"]):
                st.button(f"➜ {q}", key=f"suivi{i}", on_click=poser_suivi, args=(q,))

        # Appels au GWAS Catalog faits par Claude, et liens vers les études citées.
        if resultat.get("gwas") is not None:
            with st.container(border=True):
                st.markdown(f"**{T['gwas_titre']}**")
                etudes = etudes_citees(reponse)
                if etudes:
                    st.markdown(T["gwas_etudes"] + " · ".join(
                        f"[{a}]({LIEN_ETUDE.format(a)})" for a in etudes))
                if not resultat["gwas"]:
                    st.caption(T["gwas_aucun"])
                for a in resultat["gwas"]:
                    params = ", ".join(f"{k}={v}" for k, v in a["entree"].items())
                    etat = a.get("erreur") or T["gwas_resultats"].format(n=a.get("nb", 0))
                    st.caption(f"`{a['outil']}` ({params}) : {etat}")

        # Définitions du glossaire envoyées à Claude, affichées sous la réponse.
        definitions = [m for m in trouves if m.type == "glossaire"]
        if definitions:
            with st.container(border=True):
                st.markdown(f"**{T['definitions']}**")
                for m in definitions:
                    st.markdown(f"**{m.section}** {m.texte[len(m.section):].strip()}")

        # Références du livre (fichier rag-references.txt) pour les paragraphes cités dans la réponse
        # (ou, à défaut, pour les paragraphes retrouvés). Affichage seul : rien n'est envoyé à Claude.
        refs = references_de(dossier)
        if refs:
            cles = [c for c in sections_citees(reponse, sigles) if c in refs]
            titre_refs = T["references"]
            if not cles:
                titre_refs = T["references_trouves"]
                cles = list(dict.fromkeys(m.section.split(" ")[0] for m in trouves
                                          if m.type == "texte" and not m.livre
                                          and m.section.split(" ")[0] in refs))
            if cles:
                st.markdown(f"**{titre_refs}**")
                for c in cles:
                    r = refs[c]
                    nb = sum(not x.startswith("### ") for x in r.references)
                    with st.expander(f"{c} {r.titre} — {T['nb_refs'].format(n=nb)}"):
                        for x in r.references:
                            st.markdown(f"**{x[4:]}**" if x.startswith("### ") else f"- {x}")

        # Images des figures citées dans la réponse, affichées sans agrandissement (plus nettes)
        par_nom = {m.figure: m for m in index.morceaux if m.type == "figure"}
        citees = [par_nom[f] for f in figures_citees(reponse, sigles) if f in par_nom]
        if citees:
            st.subheader(T["figures"])
            for m in citees:
                if m.images:
                    for image in m.images:          # plusieurs captures pour un Panel
                        afficher_image(image, max(150, Image.open(image).width * taille // 100))
                    st.caption(m.texte)
                    with st.expander(T["taille_reelle"].format(fig=m.figure)):
                        for image in m.images:
                            st.image(str(image), width=Image.open(image).width, output_format="PNG")
                else:
                    st.markdown(f"**{m.figure}** {T['introuvable']} : {m.texte}")

        with st.expander(T["extraits"]):
            images = resultat.get("images") or []
            st.caption(T["images_jointes"] + (", ".join(images) if images else T["aucune"]))
            for m in trouves:
                st.markdown(f"**{m.figure if m.type == 'figure' else m.section if m.type == 'texte' else m.id}**")
                st.write(m.texte)


@st.cache_data(show_spinner=False)
def morceaux_du_chapitre(dossier_chap: str, sigle: str) -> list:
    return charger_chapitre(dossier_chap, sigle)


# Une page de l'onglet Lire ne dépasse pas ces limites. Au-delà de 500 éléments en attente d'envoi,
# Streamlit abandonne le navigateur sans message : la page reste figée, même en changeant de chapitre.
LIRE_MAX_ELEMENTS = 300
LIRE_MAX_OCTETS = 15_000_000


@st.cache_data(show_spinner=False)
def pages_a_lire(dossier_chap: str, sigle: str, sections: tuple[str, ...]) -> list[list[str]]:
    """Répartit les sections choisies en pages assez légères pour être affichées d'un coup."""
    morceaux = morceaux_du_chapitre(dossier_chap, sigle)
    legendes = {m.figure: m for m in morceaux if m.type == "figure"}
    pages: list[list[str]] = []
    elements = octets = 0
    for sec in sections:
        ms = [m for m in morceaux if m.type == "texte" and m.section == sec]
        images = [i for f in dict.fromkeys(f for m in ms for f in m.figures_citees if f in legendes)
                  for i in legendes[f].images]
        # 10 : le titre, la traduction et la zone de notes ; 2 par image : l'image et sa légende.
        e = 10 + sum(len(m.texte.split("\n\n")) for m in ms) + 2 * len(images)
        o = sum(i.stat().st_size for i in images)
        if not pages or elements + e > LIRE_MAX_ELEMENTS or octets + o > LIRE_MAX_OCTETS:
            pages.append([])
            elements = octets = 0
        pages[-1].append(sec)
        elements += e
        octets += o
    return pages


def erreur_api(e: Exception) -> None:
    if isinstance(e, anthropic.AuthenticationError):
        st.error(T["err_cle"])
    elif isinstance(e, anthropic.APIConnectionError):
        st.error(T["err_connexion"])
    elif isinstance(e, anthropic.APIStatusError):
        st.error(T["err_api"].format(code=e.status_code, msg=e.message))
    else:
        st.error(T["err_sans_cle"])


ERREURS_CLAUDE = (anthropic.AuthenticationError, anthropic.APIConnectionError, anthropic.APIStatusError, TypeError)


# Notes personnelles : une note par section, écrite sous la section dans l'onglet Lire, relue et cherchée
# dans l'onglet Notes. Enregistrées dans <dossier>/.notes/notes.json (clé « chapitre|section »).
def fichier_notes() -> Path:
    return Path(dossier).expanduser() / ".notes" / "notes.json"


def lire_notes() -> dict:
    f = fichier_notes()
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def dossier_images_notes() -> Path:
    return fichier_notes().parent / "images"


def enregistrer_image_note(fichier) -> str:
    """Copie une image (envoyée par le navigateur, ou chemin d'un fichier du PC) dans .notes/images/
    (nom = empreinte du contenu) et renvoie ce nom."""
    donnees = fichier.read_bytes() if isinstance(fichier, Path) else fichier.getvalue()
    ext = Path(fichier.name).suffix.lower() or ".png"
    nom = hashlib.sha1(donnees).hexdigest()[:16] + ext
    d = dossier_images_notes()
    d.mkdir(parents=True, exist_ok=True)
    if not (d / nom).exists():
        (d / nom).write_bytes(donnees)
    return nom


EXTENSIONS_IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
# Dossier des captures d'écran du PC où tourne l'appli (réglable par RAG_CAPTURES).
DOSSIERS_CAPTURES = ["~/Pictures/Screenshots", "~/Images/Captures d’écran", "~/Images/Captures d'écran",
                     "~/Images/Screenshots", "~/Pictures", "~/Images"]


def dossiers_captures() -> list[Path]:
    """Dossiers où chercher les captures d'écran : ceux de RAG_CAPTURES (séparés par « : »)
    et tous les dossiers ~/captures-* (par exemple les captures d'autres PC montées avec sshfs) ;
    à défaut, le premier dossier d'images habituel."""
    def a_des_images(p: Path) -> bool:
        try:
            return p.is_dir() and any(f.suffix.lower() in EXTENSIONS_IMAGES for f in p.iterdir())
        except OSError:            # montage sshfs coupé
            return False

    choisis = [Path(d).expanduser() for d in os.environ.get("RAG_CAPTURES", "").split(":") if d.strip()]
    choisis += sorted(Path.home().glob("captures-*"))
    trouves = [p for p in dict.fromkeys(choisis) if a_des_images(p)]
    if trouves:
        return trouves
    return [p for p in (Path(d).expanduser() for d in DOSSIERS_CAPTURES) if a_des_images(p)][:1]


def acces_local() -> bool:
    """Vrai si la page est ouverte depuis le PC lui-même ou le réseau local (pas par l'adresse publique) :
    la liste des captures d'écran n'est alors pas montrée aux collègues."""
    def prive(x: str) -> bool:
        x = x.strip().strip("[]")
        if x in ("", "localhost") or x.endswith(".local"):
            return True
        try:
            a = ipaddress.ip_address(x)
        except ValueError:
            return False          # un nom de domaine : l'adresse publique
        a = getattr(a, "ipv4_mapped", None) or a       # « ::ffff:127.0.0.1 »
        return a.is_private or a.is_loopback or a.is_link_local

    hote = st.context.headers.get("Host") or ""
    hote = hote.rsplit(":", 1)[0] if hote.count(":") == 1 or hote.startswith("[") else hote
    return prive(hote) and prive(st.context.ip_address or "")


def dernieres_captures(n: int = 12) -> list[Path]:
    """Les n captures les plus récentes, tous dossiers confondus."""
    images = []
    for d in dossiers_captures():
        try:
            images += [f for f in d.iterdir() if f.suffix.lower() in EXTENSIONS_IMAGES]
        except OSError:
            pass
    return sorted(images, key=lambda f: f.stat().st_mtime, reverse=True)[:n]


# Dans le texte d'une note, une capture est une marque « [📷 nom.png] » placée là où on l'a insérée.
MARQUE_IMAGE = re.compile(r"\[📷 ([0-9a-f]{16}\.(?:png|jpg|jpeg|gif|webp))\]")


def texte_avec_images(note: dict | None) -> str:
    """Texte de la note, avec à la fin la marque des images jointes avant les marques (anciennes notes)."""
    if not note:
        return ""
    texte = note.get("texte", "")
    manquantes = [n for n in note.get("images", []) if n not in MARQUE_IMAGE.findall(texte)]
    return texte + "".join(f"\n[📷 {n}]\n" for n in manquantes)


def afficher_note(texte: str) -> None:
    """Affiche une note : le texte, et chaque capture à l'endroit de sa marque."""
    morceaux = MARQUE_IMAGE.split(texte)
    for i, m in enumerate(morceaux):
        if i % 2 == 0:
            if m.strip():
                st.markdown(m.strip().replace("\n", "  \n"))     # garder les retours à la ligne
        else:
            image = dossier_images_notes() / m
            if image.exists():
                afficher_image(image, min(600, Image.open(image).width))
            else:
                st.caption(f"[📷 {m}] ?")


@st.cache_data(show_spinner=False, max_entries=200)
def miniature(chemin: str, date_modif: float) -> bytes:
    """Miniature 300 × 200 d'une capture, pour la choisir d'un coup d'œil.
    La date de modification fait partie de la clé du cache : une capture refaite est relue."""
    im = Image.open(chemin).convert("RGB")
    im.thumbnail((300, 200))
    cadre = Image.new("RGB", (300, 200), "white")      # toutes les miniatures ont la même taille
    cadre.paste(im, ((300 - im.width) // 2, (200 - im.height) // 2))
    tampon = io.BytesIO()
    cadre.save(tampon, "JPEG", quality=80)
    return tampon.getvalue()


def images_de(note: dict | None) -> list[Path]:
    """Les images d'une note qui existent encore sur le disque."""
    d = dossier_images_notes()
    return [d / nom for nom in (note or {}).get("images", []) if (d / nom).exists()]


def enregistrer_note(ch, sec: str, ordre: int, texte: str, images: list[str] | None = None) -> None:
    """Enregistre (ou supprime, si la note n'a ni texte ni image) la note d'une section.
    Relit le fichier juste avant d'écrire, pour ne pas effacer une note écrite entre-temps.
    Les fichiers image restent dans .notes/images/ (une même image peut servir à plusieurs notes)."""
    tout = lire_notes()
    cle_n = f"{ch.cle}|{sec}"
    images = list(dict.fromkeys(images or []))
    if texte.strip() or images:
        tout[cle_n] = {"chapitre": ch.cle, "sigle": ch.sigle, "numero": ch.numero, "section": sec,
                       "ordre": ordre, "texte": texte.strip(), "images": images,
                       "date": time.strftime("%d/%m/%Y %H:%M")}
    else:
        tout.pop(cle_n, None)
    f = fichier_notes()
    f.parent.mkdir(parents=True, exist_ok=True)
    temporaire = f.with_suffix(".tmp")
    temporaire.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding="utf-8")
    temporaire.replace(f)


# Onglet Lire : le texte d'un chapitre, d'une section à une autre, avec les figures citées.
# Le texte copié n'a pas de numéros de page : on choisit donc des sections (« 1-12 » à « 1-14 »).
with tab_l:
    st.caption(T["lire_intro"])
    chap_l = st.selectbox(T["lire_chapitre"], list(disponibles), format_func=nom_chapitre, key="lire_chap")
    ch_l = disponibles[chap_l]
    morceaux_l = morceaux_du_chapitre(str(ch_l.dossier), ch_l.sigle)
    sections_l = list(dict.fromkeys(m.section for m in morceaux_l if m.type == "texte"))
    if sections_l:
        court = lambda x: x if len(x) <= 70 else x[:67] + "…"  # noqa: E731
        if len(sections_l) > 1:
            debut, fin = st.select_slider(T["lire_sections"], options=sections_l,
                                          value=(sections_l[0], sections_l[min(2, len(sections_l) - 1)]),
                                          format_func=court, key=f"lire_plage_{chap_l}")
        else:
            debut = fin = sections_l[0]
        choisies = sections_l[sections_l.index(debut):sections_l.index(fin) + 1]
        pages_l = pages_a_lire(str(ch_l.dossier), ch_l.sigle, tuple(choisies))
        page_l = 1
        if len(pages_l) > 1:
            page_l = st.selectbox(
                T["lire_page"].format(n=len(pages_l)), range(1, len(pages_l) + 1),
                format_func=lambda i: f"{i} / {len(pages_l)} : {court(pages_l[i - 1][0])}",
                key=f"lire_page_{chap_l}_{debut}_{fin}")
            choisies = pages_l[page_l - 1]
        legendes_l = {m.figure: m for m in morceaux_l if m.type == "figure"}
        nombre = lambda n: f"{n:,}".replace(",", " ")  # noqa: E731

        # Traduction (interface en français seulement : en anglais, le livre se lit tel quel).
        # Une section à la fois, à la demande ; enregistrée dans <dossier>/.traductions/ pour être relue gratuitement.
        # Le texte envoyé : les paragraphes de la section et les légendes des figures qu'elle cite.
        avec_traduction = langue == "Français"
        fichier_trad = (Path(dossier).expanduser() / ".traductions"
                        / f"{ch_l.sigle + '-' if ch_l.sigle else ''}chapitre{ch_l.numero}-fr.json")
        traductions = (json.loads(fichier_trad.read_text(encoding="utf-8"))
                       if avec_traduction and fichier_trad.exists() else {})
        titre_l = ch_l.livre.titre if ch_l.livre else titre

        def a_traduire(sec: str) -> tuple[list[str], dict[str, str], str]:
            """Paragraphes et légendes de la section, et une empreinte du texte (pour savoir si
            une traduction enregistrée correspond encore au texte, après une mise à jour des données)."""
            ms = [m for m in morceaux_l if m.type == "texte" and m.section == sec]
            # Le code n'est pas traduit (ni envoyé) : il est affiché tel quel à sa place.
            paragraphes = [p for m in ms for p in m.texte.split("\n\n") if not est_code(p)]
            figs = dict.fromkeys(f for m in ms for f in m.figures_citees if f in legendes_l)
            legendes = {f: legendes_l[f].texte for f in figs}
            empreinte = hashlib.sha1(json.dumps([sec, paragraphes, legendes]).encode()).hexdigest()
            return paragraphes, legendes, empreinte

        def traduction_de(sec: str) -> dict | None:
            t = traductions.get(sec)
            return t if t and t.get("empreinte") == a_traduire(sec)[2] else None

        def traduire(sec: str) -> dict | None:
            """Appelle Claude, enregistre la traduction et renvoie-la (None en cas d'échec)."""
            paragraphes, legendes, empreinte = a_traduire(sec)
            usage_t: dict = {}
            try:
                with st.spinner(T["trad_en_cours"].format(s=sec)):
                    t = traduire_section(client(cle or None), sec, paragraphes, legendes, titre_l, usage_t)
            except ERREURS_CLAUDE as e:
                erreur_api(e)
                return None
            reel = cout(usage_t.get("entree", 0), usage_t.get("sortie", 0))
            if t is None:
                st.warning(T["trad_echec"].format(s=sec))
                return None
            t.update(empreinte=empreinte, entree=usage_t.get("entree", 0), sortie=usage_t.get("sortie", 0),
                     cout=reel, date=time.strftime("%d/%m/%Y %H:%M"))
            # Relire le fichier juste avant d'écrire : quelqu'un d'autre a pu traduire une autre section entre-temps.
            tout = json.loads(fichier_trad.read_text(encoding="utf-8")) if fichier_trad.exists() else {}
            tout[sec] = t
            fichier_trad.parent.mkdir(parents=True, exist_ok=True)
            fichier_trad.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding="utf-8")
            traductions[sec] = t
            d, c = montant(reel, 3)
            st.success(T["trad_cout"].format(entree=nombre(t["entree"]), sortie=nombre(t["sortie"]), cout=d, cents=c))
            return t

        def estimation(secs: list[str]) -> str:
            textes = [x for sec in secs for p, l, _ in [a_traduire(sec)] for x in p + list(l.values())]
            return montant(estimer_traduction(textes)[2])[1]

        montrer_trad = False
        if avec_traduction:
            st.caption(T["trad_intro"])
            montrer_trad = st.checkbox(T["trad_afficher"], value=True, key="lire_trad")
            manquantes = [sec for sec in choisies if traduction_de(sec) is None]
            if len(manquantes) > 1 and st.button(T["trad_tout"].format(n=len(manquantes), cents=estimation(manquantes)),
                                                 key=f"trad_tout_{chap_l}"):
                for sec in manquantes:
                    if traduire(sec) is None:
                        break
                montrer_trad = True

        # Légendes traduites de tout le chapitre : une figure s'affiche sous la première section qui la cite.
        legendes_fr = {f: t for sec in choisies if montrer_trad and traduction_de(sec)
                       for f, t in traduction_de(sec)["legendes"].items()}
        echapper = lambda x: re.sub(r"([$*_~`#<>\\])", r"\\\1", x)  # noqa: E731
        montrees: set = set()
        notes_l = lire_notes()
        for sec in choisies:
            trad = traduction_de(sec) if montrer_trad else None
            if avec_traduction and traduction_de(sec) is None and st.button(
                    T["trad_bouton"].format(cents=estimation([sec])), key=f"trad_{chap_l}_{sec}"):
                trad = traduire(sec)        # affichée tout de suite, même si la case est décochée
            if trad:
                legendes_fr.update(trad["legendes"])
            st.markdown(f"### {echapper(trad['titre']) if trad else sec}")
            ms = [m for m in morceaux_l if m.type == "texte" and m.section == sec]
            if trad:
                st.caption(T["trad_enregistree"].format(date=trad["date"], cents=montant(trad["cout"])[1]))
            i = 0
            for m in ms:
                paragraphes = m.texte.split("\n\n")
                for paragraphe in paragraphes:
                    if est_code(paragraphe):
                        st.code(code_de(paragraphe), language="python")
                        continue
                    # Échapper les caractères que Markdown interpréterait ($ = formule, * et _ = italique…).
                    st.markdown(echapper(trad["paragraphes"][i] if trad else paragraphe))
                    i += 1
                # Les figures citées dans ce passage, la première fois seulement.
                for fig in m.figures_citees:
                    f = legendes_l.get(fig)
                    if f is None or fig in montrees:
                        continue
                    montrees.add(fig)
                    for image in f.images:
                        afficher_image(image, max(150, Image.open(image).width * taille // 100))
                    st.caption(legendes_fr.get(fig, f.texte))
            if trad:
                with st.expander(T["trad_original"]):
                    for m in ms:
                        for paragraphe in m.texte.split("\n\n"):
                            if est_code(paragraphe):
                                continue            # déjà affiché dans la traduction
                            st.markdown(echapper(paragraphe))
            # Mes notes : sous chaque section. Une note existante s'affiche comme un petit document
            # (texte et captures à leur place) avec « ✏️ Modifier » ; sinon, la zone d'écriture est ouverte.
            note = notes_l.get(f"{ch_l.cle}|{sec}")
            cle_zone = f"note_{chap_l}_{sec}"
            cle_edit = f"edit_{cle_zone}"
            if cle_zone not in st.session_state:
                st.session_state[cle_zone] = texte_avec_images(note)
            with st.expander(T["notes_zone"] + (" ✏️" if note else ""), expanded=bool(note)):
                if note and not st.session_state.get(cle_edit):
                    afficher_note(note["texte"])
                    c1, c2 = st.columns([1, 3])
                    if c1.button(T["notes_modifier"], key=f"mod_{cle_zone}"):
                        st.session_state[cle_edit] = True
                        st.session_state[cle_zone] = texte_avec_images(note)   # le texte enregistré, à jour
                        st.rerun()
                    if f"ok_{cle_zone}" in st.session_state:
                        st.session_state.pop(f"ok_{cle_zone}")
                        c2.success(T["notes_enregistree"])
                    else:
                        c2.caption(T["notes_le"].format(date=note["date"]))
                else:
                    st.text_area(T["notes_label"], key=cle_zone, height="content", label_visibility="collapsed")
                    # Insérer une capture : sa marque [📷 …] est ajoutée au bout du texte, là où l'on écrit.
                    captures = dernieres_captures() if acces_local() else []
                    if acces_local() and not captures:
                        st.caption(T["notes_sans_captures"])
                    if captures:
                        # Les dernières captures en miniatures : un clic sur « ➕ » insère la capture dans le texte.
                        def inserer(f: Path, cle_zone=cle_zone):
                            st.session_state[cle_zone] = (st.session_state[cle_zone].rstrip()
                                                          + f"\n[📷 {enregistrer_image_note(f)}]\n")

                        ct, cr = st.columns([12, 1], vertical_alignment="center")
                        ct.caption(T["notes_inserer_capture"])
                        cr.button("🔄", key=f"maj_{cle_zone}", help=T["notes_actualiser"])
                        colonnes = st.columns(4)
                        for i, f in enumerate(captures[:8]):
                            with colonnes[i % 4]:
                                st.image(miniature(str(f), f.stat().st_mtime), width="stretch")
                                st.button("➕", key=f"ins_{cle_zone}_{f.name}", on_click=inserer, args=(f,),
                                          width="stretch", help=time.strftime('%d/%m %H:%M', time.localtime(f.stat().st_mtime)))
                    c1, c2 = st.columns([1, 3])
                    if c1.button(T["notes_enregistrer"], key=f"enr_{cle_zone}"):
                        texte_n = st.session_state[cle_zone]
                        enregistrer_note(ch_l, sec, sections_l.index(sec), texte_n, MARQUE_IMAGE.findall(texte_n))
                        st.session_state[cle_edit] = False
                        if texte_n.strip():
                            st.session_state[f"ok_{cle_zone}"] = True
                        st.rerun()
                    if note:
                        c2.caption(T["notes_le"].format(date=note["date"]))
        if page_l < len(pages_l):
            st.caption(T["lire_suite"].format(n=page_l + 1))


# Onglet Notes : toutes les notes des chapitres du livre choisi, dans l'ordre du livre, avec une recherche.
with tab_notes:
    st.caption(T["notes_intro"])
    toutes = [n for n in lire_notes().values() if n.get("chapitre") in disponibles]
    if not toutes:
        st.info(T["notes_aucune"])
    else:
        def sans_accents(x: str) -> str:
            return "".join(c for c in unicodedata.normalize("NFD", x.lower()) if unicodedata.category(c) != "Mn")

        cherche = st.text_input(T["notes_chercher"], key="notes_cherche").strip()
        mots = sans_accents(cherche).split()
        trouvees = [n for n in toutes if all(w in sans_accents(MARQUE_IMAGE.sub("", n["texte"]) + " " + n["section"]) for w in mots)]
        trouvees.sort(key=lambda n: (n.get("sigle", ""), n.get("numero", 0), n.get("ordre", 0)))
        st.caption(T["notes_nb"].format(n=len(trouvees), total=len(toutes)))
        export, images_export = [], []
        for n in trouvees:
            entete = f"{nom_chapitre(n['chapitre'])} · {n['section']}"
            with st.container(border=True):
                st.markdown(f"**{entete}**")
                st.caption(T["notes_le"].format(date=n["date"]))
                afficher_note(texte_avec_images(n))
            texte_md = MARQUE_IMAGE.sub(lambda m: f"![](images/{m.group(1)})", texte_avec_images(n))
            export.append(f"## {entete}\n\n_{T['notes_le'].format(date=n['date'])}_\n\n{texte_md}\n")
            images_export.extend(images_de(n))
        if trouvees and images_export:
            # Avec des images : un .zip qui contient mes-notes.md et le dossier images/.
            tampon = io.BytesIO()
            with zipfile.ZipFile(tampon, "w") as z:
                z.writestr("mes-notes.md", "\n".join(export))
                for image in dict.fromkeys(images_export):
                    z.write(image, f"images/{image.name}")
            st.download_button(T["notes_telecharger_zip"], tampon.getvalue(), file_name="mes-notes.zip",
                               mime="application/zip", on_click="ignore", icon="📝")
        elif trouvees:
            st.download_button(T["notes_telecharger"], "\n".join(export).encode("utf-8"),
                               file_name="mes-notes.md", mime="text/markdown", on_click="ignore", icon="📝")


# Onglet Quiz : réviser comme un étudiant. Claude pose des questions sur les sections choisies
# (texte + légendes de leurs figures, et quelques images), l'étudiant répond, Claude corrige en citant le livre.
# Seuls les chapitres du livre choisi sont proposés (avec Alberts seul, rien de Janeway).
with tab_quiz:
    st.caption(T["quiz_intro"])
    chap_z = st.selectbox(T["lire_chapitre"], list(disponibles), format_func=nom_chapitre, key="quiz_chap")
    ch_z = disponibles[chap_z]
    morceaux_z = morceaux_du_chapitre(str(ch_z.dossier), ch_z.sigle)
    sections_z = list(dict.fromkeys(m.section for m in morceaux_z if m.type == "texte"))
    if sections_z:
        court_z = lambda x: x if len(x) <= 70 else x[:67] + "…"  # noqa: E731
        if len(sections_z) > 1:
            debut_z, fin_z = st.select_slider(T["lire_sections"], options=sections_z,
                                              value=(sections_z[0], sections_z[min(2, len(sections_z) - 1)]),
                                              format_func=court_z, key=f"quiz_plage_{chap_z}")
        else:
            debut_z = fin_z = sections_z[0]
        choisies_z = sections_z[sections_z.index(debut_z):sections_z.index(fin_z) + 1]
        nb_q = st.radio(T["quiz_nb"], [3, 5, 8, 10], index=1, horizontal=True, key="quiz_nb")
        # Extraits envoyés à Claude : les paragraphes des sections, puis les légendes des figures qu'ils citent.
        textes_z = [m for m in morceaux_z if m.type == "texte" and m.section in choisies_z]
        legendes_z = {m.figure: m for m in morceaux_z if m.type == "figure"}
        figs_z = list(dict.fromkeys(f for m in textes_z for f in m.figures_citees if f in legendes_z))
        extraits_z = textes_z + [legendes_z[f] for f in figs_z]
        titre_z = ch_z.livre.titre if ch_z.livre else titre
        sigle_z = ch_z.sigle if ch_z.livre else ""

        mots_z = sum(len(m.texte.split()) for m in extraits_z)
        tokens_z = sum(estimer_tokens(m.texte) for m in extraits_z) + 800 + 1600 * min(nb_images, len(figs_z))
        d, c = montant(cout(2 * tokens_z, 4000))
        st.caption(T["quiz_estimation"].format(mots=f"{mots_z:,}".replace(",", " "),
                                               tokens=f"{tokens_z:,}".replace(",", " "), cout=d, cents=c))

        cle_quiz = (chap_z, debut_z, fin_z, nb_q, langue)
        quiz = st.session_state.get("quiz")
        if quiz and quiz["cle"] != cle_quiz:
            quiz = None          # autre chapitre, autres sections ou autre langue : on repart de zéro

        if st.button(T["quiz_nouveau"] if quiz else T["quiz_generer"], type="secondary" if quiz else "primary",
                     key="quiz_generer"):
            usage_z: dict = {}
            try:
                with st.spinner(T["quiz_en_cours"]):
                    questions = poser_questions(client(cle or None), extraits_z, nb_q, langue, titre_z,
                                                sigle_z, nb_images, usage_z)
            except ERREURS_CLAUDE as e:
                erreur_api(e)
                st.stop()
            if not questions:
                st.warning(T["quiz_vide"])
                quiz = None
            else:
                quiz = {"cle": cle_quiz, "numero": st.session_state.get("quiz_numero", 0) + 1,
                        "questions": questions, "correction": None, "usage": usage_z}
                st.session_state["quiz_numero"] = quiz["numero"]
            st.session_state["quiz"] = quiz

        if quiz:
            sigles_z = (sigle_z,) if sigle_z else ()
            reponses = []
            for i, q in enumerate(quiz["questions"], 1):
                with st.container(border=True):
                    st.markdown(f"**{T['quiz_question'].format(n=i)}.** {q['question']}")
                    # La figure sur laquelle porte la question, affichée au-dessus de la zone de réponse.
                    for nom in figures_citees(q.get("figure") or "", sigles_z)[:1]:
                        f = legendes_z.get(nom)
                        if f is not None:
                            for image in f.images:
                                afficher_image(image, max(150, Image.open(image).width * taille // 100))
                            st.caption(f.figure)
                    reponses.append(st.text_area(T["quiz_reponse"], key=f"quiz_rep_{quiz['numero']}_{i}",
                                                 height=110))
                    if quiz["correction"]:
                        with st.expander(T["quiz_attendu"]):
                            st.markdown(q.get("attendu") or "")
                            sources = (q.get("sources") or []) + ([q["figure"]] if q.get("figure") else [])
                            if sources:
                                st.caption(T["quiz_sources"].format(s=", ".join(sources)))

            if st.button(T["quiz_corriger"], type="primary", key="quiz_corriger"):
                try:
                    st.subheader(T["quiz_correction"])
                    correction = st.write_stream(corriger_quiz(client(cle or None), extraits_z, quiz["questions"],
                                                               reponses, langue, titre_z, sigle_z, quiz["usage"]))
                except ERREURS_CLAUDE as e:
                    erreur_api(e)
                    st.stop()
                quiz["correction"] = correction
                st.session_state["quiz"] = quiz
                st.rerun()       # pour afficher aussi les réponses attendues sous chaque question
            elif quiz["correction"]:
                st.subheader(T["quiz_correction"])
                st.markdown(quiz["correction"])
            if quiz.get("usage"):
                st.caption(texte_cout(quiz["usage"]))

            # Figures citées dans la correction (celles des sections choisies).
            if quiz["correction"]:
                for nom in figures_citees(quiz["correction"], sigles_z):
                    f = legendes_z.get(nom)
                    if f is not None and f.images and not any(
                            nom in figures_citees(q.get("figure") or "", sigles_z) for q in quiz["questions"]):
                        for image in f.images:
                            afficher_image(image, max(150, Image.open(image).width * taille // 100))
                        st.caption(f.texte)
