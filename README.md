<p align="center">
  <img src="bookish.png" alt="Bookish - Academic Automation Engine" width="100%">
</p>

# Bookish — Academic Automation Engine

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20WSL-orange.svg)]()

> **Bookish** is an autonomous CLI/TUI pipeline for university assignment management on Moodle. It automates authentication, performs smart differential scraping, filters out submitted/graded/overdue tasks, extracts content from multi-format attachments (PDF, OCR images, DOCX, XLSX, YouTube transcripts), generates high-grade academic drafts via OpenCode Go or Google Gemini, or delegates work to external agents (`opencode` + `tmux`), compiles publications into standardized academic PDFs with cover pages, and submits assignments directly to Moodle.

---

## Key Features

- **Stylized Startup Dashboard**: 3D ASCII splash screen with the *"continuous improvement, every day."* subtitle, real-time stage progress bar, and automatic fallback to execution logs on error.
- **Incremental Differential Scraping & Smart Caching**: Scans the current Moodle calendar month plus the next one, reuses cached assignment data unless the title changed, and keeps a `.bak` copy of the cache. Force a full re-scrape anytime with `--refresh` / `--sync`.
- **Smart Assignment Filtering**: Automatically detects and excludes:
  - Tasks already submitted (*"Enviado para calificar"*) or graded (*"Calificado"*).
  - Overdue/expired assignments based on parsed deadline timestamps.
- **Universal Multi-Format Text Extraction**:
  - **Word (`.docx`)**: Pure Python standard library extraction (`zipfile` + `xml.etree`), zero external dependencies.
  - **Excel (`.xlsx`)**: Standard library extraction parsing shared strings and multi-sheet grids into readable Markdown tables.
  - **PDF (`.pdf`)**: Native PyMuPDF text extraction with automatic fallback to **Tesseract OCR** for scanned documents.
  - **Images (`.png`, `.jpg`, `.jpeg`, `.webp`)**: OCR text extraction via Tesseract.
  - **YouTube Videos**: Auto-extracts transcripts (Spanish/English) from links embedded in assignment instructions.
- **Monthly Calendar TUI (first screen)**:
  - Opens directly on a month grid with dots on every day that has a pending assignment. If the current month is empty, it jumps to the nearest month with deadlines.
  - Navigate months with `←`/`→` (or `h`/`l`) and days with `↑`/`↓` (or `k`/`j`).
  - The bottom panel lists the selected day's assignments, with urgency colors and a friendly empty state.
- **Assignment Detail View**:
  - `Enter` opens the first assignment of the selected day with all actions available.
  - On the detail screen `h`/`l` cycle through every assignment of the visible month and `v` returns to the calendar.
  - When a PDF already exists, `M` reopens its `.md`, lets you edit it and regenerates the PDF without calling the AI.
  - AI draft generation shows an animated modal with the Bookish logo and a loading bar.
  - Scroll long instructions with `↑`/`↓` / `PgUp`/`PgDn`.
  - `Ctrl+O`: Inspect all extracted attachment texts in a full-screen, read-only Neovim/Vim buffer without leaving the TUI.
  - `j`/`k` scroll the instructions, `h`/`l` move between assignments, and `v`/`Esc` returns to the calendar.
- **Customizable AI Academic Persona**:
  - Pre-fills a Neovim buffer with system instructions and prompt rules before AI generation.
  - Enforces university-level software engineering student persona: natural cadence, no generic AI clichés (*"en resumen"*, *"cabe destacar"*), continuous narrative flow without unnecessary bullet points, and deep technical exposition.
- **Gemini or OpenCode Go**:
  - Set `BOOKISH_AI_PROVIDER=opencode` to use an OpenCode Go/Zen key through its OpenAI-compatible API.
  - Text drafts use `deepseek-v4.1-flash`; assignments with diagrams use the multimodal `mimo-v2.6-flash` model by default.
  - Gemini remains available with `BOOKISH_MULTIMODAL_PROVIDER=gemini` and `GEMINI_API_KEY`.
  - Supported inline image formats are `png`, `jpeg`, `webp`, `gif` and `bmp`; vector `.emf`/`.wmf` files are skipped with a log warning instead of failing the whole draft.
