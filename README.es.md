# Nemo Quick Preview

**Idiomas:** [Русский](README.md) | [English](README.en.md) | [Français](README.fr.md) | [Italiano](README.it.md) | Español | [简体中文](README.zh-CN.md) | [Deutsch](README.de.md)

Vista previa personalizada de imágenes, vídeos, documentos, libros electrónicos, audio y archivos comprimidos para Nemo. Funciona a través del contrato D-Bus estándar de Nemo y de la extensión `nemo-python`; no modifica el Nemo del sistema. Nemo es el gestor de archivos del escritorio Linux Cinnamon, por lo que el proyecto solo funciona en Linux; no existe una versión para macOS.

## Controles

| Acción | Tecla |
|---|---|
| Abrir la vista previa del archivo seleccionado / cerrar la actual | `Space` |
| Audio/vídeo: reproducir / pausar | `Space` |
| Audio/vídeo: retroceso / avance con aceleración al mantener pulsado | `Shift+←` / `Shift+→` |
| Abrir el archivo actual en la aplicación predeterminada del sistema y cerrar la vista previa | `Enter` |
| Cerrar la vista previa | `Esc` |
| Mover el archivo actual a la papelera y cerrar la vista previa | `Delete` |
| Vista de iconos: navegación espacial por los iconos | `←` `→` `↑` `↓` |
| Vista de lista: fila anterior / siguiente | `↑` / `↓` |
| Vista de lista: contraer / expandir carpeta | `←` / `→` |
| PDF y documentos convertibles: página anterior / siguiente | `PageUp` / `PageDown` o `Shift+↑` / `Shift+↓` |
| Hoja de cálculo con varias hojas: hoja anterior / siguiente (igual que pulsar una pestaña en la parte inferior de la ventana) | `Shift+←` / `Shift+→` |
| Hoja de cálculo: desplazar la hoja una pantalla hacia abajo / arriba | `PageDown` / `PageUp` |
| Hoja de cálculo: copiar las celdas seleccionadas arrastrando | `Ctrl+C` |
| Tabla CSV/TSV: copiar las filas seleccionadas al portapapeles | `Ctrl+C` |
| Gráficos: alejar / acercar; texto: reducir / aumentar el tamaño de la fuente; hoja de cálculo: escala de la hoja | `Ctrl+-` / `Ctrl+=` |
| Documento: tira vertical continua / modo por páginas | `Ctrl+Shift+S` |
| Eliminar la configuración guardada del archivo actual y restaurar los valores predeterminados | `Ctrl+Shift+D` |
| Audio: pausa / continuar, retroceso / avance | Botón y deslizador en la ventana |
| Activar o desactivar la memorización de la posición y del tamaño de la ventana | `Ctrl+Shift+L` |

El tamaño de la ventana se cambia arrastrando el borde de la forma habitual. La imagen se escala junto con la ventana manteniendo las proporciones; el vídeo lo escala `gtksink`. Los gráficos ampliados se pueden desplazar con la rueda del ratón o con dos dedos en el touchpad, y mover arrastrando con el botón izquierdo pulsado. `Ctrl+Shift+S` une las páginas del documento en una tira vertical continua con el mismo desplazamiento; al volver al modo por páginas se conserva la página actual. PDF, EPUB, FB2 y DjVu se renderizan página a página mediante MuPDF con una caché de páginas abiertas; las páginas se escalan al tamaño de la ventana. En EPUB, FB2 y MOBI `Ctrl+-` / `Ctrl+=` cambia específicamente el tamaño de la fuente y vuelve a paginar el texto; en los demás documentos cambia la escala gráfica. El número de página actual se muestra en el título.

Una hoja de cálculo se muestra como una tabla continua por hoja. La hoja se desplaza en todas las direcciones con la rueda del ratón o con dos dedos, mientras que sus filas y columnas inmovilizadas — el encabezado, la numeración — permanecen en su sitio arriba y a la izquierda. `Ctrl+-` / `Ctrl+=` cambia la escala de la hoja, es decir, cuántas columnas y filas caben en la ventana. Las celdas se seleccionan arrastrando, y `Ctrl+C` las copia como texto separado por tabulaciones: al pegar en Excel o LibreOffice Calc se reparte por las celdas. La hoja, la posición en ella y la escala se recuerdan como la página de un PDF.

