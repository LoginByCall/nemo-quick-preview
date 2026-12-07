# Nemo Quick Preview

**Langues :** [Русский](README.md) | [English](README.en.md) | Français | [Italiano](README.it.md) | [Español](README.es.md) | [简体中文](README.zh-CN.md) | [Deutsch](README.de.md)

Aperçu utilisateur d'images, de vidéos, de documents, de livres numériques, de fichiers audio et d'archives pour Nemo. Fonctionne via le contrat D-Bus standard de Nemo et l'extension `nemo-python` ; le Nemo du système n'est pas modifié. Nemo est le gestionnaire de fichiers de l'environnement de bureau Linux Cinnamon, le projet ne fonctionne donc que sous Linux ; il n'existe pas de version pour macOS.

## Contrôles

| Action | Touche |
|---|---|
| Ouvrir l'aperçu du fichier sélectionné / fermer l'aperçu en cours | `Space` |
| Audio/vidéo : lecture / pause | `Space` |
| Audio/vidéo : avance/rembobinage avec accélération en maintenant la touche | `Shift+←` / `Shift+→` |
| Ouvrir le fichier en cours dans l'application par défaut du système et fermer l'aperçu | `Enter` |
| Fermer l'aperçu | `Esc` |
| Déplacer le fichier en cours vers la corbeille et fermer l'aperçu | `Delete` |
| Vue en icônes : navigation spatiale entre les icônes | `←` `→` `↑` `↓` |
| Vue en liste : ligne précédente / suivante | `↑` / `↓` |
| Vue en liste : replier / déplier le dossier | `←` / `→` |
| PDF et documents convertibles : page précédente / suivante | `PageUp` / `PageDown` ou `Shift+↑` / `Shift+↓` |
| Tableur à plusieurs feuilles : feuille précédente / suivante (comme un clic sur un onglet en bas de la fenêtre) | `Shift+←` / `Shift+→` |
| Tableur : faire défiler la feuille d'un écran vers le bas / le haut | `PageDown` / `PageUp` |
| Tableur : copier les cellules sélectionnées par glissement | `Ctrl+C` |
| Tableau CSV/TSV : copier les lignes sélectionnées dans le presse-papiers | `Ctrl+C` |
| Graphismes : zoom arrière / avant ; texte : réduire / agrandir la police ; tableur : échelle de la feuille | `Ctrl+-` / `Ctrl+=` |
| Document : bande verticale continue / mode page par page | `Ctrl+Shift+S` |
| Supprimer les paramètres enregistrés du fichier en cours et rétablir les valeurs par défaut | `Ctrl+Shift+D` |
| Audio : pause / reprise, avance et rembobinage | Bouton et curseur dans la fenêtre |
| Activer ou désactiver la mémorisation de la position et de la taille de la fenêtre | `Ctrl+Shift+L` |

La taille de la fenêtre se modifie par un simple glissement du cadre. L'image est redimensionnée avec la fenêtre en conservant ses proportions ; la vidéo est mise à l'échelle par `gtksink`. Les graphismes agrandis peuvent être défilés avec la molette de la souris ou avec deux doigts sur le pavé tactile, et déplacés par glissement avec le bouton gauche maintenu enfoncé. `Ctrl+Shift+S` réunit les pages du document en une bande verticale continue avec le même défilement ; au retour au mode page par page, la page en cours est conservée. Les PDF, EPUB, FB2 et DjVu sont rendus page par page via MuPDF avec un cache des pages ouvertes ; les pages sont mises à l'échelle selon la taille de la fenêtre. Dans les EPUB, FB2 et MOBI, `Ctrl+-` / `Ctrl+=` modifie précisément la taille de la police et redivise le texte en pages ; dans les autres documents, c'est l'échelle graphique qui est modifiée. Le numéro de la page en cours s'affiche dans le titre de la fenêtre.