- **Agent Handoff Mode (`[H]`)**:
  - Designed for complex programming tasks.
  - Opens the task handoff specification in Neovim.
  - Automatically copies the entire handoff prompt to your system clipboard (`clip.exe`, `xclip`, `xsel`, `wl-copy`).
  - Detects the project directory from `- **Ruta del Proyecto:** <path>` and opens a new **`tmux` split pane** running **OpenCode** in that directory.
- **Direct Moodle Assignment Submission (`[U]`)**:
  - Automates Moodle's filemanager modal upload via Playwright headless Chromium.
  - Upload directly from the assignment detail view (`[U]`).
  - Dedicated **Upload Dashboard** accessible from the calendar/detail with single (`[1-9]`, `[Enter]`) and batch upload (`[T]`) modes.
- **Session-Scoped Academic PDF Compilation**:
  - Compiles only Markdown drafts generated in the current session.
  - Standardized UCE institutional cover page with logo, faculty, student name, enrolment number, and due date.
  - Times New Roman typography, 1.0-inch margins, Letter format, and Base64 image inlining.
  - Automatically opens generated PDFs using the system viewer (`wslview`, `xdg-open`, or `open`).
- **Completion Loop (`[V]` / `[U]` / `[Q]`)**:
  - Return to the calendar (`[V] Volver`) without re-scraping.
- **Robust Cache and Session Handling**:
  - `assignments.json` is validated on load and written atomically with a `.bak` fallback.
  - A corrupt cache shows a clear error and triggers a rebuild from Moodle when possible.
  - Rotating logs are written to `data/logs/bookish.log` for post-mortem debugging.

---

## Installation

```bash
git clone https://github.com/Frankelly-23/bookish.git
cd bookish
./install.sh
```

### What `install.sh` Does:
1. Validates system dependencies (Python 3.10+, Playwright Chromium, Tesseract OCR, clipboard utilities, document viewer).
2. Sets up a dedicated Python virtual environment in `.venv/`.
3. Installs the project in editable mode (`pip install -e .`).
4. Runs an interactive configuration wizard to configure `.env`.
5. Installs the Playwright Chromium browser binary.
6. Symlinks `bookish` to `~/.local/bin/bookish` for global terminal access.

### System Dependencies (Debian / Ubuntu / WSL)

```bash
# Optional: Tesseract OCR for scanned PDF/image text extraction
sudo apt update && sudo apt install -y tesseract-ocr tesseract-ocr-spa

# Optional: Document viewer for WSL (auto-open PDFs on Windows)
# wslview is typically included with wslu: sudo apt install wslu
```

---

## Configuration

Bookish automatically reads configuration from `.env` in the repository root or `~/.config/bookish/env`.

| Variable | Description | Default |
|---|---|---|
| `BOOKISH_USERNAME` | Moodle username / ID for automatic authentication | *(None)* |
| `BOOKISH_PASS` | Moodle password for automatic authentication | *(None)* |
| `GEMINI_API_KEY` | Google Gemini API key (fallback / optional multimodal provider) | *(None)* |
| `BOOKISH_AI_PROVIDER` | Draft provider: `gemini` or `opencode` | `gemini` |
| `OPENCODE_API_KEY` | OpenCode Go / Zen API key | *(None)* |
| `BOOKISH_OPENCODE_MODEL` | OpenCode model for text drafts | `deepseek-v4.1-flash` |
| `BOOKISH_OPENCODE_MULTIMODAL_MODEL` | OpenCode model for assignments with images | `mimo-v2.6-flash` |
| `BOOKISH_OPENCODE_BASE_URL` | OpenCode OpenAI-compatible base URL | `https://opencode.ai/zen/go/v1` |
| `BOOKISH_MULTIMODAL_PROVIDER` | Provider for image-bearing assignments (`opencode` or `gemini`) | `opencode` |
| `BOOKISH_AI_TIMEOUT` | AI request timeout in seconds | `180` |
| `BOOKISH_STUDENT_NAME` | Student full name for cover page | `Estudiante Universitario` |
| `BOOKISH_STUDENT_ENROLMENT` | Student enrolment ID / matrícula | `2024-0000` |
| `BOOKISH_OUTPUT_DIR` | Output folder for PDFs and PNGs | `/mnt/c/Users/<user>/Downloads/bookish` or `~/Downloads/bookish` |
| `BOOKISH_MOODLE_URL` | Base Moodle institution URL | `https://moodle.uce.edu.do` |
| `BOOKISH_GEMINI_MODEL` | Gemini model used for draft generation | `gemini-2.5-flash` |
| `BOOKISH_CALENDAR_MONTHS` | Months ahead of the current one to scan for deadlines | `1` |
| `BOOKISH_SUBMISSION_RECHECK` | Seconds before re-checking a cached task's submission status | `21600` |
| `BOOKISH_SCRAPE_TIMEOUT` | Playwright scraping timeout (ms) | `30000` |
| `BOOKISH_NAVIGATION_TIMEOUT` | Playwright navigation timeout (ms) | `15000` |

