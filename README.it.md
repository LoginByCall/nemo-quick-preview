# Nemo Quick Preview

**Lingue:** [Русский](README.md) | [English](README.en.md) | [Français](README.fr.md) | Italiano | [Español](README.es.md) | [简体中文](README.zh-CN.md) | [Deutsch](README.de.md)

Anteprima personalizzata di immagini, video, documenti, e-book, audio e archivi per Nemo. Funziona tramite il contratto D-Bus ufficiale di Nemo e l'estensione `nemo-python`; il Nemo di sistema non viene modificato.

## Controlli

| Azione | Tasto |
|---|---|
| Apri l'anteprima del file selezionato / chiudi quella corrente | `Space` |
| Audio/video: riproduzione / pausa | `Space` |
| Audio/video: avanzamento e riavvolgimento con accelerazione durante la pressione prolungata | `Shift+←` / `Shift+→` |
| Apri il file corrente nell'applicazione predefinita di sistema e chiudi l'anteprima | `Enter` |
| Chiudi l'anteprima | `Esc` |
| Sposta il file corrente nel cestino e chiudi l'anteprima | `Delete` |
| Icon view: navigazione spaziale tra le icone | `←` `→` `↑` `↓` |
| List view: riga precedente / successiva | `↑` / `↓` |
| List view: comprimere / espandere la cartella | `←` / `→` |
| PDF e documenti convertiti: pagina precedente / successiva | `PageUp` / `PageDown` oppure `Shift+↑` / `Shift+↓` |
| Foglio di calcolo con più fogli: foglio precedente / successivo (come un clic su una scheda in fondo alla finestra) | `Shift+←` / `Shift+→` |
| Tabella CSV/TSV: copiare le righe selezionate negli appunti | `Ctrl+C` |
| Grafica: ridurre / ingrandire; testo: diminuire / aumentare il carattere | `Ctrl+-` / `Ctrl+=` |
| Documento: flusso verticale continuo / modalità pagina per pagina | `Ctrl+Shift+S` |
| Elimina le impostazioni salvate del file corrente e ripristina i valori predefiniti | `Ctrl+Shift+D` |
| Audio: pausa / riprendere, avanzamento e riavvolgimento | Pulsante e cursore nella finestra |
| Attiva o disattiva il salvataggio di posizione e dimensione della finestra | `Ctrl+Shift+L` |

La dimensione della finestra si modifica trascinando normalmente il bordo. L'immagine si ridimensiona insieme alla finestra mantenendo le proporzioni; il video viene ridimensionato da `gtksink`. La grafica ingrandita si può scorrere con la rotella del mouse o con due dita sul trackpad e spostare trascinandola con il pulsante sinistro tenuto premuto. `Ctrl+Shift+S` unisce le pagine del documento in un unico flusso verticale continuo con lo stesso scorrimento; tornando alla modalità pagina per pagina viene conservata la pagina corrente. PDF, EPUB, FB2 e DjVu vengono renderizzati pagina per pagina tramite MuPDF con una cache delle pagine aperte; le pagine si adattano alla dimensione della finestra. In EPUB, FB2 e MOBI `Ctrl+-` / `Ctrl+=` modifica proprio la dimensione del carattere e riimpagina il testo; negli altri documenti modifica l'ingrandimento grafico. Il numero della pagina corrente è mostrato nel titolo.

Attivando il salvataggio, la geometria corrente viene salvata in `~/.config/nemo-quick-preview/geometry.json`. Gli spostamenti e i ridimensionamenti successivi della finestra ancorata vengono salvati automaticamente. Se la finestra è agganciata a un bordo o a un angolo tramite il Window Resize di sistema, per le aperture successive viene salvata l'area effettivamente agganciata. La geometria viene applicata ai file successivi e ai nuovi avvii del servizio. Premendo di nuovo `Ctrl+Shift+L` la modalità viene disattivata e il file rimosso. Lo stato del toggle è mostrato nel titolo della finestra.

