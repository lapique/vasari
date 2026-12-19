"""Écrit les manuels d'utilisation (français et anglais) en HTML, puis en PDF si Chromium est installé.

    python rag/docs/generer_manuels.py

Les PDF (manuel-fr.pdf, manual-en.pdf) sont proposés en téléchargement dans la barre de gauche de l'appli.
Après une modification du texte ci-dessous, relancez ce script et committez les PDF.
"""
import shutil
import subprocess
from pathlib import Path

ICI = Path(__file__).parent

ENCRE, DISCRET, TRAIT, ACCENT, FOND = "#1f1f1f", "#5f5f5f", "#9a9a90", "#2f6fd6", "#f0f0ee"

SCHEMA = {
    "fr": {
        "titre": "Claude ne répond qu’à partir des passages retrouvés dans le livre",
        "pc": "Recherche sur le PC de Francis : gratuite",
        "q": ("Votre question", ["en anglais ou en français"]),
        "t": ("Traduction en mots-clés", ["anglais, par Claude (moins d’1 centime)"]),
        "bm": ("Mots-clés (BM25)", ["passages qui contiennent", "les mêmes termes"]),
        "v": ("Sens (vecteurs BGE-M3)", ["passages proches par le sens", "même avec d’autres mots"]),
        "g": ("Glossaire", ["les 3 définitions", "les plus proches"]),
        "r": ("Fusion puis reranker", ["les deux classements fusionnés, puis", "les 40 premiers relus et reclassés"]),
        "e": ("Ce que Claude reçoit", ["8 extraits, légendes, 4 images de figures, 3 définitions"]),
        "c": ("Claude Opus 5.5 rédige la réponse", ["uniquement à partir de ce qu’il a reçu,",
                                                    "en citant sections et figures"]),
        "gw": ("Option GWAS", ["GWAS Catalog, TenK10K", "et analyses SMR", "case à cocher, internet"]),
        "cout": "4 à 7 centimes par question",
        "a": ("Votre réponse", ["texte cité : [section 16-7], [Fig. 16.10]",
                                "figures citées, coût réel, 3 questions de suivi"]),
    },
    "en": {
        "titre": "Claude answers only from the passages found in the book",
        "pc": "Search on Francis’s PC: free",
        "q": ("Your question", ["in English or French"]),
        "t": ("Translation into keywords", ["English, by Claude (under 1 cent)"]),
        "bm": ("Keywords (BM25)", ["passages that contain", "the same terms"]),
        "v": ("Meaning (BGE-M3 vectors)", ["passages close in meaning,", "even with other words"]),
        "g": ("Glossary", ["the 3 closest", "definitions"]),
        "r": ("Fusion, then reranker", ["both rankings merged, then the", "top 40 re-read and re-ranked"]),
        "e": ("What Claude receives", ["8 excerpts, legends, 4 figure images, 3 definitions"]),
        "c": ("Claude Opus 5.5 writes the answer", ["only from what it received,",
                                                    "citing sections and figures"]),
        "gw": ("GWAS option", ["GWAS Catalog, TenK10K", "and SMR analyses", "checkbox, internet"]),
        "cout": "4 to 7 cents per question",
        "a": ("Your answer", ["cited text: [section 16-7], [Fig. 16.10]",
                              "cited figures, actual cost, 3 follow-up questions"]),
    },
}


def boite(x, y, w, h, nom, lignes, accent=False, pointille=False):
    couleur = ACCENT if accent else TRAIT
    fond = f'fill="{ACCENT}" fill-opacity="0.12"' if accent else 'fill="white"'
    tirets = ' stroke-dasharray="5 4"' if pointille else ""
    cx = x + w / 2
    textes = [f'<text x="{cx}" y="{y + 24}" text-anchor="middle" font-size="13" font-weight="600" '
              f'fill="{ENCRE}">{nom}</text>']
    for i, ligne in enumerate(lignes):
        textes.append(f'<text x="{cx}" y="{y + 40 + 16 * i}" text-anchor="middle" '
                      f'fill="{ENCRE if accent else DISCRET}">{ligne}</text>')
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" {fond} stroke="{couleur}" '
            f'stroke-width="{2 if accent else 1.25}"{tirets}/>' + "".join(textes))