Un tableur est affiché comme un seul tableau continu par feuille. La feuille se défile dans toutes les directions avec la molette de la souris ou à deux doigts, tandis que ses lignes et colonnes figées — en-tête, numérotation — restent en place en haut et à gauche. `Ctrl+-` / `Ctrl+=` change l'échelle de la feuille, c'est-à-dire le nombre de colonnes et de lignes qui tiennent dans la fenêtre. Les cellules se sélectionnent par glissement, et `Ctrl+C` les copie comme texte séparé par des tabulations : le collage dans Excel ou LibreOffice Calc se répartit sur les cellules. La feuille, la position sur celle-ci et l'échelle sont mémorisées comme la page d'un PDF.

Lors de l'activation de la mémorisation, la géométrie actuelle est enregistrée dans `~/.config/nemo-quick-preview/geometry.json`. Les déplacements et changements de taille ultérieurs de la fenêtre épinglée sont enregistrés automatiquement. Si la fenêtre est ancrée à un bord ou à un coin via le redimensionnement de fenêtres du système, la zone réellement ancrée est conservée pour les ouvertures suivantes. La géométrie s'applique aux fichiers suivants et aux nouveaux lancements du service. Un nouveau `Ctrl+Shift+L` désactive le mode et supprime le fichier. L'état du basculement s'affiche dans le titre de la fenêtre.

Pour les PDF, EPUB, FB2, MOBI, XPS, CBZ, DjVu et documents convertibles, la page en cours et l'échelle sont enregistrées automatiquement. Un fichier `sha256-<хэш содержимого>.spt` (l'espace réservé du nom signifie « empreinte du contenu ») est créé à côté du fichier source, avec l'empreinte SHA-256, le numéro de page `page` et le facteur `zoom` ; la position ne dépend donc pas du nom du document et est restaurée après son renommage. Pour les images, RAW, modèles 3D, DWG, fichiers texte, archives et polices, le facteur `zoom` est enregistré dans un fichier sidecar identique. Pour les documents bureautiques, l'empreinte est calculée sur le fichier source et non sur le PDF temporaire. Si le répertoire est accessible en lecture seule, l'aperçu continue de fonctionner et l'erreur d'enregistrement s'affiche dans le titre de la fenêtre. Pour un classeur à plusieurs feuilles, le même fichier contient aussi le numéro de la feuille, `sheet`, la position de défilement, `offset`, et l'échelle.

Pour l'audio et la vidéo, la position de lecture en cours est enregistrée au même format `sha256-<хэш содержимого>.spt` à côté du fichier, mais dans le champ `position` en secondes. Elle est écrite périodiquement, ainsi qu'à la pause, lors de l'avance/rembobinage et à la fermeture de l'aperçu. Après la fin complète de la lecture, la position enregistrée est réinitialisée au début.

`Delete` déplace le fichier vers la corbeille du système via `Gio.File.trash()` sans confirmation supplémentaire. La restauration s'effectue avec les moyens standard du système d'exploitation. Si la corbeille n'est pas disponible pour le système de fichiers en cours, une erreur s'affiche.

## Formats pris en charge