---

## Usage

```bash
# Launch interactive pipeline
bookish

# Force a full differential re-sync from Moodle (bypassing cache)
bookish --refresh
# or
bookish --sync

# Show installed version
bookish --version

# Show CLI options
bookish --help
```

---

## TUI Keyboard Shortcuts

### Calendar View (initial screen)
| Key | Action | Description |
|:---:|---|---|
| <kbd>←</kbd> / <kbd>h</kbd> | **Mes anterior** | Moves the calendar one month back |
| <kbd>→</kbd> / <kbd>l</kbd> | **Mes siguiente** | Moves the calendar one month forward |
| <kbd>↑</kbd> / <kbd>k</kbd> | **Día anterior** | Moves the selected day backward |
| <kbd>↓</kbd> / <kbd>j</kbd> | **Día siguiente** | Moves the selected day forward |
| <kbd>n</kbd> / <kbd>]</kbd> | **Siguiente tarea** | Cycles through assignments of the selected day |
| <kbd>p</kbd> / <kbd>[</kbd> | **Tarea anterior** | Cycles backward through assignments of the selected day |
| <kbd>Enter</kbd> / <kbd>Espacio</kbd> | **Abrir detalle** | Opens the selected assignment detail |
| <kbd>U</kbd> | **Subir tareas** | Opens the upload dashboard |
| <kbd>G</kbd> | **Hoy** | Jumps to the current month and day |
| <kbd>R</kbd> | **Recargar** | Reloads cached assignments |
| <kbd>Q</kbd> / <kbd>Esc</kbd> | **Salir** | Closes Bookish |

### Assignment Detail View
| Key | Action | Description |
|:---:|---|---|
| <kbd>Y</kbd> / <kbd>Enter</kbd> | **Borrador IA (PDF)** | Opens the prompt in Neovim, shows an animated “Generando borrador” popup while the selected AI provider works, then opens the draft for editing and compiles it to PDF |
| <kbd>M</kbd> | **Editar .md existente** | Opens the existing Markdown draft in Neovim and regenerates the PDF with the converter, without calling the AI |
| <kbd>P</kbd> | **Presentación PNG** | Renders institutional cover sheet as a standalone PNG |
| <kbd>H</kbd> / <kbd>A</kbd> / <kbd>O</kbd> | **Agent Handoff** | Prepares context file in Neovim, copies to clipboard, splits tmux pane with OpenCode |
| <kbd>U</kbd> | **Subir a Moodle** | Uploads the assignment's PDF directly to Moodle |
| <kbd>N</kbd> | **Omitir** | Skips the current assignment and advances |
| <kbd>j</kbd> / <kbd>↓</kbd> | **Scroll abajo** | Scrolls the assignment instructions down |
| <kbd>k</kbd> / <kbd>↑</kbd> | **Scroll arriba** | Scrolls the assignment instructions up |
| <kbd>l</kbd> / <kbd>→</kbd> | **Siguiente tarea** | Moves to the next assignment in the month (wraps from last to first) |
| <kbd>h</kbd> / <kbd>←</kbd> | **Tarea anterior** | Moves to the previous assignment in the month (wraps from first to last) |
| <kbd>v</kbd> / <kbd>Esc</kbd> | **Calendario** | Returns to the calendar preserving month and day |
| <kbd>Q</kbd> | **Salir** | Opens the completion screen |
| <kbd>Ctrl+O</kbd> | **Ver Adjuntos** | Opens all extracted attachment texts in read-only Neovim buffer |
| <kbd>PgUp</kbd> / <kbd>PgDn</kbd> | **Salto de Página** | Fast scrolls instructions |

### Completion Screen
Shows the large Bookish splash logo, the number of pending tasks and the filename of every generated PDF ready to upload.

| Key | Action | Description |
|:---:|---|---|
| <kbd>U</kbd> | **Subir Tareas** | Opens interactive upload dashboard |
| <kbd>V</kbd> | **Volver** | Returns to the calendar |
| <kbd>Q</kbd> | **Salir** | Closes Bookish |

### Upload Dashboard
| Key | Action | Description |
|:---:|---|---|
| <kbd>1</kbd> - <kbd>9</kbd> | **Selección Rápida** | Selects and uploads task by number |
| <kbd>Enter</kbd> / <kbd>Espacio</kbd> | **Subir Seleccionada** | Uploads the currently highlighted task |
| <kbd>T</kbd> | **Subir TODAS** | Batch uploads all assignments that have generated PDFs |
| <kbd>C</kbd> / <kbd>Esc</kbd> / <kbd>Q</kbd> | **Cancelar** | Returns to the previous screen |

---

## Agent Handoff (`[H]`) Workflow

When an assignment requires real software implementation (e.g., coding projects, simulations, scripts):

```
[H] Selected in TUI
       │
       ▼
Opens data/agent_handoff/<safe_title>.md in Neovim
       │
       ├── Set project path on line:  - **Ruta del Proyecto:** /path/to/project
       ├── Add custom agent directives or requirements
       └── Save and exit (:x or :wq)
       │
       ▼
1. Entire handoff prompt is copied to system clipboard
2. Route is extracted from the specified line
3. A new tmux split pane opens in the detected directory executing OpenCode
       │
       ▼
Paste prompt (Ctrl+V) into OpenCode and manage your coding session
```

---

## Project Structure

```
bookish/
├── bookish.png                  # Project banner
├── bookish                      # Shell wrapper for global execution
├── install.sh                   # Automated setup script & dependency auditor
├── pyproject.toml               # Package configuration & dependencies
├── CONVERTER_FORMAT.md          # Academic styling specification for agents
├── bookish_pkg/                 # Main Python package
│   ├── __init__.py              # Version declaration
│   ├── config.py                # Centralized paths, .env loader, timeouts, environment constants
│   ├── utils.py                 # Date parser (dateutil fallback), overdue validator, clipboard
│   ├── scraper.py               # Moodle Playwright scraper, attachment extraction, submission upload
│   ├── moodle_selectors.py      # Configurable DOM selector fallback lists
│   ├── models.py                # Typed Assignment/SessionState models with legacy dict support
│   ├── serializers.py           # Validated cache loading, atomic saves and .bak recovery
│   ├── atomic_io.py             # Atomic text/JSON writers and backup helper
│   ├── paths.py                 # Stable draft/PDF/handoff paths per assignment
│   ├── capabilities.py          # Optional dependency detection (tmux, opencode, OCR, clipboard)
│   ├── logging_config.py        # Rotating file logger in data/logs/bookish.log
│   ├── generator.py             # Prompt building plus OpenCode Go/Gemini clients with retries
│   ├── handoff.py               # Agent handoff file, clipboard and OpenCode/tmux workflow
│   ├── actions.py               # Side effects used by the TUI screens
│   ├── converter.py             # Markdown-to-PDF compiler, presentation PNG renderer
│   ├── pipeline.py              # Startup, Moodle sync and calendar bootstrap
│   └── tui/                     # Screen router, theme, widgets and screens
│       ├── app.py               # App loop, navigation stack and error modal
│       ├── brand.py             # Splash banner and compact pixel wordmark
│       ├── theme.py             # Blue/black/gray OpenCode-inspired palette
│       ├── widgets.py           # Panel, ListBox, ScrollableText, StatusBar, Header
│       ├── calendar_logic.py    # Pure calendar/grouping helpers
│       ├── suspend.py           # Safe curses suspend/resume around subprocesses
│       └── screens/             # Calendar, detail, upload, loading and completion screens
└── data/                        # Runtime data (gitignored)
    ├── assignments.json         # Scraped assignments cache
    ├── attachments/             # Downloaded assignment files
    ├── drafts/                  # Generated Markdown drafts
    ├── agent_handoff/           # Generated agent context handoffs
    └── images/                  # University logo and graphic assets
```

---

## Standalone Module Execution

Each component can be executed independently if needed:

```bash
# Convert a single markdown file to PDF
python3 -m bookish_pkg.converter data/drafts/mi_tarea.md

# Convert all markdown files in data/drafts/
python3 -m bookish_pkg.converter

# Run scraper independently
python3 -m bookish_pkg.scraper
```

---

## License

This project is licensed under the [MIT License](LICENSE).