Al activar la memorización, la geometría actual se guarda en `~/.config/nemo-quick-preview/geometry.json`. Los movimientos y cambios de tamaño posteriores de la ventana fijada se guardan automáticamente. Si la ventana se ajusta a un borde o a una esquina mediante el Window Resize del sistema, para las siguientes aperturas se guarda el área ajustada real. La geometría se aplica a los siguientes archivos y a nuevas ejecuciones del servicio. Un nuevo `Ctrl+Shift+L` desactiva el modo y elimina el archivo. El estado de la alternancia se muestra en el título de la ventana.

Para PDF, EPUB, FB2, MOBI, XPS, CBZ, DjVu y documentos convertibles, la página actual y la escala se guardan automáticamente. Junto al archivo original se crea `sha256-<hash del contenido>.spt` con el hash SHA-256, el número de página `page` y el factor `zoom`, por lo que la posición no depende del nombre del documento y se restaura después de cambiarle el nombre. Para imágenes, RAW, modelos 3D, DWG, archivos de texto, archivos comprimidos y fuentes, se guarda el factor `zoom` en un archivo sidecar igual. Para los documentos de oficina se aplica el hash al archivo original, no al PDF temporal. Si el directorio es de solo lectura, la vista previa sigue funcionando y el error de guardado se muestra en el título. Para un libro con varias hojas, el mismo archivo guarda también el número de la hoja, `sheet`, la posición de desplazamiento, `offset`, y la escala.

Para audio y vídeo, la posición de reproducción actual se guarda en el mismo formato `sha256-<hash del contenido>.spt` junto al archivo, pero en el campo `position` en segundos. Se escribe periódicamente, al pausar, al avanzar o retroceder y al cerrar la vista previa. Cuando la reproducción termina por completo, la posición guardada se restablece al principio.

`Delete` mueve el archivo a la papelera del sistema mediante `Gio.File.trash()` sin confirmación adicional. La restauración se realiza con los medios habituales del sistema operativo. Si la papelera no está disponible para el sistema de archivos actual, se muestra un error.

## Formatos compatibles

- Imágenes y vídeo (las imágenes se decodifican en un marco de como máximo cuatro tamaños de pantalla; los archivos de cientos de megapíxeles que GdkPixbuf no puede abrir los decodifica Pillow); los RAW CR2/NEF/ARW/DNG se decodifican mediante LibRaw/rawpy. PSD/XCF se convierten mediante ImageMagick, y AI mediante MuPDF o Ghostscript.
- STL y OBJ: renderizado offscreen de la geometría 3D mediante trimesh y Matplotlib.
- DWG: conversión mediante LibreDWG a DXF y renderizado mediante ezdxf con escala automática.
- OneNote `.one`: conversión local a PDF mediante Aspose.Note FOSS, sin Microsoft Office ni peticiones de red.
- HTML y Markdown: renderizado estático mediante WeasyPrint sin JavaScript ni recursos de red; en caso de error hay disponible una alternativa de texto (fallback); los archivos de más de 1 MiB se muestran directamente como texto.
- Fuentes TTF, OTF, WOFF y WOFF2: nombre, estilo tipográfico, muestras de texto y glifos.
- Texto y código fuente: se cargan como máximo 1 MiB y la sintaxis se resalta mediante GtkSourceView. Al superar el límite se muestra una advertencia en la parte inferior de la ventana. Las líneas de más de 32 KiB de caracteres se recortan (con aviso en la parte inferior de la ventana) y el resaltado se desactiva cuando una línea supera los 2000 caracteres: GtkSourceView tarda demasiado en ellas. Los archivos sin extensión y las claves públicas `.pub` se abren como texto.
- CSV y TSV: una tabla como en Excel — encabezados A, B, C…, números de fila, cifras alineadas a la derecha; como el texto, se cargan como máximo 1 MiB y una nota en la parte inferior de la ventana indica el truncamiento. Las filas se eligen con el ratón: clic, Ctrl+clic, Mayús+clic o arrastre; `Ctrl+C` copia las filas seleccionadas como texto separado por tabulaciones, que Excel o LibreOffice Calc pega en celdas.
- DOC/DOCX, XLS/XLSX/XLSM, PPT/PPTX/PPSX, ODF y sus plantillas, RTF, VSD/VSDX: LibreOffice convierte el documento a un PDF temporal. Las hojas de cálculo (XLS/XLSX/XLSM/ODS) se muestran hoja por hoja, cada una como una tabla continua con sus filas y columnas inmovilizadas, siempre que la hoja tenga como máximo 100 000 celdas con datos; una hoja mayor se muestra como sus primeras 200 páginas de impresión: una hoja imprime una página por cada ~45 filas, así que un libro grande daría lugar a un PDF de gigabytes. Un libro con varias hojas se muestra hoja por hoja: en la parte inferior de la ventana hay pestañas con los nombres de las hojas visibles, se cambia de hoja pulsando su pestaña o con `Shift+←` / `Shift+→`.
- PDF, EPUB, FB2, MOBI sin DRM, XPS y CBZ: renderizado directamente mediante MuPDF; DjVu, página a página mediante DjVuLibre y MuPDF.
- Audio: portada, título, intérprete, álbum, duración, pausa y retroceso/avance mediante GStreamer.
- ZIP, TAR (incluidas las variantes comprimidas), 7z, RAR, ISO y CAB: nombre, tamaño y fecha de los elementos sin desempaquetar el archivo comprimido. La lista se lee en segundo plano y se rellena por trozos, así que un archivo con cientos de miles de elementos no bloquea la ventana. Un archivo sin extensión, o con una extensión que no indica el formato, se reconoce por su contenido.