def schema(langue):
    s = SCHEMA[langue]
    fleches = ["M220 92H250", "M380 120V196", "M380 180H144V196", "M380 180H616V196", "M144 268V300",
               "M380 268V300", "M262 372V404", "M616 268V432H590", "M380 460V516", "M566 552H530",
               "M380 588V628"]
    return f"""<svg viewBox="0 0 760 724" xmlns="http://www.w3.org/2000/svg" font-family="DejaVu Sans, Arial, sans-serif" font-size="11.5">
<defs><marker id="fleche" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{TRAIT}"/></marker></defs>
<text x="24" y="34" font-size="15" font-weight="600" fill="{ENCRE}">{s['titre']}</text>
<rect x="24" y="140" width="712" height="336" rx="8" fill="{FOND}" stroke="#dcdcd6"/>
<text x="40" y="162" font-weight="600" fill="{DISCRET}">{s['pc']}</text>
<g fill="none" stroke="{TRAIT}" stroke-width="1.25">{''.join(f'<path d="{d}" marker-end="url(#fleche)"/>' for d in fleches)}</g>
{boite(40, 64, 180, 56, *s['q'])}
{boite(250, 64, 260, 56, *s['t'])}
{boite(40, 196, 208, 72, *s['bm'])}
{boite(276, 196, 208, 72, *s['v'])}
{boite(512, 196, 208, 72, *s['g'])}
{boite(112, 300, 300, 72, *s['r'])}
{boite(170, 404, 420, 56, *s['e'])}
{boite(230, 516, 300, 72, *s['c'], accent=True)}
{boite(566, 508, 170, 88, *s['gw'], pointille=True)}
<text x="392" y="612" fill="{DISCRET}">{s['cout']}</text>
{boite(170, 628, 420, 72, *s['a'])}
</svg>"""


STYLE = """
@page { size: A4; margin: 18mm 18mm 20mm 18mm; }
body { max-width: 860px; font-family: "DejaVu Sans", Arial, sans-serif; font-size: 10pt; line-height: 1.45; color: #1f1f1f; }
h1 { font-size: 20pt; margin: 0 0 2pt 0; }
.date { color: #5f5f5f; margin-bottom: 12pt; }
h2 { font-size: 13pt; margin: 16pt 0 6pt 0; border-bottom: 1px solid #dcdcd6; padding-bottom: 2pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #dcdcd6; padding: 4pt 6pt; vertical-align: top; text-align: left; }
th { background: #f0f0ee; }
.schema { page-break-inside: avoid; margin: 6pt 0; }
.schema svg { display: block; width: 78%; height: auto; margin: 0 auto; }
li { margin-bottom: 3pt; }
em.ui { font-style: normal; color: #5f5f5f; }
"""