Per PDF, EPUB, FB2, MOBI, XPS, CBZ, DjVu e i documenti convertiti la pagina corrente e l'ingrandimento vengono salvati automaticamente. Accanto al file originale viene creato un `sha256-<hash del contenuto>.spt` con l'hash SHA-256, il numero di pagina `page` e il fattore `zoom`, quindi la posizione non dipende dal nome del documento e viene ripristinata dopo la sua rinomina. Per immagini, RAW, modelli 3D, DWG, file di testo, archivi e caratteri nello stesso file sidecar viene salvato il fattore `zoom`. Per i documenti office viene calcolato l'hash del file originale, non del PDF temporaneo. Se la directory è accessibile solo in lettura, l'anteprima continua a funzionare e l'errore di salvataggio viene mostrato nel titolo. Per un workbook con più fogli lo stesso file contiene anche il numero del foglio, `sheet`.

Per audio e video la posizione di riproduzione corrente viene salvata nello stesso formato `sha256-<hash del contenuto>.spt` accanto al file, ma nel campo `position` in secondi. Viene scritta periodicamente, in pausa, durante l'avanzamento e il riavvolgimento e alla chiusura dell'anteprima. Al termine completo della riproduzione la posizione salvata viene riportata all'inizio.

`Delete` sposta il file nel cestino di sistema tramite `Gio.File.trash()` senza conferma aggiuntiva. Il ripristino si effettua con gli strumenti standard del sistema operativo. Se il cestino non è disponibile per il file system corrente, viene mostrato un errore.

## Formati supportati

- Immagini e video (le immagini vengono decodificate entro al massimo quattro dimensioni dello schermo; i file di centinaia di megapixel che GdkPixbuf non riesce ad aprire vengono decodificati da Pillow); i RAW CR2/NEF/ARW/DNG vengono decodificati tramite LibRaw/rawpy. PSD/XCF vengono convertiti tramite ImageMagick, AI tramite MuPDF o Ghostscript.
- STL e OBJ: rendering offscreen della geometria 3D tramite trimesh e Matplotlib.
- DWG: conversione in DXF tramite LibreDWG e rendering tramite ezdxf con scala automatica.
- OneNote `.one`: conversione locale in PDF tramite Aspose.Note FOSS, senza Microsoft Office né richieste di rete.
- HTML e Markdown: rendering statico tramite WeasyPrint senza JavaScript e risorse di rete; in caso di errore è disponibile un fallback testuale; i file oltre 1 MiB vengono mostrati subito come testo.
- Caratteri TTF, OTF, WOFF e WOFF2: nome, stile, esempi di testo e glifi.
- Testo e codice sorgente: viene caricato al massimo 1 MiB, la sintassi viene evidenziata tramite GtkSourceView. Superato il limite, nella parte inferiore della finestra viene mostrato un avviso. Le righe più lunghe di 32 KiB di caratteri vengono tagliate (con nota in fondo alla finestra) e l'evidenziazione viene disattivata quando una riga supera i 2000 caratteri: GtkSourceView impiega troppo tempo.
- CSV e TSV: una tabella come in Excel — intestazioni A, B, C…, numeri di riga, numeri allineati a destra; come per il testo, viene caricato al massimo 1 MiB e una nota in fondo alla finestra segnala il troncamento. Le righe si scelgono con il mouse: clic, Ctrl+clic, Maiusc+clic o trascinamento; `Ctrl+C` copia le righe selezionate come testo separato da tabulazioni, che Excel o LibreOffice Calc incolla nelle celle.
- DOC/DOCX, XLS/XLSX/XLSM, PPT/PPTX/PPSX, ODF e relativi modelli, RTF, VSD/VSDX: LibreOffice converte il documento in un PDF temporaneo. I fogli di calcolo (XLS/XLSX/XLSM/ODS) vengono mostrati come prime 200 pagine: un foglio stampa una pagina ogni ~45 righe, quindi un grande workbook diventerebbe altrimenti un PDF di gigabyte. Un workbook con più fogli viene mostrato foglio per foglio: in fondo alla finestra ci sono schede con i nomi dei fogli visibili, si passa a un foglio cliccandone la scheda o con `Shift+←` / `Shift+→`, e ogni foglio viene mostrato come le sue prime 200 pagine.
- PDF, EPUB, FB2, MOBI senza DRM, XPS e CBZ: rendering direttamente tramite MuPDF; DjVu pagina per pagina tramite DjVuLibre e MuPDF.
- Audio: copertina, titolo, interprete, album, durata, pausa e avanzamento tramite GStreamer.
- ZIP, TAR (comprese le varianti compresse), 7z, RAR, ISO e CAB: nome, dimensione e data degli elementi senza estrarre l'archivio. L'elenco viene letto in background e riempito a porzioni, così un archivio con centinaia di migliaia di elementi non blocca la finestra.