La conversión y el renderizado a PDF se realizan en un directorio temporal que se elimina al cambiar de archivo o al cerrar la vista previa. Para documentos y archivos comprimidos se necesitan archivos locales.

## Dependencias

- Nemo con `nemo-python`.
- Python 3, PyGObject y `python3-venv`.
- GTK 3, GtkSourceView 4, GdkPixbuf, ATK.
- GStreamer con `playbin`, `gtksink`, `GstPbutils` y los códecs de los formatos necesarios.
- MuPDF 2.2 para PDF, EPUB, FB2, MOBI, XPS y CBZ; el instalador crea un `venv` aislado y lo instala mediante pip.
- DjVuLibre para DjVu; si no existe el `ddjvu` del sistema, el instalador desempaqueta los paquetes de Ubuntu en un directorio de usuario sin `sudo`.
- LibreOffice para documentos de oficina, ODF, RTF y VSD. Mostrar una hoja como una tabla continua requiere LibreOffice 7.4 o posterior; una versión más antigua la abre como páginas de impresión, todas.
- `olefile` lee las áreas inmovilizadas de un archivo XLS directamente del archivo; el instalador lo instala mediante pip en el mismo `venv`.
- `rawpy`/LibRaw para RAW CR2, NEF, ARW y DNG.
- FontTools y Brotli para fuentes; WOFF/WOFF2 se convierten a un TTF temporal y Fontconfig registra la fuente para Pango.
- Python-Markdown y WeasyPrint para el renderizado estático de HTML/Markdown. Pillow (instalado con WeasyPrint) decodifica las imágenes que GdkPixbuf no puede abrir.
- ImageMagick para PSD/XCF y Ghostscript para las variantes PostScript de AI.
- trimesh, NumPy y Matplotlib para el renderizado offscreen de STL/OBJ.
- LibreDWG y ezdxf para DWG; si no existe el `dwg2dxf` del sistema, el instalador compila LibreDWG en un directorio de usuario, para lo que se necesitan GCC, Make y curl.
- Aspose.Note FOSS y ReportLab para la conversión local de OneNote a PDF.
- `7zip` para 7z, ISO y CAB; ZIP y TAR se leen con los medios de Python. Para RAR se necesita `7zip-rar` o `unrar`.

Para Ubuntu:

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

El paquete estándar `nemo-preview` no es necesario. El servicio D-Bus de usuario tiene prioridad sobre el servicio del sistema del mismo nombre.

## Instalación

```bash
git clone https://github.com/LoginByCall/nemo-quick-preview.git
cd nemo-quick-preview
./install.sh
nemo -q
nemo
```

`sudo` no es necesario. El instalador copia los archivos a directorios de usuario, registra el servicio D-Bus y detiene el proceso de vista previa anterior. En la primera instalación se necesitan red y metadatos de los paquetes de Ubuntu: las dependencias de Python se instalan mediante pip en un `venv` aislado; si no existe el `dwg2dxf` del sistema se compila un LibreDWG local; y si no existe el `ddjvu` del sistema, los paquetes de DjVuLibre se descargan mediante `apt download` y se desempaquetan en un directorio de usuario. Es necesario reiniciar Nemo para que se cargue la extensión de navegación.

## Estructura del proyecto

```text
Nemo-preview/
├── install.sh
├── README.md
└── src/
    ├── nemo_quick_preview.py
    ├── nemo_quick_preview_formats.py
    └── nemo_quick_preview_navigation.py
```