FR = """
<h1>Immunobiology Q&amp;A : manuel d’utilisation</h1>
<div class="date">Décembre 2026</div>

<p>Immunobiology Q&amp;A répond à vos questions d’immunologie à partir du texte et des figures de
<i>Janeway’s Immunobiology, 10<sup>th</sup> edition</i> (Murphy, Weaver, Berg), en citant ses sources.
Une question coûte quelques centimes.</p>

<h2>Accès</h2>
<ul>
<li>Ouvrez <a href="https://sapelle.internet-box.ch/rag/">https://sapelle.internet-box.ch/rag/</a> dans votre
navigateur et entrez le mot de passe que Francis vous a transmis.</li>
<li>L’appli tourne sur le PC de Francis : si la page ne répond pas, c’est que le PC est éteint. Prévenez Francis.</li>
<li>Le choix <b>Language / Langue</b>, en haut de la barre de gauche, passe l’interface en français. Ce manuel
donne les noms français, suivis des noms anglais entre parenthèses.</li>
<li>Vous pouvez poser vos questions en anglais ou en français. La langue de la réponse suit le choix
Language / Langue (anglais par défaut), quelle que soit la langue de la question.</li>
<li>En plus de ce manuel, la page a neuf onglets : <b>Question</b>, <b>Lire</b>, <b>Quiz</b>, <b>Notes</b>, <b>Comparer les recherches</b>, <b>Résumé de chapitre</b>,
<b>Glossaire</b>, <b>Cellules immunitaires × traits</b> et <b>Analyses génétiques (SMR)</b>. La plupart du temps,
seul l’onglet <b>Question</b> vous servira. Le dernier onglet, <b>📘 Manuel</b>, affiche ce manuel ; le bouton
<b>Manuel d’utilisation (PDF)</b>, en haut de la barre de gauche, le télécharge.</li>
</ul>

<h2>Comment ça marche</h2>
<div class="schema">{schema}</div>
<p>Toute la recherche se fait sur le PC de Francis et ne coûte rien ; seules la traduction et la rédaction de la
réponse appellent Claude. Les chiffres (8 extraits, 4 images) se règlent dans la barre de gauche.</p>

<h2>Poser une question (onglet Question)</h2>
<ol>
<li>Tapez votre question dans <b>Votre question</b> <em class="ui">(Your question)</em>, par exemple « Comment
fonctionnent les vaccins conjugués ? », puis cliquez sur <b>Demander</b> <em class="ui">(Ask)</em>.</li>
<li>La ligne <b>Recherche effectuée avec</b> <em class="ui">(Search query)</em> montre les mots-clés anglais que
Claude a tirés de votre question pour chercher dans le livre.</li>
<li>La <b>Réponse</b> <em class="ui">(Answer)</em> s’écrit au fil de l’eau. Chaque affirmation porte sa source :
[section 16-7], [Fig. 16.10], [chapitre 16], [Glossary: terme] ou [GWAS: GCST…].</li>
<li>Sous la réponse, une ligne donne le coût réel de la question en dollars.</li>
<li><b>Pour aller plus loin</b> <em class="ui">(Go further)</em> propose trois questions de suivi : un clic les
pose directement.</li>
<li><b>Figures citées</b> <em class="ui">(Cited figures)</em> montre les figures citées avec leur légende ;
<b>Voir … en taille réelle</b> les agrandit.</li>
<li><b>Définitions utilisées (glossaire)</b> liste les entrées du glossaire utilisées.</li>
<li><b>Références du livre pour les paragraphes cités</b> <em class="ui">(Book references for the cited sections)</em>
liste, paragraphe par paragraphe, les références bibliographiques du livre pour les sections citées dans la réponse
(ou, à défaut, pour les sections retrouvées). Un clic sur un paragraphe les déplie. Gratuit : rien n’est envoyé à
Claude.</li>
<li><b>Voir les extraits envoyés à Claude</b> <em class="ui">(Show the excerpts sent to Claude)</em> affiche les
passages du livre que Claude a lus : c’est là qu’on vérifie une réponse.</li>
</ol>
<p>Claude ne répond qu’à partir des extraits qu’on lui donne. Si la réponse dit que le livre n’en parle pas,
reformulez avec les termes du livre ou augmentez le <b>Nombre d’extraits envoyés à Claude</b>.</p>

<h2>Réglages de la barre de gauche</h2>
<p>Les réglages par défaut conviennent à presque toutes les questions. Ils ne valent que pour votre onglet de
navigateur.</p>
<table>
<tr><th>Réglage</th><th>Ce qu’il fait</th><th>Par défaut</th><th>Coût</th></tr>
<tr><td>Chapitres où chercher <em class="ui">(Chapters to search)</em></td><td>Limite la recherche à certains chapitres (1 à 16 indexés)</td><td>Tous</td><td>Gratuit</td></tr>
<tr><td>Chercher aussi dans le glossaire <em class="ui">(Also search the glossary)</em></td><td>Ajoute les 3 définitions du glossaire les plus proches de la question</td><td>Coché</td><td>Gratuit</td></tr>
<tr><td>Consulter aussi le GWAS Catalog <em class="ui">(Also consult the GWAS Catalog)</em></td><td>Claude peut interroger le GWAS Catalog (EBI), les colocalisations TenK10K et les analyses SMR pour une question sur un gène, un variant rs…, une maladie ou un trait</td><td>Décoché</td><td>+1 à 3 centimes par question qui s’en sert</td></tr>
<tr><td>Recherche aussi par le sens (vecteurs) <em class="ui">(Also search by meaning)</em></td><td>Ajoute une recherche par le sens (modèle BGE-M3 sur la carte graphique) à la recherche par mots-clés</td><td>Coché</td><td>Gratuit</td></tr>
<tr><td>Reclasser les passages (reranker) <em class="ui">(Re-rank passages)</em></td><td>Un second modèle relit les 40 meilleurs passages avec la question et les reclasse finement</td><td>Coché</td><td>Gratuit</td></tr>
<tr><td>Clé API Anthropic (facultatif) <em class="ui">(Anthropic API key)</em></td><td>Laissez vide : la clé de Francis est déjà configurée</td><td>Vide</td><td>—</td></tr>
<tr><td>Taille des figures (%) <em class="ui">(Figure size)</em></td><td>Taille d’affichage des figures citées</td><td>60 %</td><td>Gratuit</td></tr>
<tr><td>Figures montrées à Claude (images) <em class="ui">(Figures shown to Claude)</em></td><td>Nombre d’images de figures que Claude regarde en plus des légendes (0 à 8)</td><td>4</td><td>0,1 à 0,3 centime par image</td></tr>
<tr><td>Nombre d’extraits envoyés à Claude <em class="ui">(Number of excerpts sent to Claude)</em></td><td>Nombre de passages du livre envoyés à Claude (3 à 15)</td><td>8</td><td>Un peu plus par extrait</td></tr>
</table>
<p>En bas de la barre, une ligne indique le modèle de recherche utilisé (« BAAI/bge-m3 sur la carte graphique »).
Si la carte graphique n’est pas disponible, la case du reranker disparaît et la recherche passe sur un petit
modèle : les réponses restent bonnes, un peu moins précises.</p>

<h2>Les autres onglets du livre</h2>
<p><b>Comparer les recherches</b> <em class="ui">(Compare searches)</em> montre, pour une question, les passages
trouvés par chaque méthode côte à côte : mots-clés seuls (BM25), sens seul (vecteurs), hybride et, si le reranker
est actif, après reranker (c’est cette colonne qui sert aux réponses). Une pastille indique l’origine de chaque
passage : vert, trouvé par les deux méthodes ; bleu, seulement par le sens ; orange, seulement par les mots-clés.
Claude n’écrit pas de réponse. La case <b>Traduire d’abord en anglais avec Claude</b> coûte moins d’un centime ;
décochez-la pour une question déjà en anglais. Utile pour comprendre pourquoi une réponse a raté un passage.</p>
<p><b>Lire</b> <em class="ui">(Read)</em> affiche le texte du livre, en anglais, d’une section à une autre,
avec les figures. C’est gratuit. Avec l’interface en français, chaque section a un bouton
<b>Traduire cette section</b> : Claude la traduit en français (texte et légendes de ses figures), avec les termes
techniques anglais entre parenthèses. Le coût estimé est écrit sur le bouton (2 à 5 centimes pour une section
ordinaire), le coût réel s’affiche après. La traduction est enregistrée : elle s’affiche ensuite gratuitement,
pour tout le monde, et le texte anglais reste visible dans <b>Texte original (anglais)</b>. Décochez
<b>Afficher les traductions enregistrées</b> pour revenir à l’anglais. Pour simplement lire, la traduction de
Google (clic droit dans le navigateur, « Traduire en français ») est gratuite, mais moins juste sur le
vocabulaire scientifique.</p>
<p>Sous chaque section, <b>📝 Mes notes</b> <em class="ui">(My notes)</em> ouvre une zone de texte pour écrire
votre note sur cette section, puis <b>Enregistrer la note</b>. La note est enregistrée sur le PC de Francis et
réapparaît sous la section à chaque lecture. <b>Joindre des images</b> ajoute des images à la note (capture,
schéma, photo : PNG, JPG, GIF ou WEBP) ; elles sont jointes au clic sur <b>Enregistrer la note</b> et s’affichent
sous le texte. Le plus simple : copiez une capture d’écran, cliquez dans la zone pointillée <b>📋 Cliquez ici,
puis Ctrl+V</b> et collez-la ; elle est jointe tout de suite. Si la fenêtre de choix de fichier ne s’ouvre pas,
faites aussi glisser l’image sur la zone d’envoi, ou
choisissez-la dans <b>Ou choisir parmi mes dernières captures d’écran</b> (sur le PC de Francis ou son réseau local
seulement). <b>Retirer cette image</b> en enlève une. Pour supprimer la note, videz le texte, retirez les
images et enregistrez. Gratuit.
Attention : les notes sont communes à tous ceux qui utilisent l’appli.</p>
<p><b>Notes</b> rassemble toutes les notes du livre choisi, dans l’ordre du livre. La case
<b>Chercher dans les notes</b> garde celles qui contiennent les mots tapés (dans la note ou le titre de la
section, accents ignorés), avec leurs images. <b>Télécharger ces notes</b> les enregistre dans un fichier texte
(.md), ou dans un .zip avec un dossier images/ si des notes ont des images.</p>
<p><b>Quiz</b> sert à réviser : choisissez un chapitre, une plage de sections et le nombre de questions, puis
<b>Poser les questions</b>. Claude pose des questions de compréhension tirées de ces sections, parfois sur une
figure. Répondez dans les zones de texte, puis <b>Corriger mes réponses</b> : chaque réponse est notée
(✅ 🟡 ❌), avec la bonne réponse, la section ou la figure à relire et un score. Le coût estimé s’affiche avant.</p>
<p><b>Résumé de chapitre</b> <em class="ui">(Chapter summary)</em> fait résumer un chapitre entier par Claude
(texte et légendes, sans les images). Choisissez le chapitre : le coût estimé s’affiche avant le clic (environ
20 centimes pour le chapitre 16). Le résumé est enregistré : si quelqu’un l’a déjà demandé, il s’affiche
gratuitement. N’utilisez <b>Refaire le résumé (payant)</b> que si le résumé enregistré ne convient pas.</p>
<p><b>Glossaire</b> <em class="ui">(Glossary)</em> permet de chercher un terme, ou un mot dans les définitions,
dans le glossaire du livre, complété par les définitions que Francis y ajoute (par exemple eQTL ou SMR).
Gratuit, sans Claude. Pour proposer une définition, envoyez-la à Francis.</p>

<h2>Les onglets de génétique</h2>
<p>Ces deux onglets relient le livre aux données génétiques humaines. Ils sont gratuits : aucun appel à Claude,
sauf le bouton <b>Expliquer avec le livre</b>.</p>
<p><b>Cellules immunitaires × traits</b> <em class="ui">(Immune cells × traits)</em> affiche les colocalisations
publiées par TenK10K entre les eQTL de 28 types de cellules immunitaires (1 925 personnes) et des traits GWAS.</p>
<ul>
<li>Le curseur <b>Seuil PP.H4</b> fixe la probabilité minimale qu’un même variant agisse sur l’expression du gène
et sur le trait (0,5 par défaut).</li>
<li>Le classement montre les traits qui ont le plus de gènes colocalisés, et la carte les répartit par type
cellulaire.</li>
<li><b>Chercher un gène</b> (par exemple IL7R) liste les traits et les cellules où ce gène colocalise.</li>
</ul>
<p><b>Analyses génétiques (SMR)</b> <em class="ui">(Genetic analyses)</em> montre les analyses SMR et de
colocalisation faites par Francis : eQTL TenK10K × un GWAS publié. On y trouve la maladie de Crohn, le nombre de
lymphocytes et sept biomarqueurs : tension artérielle, VO2max, cholestérol total, cholestérol HDL, triglycérides,
urée sanguine et globules blancs.</p>
<ul>
<li><b>Analyse</b> choisit l’analyse ; sa bulle d’aide et la ligne en dessous décrivent le GWAS utilisé. Le
graphique donne le nombre de gènes retenus par type cellulaire.</li>
<li>Un gène est retenu quand le test SMR est significatif après correction de Bonferroni et que la
colocalisation atteint PP.H4 ≥ 0,8.</li>
<li>Le champ <b>Filtrer</b> réduit la liste à un gène ou un type cellulaire (par exemple IL7 ou CD4_TCM).
<b>Affichage</b> montre un gène par ligne ou une ligne par gène × type cellulaire.</li>
<li>Les petits « ? » à côté du graphique, des tableaux et de chaque colonne (top_snp, b_smr, p_smr, pp_h4…)
expliquent chaque chiffre. Un b_smr négatif veut dire que moins le gène est exprimé, plus le risque ou la valeur du
trait est élevé.</li>
<li><b>Détail d’un gène</b> affiche les chiffres d’un gène. <b>Expliquer avec le livre</b> pose la question
correspondante dans l’onglet <b>Question</b> (coût d’une question normale).</li>
<li>Le test HEIDI n’est pas encore fait : un signal peut venir de deux variants voisins plutôt que d’un seul.
À garder en tête avant de conclure.</li>
</ul>

<h2>Coûts</h2>
<p>Chaque appel à Claude est payé à l’usage par Francis, sur l’API d’Anthropic (modèle Claude Opus 5.5).
Le coût réel s’affiche après chaque réponse.</p>
<table>
<tr><th>Action</th><th>Coût approximatif</th></tr>
<tr><td>Une question (onglet Question)</td><td>4 à 7 centimes</td></tr>
<tr><td>Une question avec le GWAS Catalog</td><td>1 à 3 centimes de plus</td></tr>
<tr><td>Chaque figure montrée à Claude</td><td>0,1 à 0,3 centime</td></tr>
<tr><td>Un quiz de 5 questions sur 3 sections (questions + correction)</td><td>environ 10 centimes</td></tr>
<tr><td>Résumé d’un chapitre (première fois)</td><td>environ 20 centimes</td></tr>
<tr><td>Relire un résumé enregistré</td><td>gratuit</td></tr>
<tr><td>Traduire une section (onglet Lire, première fois)</td><td>2 à 5 centimes</td></tr>
<tr><td>Lire le livre, relire une traduction enregistrée, écrire des notes</td><td>gratuit</td></tr>
<tr><td>Comparer les recherches, avec traduction</td><td>moins d’un centime</td></tr>
<tr><td>Glossaire, Cellules immunitaires × traits, Analyses génétiques (SMR)</td><td>gratuit</td></tr>
</table>
<p>La recherche dans le livre (mots-clés, vecteurs, reranker) tourne sur le PC de Francis et ne coûte rien.</p>

<h2>Conseils et limites</h2>
<ul>
<li>Posez des questions précises (un mécanisme, une cellule, une molécule) plutôt que « parle-moi de l’immunité
innée ». Pour une vue d’ensemble, préférez <b>Résumé de chapitre</b>.</li>
<li>Utilisez le vocabulaire du livre : « class switching » trouve mieux que « changement d’isotype » si la
recherche rate.</li>
<li>Vérifiez les points importants dans <b>Voir les extraits envoyés à Claude</b> ou dans le livre, à la section
citée.</li>
<li>Claude ne connaît que les extraits retrouvés : une réponse peut être incomplète si le bon passage n’a pas été
trouvé.</li>
<li>Ne cochez <b>Consulter aussi le GWAS Catalog</b> que pour les questions de génétique humaine : c’est plus lent
et un peu plus cher.</li>
<li>Le texte et les figures de <i>Janeway’s Immunobiology, 10<sup>th</sup> edition</i> sont protégés par le droit
d’auteur : ne les diffusez pas hors du groupe.</li>
</ul>
"""