- Images et vidéos (les images sont décodées dans un cadre d'au plus quatre écrans ; les fichiers de centaines de mégapixels que GdkPixbuf ne peut pas ouvrir sont décodés par Pillow) ; les RAW CR2/NEF/ARW/DNG sont décodés via LibRaw/rawpy. Les PSD/XCF sont convertis via ImageMagick, les AI via MuPDF ou Ghostscript.
- STL et OBJ : rendu hors écran (offscreen) de la géométrie 3D via trimesh et Matplotlib.
- DWG : conversion en DXF via LibreDWG et rendu via ezdxf avec échelle automatique.
- OneNote `.one` : conversion locale en PDF via Aspose.Note FOSS, sans Microsoft Office ni requêtes réseau.
- HTML et Markdown : rendu statique via WeasyPrint, sans JavaScript ni ressources réseau ; en cas d'erreur, un mode texte de repli est disponible ; les fichiers de plus de 1 Mio sont directement affichés comme texte.
- Polices TTF, OTF, WOFF et WOFF2 : nom, style, échantillons de texte et caractères.
- Texte et code source : chargement d'au plus 1 Mio, coloration syntaxique via GtkSourceView. Si la limite est dépassée, un avertissement s'affiche en bas de la fenêtre. Les lignes de plus de 32 Kio de caractères sont coupées (mention en bas de la fenêtre) et la coloration est désactivée dès qu'une ligne dépasse 2000 caractères : GtkSourceView met alors beaucoup trop de temps. Les fichiers sans extension et les clés publiques `.pub` s'ouvrent comme du texte.
- CSV et TSV : un tableau comme dans Excel — en-têtes A, B, C…, numéros de ligne, nombres alignés à droite ; comme pour le texte, 1 Mio au plus est chargé et une mention en bas de la fenêtre signale la troncature. Les lignes se choisissent à la souris : clic, Ctrl+clic, Maj+clic ou glissement ; `Ctrl+C` copie les lignes sélectionnées en texte séparé par des tabulations, qu'Excel ou LibreOffice Calc colle dans des cellules.
- DOC/DOCX, XLS/XLSX/XLSM, PPT/PPTX/PPSX, ODF et leurs modèles, RTF, VSD/VSDX : LibreOffice convertit le document en un PDF temporaire. Les tableurs (XLS/XLSX/XLSM/ODS) sont affichés feuille par feuille, chacune comme un seul tableau continu avec ses lignes et colonnes figées, tant que la feuille contient au plus 100 000 cellules de données ; une feuille plus grande est affichée sous forme de ses 200 premières pages d'impression : une feuille s'imprime sur une page par ~45 lignes, et un grand classeur donnerait sinon un PDF de plusieurs gigaoctets. Un classeur à plusieurs feuilles est affiché feuille par feuille : des onglets avec les noms des feuilles visibles se trouvent en bas de la fenêtre, on passe à une feuille en cliquant sur son onglet ou avec `Shift+←` / `Shift+→`.
- PDF, EPUB, FB2, MOBI sans DRM, XPS et CBZ : rendu directement via MuPDF ; DjVu, page par page via DjVuLibre et MuPDF.
- Audio : pochette, titre, artiste, album, durée, pause et avance/rembobinage via GStreamer.
- ZIP, TAR (y compris les variantes compressées), 7z, RAR, ISO et CAB : nom, taille et date des éléments, sans extraction de l'archive. La liste est lue en arrière-plan et remplie par portions, ce qui évite de bloquer la fenêtre. Une archive sans extension, ou dont l'extension ne dit rien sur le format, est reconnue à son contenu.

Les conversions et le rendu PDF s'effectuent dans un répertoire temporaire, qui est supprimé au changement de fichier ou à la fermeture de l'aperçu. Les documents et les archives nécessitent des fichiers locaux.

## Dépendances

- Nemo avec `nemo-python`.
- Python 3, PyGObject et `python3-venv`.
- GTK 3, GtkSourceView 4, GdkPixbuf, ATK.
- GStreamer avec `playbin`, `gtksink`, `GstPbutils` et les codecs pour les formats souhaités.
- MuPDF 2.2 pour PDF, EPUB, FB2, MOBI, XPS et CBZ ; l'installateur crée un `venv` isolé et l'installe via pip.
- DjVuLibre pour DjVu ; en l'absence de `ddjvu` système, l'installateur décompresse les paquets Ubuntu dans un répertoire utilisateur sans `sudo`.
- LibreOffice pour les documents bureautiques, ODF, RTF et VSD. Afficher une feuille comme un seul tableau continu nécessite LibreOffice 7.4 ou plus récent ; une version plus ancienne l'ouvre comme pages d'impression, toutes.
- `olefile` lit les zones figées d'un fichier XLS directement dans le fichier ; l'installateur l'installe via pip dans le même `venv`.
- `rawpy`/LibRaw pour les RAW CR2, NEF, ARW et DNG.
- FontTools et Brotli pour les polices ; les WOFF/WOFF2 sont convertis en un TTF temporaire et Fontconfig enregistre la police pour Pango.
- Python-Markdown et WeasyPrint pour le rendu HTML/Markdown statique. Pillow (installé avec WeasyPrint) décode les images que GdkPixbuf ne peut pas ouvrir.
- ImageMagick pour PSD/XCF et Ghostscript pour les variantes PostScript des AI.
- trimesh, NumPy et Matplotlib pour le rendu hors écran STL/OBJ.
- LibreDWG et ezdxf pour DWG ; en l'absence de `dwg2dxf` système, l'installateur compile LibreDWG dans le répertoire utilisateur, ce qui nécessite GCC, Make et curl.
- Aspose.Note FOSS et ReportLab pour la conversion locale de OneNote en PDF.
- `7zip` pour 7z, ISO et CAB ; ZIP et TAR sont lus avec les moyens de Python. Pour RAR, `7zip-rar` ou `unrar` est nécessaire.

Pour Ubuntu :

```bash
sudo apt install \
  nemo nemo-python python3-gi python3-venv \
  gir1.2-atk-1.0 gir1.2-gdkpixbuf-2.0 \
  gir1.2-gst-plugins-base-1.0 gir1.2-gtk-3.0 gir1.2-gtksource-4 \
  gstreamer1.0-gtk3 gstreamer1.0-plugins-good \
  gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav \
  libreoffice 7zip unrar imagemagick ghostscript \
  build-essential curl
```

Le paquet standard `nemo-preview` n'est pas nécessaire. Le service D-Bus utilisateur a la priorité sur le service système du même nom.

## Installation

```bash
git clone https://github.com/LoginByCall/nemo-quick-preview.git
cd nemo-quick-preview
./install.sh
nemo -q
nemo
```

`sudo` n'est pas nécessaire. L'installateur copie les fichiers dans les répertoires utilisateur, enregistre le service D-Bus et arrête l'ancien processus d'aperçu. Lors de la première installation, le réseau et les métadonnées des paquets Ubuntu sont nécessaires : les dépendances Python sont installées via pip dans un `venv` isolé, en l'absence de `dwg2dxf` système un LibreDWG local est compilé, et en l'absence de `ddjvu` système les paquets DjVuLibre sont téléchargés via `apt download` puis décompressés dans le répertoire utilisateur. Le redémarrage de Nemo est nécessaire pour charger l'extension de navigation.

## Structure du projet

```text
Nemo-preview/
├── install.sh
├── README.md
└── src/
    ├── nemo_quick_preview.py
    ├── nemo_quick_preview_formats.py
    └── nemo_quick_preview_navigation.py
```

| Fichier | Rôle | Installé dans |
|---|---|---|
| `src/nemo_quick_preview.py` | Fenêtre GTK, multimédia, PDF, documents, texte, archives, touches, géométrie | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_formats.py` | Détection des formats, lecture de texte limitée, conversion, métadonnées d'archives | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_navigation.py` | Navigation via la vue active de Nemo | `~/.local/share/nemo-python/extensions/` |
| Service D-Bus créé par l'installateur | Lancement automatique de l'aperçu à la demande de Nemo | `~/.local/share/dbus-1/services/org.nemo.Preview.service` |

## Architecture

- `org.nemo.Preview`, `/org/nemo/Preview` : interface standard de Nemo avec les méthodes `ShowFile(uri, xid, closeIfAlreadyShown)` et `Close()`. Le XID de la fenêtre source sert à naviguer dans la bonne fenêtre de Nemo.
- `org.nemo.Preview.Navigation`, `/org/nemo/Preview/Navigation` : interface interne du projet pour mémoriser la fenêtre active et transmettre la navigation.
- La vue en liste utilise le `GtkTreeModel` réel, de sorte que le critère de tri en cours et l'ordre inverse sont conservés.
- La vue en icônes/compacte reçoit la flèche directement via `NemoIconContainer` ; l'URI sélectionné est mis en correspondance avec l'élément d'accessibilité.
- MuPDF ouvre directement les PDF, EPUB, FB2, MOBI, XPS et CBZ. DjVuLibre n'extrait que la page DjVu demandée dans un PDF d'une seule page, que MuPDF rend ensuite ; le PDF temporaire est supprimé immédiatement après le rendu de la page et la conversion de tout le livre n'est pas effectuée. La première page ou la page enregistrée est rendue dans un thread d'arrière-plan avec une taille allant jusqu'à 2000 px. Les autres pages ne sont rendues qu'à leur ouverture. En mode continu, la mémoire conserve les pages visibles plus deux voisines de chaque côté, rendues à l'avance dans un thread d'arrière-plan ; le cache PNG temporaire ne garde que 16 pages de chaque côté de la page actuelle et est supprimé au changement de fichier ou à la fermeture de l'aperçu.
- Les documents bureautiques, ODF, RTF et VSD sont convertis en PDF par LibreOffice dans un répertoire temporaire isolé, puis le même moteur de rendu MuPDF est utilisé. La conversion s'exécute dans un thread d'arrière-plan ; la conversion déjà lancée est arrêtée dès que l'utilisateur sélectionne un autre fichier ou ferme l'aperçu.
- Un classeur à plusieurs feuilles est affiché feuille par feuille. Les noms des feuilles visibles sont lus dans le fichier lui-même (`xl/workbook.xml` pour XLSX, `content.xml` pour ODS ; XLS et XLSB sont d'abord enregistrés par LibreOffice en XLSX). Une feuille est convertie à part quand l'utilisateur y passe : LibreOffice reçoit une copie du classeur ne contenant que cette feuille, coupée après sa dernière ligne tenant une valeur, et l'exporte comme une seule page. La page est ouverte une fois : la partie visible et ses marges sont rendues à partir de sa display list en tuiles avec une réserve, de sorte que le défilement ne fait surtout que déplacer des tuiles prêtes et qu'à peine plus que la fenêtre reste en mémoire. Les lignes et colonnes figées sont lues dans la feuille (`<pane>`), dans les paramètres d'affichage d'un classeur ODF ou dans les enregistrements d'un fichier XLS ; LibreOffice mesure leur taille exacte en enregistrant le classeur comme ODF. Une feuille de plus de 100 000 cellules de données s'ouvre comme des pages d'impression, 200 au plus ; avec LibreOffice antérieur à 7.4, toute feuille s'ouvre comme des pages d'impression, toutes : l'ancienne version ne comprend pas la limite de pages. La feuille, l'échelle et la position de défilement sont enregistrées dans le sidecar.
- GtkSourceView sélectionne le langage d'après le nom et le type MIME du fichier. Le backend texte lit au maximum 1 Mio plus un octet, afin de déterminer la troncature. Les lignes de plus de 32 Kio de caractères sont coupées, et la coloration est désactivée dès qu'une ligne dépasse 2000 caractères.
- Les CSV et TSV sont analysés par le module `csv` : le séparateur (virgule, point-virgule, tabulation ou `|`) est choisi d'après la première ligne, l'encodage est UTF-8 ou, à défaut, cp1251 (celui d'Excel). Comme pour une archive, le tableau est rempli par portions avant d'être affiché, et les colonnes sont dimensionnées d'après leur plus longue cellule. `Ctrl+C` met les lignes sélectionnées dans le presse-papiers en texte séparé par des tabulations ; une cellule contenant une tabulation, un guillemet ou un saut de ligne est mise entre guillemets comme en CSV.
- L'audio utilise `GstPbutils.Discoverer` pour les balises et la pochette, et `playbin` pour la lecture et l'avance/rembobinage. L'audio et la vidéo partagent les mêmes commandes lecture/pause sur `Space`, l'avance/rembobinage accéléré Shift+flèches et le sidecar SHA-256 avec la position en secondes.
- Le RAW est décodé dans un thread d'arrière-plan via rawpy : le JPEG/bitmap intégré est d'abord extrait ; en son absence, un décodage complet est effectué. Le résultat est affiché par le moteur de rendu d'images commun.
- Les TTF/OTF sont enregistrées directement dans Fontconfig ; les WOFF/WOFF2 sont d'abord convertis en un TTF temporaire par FontTools. Les échantillons de texte sont affichés via Pango.
- Le HTML est rendu par WeasyPrint dans un thread d'arrière-plan. JavaScript n'est pas exécuté et les ressources HTTP/HTTPS/FTP sont bloquées ; en cas d'erreur, ainsi que pour les fichiers de plus de 1 Mio, l'ancien aperçu textuel est rouvert. Les AI compatibles PDF sont ouverts par MuPDF, les AI PostScript sont convertis par Ghostscript. Les PSD/XCF et STL/OBJ sont rendus en PNG temporaires via ImageMagick et Matplotlib Agg respectivement.
- OneNote est converti en PDF temporaire par Aspose.Note FOSS et utilise le moteur page par page commun avec mémorisation de la position. Le DWG est converti en DXF par LibreDWG dans un thread d'arrière-plan et rendu par ezdxf via Matplotlib Agg avec mise à l'échelle automatique du modelspace.
- Les ZIP/TAR sont lus via `zipfile`/`tarfile`, les 7z/ISO/CAB via `7z l -slt`, les RAR via 7z avec repli sur `unrar lt` ; le contenu des éléments n'est pas extrait. La liste est lue dans un thread d'arrière-plan et remplit le tableau par portions.
- Le service est lancé avec `GDK_BACKEND=x11` (XWayland sous Wayland) : c'est le seul moyen pour la fenêtre de mémoriser sa place à l'écran — Wayland ne permet pas à une application de connaître ni de fixer la position de sa fenêtre, seule la taille y serait mémorisée. Un XWayland fonctionnel est requis ; sans serveur X, le service fonctionne sous Wayland.

## Limitations

- L'aperçu texte est limité à 1 Mio ; le Markdown et le HTML de plus de 1 Mio, ainsi que le code source, sont affichés comme du texte avec coloration, et non comme une page HTML rendue. Le tableau CSV et TSV montre le même premier Mio.
- Les images sont décodées dans un cadre d'au plus quatre écrans : les fins détails des très grandes images sont adoucis au zoom maximal.
- Les EPUB et FB2 sont affichés avec la mise en page paginée de MuPDF ; elle peut différer de celle d'une liseuse spécialisée.
- OneNote est affiché via l'export PDF d'Aspose.Note FOSS ; la disposition des éléments peut différer de celle de Microsoft OneNote.
- Le DWG est affiché comme une projection du modelspace sur le plan XY. Les objets ACIS et un rendu 3D complet ne sont pas pris en charge par le moteur ezdxf.
- Les archives ne sont affichées que sous forme de liste d'éléments : l'ouverture et l'extraction d'éléments depuis la fenêtre d'aperçu ne sont pas effectuées.
- Dans la vue en icônes, les fichiers portant le même nom affiché sont ignorés lors de la mise en correspondance des URI, afin de ne pas ouvrir le mauvais fichier.
- Le placement manuel des icônes utilise la navigation spatiale standard de Nemo, et non l'ordre alphabétique.
- Une feuille de tableur de plus de 100 000 cellules de données est affichée comme des pages d'impression (200 au plus), pas comme un tableau continu.
- Les zones figées d'un classeur XLSB ne sont pas trouvées : LibreOffice les perd en enregistrant le classeur en XLSX, donc une telle feuille s'ouvre sans ses lignes et colonnes figées.
- Les tableurs sont dessinés par LibreOffice : les polices absentes du système et la mise en forme inhabituelle peuvent rendre autrement que dans Excel.

## Désinstallation

```bash
rm -rf ~/.local/lib/nemo-quick-preview
rm -f ~/.local/share/nemo-python/extensions/nemo_quick_preview_navigation.py
rm -f ~/.local/share/dbus-1/services/org.nemo.Preview.service
nemo -q
nemo
```

La géométrie enregistrée se supprime séparément si nécessaire :

```bash
rm -rf ~/.config/nemo-quick-preview
```

## Licence

Le projet est distribué sous licence MIT. Le texte complet se trouve dans le fichier [LICENSE](LICENSE).