| Archivo | Propósito | Se instala en |
|---|---|---|
| `src/nemo_quick_preview.py` | Ventana GTK, multimedia, PDF, documentos, texto, archivos comprimidos, teclas, geometría | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_formats.py` | Detección de formatos, lectura de texto limitada, conversión, metadatos de archivos comprimidos | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_navigation.py` | Navegación a través de la vista activa de Nemo | `~/.local/share/nemo-python/extensions/` |
| Servicio D-Bus creado por el instalador | Autoarranque de la vista previa a petición de Nemo | `~/.local/share/dbus-1/services/org.nemo.Preview.service` |

## Arquitectura

- `org.nemo.Preview`, `/org/nemo/Preview`: interfaz estándar de Nemo con los métodos `ShowFile(uri, xid, closeIfAlreadyShown)` y `Close()`. El XID de la ventana de origen se usa para navegar en la ventana de Nemo correcta.
- `org.nemo.Preview.Navigation`, `/org/nemo/Preview/Navigation`: interfaz interna del proyecto para memorizar la ventana activa y transmitir la navegación.
- La vista de lista usa el `GtkTreeModel` real, por lo que se conservan el criterio de ordenación actual y el orden inverso (reverse order).
- La vista de iconos/compacta recibe la tecla de flecha directamente a través de `NemoIconContainer`; el URI seleccionado se asocia con el elemento de accesibilidad.
- MuPDF abre directamente PDF, EPUB, FB2, MOBI, XPS y CBZ. DjVuLibre extrae solo la página DjVu solicitada a un PDF de una sola página, que después renderiza MuPDF; el PDF temporal se elimina justo después de renderizar la página y no se convierte el libro completo. La primera página o la guardada se renderiza en un hilo secundario con un tamaño de hasta 2000 px. Las demás páginas solo se renderizan al abrirlas. En el modo continuo, la memoria mantiene las páginas visibles más dos vecinas por lado, renderizadas por adelantado en un hilo secundario; la caché PNG temporal solo conserva 16 páginas por lado alrededor de la actual y se elimina al cambiar de archivo o cerrar la vista previa.
- Los documentos de oficina, ODF, RTF y VSD se convierten con LibreOffice a PDF en un directorio temporal aislado y después se usa el mismo renderizador de MuPDF. La conversión se realiza en un hilo secundario; la conversión ya iniciada se detiene en cuanto el usuario selecciona otro archivo o cierra la vista previa.
- Un libro con varias hojas se muestra hoja por hoja. Los nombres de las hojas visibles se leen del propio archivo (`xl/workbook.xml` para XLSX, `content.xml` para ODS; XLS y XLSB los guarda primero LibreOffice como XLSX). Una hoja se convierte por separado cuando se pasa a ella: LibreOffice recibe una copia del libro que solo contiene esa hoja, cortada tras su última fila con valor, y la exporta como una sola página. La página se abre una vez: la parte visible y su margen se renderizan desde su display list en teselas con reserva, de modo que el desplazamiento casi solo mueve teselas ya hechas y en memoria queda poco más que la ventana. Las filas y columnas inmovilizadas se leen de la hoja (`<pane>`), de los ajustes de vista de un libro ODF o de los registros de un archivo XLS; LibreOffice mide su tamaño exacto guardando el libro como ODF. Una hoja con más de 100 000 celdas de datos se abre como páginas de impresión, 200 como máximo; con LibreOffice anterior a 7.4, cualquier hoja se abre como páginas de impresión, todas: la versión antigua no entiende el límite de páginas. La hoja, la escala y la posición de desplazamiento se guardan en el sidecar.
- GtkSourceView elige el lenguaje por el nombre y el tipo MIME del archivo. El backend de texto lee como máximo 1 MiB más un byte para determinar el truncamiento. Las líneas de más de 32 KiB de caracteres se recortan y el resaltado se desactiva cuando una línea supera los 2000 caracteres.
- CSV y TSV se analizan con el módulo `csv`: el separador (coma, punto y coma, tabulación o `|`) se elige a partir de la primera línea, la codificación es UTF-8 o, si falla, cp1251 (la que escribe Excel). Igual que un archivo comprimido, la tabla se rellena por trozos antes de mostrarse y las columnas se dimensionan según su celda más larga. `Ctrl+C` pone las filas seleccionadas en el portapapeles como texto separado por tabulaciones; una celda con tabulación, comillas o salto de línea se entrecomilla como en CSV.
- El audio usa `GstPbutils.Discoverer` para las etiquetas y la portada, y `playbin` para la reproducción y el retroceso/avance. El audio y el vídeo comparten el play/pause con Space, el retroceso/avance acelerado con Shift+flechas y el sidecar SHA-256 con la posición en segundos.
- El RAW se decodifica en un hilo secundario mediante rawpy: primero se extrae el JPEG/bitmap incrustado y, si no existe, se realiza la decodificación completa. El resultado se muestra con el renderizador de imágenes común.
- TTF/OTF se registran en Fontconfig directamente; WOFF/WOFF2 primero se convierten con FontTools a un TTF temporal. Las muestras de texto se generan mediante Pango.
- El HTML se renderiza con WeasyPrint en un hilo secundario. JavaScript no se ejecuta y los recursos HTTP/HTTPS/FTP se bloquean; en caso de error, y también con archivos de más de 1 MiB, se abre la vista previa de texto anterior. El AI compatible con PDF se abre con MuPDF y el AI PostScript se convierte con Ghostscript. PSD/XCF y STL/OBJ se renderizan a PNG temporales mediante ImageMagick y Matplotlib Agg respectivamente.
- OneNote se convierte con Aspose.Note FOSS a un PDF temporal y usa el renderizador por páginas común con conservación de la posición. El DWG se convierte en un hilo secundario con LibreDWG a DXF y se renderiza con ezdxf mediante Matplotlib Agg con escala automática del modelspace.
- ZIP/TAR se leen mediante `zipfile`/`tarfile`, 7z/ISO/CAB mediante `7z l -slt` y RAR mediante 7z con fallback a `unrar lt`; el contenido de los elementos no se extrae. La lista se lee en un hilo secundario y rellena la tabla por trozos.
- El servicio se inicia con `GDK_BACKEND=x11` (XWayland bajo Wayland): es la única forma de que la ventana recuerde su lugar en la pantalla — Wayland no permite a una aplicación conocer ni fijar la posición de su ventana, allí solo se memorizaría el tamaño. Requiere un XWayland que funcione; sin servidor X el servicio funciona bajo Wayland.