La conversione e il rendering PDF avvengono in una directory temporanea, che viene rimossa al cambio di file o alla chiusura dell'anteprima. Per documenti e archivi servono file locali.

## Dipendenze

- Nemo con `nemo-python`.
- Python 3, PyGObject e `python3-venv`.
- GTK 3, GtkSourceView 4, GdkPixbuf, ATK.
- GStreamer con `playbin`, `gtksink`, `GstPbutils` e i codec per i formati richiesti.
- MuPDF 2.2 per PDF, EPUB, FB2, MOBI, XPS e CBZ; il programma di installazione crea un `venv` isolato e lo installa tramite pip.
- DjVuLibre per DjVu; in assenza del `ddjvu` di sistema il programma di installazione estrae i pacchetti Ubuntu in una directory utente senza `sudo`.
- LibreOffice per i documenti office, ODF, RTF e VSD. Mostrare i fogli di calcolo tramite le prime pagine richiede LibreOffice 7.4 o successivo; una versione più vecchia esporta il foglio intero.
- `rawpy`/LibRaw per RAW CR2, NEF, ARW e DNG.
- FontTools e Brotli per i caratteri; WOFF/WOFF2 vengono convertiti in un TTF temporaneo e Fontconfig registra il carattere per Pango.
- Python-Markdown e WeasyPrint per il rendering HTML/Markdown statico. Pillow (installato con WeasyPrint) decodifica le immagini che GdkPixbuf non riesce ad aprire.
- ImageMagick per PSD/XCF e Ghostscript per le varianti PostScript di AI.
- trimesh, NumPy e Matplotlib per il rendering offscreen di STL/OBJ.
- LibreDWG e ezdxf per DWG; in assenza del `dwg2dxf` di sistema il programma di installazione compila LibreDWG in una directory utente, per cui servono GCC, Make e curl.
- Aspose.Note FOSS e ReportLab per la conversione locale di OneNote in PDF.
- `p7zip-full` per 7z, ISO e CAB; ZIP e TAR vengono letti con gli strumenti di Python. Per RAR servono `p7zip-rar` o `unrar`.

Per Ubuntu:

```bash
sudo apt install \
  nemo nemo-python python3-gi python3-venv \
  gir1.2-atk-1.0 gir1.2-gdk-pixbuf-2.0 \
  gir1.2-gst-plugins-base-1.0 gir1.2-gtk-3.0 gir1.2-gtksource-4 \
  gstreamer1.0-gtk3 gstreamer1.0-plugins-good \
  gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly gstreamer1.0-libav \
  libreoffice p7zip-full unrar imagemagick ghostscript \
  build-essential curl
```

Il pacchetto ufficiale `nemo-preview` non è richiesto. Il D-Bus service utente ha la precedenza sul servizio di sistema omonimo.

## Installazione

```bash
git clone https://github.com/LoginByCall/nemo-quick-preview.git
cd nemo-quick-preview
./install.sh
nemo -q
nemo
```

`sudo` non è necessario. Il programma di installazione copia i file nelle directory utente, registra il D-Bus service e arresta il vecchio processo di anteprima. Alla prima installazione servono la rete e i metadati dei pacchetti Ubuntu: le dipendenze Python vengono installate tramite pip in un `venv` isolato, in assenza del `dwg2dxf` di sistema viene compilato un LibreDWG locale, e in assenza del `ddjvu` di sistema i pacchetti DjVuLibre vengono scaricati tramite `apt download` ed estratti in una directory utente. Il riavvio di Nemo è necessario per caricare l'estensione di navigazione.

