# Questions sur le livre (RAG)

Cette page Streamlit permet de poser une question (en anglais ou en français) sur les chapitres du livre.
Le titre du livre (champ « Book title / Titre du livre », ou variable `RAG_TITRE`) est repris
dans les réponses de Claude.
L'interface et la réponse de Claude sont en anglais par défaut ; le choix « Language / Langue »
en haut de la barre de gauche passe tout en français (ou lancez avec `RAG_LANGUE=Français`).
Claude cite les sections (ex. [section 16-7]) et les figures (ex. [Fig. 16.10]),
et la page affiche les images des figures citées.

## Comment ça marche

1. **Découpage** (`recherche.py`) : le texte est coupé en morceaux d'un ou deux paragraphes
   (environ 300 mots), chacun rattaché à sa section (« 16-7 Conjugate vaccines… »).
   Chaque légende de figure devient un morceau à part, relié à son image `fig16-X.png`.
2. **Recherche** : le livre est en anglais. Claude traduit d'abord la question en mots-clés anglais,
   puis un moteur de recherche par mots-clés (BM25) retrouve les 8 morceaux les plus proches.
   Les légendes des figures citées dans ces morceaux sont ajoutées.
3. **Images** : les images des figures retrouvées (4 au maximum par défaut, réglable dans la barre
   de gauche) sont jointes à la question, pour que Claude lise les schémas et tableaux et pas
   seulement les légendes. Chaque image ajoute environ 0,1 à 0,3 centime par question.
4. **Réponse** : Claude (modèle `claude-opus-5-5`) lit ces extraits et répond en français, en citant ses sources.

**Recherche hybride.** En plus de la recherche par mots-clés (BM25), la case « Also search by meaning
(vectors) » ajoute une recherche par le sens : un petit modèle d'embedding local et gratuit
(`BAAI/bge-small-en-v1.5`, 67 Mo, via `fastembed`) compare la question traduite en anglais aux passages.
Les deux classements sont fusionnés (Reciprocal Rank Fusion). Le modèle est téléchargé une seule fois au
premier lancement (il faut internet), et les vecteurs sont gardés dans `~/immuno-data/.vecteurs/`.

**Sur la carte graphique (NVIDIA).** Si PyTorch avec CUDA est installé, l'appli prend automatiquement un
modèle plus grand et multilingue, `BAAI/bge-m3` (environ 2,3 Go, chargé en demi-précision : environ 1,2 Go
de mémoire sur la carte). Installation, une seule fois (environ 3 Go à télécharger) :

```bash
pip install -r rag/requirements-gpu.txt
```

Au lancement suivant, les vecteurs sont recalculés avec ce modèle (une à quelques minutes la première fois,
puis gardés en cache). La barre de gauche indique le modèle utilisé. Si la carte n'est pas disponible ou si le
chargement échoue, l'appli reprend le petit modèle sur le processeur et l'indique par un avertissement.

**Reranker (carte graphique).** Avec le même `pip install -r rag/requirements-gpu.txt`, la case « Re-rank
passages (reranker) » ajoute un dernier tri : le modèle `BAAI/bge-reranker-v2-m3` (environ 2,3 Go, téléchargé
une seule fois, environ 1,2 Go sur la carte) relit la question avec chacun des 40 premiers passages de la
recherche hybride et garde les meilleurs pour Claude. Gratuit et local ; si la carte ou le modèle n'est pas
disponible, l'appli continue sans reclassement et l'indique.