## Limitaciones

- La vista previa de texto está limitada a 1 MiB; Markdown y HTML de más de 1 MiB, así como el código fuente, se muestran como texto con resaltado, no como una página HTML renderizada. La tabla CSV y TSV muestra los mismos primeros 1 MiB.
- Las imágenes se decodifican en un marco de como máximo cuatro tamaños de pantalla, por lo que los detalles finos de imágenes muy grandes quedan suavizados con el zoom máximo.
- EPUB y FB2 se muestran con la paginación de MuPDF; puede diferir de la de un lector especializado.
- OneNote se muestra mediante la exportación a PDF de Aspose.Note FOSS; la disposición de los elementos puede diferir de la de Microsoft OneNote.
- El DWG se muestra como la proyección del modelspace en el plano XY. Los objetos ACIS y el renderizado 3D completo no están soportados por el motor ezdxf.
- Los archivos comprimidos solo se muestran como lista de elementos: la apertura y la extracción de elementos desde la ventana de vista previa no se realizan.
- En la vista de iconos, los archivos con nombres visibles idénticos se omiten al asociar URIs para no abrir el archivo equivocado.
- La colocación manual de iconos usa la navegación espacial estándar de Nemo, no el orden alfabético.
- Una hoja de cálculo con más de 100 000 celdas de datos se muestra como páginas de impresión (200 como máximo), no como una tabla continua.
- Las áreas inmovilizadas de un libro XLSB no se encuentran: LibreOffice las pierde al guardar el libro como XLSX, así que una hoja así se abre sin sus filas y columnas inmovilizadas.
- Las hojas de cálculo las dibuja LibreOffice: las fuentes que faltan en el sistema y el formato poco habitual pueden verse distintos que en Excel.

## Desinstalación

```bash
rm -rf ~/.local/lib/nemo-quick-preview
rm -f ~/.local/share/nemo-python/extensions/nemo_quick_preview_navigation.py
rm -f ~/.local/share/dbus-1/services/org.nemo.Preview.service
nemo -q
nemo
```

La geometría guardada se elimina aparte si es necesario:

```bash
rm -rf ~/.config/nemo-quick-preview
```

## Licencia

El proyecto se distribuye bajo la licencia MIT. El texto completo se encuentra en el archivo [LICENSE](LICENSE).