## Struttura del progetto

```text
Nemo-preview/
├── install.sh
├── README.md
└── src/
    ├── nemo_quick_preview.py
    ├── nemo_quick_preview_formats.py
    └── nemo_quick_preview_navigation.py
```

| File | Scopo | Installato in |
|---|---|---|
| `src/nemo_quick_preview.py` | Finestra GTK, multimedialità, PDF, documenti, testo, archivi, tasti, geometria | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_formats.py` | Rilevamento dei formati, lettura limitata del testo, conversione, metadati degli archivi | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_navigation.py` | Navigazione tramite la vista attiva di Nemo | `~/.local/share/nemo-python/extensions/` |
| D-Bus service creato dal programma di installazione | Avvio automatico dell'anteprima su richiesta di Nemo | `~/.local/share/dbus-1/services/org.nemo.Preview.service` |

## Architettura

- `org.nemo.Preview`, `/org/nemo/Preview`: interfaccia ufficiale di Nemo con i metodi `ShowFile(uri, xid, closeIfAlreadyShown)` e `Close()`. Il XID della finestra di origine viene usato per navigare nella finestra di Nemo corretta.
- `org.nemo.Preview.Navigation`, `/org/nemo/Preview/Navigation`: interfaccia interna del progetto per ricordare la finestra attiva e trasmettere la navigazione.
- List view usa l'attuale `GtkTreeModel`, quindi vengono conservati il criterio di ordinamento corrente e il reverse order.
- Icon/compact view riceve la freccia direttamente tramite `NemoIconContainer`; l'URI selezionato viene associato all'elemento accessibility.
- MuPDF apre direttamente PDF, EPUB, FB2, MOBI, XPS e CBZ. DjVuLibre estrae solo la pagina DjVu richiesta in un PDF di una sola pagina, che poi viene renderizzato da MuPDF; il PDF temporaneo viene rimosso subito dopo il rendering della pagina e la conversione dell'intero libro non viene eseguita. La prima pagina o quella salvata viene renderizzata in un thread in background con dimensione fino a 2000 px. Le altre pagine vengono renderizzate solo all'apertura. In modalità continua la memoria conserva le pagine visibili più due vicine per lato, renderizzate in anticipo in un thread in background; la cache PNG temporanea mantiene solo 16 pagine per lato attorno a quella corrente e viene rimossa al cambio di file o alla chiusura dell'anteprima.
- I documenti office, ODF, RTF e VSD vengono convertiti in PDF da LibreOffice in una directory temporanea isolata, dopodiché viene usato lo stesso renderer MuPDF. La conversione avviene in un thread in background; la conversione già avviata viene interrotta appena l'utente seleziona un altro file o chiude l'anteprima.
- Un workbook con più fogli viene mostrato foglio per foglio. I nomi dei fogli visibili sono letti dal file stesso (`xl/workbook.xml` per XLSX, `content.xml` per ODS; XLS e XLSB vengono prima salvati da LibreOffice come XLSX). Un foglio viene convertito a parte quando si passa a lui: in una copia del workbook gli altri fogli sono nascosti e LibreOffice li lascia fuori dal PDF. I fogli già aperti non vengono convertiti di nuovo; il foglio viene salvato nel sidecar insieme alla pagina e all'ingrandimento.
- GtkSourceView sceglie il linguaggio in base al nome e al tipo MIME del file. Il backend testuale legge al massimo 1 MiB più un byte per determinare il troncamento. Le righe più lunghe di 32 KiB di caratteri vengono tagliate e l'evidenziazione viene spenta quando una riga supera i 2000 caratteri.
- CSV e TSV vengono analizzati dal modulo `csv`: il separatore (virgola, punto e virgola, tabulazione o `|`) è scelto in base alla prima riga, la codifica è UTF-8 oppure, in caso di errore, cp1251 (quella di Excel). Come per un archivio, la tabella viene riempita a porzioni prima di essere mostrata e le colonne sono dimensionate in base alla cella più lunga. `Ctrl+C` mette le righe selezionate negli appunti come testo separato da tabulazioni; una cella con tabulazione, virgoletta o a capo viene messa tra virgolette come nel CSV.
- L'audio usa `GstPbutils.Discoverer` per i tag e la copertina, mentre `playbin` per la riproduzione e l'avanzamento. Audio e video condividono Space play/pause, l'avanzamento con accelerazione Shift+frecce e il sidecar SHA-256 con la posizione in secondi.
- I RAW vengono decodificati in un thread in background tramite rawpy: prima viene estratto il JPEG/bitmap incorporato e, in sua assenza, viene eseguita la decodifica completa. Il risultato viene mostrato dal image renderer comune.
- TTF/OTF vengono registrati direttamente in Fontconfig; WOFF/WOFF2 vengono prima convertiti da FontTools in un TTF temporaneo. Gli esempi di testo vengono mostrati tramite Pango.
- L'HTML viene renderizzato da WeasyPrint in un thread in background. JavaScript non viene eseguito e le risorse HTTP/HTTPS/FTP sono bloccate; in caso di errore, e per i file oltre 1 MiB, si riapre il preview testuale precedente. Gli AI compatibili PDF vengono aperti da MuPDF, gli AI PostScript vengono convertiti da Ghostscript. PSD/XCF e STL/OBJ vengono renderizzati in PNG temporanei tramite ImageMagick e Matplotlib Agg rispettivamente.
- OneNote viene convertito in un PDF temporaneo da Aspose.Note FOSS e usa il renderer paginato comune con salvataggio della posizione. DWG viene convertito in un thread in background in DXF da LibreDWG e renderizzato da ezdxf tramite Matplotlib Agg con scala automatica del modelspace.
- ZIP/TAR vengono letti tramite `zipfile`/`tarfile`, 7z/ISO/CAB tramite `7z l -slt`, RAR tramite 7z con fallback su `unrar lt`; il contenuto degli elementi non viene estratto. L'elenco viene letto in un thread in background e riempie la tabella a porzioni.
- Il servizio viene avviato con `GDK_BACKEND=x11` (XWayland sotto Wayland): è l'unico modo per far ricordare alla finestra il suo posto sullo schermo — Wayland non permette a un'applicazione di conoscere né di impostare la posizione della finestra, lì verrebbe memorizzata solo la dimensione. Richiede un XWayland funzionante; senza server X il servizio funziona sotto Wayland.