**Comparer les recherches.** L'onglet « Compare searches » montre côte à côte, pour une question, les
passages trouvés par les mots-clés seuls (BM25), par le sens seul (vecteurs) et par la recherche hybride
(et, si le reranker est actif, après reranker : c'est alors cette colonne qui sert aux réponses), avec leur rang et une pastille : 🟢 trouvé par les deux, 🔵 seulement par le
sens, 🟠 seulement par les mots-clés. Claude n'écrit pas de réponse ; seule la traduction en anglais
(facultative, moins d'un centime) l'appelle.

**Lire.** L'onglet « Read / Lire » affiche le texte d'un chapitre, d'une section à une autre
(ex. 1-12 à 1-14), avec les figures citées sous le paragraphe qui les cite. Le texte copié n'a pas de
numéros de page : on choisit donc des sections. Gratuit, sans appel à Claude.

**Quiz.** L'onglet « Quiz » sert à réviser comme un étudiant : on choisit un chapitre du livre choisi et
une plage de sections (comme dans Lire), puis le nombre de questions. Claude reçoit le texte de ces
sections, les légendes des figures qu'elles citent et quelques images (réglage « images »), et pose des
questions de compréhension, parfois sur une figure (affichée au-dessus de la zone de réponse). On répond,
puis « Corriger mes réponses » : Claude note chaque réponse (✅ 🟡 ❌), donne la bonne réponse en citant
la section ou la figure, un score et des conseils de révision. Deux appels à Claude (questions, puis
correction) ; le coût estimé est affiché avant. Avec Alberts seul, rien de Janeway n'est envoyé.

**Résumé de chapitre.** La recherche ne retrouve que quelques passages : elle ne suffit pas pour résumer
un chapitre entier. L'onglet « Chapter summary » envoie donc le chapitre complet (texte et légendes,
sans les images, environ 34 000 tokens pour le chapitre 16) à Claude. Le coût estimé (environ 20 centimes
avec Opus) est affiché avant le clic, et le coût réel après. Le résumé est enregistré dans
`~/immuno-data/.resumes/` (un fichier par chapitre et par langue) : le relire ensuite est gratuit.

## Manuel d'utilisation (PDF)

Le bouton « User guide (PDF) / Manuel d'utilisation (PDF) », en haut de la barre de gauche, télécharge le manuel
pour les collègues dans la langue choisie : `rag/docs/manual-en.pdf` ou `rag/docs/manuel-fr.pdf`.
Le dernier onglet, « 📘 User guide / 📘 Manuel », affiche le même manuel dans la page (fichiers `.html` du même dossier).
Le texte est dans `rag/docs/generer_manuels.py` ; après une modification, refaites les PDF avec
`python rag/docs/generer_manuels.py` (il faut Chromium ou Google Chrome) et committez-les.

## Données GWAS (GWAS Catalog)

Case « Also consult the GWAS Catalog » dans la barre de gauche (décochée par défaut).
Quand elle est cochée, Claude peut interroger lui-même le [GWAS Catalog](https://www.ebi.ac.uk/gwas/)
(API REST v2 de l'EBI, gratuite, sans compte) pour une question sur un gène, un variant (rs…),
une maladie ou un trait. Il combine ces associations avec le livre et cite les études ainsi :
`[GWAS: GCST…]`. Sous la réponse : les liens vers les études citées et la liste des requêtes faites.

- Code : `rag/gwas.py` (3 outils : trouver le libellé EFO d'un trait, associations triées par p-valeur, études).
- Les réponses de l'API sont gardées 30 jours dans `~/immuno-data/.gwas/` (reposer la question ne refait pas l'appel).
- Coût : environ 1 à 3 centimes de plus par question qui utilise le GWAS Catalog
  (le début du message est mis en cache pour que les allers-retours coûtent peu).
- Pas encore branchés : OpenGWAS (jeton), Pan-UK Biobank, FinnGen (gros fichiers).

## Cellules immunitaires × traits (TenK10K)

Onglet « Immune cells × traits » : les colocalisations publiées par TenK10K entre les eQTL de
28 types de cellules immunitaires et des traits GWAS (gratuit, sans Claude). Classement des traits
par nombre de gènes colocalisés, carte trait × type cellulaire, recherche d'un gène.
Si la case GWAS est cochée, Claude peut aussi s'en servir dans ses réponses (outil `tenk10k_coloc`).

```bash
mkdir -p ~/immuno-data/tenk10k && cd ~/immuno-data/tenk10k
wget -O coloc_100kb.zip "https://zenodo.org/records/17474113/files/coloc_100kb.zip?download=1"   # 626 Mo
unzip -q coloc_100kb.zip
```

La première ouverture de l'onglet lit tous les fichiers (une seule fois) et garde les
colocalisations probables (PP.H4 ≥ 0,5) dans `~/immuno-data/.tenk10k/colocalisations-v2.csv`
(quelques minutes pour les 40 000 fichiers). Les gènes ENSG… sont traduits en symboles avec la
table de l'HGNC, téléchargée une fois (17 Mo).
Code : `rag/tenk10k.py`. Données : Zenodo 17474113, licence CC-BY 4.0.

## SMR et colocalisation sur un GWAS (rag/smr.py)

Croise les eQTL complets de TenK10K (`~/immuno-data/tenk10k/common_100kb.zip`, 15 Go, lu directement
dans le zip) avec un GWAS du GWAS Catalog (téléchargé avec `rag/telecharger_gwas.py`).
Pour chaque gène et chacun des 28 types cellulaires : test SMR sur le top cis-eQTL (p < 5e-8) et
coloc.abf (PP.H4). Pas de HEIDI pour l'instant (il faut un panel LD). Gratuit, sur le processeur,
environ 1 h pour les 28 types cellulaires ; un type déjà fait n'est pas refait.

```bash
pip install -r rag/requirements.txt      # ajoute scipy
nohup python rag/smr.py ~/immuno-data/gwas-sumstats/28067908-GCST004132-EFO_0000384.h.tsv.gz \
      --nom crohn --type cc > ~/immuno-data/smr-crohn.log 2>&1 &
tail -f ~/immuno-data/smr-crohn.log      # suivre l'avancement (Ctrl+C arrête seulement l'affichage)
```

Résultats dans `~/immuno-data/.smr/<nom>/` : `resultats.csv` (un gène × type cellulaire par ligne),
`resume.csv` (par type cellulaire : SMR significatifs après Bonferroni, colocalisations PP.H4 ≥ 0,8).

Onglet « Genetic analyses (SMR) » de l'appli : choix de l'analyse, gènes retenus par type cellulaire
(graphique), liste des gènes retenus, détail d'un gène et bouton « Explain with the book » qui pose
la question correspondante dans l'onglet Question. Quand la case GWAS est cochée, Claude peut aussi
consulter ces résultats dans le dialogue (outil `smr_results`).

## Les données (ne sont pas dans le dépôt)

Le texte et les images du livre sont protégés par le droit d'auteur : ils restent sur votre PC.
Mettez chaque chapitre dans son propre sous-dossier de `~/immuno-data/` :

```
~/immuno-data/
  chapitre15/   rag-ch15.txt  rag-legendes-ch15.txt  fig15-1.png … fig15-50.png
  chapitre16/   rag-ch16.txt  rag-legendes-ch16.txt  fig16-1.png … fig16-36.png
```

Facultatif : le glossaire, dans `~/immuno-data/glossaire/rag-glossaire.txt`, une entrée par paragraphe
(terme, définition, puis les chapitres entre parenthèses). Il est consultable dans l'onglet
« Glossary / Glossaire » (sans appel à Claude), et la case « Chercher aussi dans le glossaire »
ajoute les 3 entrées les plus proches aux extraits envoyés à Claude, qui les cite [Glossary: terme].
Vos propres définitions (ex. eQTL, SMR…) peuvent aller dans un autre fichier `.txt` du même dossier,
par exemple `~/immuno-data/glossaire/mes-definitions.txt`, au même format (un terme suivi de sa définition
par paragraphe, une ligne vide entre deux entrées). Tous les `.txt` du dossier sont chargés au lancement.

Facultatif : les références du livre (bibliographie), dans `~/immuno-data/references/rag-references.txt`
(ou `chapitreNN/rag-references-chNN.txt`). Format : un paragraphe par référence, une ligne vide entre deux ;
une ligne « 16-33 » suivie du titre du paragraphe ouvre les références de ce paragraphe ; les références
placées avant le premier numéro sont les références générales. Sous chaque réponse, l'appli affiche les
références des paragraphes cités par Claude (ou, à défaut, des paragraphes retrouvés). C'est gratuit :
rien n'est envoyé à Claude.

Facultatif : une image de la couverture nommée `couverture.png` (ou `.jpg`) placée directement dans
`~/immuno-data/` s'affiche à côté de la référence du livre, sous le titre de la page.

La page charge automatiquement tous les sous-dossiers qui contiennent un fichier `rag-chXX.txt`.
Pour ajouter un chapitre, il suffit de créer son dossier puis de recharger la page.
Dans la barre de gauche, « Chapitres où chercher » permet de limiter la recherche à certains chapitres.
Un autre emplacement que `~/immuno-data` marche aussi : il suffit de l'indiquer dans la barre de gauche.

### Tableaux en image

Un tableau peut être ajouté comme une figure : son image `table1-1.png` dans le dossier du chapitre, et une
ligne dans `rag-legendes-chN.txt` qui commence par « Table 1.1 » (ou « Table 1–1 »), suivie de son titre.
Le texte qui cite « Table 1–1 » le fait remonter avec le paragraphe, Claude voit l'image et le cite [Table 1.1],
et l'onglet Lire l'affiche sous le paragraphe qui le cite.
Le nom `Tab-1-1.png` marche aussi (majuscules ou minuscules indifférentes), et la ligne de légende est
facultative : sans elle, le tableau est ajouté sous son seul nom.

### Panels (encadrés illustrés d'Alberts)

Un Panel est trop long pour une seule capture : on en fait plusieurs, nommées
`Panel2-1-A.png`, `Panel2-1-B.png`, `Panel2-1-C.png`… (lettre en majuscule ou minuscule).
Elles forment un seul élément « Panel 2.1 » : le texte qui cite « Panel 2–1 » le fait remonter,
Claude reçoit toutes ses captures (elles comptent dans le nombre d'images montrées à Claude) et le cite [Panel 2.1].
Une ligne « Panel 2.1 titre » dans `rag-legendes-chN.txt` est facultative ; elle donne son titre et aide la recherche.

### Un autre livre (ex. Molecular Biology of the Cell, d'Alberts)

Chaque livre en plus de Janeway va dans son propre sous-dossier, avec un fichier `livre.txt`
qui donne son titre et son sigle :

```
~/immuno-data/
  chapitre15/  chapitre16/ …        Janeway (inchangé)
  alberts/
    livre.txt
    molecular-ch1/   rag-ch1.txt   rag-legendes-ch1.txt   fig1-1.png …
    molecular-ch12/  rag-ch12.txt  rag-legendes-ch12.txt  fig12-1.png …
```

`livre.txt` :

```
titre: Molecular Biology of the Cell, Seventh Edition, by Bruce Alberts et al.
court: Molecular Biology of the Cell
sigle: MBoC
```

Une ligne facultative `exemple: …` donne la question affichée en exemple quand ce livre est choisi seul.

Les chapitres de ce livre apparaissent dans la barre de gauche sous la forme « MBoC 12 », et tous ses
identifiants commencent par le sigle (« MBoC 12-3 », « MBoC Fig. 12.3 ») : ils ne se mélangent pas avec
ceux de Janeway (« 16-7 », « Fig. 16.7 »). Claude cite chaque passage avec son livre, ex. [MBoC section 12-3].
En haut de la barre de gauche, « Livre » permet de choisir Janeway, Alberts ou les deux : le titre
de la page, la couverture (`couverture.png` dans le dossier du livre, ex. `alberts/couverture.png`), la
source, les chapitres proposés et l'exemple de question suivent ce choix. Avec Alberts seul, rien de
Janeway ni de l'immunologie n'apparaît : ni son titre, ni sa couverture, ni les onglets Glossaire, Cellules immunitaires, SMR et Guide, ni la case GWAS.
Le glossaire et les références restent ceux de Janeway. Les résumés d'un autre livre sont enregistrés
sous `.resumes/MBoC-chapitre12-fr.json`.

### Un livre avec du code (Single-cell best practices)

Ce livre libre (licence Apache 2.0) est converti directement depuis son PDF, qui contient le texte :

```bash
pip install pymupdf
python convertir_sc.py book.pdf ~/immuno-data/single-cell
```

(`convertir_sc.py` est dans les fichiers du projet, `donnees/single-cell/`, avec le résultat déjà converti.)
Le dossier obtenu a la même forme que celui d'Alberts : `livre.txt` (sigle SCBP), `couverture.png`, `glossaire/` et
`single-cell-ch1/` … `single-cell-ch9/`. Deux conventions en plus dans `rag-chN.txt` :

- un bloc de code (ou un tableau de résultats) est entouré de deux lignes `~~~` ; ses retraits sont gardés, l'onglet
  Lire l'affiche comme du code, et il n'est ni traduit ni envoyé pour le résumé de chapitre ;
- une ligne courte qui commence par `¶` est un paragraphe et non un titre.

Les graphiques produits par le code n'ont pas de numéro dans le livre. Ils portent celui de leur page :
« Plot 2.91 » est le graphique de la page 91, dans le chapitre 2 (image `plot2-91-A.png`, puis `-B`… s'il y en a
plusieurs sur la page), et Claude les cite [SCBP Plot 2.91]. Les numéros de section (« SCBP 2-24 ») sont ajoutés
pour l'appli ; le titre de chaque section rappelle le numéro du livre et la page.

## Clé API

L'appel à Claude passe par l'API d'Anthropic, qui est **séparée de l'abonnement claude.ai** et se paie
à l'usage (quelques centimes par question).

- Créez un compte sur <https://platform.claude.com>, ajoutez un peu de crédit (Billing),
  puis créez une clé dans **API Keys**. Elle commence par `sk-ant-`.
- Dans le terminal, avant de lancer l'appli : `export ANTHROPIC_API_KEY=sk-ant-...`
  (ou collez la clé dans le champ « Clé API » de la page).
- Alternative sans clé : installer l'outil `ant` puis `ant auth login` (connexion par le navigateur).

Ne mettez jamais la clé dans un fichier du dépôt.

## Lancer

```bash
cd ~/vasari
git checkout main && git pull
source app-chargement/.venv/bin/activate   # l'environnement déjà créé pour l'appli de chargement
pip install -r rag/requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
streamlit run rag/app_rag.py
```

## Tester la recherche seule (sans clé)

```bash
python rag/essai_recherche.py ~/immuno-data "conjugate vaccines polysaccharide"
```