EN = """
<h1>Immunobiology Q&amp;A: user guide</h1>
<div class="date">December 2026</div>

<p>Immunobiology Q&amp;A answers your immunology questions from the text and figures of
<i>Janeway’s Immunobiology, 10<sup>th</sup> edition</i> (Murphy, Weaver, Berg), and cites its sources.
A question costs a few cents.</p>

<h2>Access</h2>
<ul>
<li>Open <a href="https://sapelle.internet-box.ch/rag/">https://sapelle.internet-box.ch/rag/</a> in your browser
and enter the password Francis gave you.</li>
<li>The app runs on Francis’s PC: if the page does not respond, the PC is switched off. Let Francis know.</li>
<li>The <b>Language / Langue</b> choice at the top of the sidebar switches the interface between English and
French.</li>
<li>You can ask in English or French. The answer’s language follows the Language / Langue choice (English by
default), whatever the language of the question.</li>
<li>Besides this guide, the page has nine tabs: <b>Question</b>, <b>Read</b>, <b>Quiz</b>, <b>Notes</b>, <b>Compare searches</b>, <b>Chapter summary</b>, <b>Glossary</b>,
<b>Immune cells × traits</b> and <b>Genetic analyses (SMR)</b>. Most of the time you only need the
<b>Question</b> tab. The last tab, <b>📘 User guide</b>, shows this guide; the <b>User guide (PDF)</b> button at the
top of the sidebar downloads it.</li>
</ul>

<h2>How it works</h2>
<div class="schema">{schema}</div>
<p>All the searching runs on Francis’s PC and costs nothing; only the translation and the writing of the answer
call Claude. The numbers (8 excerpts, 4 images) can be changed in the sidebar.</p>

<h2>Asking a question (Question tab)</h2>
<ol>
<li>Type your question in <b>Your question (in English or French)</b>, for example “How do conjugate vaccines
work?”, then click <b>Ask</b>.</li>
<li><b>Search query</b> shows the English keywords Claude drew from your question to search the book.</li>
<li>The <b>Answer</b> appears as it is written. Each statement carries its source: [section 16-7], [Fig. 16.10],
[Chapter 16], [Glossary: term] or [GWAS: GCST…].</li>
<li>Under the answer, a line gives the actual cost of the question in dollars.</li>
<li><b>Go further</b> suggests three follow-up questions: one click asks them.</li>
<li><b>Cited figures</b> shows the cited figures with their legends; <b>Show … at full size</b> enlarges them.</li>
<li><b>Definitions used (glossary)</b> lists the glossary entries used.</li>
<li><b>Book references for the cited sections</b> lists, section by section, the book’s bibliographic references
for the sections cited in the answer (or, failing that, for the sections found). Click a section to expand it.
Free: nothing is sent to Claude.</li>
<li><b>Show the excerpts sent to Claude</b> displays the passages of the book Claude read: this is where you check
an answer.</li>
</ol>
<p>Claude answers only from the excerpts it is given. If the answer says the book does not cover it, rephrase with
the book’s terms or raise <b>Number of excerpts sent to Claude</b>.</p>

<h2>Sidebar settings</h2>
<p>The default settings suit almost every question. They apply only to your own browser tab.</p>
<table>
<tr><th>Setting</th><th>What it does</th><th>Default</th><th>Cost</th></tr>
<tr><td>Chapters to search</td><td>Limits the search to some chapters (1 to 16 indexed)</td><td>All</td><td>Free</td></tr>
<tr><td>Also search the glossary</td><td>Adds the 3 glossary definitions closest to the question</td><td>On</td><td>Free</td></tr>
<tr><td>Also consult the GWAS Catalog (internet)</td><td>Claude may query the GWAS Catalog (EBI), the TenK10K colocalisations and the SMR analyses for a question about a gene, an rs… variant, a disease or a trait</td><td>Off</td><td>+1 to 3 cents per question that uses it</td></tr>
<tr><td>Also search by meaning (vectors)</td><td>Adds a search by meaning (BGE-M3 model on the graphics card) to the keyword search</td><td>On</td><td>Free</td></tr>
<tr><td>Re-rank passages (reranker)</td><td>A second model re-reads the top 40 passages with the question and re-ranks them finely</td><td>On</td><td>Free</td></tr>
<tr><td>Anthropic API key (optional)</td><td>Leave empty: Francis’s key is already set up</td><td>Empty</td><td>—</td></tr>
<tr><td>Figure size (%)</td><td>Display size of the cited figures</td><td>60%</td><td>Free</td></tr>
<tr><td>Figures shown to Claude (images)</td><td>Number of figure images Claude looks at besides the legends (0 to 8)</td><td>4</td><td>0.1 to 0.3 cent per image</td></tr>
<tr><td>Number of excerpts sent to Claude</td><td>Number of book passages sent to Claude (3 to 15)</td><td>8</td><td>A little more per excerpt</td></tr>
</table>
<p>At the bottom of the sidebar, a line names the search model in use (“BAAI/bge-m3 on the graphics card”).
If the graphics card is unavailable, the reranker checkbox disappears and the search uses a small model: answers
stay good, slightly less precise.</p>

<h2>The other book tabs</h2>
<p><b>Compare searches</b> shows, for one question, the passages found by each method side by side: keywords only
(BM25), meaning only (vectors), hybrid and, when the reranker is on, after reranker (this column feeds the
answers). A coloured dot shows where each passage came from: green, found by both methods; blue, only by meaning;
orange, only by keywords. Claude writes no answer. The <b>Translate into English with Claude first</b> checkbox
costs under one cent; untick it for a question already in English. Useful to understand why an answer missed a
passage.</p>
<p><b>Read</b> shows the book’s text, in English, from one section to another, with its figures. It is
free. Translation buttons only appear when the interface is in French (<b>Traduire cette section</b>): Claude
translates the section into French (text and figure legends), for about 2 to 5 cents per section, and the
translation is saved so that reading it again is free for everyone.</p>
<p>Under each section, <b>📝 My notes</b> opens a text box to write your note on that section, then
<b>Save note</b>. The note is saved on Francis’s PC and shows again under the section every time.
<b>Attach images</b> adds images to the note (screenshot, drawing, photo: PNG, JPG, GIF or WEBP); they are attached
when you click <b>Save note</b> and show under the text. Easiest: copy a screenshot, click the dashed box
<b>📋 Click here, then Ctrl+V</b> and paste it; it is attached at once. If the file window does not open, drag the image onto
the box, or pick it in <b>Or pick from my latest screenshots</b> (only on Francis’s PC or local network).
<b>Remove this image</b> takes one away. To delete the
note, clear the text, remove the images and save. Free. Note that notes are shared by everyone who uses the app.</p>
<p><b>Notes</b> gathers all the notes for the chosen book, in book order. <b>Search notes</b> keeps those
containing the words you type (in the note or the section title, accents ignored), with their images.
<b>Download these notes</b> saves them to a text file (.md), or to a .zip with an images/ folder if some notes
have images.</p>
<p><b>Quiz</b> is for revising: pick a chapter, a range of sections and the number of questions, then
<b>Ask me questions</b>. Claude asks comprehension questions drawn from those sections, sometimes about a
figure. Type your answers, then <b>Grade my answers</b>: each answer is marked (✅ 🟡 ❌), with the right
answer, the section or figure to reread and a score. The estimated cost shows beforehand.</p>
<p><b>Chapter summary</b> has Claude summarize a whole chapter (text and legends, without images). Pick the
chapter: the estimated cost shows before you click (about 20 cents for chapter 16). The summary is saved: if
someone already asked for it, it shows for free. Use <b>Summarize again (paid)</b> only if the saved summary does
not suit you.</p>
<p><b>Glossary</b> lets you search the book’s glossary for a term, or a word in the definitions, along with the
definitions Francis adds to it (for example eQTL or SMR). Free, no Claude. To suggest a definition, send it to
Francis.</p>

<h2>The genetics tabs</h2>
<p>These two tabs link the book to human genetic data. They are free: no Claude call, except the
<b>Explain with the book</b> button.</p>
<p><b>Immune cells × traits</b> shows the colocalisations published by TenK10K between eQTLs of 28 immune cell
types (1,925 people) and GWAS traits.</p>
<ul>
<li>The <b>PP.H4 threshold</b> slider sets the minimum probability that one variant affects both the gene’s
expression and the trait (0.5 by default).</li>
<li>The ranking shows the traits with the most colocalised genes, and the map spreads them by cell type.</li>
<li><b>Look up a gene</b> (e.g. IL7R) lists the traits and cells where that gene colocalises.</li>
</ul>
<p><b>Genetic analyses (SMR)</b> shows the SMR and colocalisation analyses run by Francis: TenK10K eQTLs × a
published GWAS. They cover Crohn’s disease, lymphocyte count and seven biomarkers: blood pressure, VO2max, total
cholesterol, HDL cholesterol, triglycerides, blood urea and white blood cells.</p>
<ul>
<li><b>Analysis</b> picks the analysis; its help bubble and the line below describe the GWAS used. The chart
gives the number of genes kept per cell type.</li>
<li>A gene is kept when its SMR test is significant after Bonferroni correction and colocalisation reaches
PP.H4 ≥ 0.8.</li>
<li>The <b>Filter</b> box narrows the list to a gene or a cell type (e.g. IL7 or CD4_TCM). <b>View</b> shows one
gene per row or one row per gene × cell type.</li>
<li>The small “?” next to the chart, the tables and each column (top_snp, b_smr, p_smr, pp_h4…) explain each number.
A negative b_smr means the lower the gene’s expression, the higher the risk or the trait’s value.</li>
<li><b>Gene details</b> shows one gene’s numbers. <b>Explain with the book</b> asks the matching question in the
<b>Question</b> tab (the cost of a normal question).</li>
<li>The HEIDI test is not done yet: a signal may come from two nearby variants rather than one. Keep this in mind
before drawing conclusions.</li>
</ul>

<h2>Costs</h2>
<p>Each call to Claude is paid per use by Francis, on Anthropic’s API (Claude Opus 5.5 model). The actual cost is
shown after each answer.</p>
<table>
<tr><th>Action</th><th>Approximate cost</th></tr>
<tr><td>One question (Question tab)</td><td>4 to 7 cents</td></tr>
<tr><td>A question using the GWAS Catalog</td><td>1 to 3 cents more</td></tr>
<tr><td>Each figure shown to Claude</td><td>0.1 to 0.3 cent</td></tr>
<tr><td>A 5-question quiz on 3 sections (questions + grading)</td><td>about 10 cents</td></tr>
<tr><td>Chapter summary (first time)</td><td>about 20 cents</td></tr>
<tr><td>Reading a saved summary again</td><td>free</td></tr>
<tr><td>Translating a section into French (Read tab, first time)</td><td>2 to 5 cents</td></tr>
<tr><td>Reading the book or a saved translation, writing notes</td><td>free</td></tr>
<tr><td>Compare searches, with translation</td><td>under one cent</td></tr>
<tr><td>Glossary, Immune cells × traits, Genetic analyses (SMR)</td><td>free</td></tr>
</table>
<p>The search in the book (keywords, vectors, reranker) runs on Francis’s PC and costs nothing.</p>

<h2>Tips and limits</h2>
<ul>
<li>Ask precise questions (a mechanism, a cell, a molecule) rather than “tell me about innate immunity”. For an
overview, use <b>Chapter summary</b>.</li>
<li>Use the book’s vocabulary: if the search misses, the book’s own term often finds more.</li>
<li>Check important points in <b>Show the excerpts sent to Claude</b>, or in the book at the cited section.</li>
<li>Claude only knows the excerpts found: an answer may be incomplete if the right passage was not found.</li>
<li>Tick <b>Also consult the GWAS Catalog</b> only for human genetics questions: it is slower and a little more
expensive.</li>
<li>The text and figures of <i>Janeway’s Immunobiology, 10<sup>th</sup> edition</i> are under copyright: do not
share them outside the group.</li>
</ul>
"""

MANUELS = {"fr": ("manuel-fr", FR), "en": ("manual-en", EN)}


def html(langue):
    _, corps = MANUELS[langue]
    titre = "Immunobiology Q&amp;A"
    return (f'<!DOCTYPE html><html lang="{langue}"><head><meta charset="utf-8"><base target="_blank"><title>{titre}</title>'
            f"<style>{STYLE}</style></head><body>{corps.replace('{schema}', schema(langue))}</body></html>")


def chromium():
    for nom in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        if chemin := shutil.which(nom):
            return chemin
    return None


if __name__ == "__main__":
    navigateur = chromium()
    for langue, (nom, _) in MANUELS.items():
        page = ICI / f"{nom}.html"
        page.write_text(html(langue), encoding="utf-8")
        print("écrit :", page)
        if navigateur:
            pdf = ICI / f"{nom}.pdf"
            subprocess.run([navigateur, "--headless", "--no-sandbox", "--no-pdf-header-footer",
                            f"--print-to-pdf={pdf}", page.as_uri()], check=True, capture_output=True)
            print("écrit :", pdf)
    if not navigateur:
        print("Chromium introuvable : ouvrez les .html dans un navigateur et imprimez-les en PDF.")
