# Nemo Quick Preview

**Sprachen:** [Русский](README.md) | [English](README.en.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [简体中文](README.zh-CN.md) | Deutsch

Eine benutzerdefinierte Vorschau für Bilder, Videos, Dokumente, E-Books, Audio und Archive in Nemo. Sie arbeitet über die integrierte D-Bus-Schnittstelle von Nemo und die Erweiterung `nemo-python`; das systemweite Nemo wird nicht verändert. Nemo ist der Dateimanager der Linux-Arbeitsumgebung Cinnamon, deshalb läuft das Projekt nur unter Linux; eine Version für macOS gibt es nicht.

## Bedienung

| Aktion | Taste |
|---|---|
| Vorschau der markierten Datei öffnen / aktuelle Vorschau schließen | `Space` |
| Audio/Video: Wiedergabe / Pause | `Space` |
| Audio/Video: Spulen mit Beschleunigung beim Gedrückthalten | `Shift+←` / `Shift+→` |
| Aktuelle Datei in der Standardanwendung des Systems öffnen und Vorschau schließen | `Enter` |
| Vorschau schließen | `Esc` |
| Aktuelle Datei in den Papierkorb verschieben und Vorschau schließen | `Delete` |
| Symbolansicht: räumliche Navigation zwischen den Symbolen | `←` `→` `↑` `↓` |
| Listenansicht: vorherige / nächste Zeile | `↑` / `↓` |
| Listenansicht: Ordner einklappen / aufklappen | `←` / `→` |
| PDF und konvertierbare Dokumente: vorherige / nächste Seite | `PageUp` / `PageDown` oder `Shift+↑` / `Shift+↓` |
| Tabelle mit mehreren Blättern: vorheriges / nächstes Blatt (wie ein Klick auf einen Reiter unten im Fenster) | `Shift+←` / `Shift+→` |
| Tabelle: Blatt um einen Bildschirm nach unten / oben scrollen | `PageDown` / `PageUp` |
| Tabelle: die durch Ziehen markierten Zellen kopieren | `Ctrl+C` |
| CSV/TSV-Tabelle: ausgewählte Zeilen in die Zwischenablage kopieren | `Ctrl+C` |
| Grafik: herauszoomen / hineinzoomen; Text: Schrift verkleinern / vergrößern; Tabelle: Blattmaßstab | `Ctrl+-` / `Ctrl+=` |
| Dokument: fortlaufendes vertikales Band / Seitenmodus | `Ctrl+Shift+S` |
| Gespeicherte Einstellungen der aktuellen Datei löschen und Standardwerte wiederherstellen | `Ctrl+Shift+D` |
| Audio: Pause / Fortsetzen, Spulen | Schaltfläche und Schieberegler im Fenster |
| Merken von Fensterposition und -größe ein- oder ausschalten | `Ctrl+Shift+L` |

Die Fenstergröße wird wie gewohnt durch Ziehen am Fensterrahmen geändert. Das Bild wird zusammen mit dem Fenster unter Beibehaltung der Proportionen skaliert; Videos skaliert `gtksink`. Vergrößerte Grafiken lassen sich mit dem Mausrad oder mit zwei Fingern auf dem Trackpad scrollen und durch Ziehen bei gedrückter linker Maustaste verschieben. `Ctrl+Shift+S` fasst die Seiten eines Dokuments zu einem fortlaufenden vertikalen Band mit demselben Bildlauf zusammen; beim Zurückkehren in den Seitenmodus bleibt die aktuelle Seite erhalten. PDF, EPUB, FB2 und DjVu werden seitenweise über MuPDF mit einem Cache der geöffneten Seiten gerendert; die Seiten werden an die Fenstergröße angepasst. In EPUB, FB2 und MOBI ändert `Ctrl+-` / `Ctrl+=` gezielt die Schriftgröße und bricht den Text neu in Seiten um; in den übrigen Dokumenten wird der Grafikmaßstab geändert. Die Nummer der aktuellen Seite wird in der Titelleiste angezeigt.

Eine Tabelle wird pro Blatt als eine durchgehende Tabelle gezeigt. Das Blatt lässt sich mit dem Mausrad oder mit zwei Fingern in alle Richtungen scrollen, während seine fixierten Zeilen und Spalten — Kopfzeile, Nummerierung — oben und links an ihrer Stelle bleiben. `Ctrl+-` / `Ctrl+=` ändert den Maßstab des Blatts, also wie viele Spalten und Zeilen ins Fenster passen. Zellen werden durch Ziehen markiert, und `Ctrl+C` kopiert sie als Text mit Tabulatoren: Beim Einfügen in Excel oder LibreOffice Calc verteilt er sich auf die Zellen. Blatt, Position darauf und Maßstab werden wie die Seite eines PDF gemerkt.

Wenn das Merken eingeschaltet ist, wird die aktuelle Geometrie in `~/.config/nemo-quick-preview/geometry.json` gespeichert. Nachfolgende Verschiebungen und Größenänderungen des Fensters mit gespeicherter Geometrie werden automatisch gesichert. Ist das Fenster über das systemweite Window Resize an einer Kante oder Ecke angedockt, wird für die nächsten Öffnungen der tatsächlich angedockte Bereich gespeichert. Die Geometrie wird auf die folgenden Dateien und neuen Starts des Dienstes angewendet. Erneutes `Ctrl+Shift+L` schaltet den Modus aus und löscht die Datei. Der Status des Umschaltens wird in der Titelleiste des Fensters angezeigt.

Für PDF, EPUB, FB2, MOBI, XPS, CBZ, DjVu und konvertierbare Dokumente werden die aktuelle Seite und der Maßstab automatisch gespeichert. Neben der Quelldatei wird eine Datei `sha256-<Inhalts-Hash>.spt` mit dem SHA-256-Hash, der Seitennummer `page` und dem Faktor `zoom` erstellt; dadurch hängt die Position nicht vom Namen des Dokuments ab und wird nach einer Umbenennung wiederhergestellt. Für Bilder, RAW, 3D-Modelle, DWG, Textdateien, Archive und Schriften wird in einer ebenso aufgebauten Sidecar-Datei der Faktor `zoom` gespeichert. Bei Office-Dokumenten wird die Quelldatei gehasht, nicht das temporäre PDF. Ist das Verzeichnis schreibgeschützt, funktioniert die Vorschau weiterhin; der Fehler beim Speichern wird in der Titelleiste angezeigt. Bei einer Arbeitsmappe mit mehreren Blättern speichert dieselbe Datei zusätzlich die Blattnummer `sheet`, die Scrollposition `offset` und den Maßstab.

Bei Audio und Video wird die aktuelle Wiedergabeposition neben der Datei im selben Format `sha256-<Inhalts-Hash>.spt` gespeichert, jedoch im Feld `position` in Sekunden. Sie wird periodisch sowie bei Pause, beim Spulen und beim Schließen der Vorschau geschrieben. Nach dem vollständigen Abspielen wird die gespeicherte Position auf den Anfang zurückgesetzt.

`Delete` verschiebt die Datei über `Gio.File.trash()` in den Papierkorb des Systems, ohne zusätzliche Bestätigung. Das Wiederherstellen erfolgt mit den Bordmitteln des Betriebssystems. Ist der Papierkorb für das aktuelle Dateisystem nicht verfügbar, wird eine Fehlermeldung angezeigt.

## Unterstützte Formate

- Bilder und Videos (Bilder werden in höchstens vier Bildschirmgrößen dekodiert; Dateien mit Hunderten Megapixeln, die GdkPixbuf nicht öffnen kann, dekodiert Pillow); RAW CR2/NEF/ARW/DNG wird über LibRaw/rawpy dekodiert. PSD/XCF wird über ImageMagick konvertiert, AI über MuPDF oder Ghostscript.
- STL und OBJ: Offscreen-Rendering der 3D-Geometrie über trimesh und Matplotlib.
- DWG: Konvertierung über LibreDWG in DXF und Rendering über ezdxf mit automatischem Maßstab.
- OneNote `.one`: lokale Konvertierung in PDF über Aspose.Note FOSS, ohne Microsoft Office und ohne Netzwerkanfragen.
- HTML und Markdown: statisches Rendering über WeasyPrint ohne JavaScript und ohne Netzwerkressourcen; im Fehlerfall ist ein textbasierter Fallback verfügbar; Dateien über 1 MiB werden direkt als Text angezeigt.
- Schriften TTF, OTF, WOFF und WOFF2: Name, Schriftschnitt, Textbeispiele und Zeichen.
- Text und Quellcode: Es werden höchstens 1 MiB geladen, die Syntax wird über GtkSourceView hervorgehoben. Bei Überschreitung des Limits wird unten im Fenster eine Warnung angezeigt. Zeilen über 32 KiB Zeichen werden gekürzt (mit Hinweis unten im Fenster), und die Hervorhebung wird ab 2000 Zeichen pro Zeile abgeschaltet: GtkSourceView braucht dafür viel zu lange. Dateien ohne Erweiterung und öffentliche `.pub`-Schlüssel werden als Text geöffnet.
- CSV und TSV: eine Tabelle wie in Excel — Spaltenköpfe A, B, C…, Zeilennummern, Zahlen rechtsbündig; wie Text werden höchstens 1 MiB geladen, ein Hinweis unten im Fenster meldet die Kürzung. Zeilen werden mit der Maus gewählt: Klick, Ctrl+Klick, Umschalt+Klick oder Ziehen; `Ctrl+C` kopiert die ausgewählten Zeilen als Text mit Tabulatoren, den Excel oder LibreOffice Calc in Zellen einfügt.
- DOC/DOCX, XLS/XLSX/XLSM, PPT/PPTX/PPSX, ODF samt Vorlagen, RTF, VSD/VSDX: LibreOffice konvertiert das Dokument in ein temporäres PDF. Tabellen (XLS/XLSX/XLSM/ODS) werden Blatt für Blatt gezeigt, jedes Blatt als eine durchgehende Tabelle mit seinen fixierten Zeilen und Spalten, solange das Blatt höchstens 100 000 Zellen mit Daten enthält; ein größeres Blatt wird als seine ersten 200 Druckseiten gezeigt: Ein Blatt druckt auf eine Seite je ~45 Zeilen, eine große Arbeitsmappe ergäbe sonst ein PDF mit Gigabytes. Eine Arbeitsmappe mit mehreren Blättern wird Blatt für Blatt gezeigt: Unten im Fenster liegen Reiter mit den Namen der sichtbaren Blätter, ein Blatt wird per Klick auf seinen Reiter oder mit `Shift+←` / `Shift+→` gewechselt.
- PDF, EPUB, FB2, MOBI ohne DRM, XPS und CBZ: direktes Rendering über MuPDF; DjVu seitenweise über DjVuLibre und MuPDF.
- Audio: Cover, Titel, Interpret, Album, Dauer, Pause und Spulen über GStreamer.
- ZIP, TAR (einschließlich komprimierter Varianten), 7z, RAR, ISO und CAB: Name, Größe und Datum der Einträge, ohne das Archiv zu entpacken. Die Liste wird im Hintergrund gelesen und in Portionen gefüllt, sodass ein Archiv mit Hunderttausenden Einträgen das Fenster nicht blockiert. Ein Archiv ohne Erweiterung oder mit einer, die nichts über das Format sagt, wird am Inhalt erkannt.

Konvertierung und PDF-Rendering finden in einem temporären Verzeichnis statt, das beim Wechsel der Datei oder beim Schließen der Vorschau gelöscht wird. Für Dokumente und Archive sind lokale Dateien erforderlich.

## Abhängigkeiten

- Nemo mit `nemo-python`.
- Python 3, PyGObject und `python3-venv`.
- GTK 3, GtkSourceView 4, GdkPixbuf, ATK.
- GStreamer mit `playbin`, `gtksink`, `GstPbutils` und Codecs für die benötigten Formate.
- MuPDF 2.2 für PDF, EPUB, FB2, MOBI, XPS und CBZ; der Installer erstellt eine isolierte `venv` und installiert es darin über pip.
- DjVuLibre für DjVu; fehlt das systemweite `ddjvu`, entpackt der Installer Ubuntu-Pakete ohne `sudo` in ein Benutzerverzeichnis.
- LibreOffice für Office-Dokumente, ODF, RTF und VSD. Ein Blatt als eine durchgehende Tabelle zu zeigen benötigt LibreOffice 7.4 oder neuer; ältere Versionen öffnen es als Druckseiten, alle zusammen.
- `olefile` liest die fixierten Bereiche einer XLS-Datei direkt aus der Datei; der Installer installiert es über pip in dieselbe `venv`.
- `rawpy`/LibRaw für RAW CR2, NEF, ARW und DNG.
- FontTools und Brotli für Schriften; WOFF/WOFF2 wird in eine temporäre TTF-Datei konvertiert, Fontconfig registriert die Schrift für Pango.
- Python-Markdown und WeasyPrint für das statische HTML-/Markdown-Rendering. Pillow (wird mit WeasyPrint installiert) dekodiert Bilder, die GdkPixbuf nicht öffnen kann.
- ImageMagick für PSD/XCF und Ghostscript für die PostScript-Varianten von AI.
- trimesh, NumPy und Matplotlib für das Offscreen-Rendering von STL/OBJ.
- LibreDWG und ezdxf für DWG; fehlt das systemweite `dwg2dxf`, kompiliert der Installer LibreDWG in einem Benutzerverzeichnis, wofür GCC, Make und curl benötigt werden.
- Aspose.Note FOSS und ReportLab für die lokale Konvertierung von OneNote in PDF.
- `7zip` für 7z, ISO und CAB; ZIP und TAR werden mit Python-Bordmitteln gelesen. Für RAR ist `7zip-rar` oder `unrar` erforderlich.

Für Ubuntu:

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

Das Systempaket `nemo-preview` wird nicht benötigt. Der benutzerdefinierte D-Bus-Dienst hat Vorrang vor dem gleichnamigen systemweiten Dienst.

## Installation

```bash
git clone https://github.com/LoginByCall/nemo-quick-preview.git
cd nemo-quick-preview
./install.sh
nemo -q
nemo
```

`sudo` ist nicht erforderlich. Der Installer kopiert die Dateien in Benutzerverzeichnisse, registriert den D-Bus-Dienst und beendet den alten Vorschau-Prozess. Bei der Erstinstallation sind eine Netzwerkverbindung und die Paket-Metadaten von Ubuntu erforderlich: Die Python-Abhängigkeiten werden über pip in eine isolierte `venv` installiert, fehlt das systemweite `dwg2dxf`, wird ein lokales LibreDWG kompiliert, und fehlt das systemweite `ddjvu`, werden die DjVuLibre-Pakete über `apt download` heruntergeladen und in ein Benutzerverzeichnis entpackt. Ein Neustart von Nemo ist erforderlich, damit die Navigationserweiterung geladen wird.

## Projektstruktur

```text
Nemo-preview/
├── install.sh
├── README.md
└── src/
    ├── nemo_quick_preview.py
    ├── nemo_quick_preview_formats.py
    └── nemo_quick_preview_navigation.py
```

| Datei | Zweck | Installiert in |
|---|---|---|
| `src/nemo_quick_preview.py` | GTK-Fenster, Multimedia, PDF, Dokumente, Text, Archive, Tasten, Geometrie | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_formats.py` | Formaterkennung, begrenztes Lesen von Text, Konvertierung, Archiv-Metadaten | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_navigation.py` | Navigation über die aktive Ansicht von Nemo | `~/.local/share/nemo-python/extensions/` |
| Vom Installer erstellter D-Bus-Dienst | Automatischer Start der Vorschau auf Anforderung von Nemo | `~/.local/share/dbus-1/services/org.nemo.Preview.service` |

## Architektur

- `org.nemo.Preview`, `/org/nemo/Preview`: die integrierte Schnittstelle von Nemo mit den Methoden `ShowFile(uri, xid, closeIfAlreadyShown)` und `Close()`. Die XID des Ursprungsfensters wird verwendet, um im richtigen Nemo-Fenster zu navigieren.
- `org.nemo.Preview.Navigation`, `/org/nemo/Preview/Navigation`: projektinterne Schnittstelle zum Merken des aktiven Fensters und zur Weitergabe der Navigation.
- Die Listenansicht verwendet das tatsächliche `GtkTreeModel`, sodass das aktuelle Sortierkriterium und die umgekehrte Reihenfolge (reverse order) erhalten bleiben.
- Die Symbol-/Kompaktansicht erhält die Pfeiltaste unmittelbar über `NemoIconContainer`; der ausgewählte URI wird einem Accessibility-Element zugeordnet.
- MuPDF öffnet PDF, EPUB, FB2, MOBI, XPS und CBZ direkt. DjVuLibre extrahiert nur die angeforderte DjVu-Seite in ein einseitiges PDF, das anschließend von MuPDF gerendert wird; das temporäre PDF wird sofort nach dem Rendern der Seite gelöscht, das gesamte Buch wird nicht konvertiert. Die erste oder die gespeicherte Seite wird in einem Hintergrund-Thread mit einer Größe von bis zu 2000 px gerendert. Die übrigen Seiten werden erst beim Öffnen gerendert. Im Dauermodus hält der Speicher die sichtbaren Seiten plus je zwei Nachbarseiten, die vorab in einem Hintergrund-Thread gerendert werden; der temporäre PNG-Cache behält nur je 16 Seiten um die aktuelle Seite und wird beim Dateiwechsel oder beim Schließen der Vorschau entfernt.
- Office-Dokumente, ODF, RTF und VSD werden von LibreOffice in einem isolierten temporären Verzeichnis in PDF konvertiert; anschließend kommt derselbe MuPDF-Renderer zum Einsatz. Die Konvertierung erfolgt in einem Hintergrund-Thread; die bereits laufende Konvertierung wird gestoppt, sobald der Benutzer eine andere Datei auswählt oder die Vorschau schließt.
- Eine Arbeitsmappe mit mehreren Blättern wird Blatt für Blatt gezeigt. Die Namen der sichtbaren Blätter werden aus der Datei selbst gelesen (`xl/workbook.xml` bei XLSX, `content.xml` bei ODS; XLS und XLSB speichert LibreOffice zuerst als XLSX). Ein Blatt wird separat umgewandelt, sobald der Betrachter dorthin wechselt: LibreOffice bekommt eine Kopie der Arbeitsmappe, die nur dieses Blatt enthält, hinter der letzten Zeile mit Wert abgeschnitten, und exportiert es als eine einzige Seite. Die Seite wird einmal geöffnet: Der sichtbare Teil und sein Rand werden aus ihrer Display-List in Kacheln mit Vorrat gerendert, sodass das Scrollen meist nur fertige Kacheln bewegt und im Speicher wenig mehr als das Fenster bleibt. Fixierte Zeilen und Spalten werden aus dem Blatt gelesen (`<pane>`), aus den Ansichtseinstellungen einer ODF-Arbeitsmappe oder aus den Datensätzen einer XLS-Datei; LibreOffice misst ihre genaue Größe, indem es die Arbeitsmappe als ODF speichert. Ein Blatt mit mehr als 100 000 Datenzellen öffnet als Druckseiten, höchstens 200; mit LibreOffice älter als 7.4 öffnet jedes Blatt als Druckseiten, alle zusammen: Die alte Version versteht das Seitenlimit nicht. Blatt, Maßstab und Scrollposition werden im Sidecar gespeichert.
- GtkSourceView wählt die Sprache anhand des Dateinamens und des MIME-Typs. Das Text-Backend liest höchstens 1 MiB plus ein Byte, um eine Kürzung zu erkennen. Zeilen über 32 KiB Zeichen werden gekürzt, und die Hervorhebung wird abgeschaltet, sobald eine Zeile länger als 2000 Zeichen ist.
- CSV und TSV werden mit dem Modul `csv` gelesen: das Trennzeichen (Komma, Semikolon, Tabulator oder `|`) wird anhand der ersten Zeile gewählt, die Kodierung ist UTF-8 oder, wenn das scheitert, cp1251 (so schreibt Excel). Wie ein Archiv wird die Tabelle vor dem Anzeigen in Portionen gefüllt, die Spalten werden auf ihre längste Zelle bemessen. `Ctrl+C` legt die ausgewählten Zeilen als Text mit Tabulatoren in der Zwischenablage ab; eine Zelle mit Tabulator, Anführungszeichen oder Zeilenumbruch wird wie in CSV in Anführungszeichen gesetzt.
- Audio verwendet `GstPbutils.Discoverer` für Tags und Cover sowie `playbin` für Wiedergabe und Spulen. Audio und Video nutzen gemeinsam Play/Pause per Space, beschleunigtes Spulen mit Shift+Pfeiltasten und den SHA-256-Sidecar mit der Position in Sekunden.
- RAW wird in einem Hintergrund-Thread über rawpy dekodiert: Zuerst wird das eingebettete JPEG/Bitmap extrahiert, fehlt es, erfolgt die vollständige Dekodierung. Das Ergebnis wird vom gemeinsamen Image-Renderer angezeigt.
- TTF/OTF werden direkt in Fontconfig registriert; WOFF/WOFF2 wird zunächst von FontTools in eine temporäre TTF-Datei konvertiert. Textbeispiele werden über Pango ausgegeben.
- HTML wird von WeasyPrint in einem Hintergrund-Thread gerendert. JavaScript wird nicht ausgeführt, HTTP/HTTPS/FTP-Ressourcen werden blockiert; im Fehlerfall sowie bei Dateien über 1 MiB wird die bisherige Textvorschau geöffnet. PDF-kompatibles AI wird von MuPDF geöffnet, PostScript-AI wird von Ghostscript konvertiert. PSD/XCF und STL/OBJ werden über ImageMagick bzw. Matplotlib Agg in temporäre PNG-Dateien gerendert.
- OneNote wird von Aspose.Note FOSS in ein temporäres PDF konvertiert und verwendet den gemeinsamen seitenweisen Renderer mit Positionsspeicherung. DWG wird in einem Hintergrund-Thread von LibreDWG in DXF konvertiert und von ezdxf über Matplotlib Agg mit automatischem Modelspace-Maßstab gerendert.
- ZIP/TAR wird über `zipfile`/`tarfile` gelesen, 7z/ISO/CAB über `7z l -slt`, RAR über 7z mit Fallback auf `unrar lt`; der Inhalt der Einträge wird nicht extrahiert. Die Liste wird in einem Hintergrund-Thread gelesen und füllt die Tabelle in Portionen.
- Der Dienst wird mit `GDK_BACKEND=x11` gestartet (unter Wayland XWayland): Nur so merkt sich das Fenster seinen Platz auf dem Bildschirm — Wayland erlaubt einer Anwendung weder, die Fensterposition zu lesen, noch sie zu setzen; dort würde nur die Größe gespeichert. Ein funktionierendes XWayland ist erforderlich; ohne X-Server läuft der Dienst unter Wayland.

## Einschränkungen

- Die Textvorschau ist auf 1 MiB begrenzt; Markdown und HTML über 1 MiB sowie Quellcode werden als Text mit Hervorhebung angezeigt, nicht als gerenderte HTML-Seite. Die CSV- und TSV-Tabelle zeigt dieselben ersten 1 MiB.
- Bilder werden in höchstens vier Bildschirmgrößen dekodiert, daher wirken feine Details sehr großer Bilder beim maximalen Zoom geglättet.
- EPUB und FB2 werden mit dem seitenweisen MuPDF-Layout angezeigt; dieses kann vom Layout eines spezialisierten E-Book-Readers abweichen.
- OneNote wird über den PDF-Export von Aspose.Note FOSS angezeigt; die Anordnung der Elemente kann von Microsoft OneNote abweichen.
- DWG wird als Projektion des Modelspace auf die XY-Ebene angezeigt. ACIS-Objekte und vollwertiges 3D-Rendering werden von der ezdxf-Engine nicht unterstützt.
- Archive werden nur als Liste der Einträge angezeigt: Einträge können aus dem Vorschaufenster heraus nicht geöffnet oder extrahiert werden.
- In der Symbolansicht werden Dateien mit identischen angezeigten Namen bei der URI-Zuordnung übersprungen, damit nicht die falsche Datei geöffnet wird.
- Bei manuell angeordneten Symbolen wird die in Nemo eingebaute räumliche Navigation verwendet, nicht die alphabetische Reihenfolge.
- Ein Tabellenblatt mit mehr als 100 000 Datenzellen wird als Druckseiten gezeigt (höchstens 200), nicht als durchgehende Tabelle.
- Die fixierten Bereiche einer XLSB-Arbeitsmappe werden nicht gefunden: LibreOffice verliert sie beim Speichern der Arbeitsmappe als XLSX, daher öffnet ein solches Blatt ohne fixierte Zeilen und Spalten.
- Tabellen zeichnet LibreOffice: Auf dem System fehlende Schriften und ungewöhnliche Formatierung können anders aussehen als in Excel.

## Deinstallation

```bash
rm -rf ~/.local/lib/nemo-quick-preview
rm -f ~/.local/share/nemo-python/extensions/nemo_quick_preview_navigation.py
rm -f ~/.local/share/dbus-1/services/org.nemo.Preview.service
nemo -q
nemo
```

Die gespeicherte Geometrie wird bei Bedarf separat gelöscht:

```bash
rm -rf ~/.config/nemo-quick-preview
```

## Lizenz

Das Projekt wird unter der MIT-Lizenz verbreitet. Der vollständige Lizenztext befindet sich in der Datei [LICENSE](LICENSE).
