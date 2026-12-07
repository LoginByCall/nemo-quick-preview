# Nemo Quick Preview

**语言：** [Русский](README.md) | [English](README.en.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | 简体中文 | [Deutsch](README.de.md)

用于 Nemo 的自定义预览工具，可预览图片、视频、文档、电子书、音频和归档文件。它通过 Nemo 原生的 D-Bus 契约和 `nemo-python` 扩展工作；不会修改系统自带的 Nemo。Nemo 是 Linux 桌面 Cinnamon 的文件管理器，因此本项目只能在 Linux 上运行，没有 macOS 版本。

## 操作

| 操作 | 按键 |
|---|---|
| 打开所选文件的预览 / 关闭当前预览 | `Space` |
| 音频/视频：播放 / 暂停 | `Space` |
| 音频/视频：按住时加速快退 / 快进 | `Shift+←` / `Shift+→` |
| 用系统默认应用打开当前文件并关闭预览 | `Enter` |
| 关闭预览 | `Esc` |
| 将当前文件移到回收站并关闭预览 | `Delete` |
| 图标视图：按空间位置在图标间导航 | `←` `→` `↑` `↓` |
| 列表视图：上一行 / 下一行 | `↑` / `↓` |
| 列表视图：折叠 / 展开文件夹 | `←` / `→` |
| PDF 及可转换文档：上一页 / 下一页 | `PageUp` / `PageDown` 或 `Shift+↑` / `Shift+↓` |
| 含多个工作表的电子表格：上一个 / 下一个工作表（等同于点击窗口底部的标签） | `Shift+←` / `Shift+→` |
| 电子表格：将工作表向下 / 向上滚动一屏 | `PageDown` / `PageUp` |
| 电子表格：复制拖动选中的单元格 | `Ctrl+C` |
| CSV/TSV 表格：复制选中行到剪贴板 | `Ctrl+C` |
| 图像：缩小 / 放大；文本：减小 / 增大字号；电子表格：工作表缩放 | `Ctrl+-` / `Ctrl+=` |
| 文档：连续纵向滚动 / 分页模式 | `Ctrl+Shift+S` |
| 删除当前文件已保存的设置并恢复默认值 | `Ctrl+Shift+D` |
| 音频：暂停 / 继续、快进/快退 | 窗口中的按钮和滑块 |
| 开启或关闭窗口位置和大小的记忆功能 | `Ctrl+Shift+L` |

窗口大小通过普通拖动边框来调整。图像随窗口一起缩放并保持比例；视频由 `gtksink` 缩放。放大后的图像可以用鼠标滚轮或触控板双指滚动，也可以按住鼠标左键拖动来平移。`Ctrl+Shift+S` 将文档的各页合并为一条连续的纵向长条，滚动方式相同；返回分页模式时会保留当前页。PDF、EPUB、FB2 和 DjVu 通过 MuPDF 逐页渲染，并缓存已打开的页面；页面会缩放以适应窗口大小。在 EPUB、FB2 和 MOBI 中，`Ctrl+-` / `Ctrl+=` 改变的是字号，并会重新对文本分页；在其他文档中改变的则是图像缩放比例。当前页码显示在标题栏中。

电子表格的每个工作表显示为一张连续的表格。工作表可用鼠标滚轮或双指朝各个方向滚动，其中冻结的行和列（表头、编号）固定在上方和左侧。`Ctrl+-` / `Ctrl+=` 改变工作表的缩放，即窗口内能容纳多少列和行。拖动鼠标可选中单元格，`Ctrl+C` 将其复制为制表符分隔的文本，粘贴到 Excel 或 LibreOffice Calc 时会按单元格展开。工作表、在其上的位置和缩放系数会像 PDF 页码一样被记住。

开启记忆功能后，当前窗口几何信息会保存到 `~/.config/nemo-quick-preview/geometry.json`。之后对该窗口的移动和尺寸调整都会自动保存。如果窗口通过系统的 Window Resize 贴靠到边缘或角落，则会保存实际贴靠的区域，用于后续打开。几何信息会应用到后续文件以及服务的新一次启动。再次按 `Ctrl+Shift+L` 会关闭该模式并删除该文件。切换状态显示在窗口标题中。

对于 PDF、EPUB、FB2、MOBI、XPS、CBZ、DjVu 和可转换文档，当前页和缩放比例会自动保存。会在源文件旁创建 `sha256-<内容哈希>.spt`，其中包含 SHA-256 哈希、页码 `page` 和缩放系数 `zoom`，因此位置不依赖于文档的文件名，重命名后也能恢复。对于图像、RAW、3D 模型、DWG、文本文件、归档和字体，则会在同样的 sidecar 文件中保存缩放系数 `zoom`。对于办公文档，计算哈希的是源文件，而不是临时 PDF。如果目录是只读的，预览仍可正常工作，保存错误会显示在标题中。对于含多个工作表的工作簿，同一个文件还保存工作表编号 `sheet`、滚动位置 `offset` 和缩放系数。

对于音频和视频，当前播放位置以同样的 `sha256-<内容哈希>.spt` 格式保存在文件旁，但使用的是以秒为单位的 `position` 字段。该位置会周期性写入，并在暂停、快进/快退和关闭预览时写入。播放完全结束后，保存的位置会重置到开头。

`Delete` 通过 `Gio.File.trash()` 将文件移到系统回收站，无需额外确认。恢复使用操作系统的标准工具完成。如果当前文件系统不支持回收站，则会显示错误。

## 支持的格式

- 图像和视频（图像最多按四个屏幕的大小解码，GdkPixbuf 打不开的数亿像素文件由 Pillow 解码）；RAW CR2/NEF/ARW/DNG 通过 LibRaw/rawpy 解码。PSD/XCF 通过 ImageMagick 转换，AI 通过 MuPDF 或 Ghostscript 转换。
- STL 和 OBJ：通过 trimesh 和 Matplotlib 离屏渲染 3D 几何体。
- DWG：通过 LibreDWG 转换为 DXF，再通过 ezdxf 以自动比例渲染。
- OneNote `.one`：通过 Aspose.Note FOSS 在本地转换为 PDF，无需 Microsoft Office，也不发起网络请求。
- HTML 和 Markdown：通过 WeasyPrint 进行静态渲染，不执行 JavaScript，也不加载网络资源；出错时可回退为文本显示；超过 1 MiB 的文件直接以文本显示。
- TTF、OTF、WOFF 和 WOFF2 字体：名称、字体样式、文本样例和字符。
- 文本和源代码：最多加载 1 MiB，语法高亮由 GtkSourceView 实现。超出限制时，窗口底部会显示警告。超过 32 KiB 字符的行会被截断（窗口底部有提示），行超过 2000 字符时关闭语法高亮：GtkSourceView 处理这类行过于缓慢。无扩展名的文件和 `.pub` 公钥以文本方式打开。
- CSV 和 TSV：类似 Excel 的表格——列标题 A、B、C…、行号、数字右对齐；与文本一样最多加载 1 MiB，窗口底部的提示会说明截断。行用鼠标选取：单击、Ctrl+单击、Shift+单击或拖动；`Ctrl+C` 将选中的行复制为制表符分隔的文本，粘贴到 Excel 或 LibreOffice Calc 时会分到各个单元格。
- DOC/DOCX、XLS/XLSX/XLSM、PPT/PPTX/PPSX、ODF 及其模板、RTF、VSD/VSDX：由 LibreOffice 将文档转换为临时 PDF。电子表格（XLS/XLSX/XLSM/ODS）按工作表逐个显示，每个工作表是一张带冻结行列的连续表格，前提是该工作表的数据单元格不超过 100 000 个；更大的工作表显示前 200 个打印页：工作表每约 45 行打印为一页，否则大型工作簿会渲染出数 GB 的 PDF。含多个工作表的工作簿按工作表逐个显示：窗口底部是可见工作表名称的标签，点击标签或按 `Shift+←` / `Shift+→` 切换工作表。
- PDF、EPUB、FB2、无 DRM 的 MOBI、XPS 和 CBZ：直接通过 MuPDF 渲染；DjVu 通过 DjVuLibre 和 MuPDF 逐页渲染。
- 音频：通过 GStreamer 显示封面、标题、艺术家、专辑、时长，并提供暂停和快进/快退。
- ZIP、TAR（含压缩变体）、7z、RAR、ISO 和 CAB：显示条目的名称、大小和日期，无需解压归档。列表在后台读取并分批填充，因此含数十万个条目的归档不会卡住窗口。无扩展名或扩展名无法说明格式的归档按内容识别。

转换和 PDF 渲染在临时目录中进行，该目录在切换文件或关闭预览时删除。文档和归档需要是本地文件。

## 依赖项

- 带有 `nemo-python` 的 Nemo。
- Python 3、PyGObject 和 `python3-venv`。
- GTK 3、GtkSourceView 4、GdkPixbuf、ATK。
- GStreamer，需带有 `playbin`、`gtksink`、`GstPbutils` 以及所需格式对应的编解码器。
- MuPDF 2.2，用于 PDF、EPUB、FB2、MOBI、XPS 和 CBZ；安装脚本会创建隔离的 `venv` 并通过 pip 安装它。
- DjVuLibre，用于 DjVu；如果系统没有 `ddjvu`，安装脚本会将 Ubuntu 软件包解压到用户目录，无需 `sudo`。
- LibreOffice，用于办公文档、ODF、RTF 和 VSD。将工作表显示为一张连续表格需要 LibreOffice 7.4 或更新版本；更旧的版本会将其作为打印页整体打开。
- `olefile` 直接从 XLS 文件读取其冻结区域；安装脚本会通过 pip 将其安装到同一个 `venv`。
- `rawpy`/LibRaw，用于 RAW CR2、NEF、ARW 和 DNG。
- FontTools 和 Brotli，用于字体；WOFF/WOFF2 会被转换为临时 TTF，并由 Fontconfig 为 Pango 注册该字体。
- Python-Markdown 和 WeasyPrint，用于静态 HTML/Markdown 渲染。Pillow（随 WeasyPrint 一起安装）负责解码 GdkPixbuf 打不开的图像。
- ImageMagick，用于 PSD/XCF；Ghostscript，用于 PostScript 版的 AI。
- trimesh、NumPy 和 Matplotlib，用于 STL/OBJ 的离屏渲染。
- LibreDWG 和 ezdxf，用于 DWG；如果系统没有 `dwg2dxf`，安装脚本会在用户目录中编译 LibreDWG，这需要 GCC、Make 和 curl。
- Aspose.Note FOSS 和 ReportLab，用于在本地将 OneNote 转换为 PDF。
- `7zip`，用于 7z、ISO 和 CAB；ZIP 和 TAR 由 Python 自带的工具读取。RAR 需要 `7zip-rar` 或 `unrar`。

对于 Ubuntu：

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

不需要系统自带的 `nemo-preview` 软件包。自定义 D-Bus 服务优先于同名的系统服务。

## 安装

```bash
git clone https://github.com/LoginByCall/nemo-quick-preview.git
cd nemo-quick-preview
./install.sh
nemo -q
nemo
```

不需要 `sudo`。安装脚本会将文件复制到用户目录，注册 D-Bus 服务，并停止旧的预览进程。首次安装需要网络和 Ubuntu 软件包元数据：Python 依赖通过 pip 安装到隔离的 `venv` 中，如果系统没有 `dwg2dxf` 则在本地编译 LibreDWG，如果系统没有 `ddjvu` 则通过 `apt download` 下载 DjVuLibre 软件包并解压到用户目录。必须重新启动 Nemo 才能加载导航扩展。

## 项目结构

```text
Nemo-preview/
├── install.sh
├── README.md
└── src/
    ├── nemo_quick_preview.py
    ├── nemo_quick_preview_formats.py
    └── nemo_quick_preview_navigation.py
```

| 文件 | 用途 | 安装到 |
|---|---|---|
| `src/nemo_quick_preview.py` | GTK 窗口、多媒体、PDF、文档、文本、归档、按键、几何信息 | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_formats.py` | 格式检测、受限的文本读取、转换、归档元数据 | `~/.local/lib/nemo-quick-preview/` |
| `src/nemo_quick_preview_navigation.py` | 通过 Nemo 的活动视图进行导航 | `~/.local/share/nemo-python/extensions/` |
| 由安装脚本创建的 D-Bus 服务 | 响应 Nemo 请求自动启动预览 | `~/.local/share/dbus-1/services/org.nemo.Preview.service` |

## 架构

- `org.nemo.Preview`、`/org/nemo/Preview`：Nemo 的原生接口，包含方法 `ShowFile(uri, xid, closeIfAlreadyShown)` 和 `Close()`。源窗口的 XID 用于在对应的 Nemo 窗口中导航。
- `org.nemo.Preview.Navigation`、`/org/nemo/Preview/Navigation`：项目内部接口，用于记住活动窗口并传递导航操作。
- 列表视图使用实际的 `GtkTreeModel`，因此会保留当前的排序依据和倒序设置。
- 图标/紧凑视图直接通过 `NemoIconContainer` 接收方向键操作；所选 URI 会与辅助功能（accessibility）元素进行匹配。
- MuPDF 直接打开 PDF、EPUB、FB2、MOBI、XPS 和 CBZ。DjVuLibre 只将所请求的 DjVu 页面提取为单页 PDF，再由 MuPDF 渲染；临时 PDF 在该页渲染完成后立即删除，不会转换整本书。首页或已保存的页面在后台线程中以最大 2000 px 的尺寸渲染。其余页面仅在打开时渲染。连续模式下，内存中保留可见页面及两侧各两页相邻页面，并在后台线程中提前渲染；临时 PNG 缓存只保留当前页两侧各 16 页，并在切换文件或关闭预览时删除。
- 办公文档、ODF、RTF 和 VSD 由 LibreOffice 在隔离的临时目录中转换为 PDF，随后使用同一个 MuPDF 渲染器。转换在后台线程中执行；用户一旦选择其他文件或关闭预览，正在进行的转换就会停止。
- 含多个工作表的工作簿按工作表逐个显示。可见工作表的名称直接从文件读取（XLSX 读 `xl/workbook.xml`，ODS 读 `content.xml`；XLS 和 XLSB 先由 LibreOffice 另存为 XLSX）。切换到某个工作表时才单独转换它：LibreOffice 拿到只含该工作表的工作簿副本（在最后一个有值的行之后截断），并将其导出为单页。该页只打开一次：可见部分及其边距从其 display list 按带余量的图块渲染，因此滚动通常只是移动现成的图块，内存中只保留比窗口略多的内容。冻结的行和列从工作表读取（`<pane>`），或从 ODF 工作簿的视图设置、XLS 文件的记录读取；LibreOffice 通过将工作簿另存为 ODF 来测量其精确尺寸。数据单元格超过 100 000 个的工作表作为打印页打开，最多 200 页；LibreOffice 早于 7.4 时，任何工作表都整体作为打印页打开：旧版本不理解页数限制。工作表、缩放系数和滚动位置保存在 sidecar 中。
- GtkSourceView 根据文件名和 MIME 类型选择语言。文本后端最多读取 1 MiB 外加一个字节，用于判断内容是否被截断。超过 32 KiB 字符的行会被截断，行超过 2000 字符时关闭语法高亮。
- CSV 和 TSV 由 `csv` 模块解析：分隔符（逗号、分号、制表符或 `|`）按第一行选择，编码为 UTF-8，失败时回退到 cp1251（Excel 的保存编码）。与归档一样，表格在显示前分批填充，列宽按最长的单元格设置。 `Ctrl+C` 将选中的行以制表符分隔的文本放入剪贴板；含制表符、引号或换行的单元格按 CSV 规则加引号。
- 音频使用 `GstPbutils.Discoverer` 获取标签和封面，使用 `playbin` 进行播放和快进/快退。音频和视频共用 Space 播放/暂停、Shift+方向键的加速快进/快退，以及保存秒数位置的 SHA-256 sidecar。
- RAW 通过 rawpy 在后台线程中解码：先提取内嵌的 JPEG/位图，若不存在则进行完整解码。结果由通用的图像渲染器显示。
- TTF/OTF 直接在 Fontconfig 中注册；WOFF/WOFF2 先由 FontTools 转换为临时 TTF。文本样例通过 Pango 绘制。
- HTML 由 WeasyPrint 在后台线程中渲染。不执行 JavaScript，HTTP/HTTPS/FTP 资源被阻止；出错时以及文件超过 1 MiB 时，打开原有的文本预览。PDF 兼容的 AI 由 MuPDF 打开，PostScript AI 由 Ghostscript 转换。PSD/XCF 和 STL/OBJ 分别通过 ImageMagick 和 Matplotlib Agg 渲染为临时 PNG。
- OneNote 由 Aspose.Note FOSS 转换为临时 PDF，并使用支持位置保存的通用分页渲染器。DWG 在后台线程中由 LibreDWG 转换为 DXF，再由 ezdxf 通过 Matplotlib Agg 渲染，模型空间（modelspace）采用自动比例。
- ZIP/TAR 通过 `zipfile`/`tarfile` 读取，7z/ISO/CAB 通过 `7z l -slt` 读取，RAR 通过 7z 读取并回退到 `unrar lt`；不会提取条目内容。列表在后台线程中读取并分批填充表格。
- 服务以 `GDK_BACKEND=x11` 启动（Wayland 会话下即 XWayland）：只有这样才能记住窗口在屏幕上的位置——Wayland 不允许应用读取或设置窗口位置，那里只会记住尺寸。需要可用的 XWayland；没有 X 服务器时服务使用 Wayland。

## 限制

- 文本预览限制为 1 MiB；超过 1 MiB 的 Markdown 和 HTML 以及源代码以带语法高亮的文本形式显示，而不是渲染后的 HTML 页面。CSV 和 TSV 表格同样只显示前 1 MiB。
- 图像最多按四个屏幕的大小解码，因此超大图像在最大缩放时细节会有所平滑。
- EPUB 和 FB2 以 MuPDF 的分页布局显示；该布局可能与专用阅读器的布局不同。
- OneNote 通过 Aspose.Note FOSS 的 PDF 导出显示；元素的位置可能与 Microsoft OneNote 中不同。
- DWG 显示为模型空间（modelspace）在 XY 平面上的投影。ezdxf 引擎不支持 ACIS 对象和完整的 3D 渲染。
- 归档仅显示为条目列表：无法从预览窗口打开或提取条目。
- 在图标视图中，显示名称相同的文件会在 URI 匹配时被跳过，以免打开错误的文件。
- 手动排列的图标使用 Nemo 原生的空间导航，而不是按字母顺序。
- 数据单元格超过 100 000 个的工作表显示为打印页（最多 200 页），而不是连续表格。
- 找不到 XLSB 工作簿的冻结区域：LibreOffice 将工作簿另存为 XLSX 时会丢失它们，因此这类工作表打开时没有冻结的行和列。
- 电子表格由 LibreOffice 绘制：系统中缺少的字体和不常见的格式可能与 Excel 中的显示不同。

## 卸载

```bash
rm -rf ~/.local/lib/nemo-quick-preview
rm -f ~/.local/share/nemo-python/extensions/nemo_quick_preview_navigation.py
rm -f ~/.local/share/dbus-1/services/org.nemo.Preview.service
nemo -q
nemo
```

如有需要，可单独删除已保存的几何信息：

```bash
rm -rf ~/.config/nemo-quick-preview
```

## 许可证

本项目基于 MIT 许可证发布。完整文本见 [LICENSE](LICENSE) 文件。
