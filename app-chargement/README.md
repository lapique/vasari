# Appli de chargement des articles (RAG immunobiologie)

Première version pour charger les « articles » du livre : des **paragraphes** (texte)
et des **figures** (nom de figure + légende, image facultative).

## Récupérer et lancer

Il faut Python 3.10 ou plus récent et Git.

```bash
git clone https://github.com/lapique/vasari.git
cd vasari/app-chargement
python -m venv .venv
source .venv/bin/activate      # sous Windows : .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Pour récupérer plus tard les nouvelles versions : `git pull` dans le dossier `vasari`.

Le dossier `data/` (vos articles chargés) reste sur votre ordinateur : il est exclu de Git
par le fichier `.gitignore` à la racine du dépôt.

L'appli s'ouvre dans le navigateur avec six onglets : **Importer un fichier**,
**Coller un long texte**, **Saisir un article**, **Ajouter les images**, **Parcourir** (filtres, recherche ; choisir un article puis « Supprimer cet article » pour l'effacer) et **Exporter**.

## Coller un long texte

Pour une section copiée d'un ebook : indiquer le chapitre, la section et les pages, coller le texte,
puis cliquer sur **Découper**.

- Un article **paragraphe** par paragraphe (les paragraphes sont séparés par une ligne vide).
- Chaque ligne qui commence par « Fig. 1.1 » (ou « Figure 1.1 »), souvent précédée du caractère ￼
  ou �, devient un article **figure** et est retirée du paragraphe. Ces caractères sont supprimés.
- Un numéro de section seul sur sa ligne (ex. `1-8`) suivi du titre de la section sur la ligne
  suivante change la section des articles qui suivent ; le titre est gardé dans `titre_section`.
- Les figures citées (« Fig. 1.1 », « Figs. 1.3 and 1.4 ») sont remplies automatiquement.
- Une figure déjà présente n'est pas dupliquée et garde son image.
- Un aperçu modifiable s'affiche avant l'enregistrement. Si un ancien article contenait tout le
  texte en un seul bloc, l'appli propose de le supprimer.

## Figures : légendes d'abord, images ensuite

Quand le texte collé (onglet « Coller un long texte ») ou saisi (onglet « Saisir un article »,
type paragraphe) contient des légendes « Fig. 1.1 … », les articles figure sont créés
automatiquement avec leur nom et leur légende, sans image.

Ensuite, l'onglet **Ajouter les images** liste les figures qui n'ont pas encore d'image : pour
chacune, choisir le fichier puis cliquer sur « Attacher l'image ». L'image est enregistrée dans
`data/images/` sous le nom de l'id de la figure (ex. `ch1-fig-1-1.png`) et rattachée à l'article
existant. Les figures qui ont déjà une image peuvent aussi la changer.

## Format d'un article

| Champ | Obligatoire | Paragraphe | Figure |
|---|---|---|---|
| `type` | oui | `paragraphe` | `figure` |
| `chapitre` | oui | ex. `1` | ex. `1` |
| `texte` | oui | texte du paragraphe | légende |
| `figure` | figure seulement | – | ex. `Figure 1.3` |
| `section` | non | | |
| `titre_section` | non | titre de la section (rempli par le découpage) | |
| `page` | non | page du livre : `12`, ou une plage `12-14` si l'article s'étend sur plusieurs pages | |
| `page_fin` | non | dernière page (rempli automatiquement à partir de `12-14`) | |
| `figures_citees` | non | figures citées dans le paragraphe (liste JSON, ou séparées par `;` en CSV) | – |
| `image` | non | – | chemin relatif, ex. `images/figure_1_3.png` |
| `id` | non | généré : `ch1-p-<empreinte du texte>` | généré : `ch1-fig-1-3` |

Formats acceptés : `.json` (liste d'articles), `.jsonl` (un article par ligne), `.csv`
(séparateur `;` ou `,`, en UTF-8). Exemples dans `exemples/`.

Les ids générés sont stables : réimporter le même fichier remplace les articles au lieu
de les dupliquer.

## Stockage

- `data/articles.jsonl` : tous les articles, un par ligne (entrée de l'étape d'indexation).
- `data/images/` : images des figures.