## Limitazioni

- L'anteprima testuale è limitata a 1 MiB; Markdown e HTML oltre 1 MiB, così come il codice sorgente, vengono mostrati come testo evidenziato, non come pagina HTML renderizzata. La tabella CSV e TSV mostra gli stessi primi 1 MiB.
- Le immagini vengono decodificate entro al massimo quattro dimensioni dello schermo: i dettagli fini delle immagini molto grandi risultano smussati allo zoom massimo.
- EPUB e FB2 vengono mostrati con l'impaginazione di MuPDF; può differire da quella di un lettore specializzato.
- OneNote viene mostrato tramite l'esportazione PDF di Aspose.Note FOSS; la disposizione degli elementi può differire da quella di Microsoft OneNote.
- DWG viene visualizzato come proiezione del modelspace sul piano XY. Gli oggetti ACIS e il rendering 3D completo non sono supportati dal motore ezdxf.
- Gli archivi vengono mostrati solo come elenco di elementi: apertura ed estrazione degli elementi dalla finestra di anteprima non sono previste.
- In icon view i file con nomi visualizzati identici vengono ignorati durante l'associazione degli URI, per non aprire il file sbagliato.
- La disposizione manuale delle icone usa la navigazione spaziale ufficiale di Nemo, non l'ordine alfabetico.

## Rimozione

```bash
rm -rf ~/.local/lib/nemo-quick-preview
rm -f ~/.local/share/nemo-python/extensions/nemo_quick_preview_navigation.py
rm -f ~/.local/share/dbus-1/services/org.nemo.Preview.service
nemo -q
nemo
```

La geometria salvata viene rimossa separatamente se necessario:

```bash
rm -rf ~/.config/nemo-quick-preview
```

## Licenza

Il progetto è distribuito con licenza MIT. Il testo completo si trova nel file [LICENSE](LICENSE).
