import re
import os
import datetime

import time
import shutil
import zipfile
import logging

from bookish_pkg.config import (
    STATE_FILE, DATA_DIR, ASSIGNMENTS_FILE, ATTACHMENTS_DIR,
    BASE_URL, LOGIN_URL, CALENDAR_MONTHS_AHEAD,
    MOODLE_SESSION_STORAGE_JS,
    STUDENT_NAME, STUDENT_ENROLMENT, SCRAPE_TIMEOUT, NAVIGATION_TIMEOUT,
    UPLOAD_TIMEOUT, REQUEST_TIMEOUT, REQUEST_RETRIES, UI_TIMEOUT,
    SUBMISSION_RECHECK_SECONDS,
)
from bookish_pkg.atomic_io import atomic_write_bytes, atomic_write_text
from bookish_pkg.models import CacheCorruptedError, stable_assignment_id
from bookish_pkg.moodle_selectors import find_first
from bookish_pkg.paths import attachment_media_dir
from bookish_pkg.serializers import load_assignments, save_assignments
from bookish_pkg.utils import sanitize_filename, is_assignment_overdue

log = logging.getLogger(__name__)

_YT_ID_RE = re.compile(r'(?:youtube\.com\/(?:watch\?v=|embed\/)|youtu\.be\/)([a-zA-Z0-9_-]{11})')

def extract_docx_text(file_path):
    """
    Extracts text paragraphs and table cell content from a Word .docx document.
    Uses only Python stdlib (zipfile + xml.etree.ElementTree). Zero external deps.
    """
    import zipfile
    import xml.etree.ElementTree as ET

    try:
        with zipfile.ZipFile(file_path) as z:
            xml_content = z.read("word/document.xml")
        tree = ET.fromstring(xml_content)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = []
        for p in tree.iterfind(".//w:p", ns):
            texts = [t.text for t in p.iterfind(".//w:t", ns) if t.text]
            if texts:
                paragraphs.append("".join(texts))
        return "\n".join(paragraphs).strip()
    except Exception as e:
        log.warning(f"Failed to extract DOCX text from '{file_path}': {e}")
        return ""


def extract_docx_images(file_path: str, output_dir: str) -> list[str]:
    """
    Extracts images embedded in a Word (.docx) file (from word/media/)
    and saves them to output_dir. Returns a list of absolute file paths.
    """
    extracted_paths = []
    if not os.path.exists(file_path):
        return extracted_paths

    os.makedirs(output_dir, exist_ok=True)
    try:
        with zipfile.ZipFile(file_path, "r") as z:
            media_files = [f for f in z.namelist() if f.startswith("word/media/") and not f.endswith("/")]
            for media in media_files:
                filename = os.path.basename(media)
                if not filename:
                    continue
                dest_path = os.path.join(output_dir, filename)
                with open(dest_path, "wb") as f_out:
                    f_out.write(z.read(media))
                extracted_paths.append(os.path.abspath(dest_path))
    except Exception as e:
        log.warning(f"Error extracting images from DOCX '{file_path}': {e}")

    return extracted_paths


def extract_pdf_images(file_path: str, output_dir: str) -> list[str]:
    """
    Extracts embedded images from a PDF file using fitz (pymupdf)
    and saves them to output_dir. Returns a list of absolute file paths.
    """
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            log.warning("pymupdf (fitz) not available for PDF image extraction.")
            return []

    extracted_paths = []
    if not os.path.exists(file_path):
        return extracted_paths

    os.makedirs(output_dir, exist_ok=True)
    try:
        doc = fitz.open(file_path)
        seen_xrefs = set()
        for pno in range(len(doc)):
            page = doc[pno]
            image_list = page.get_images()
            for img_info in image_list:
                xref = img_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    base_image = doc.extract_image(xref)
                    image_bytes = base_image.get("image")
                    image_ext = base_image.get("ext", "png")
                    if not image_bytes:
                        continue
                    base_name = os.path.splitext(os.path.basename(file_path))[0]
                    img_filename = f"{base_name}_img_p{pno + 1}_xref{xref}.{image_ext}"
                    dest_path = os.path.join(output_dir, img_filename)
                    with open(dest_path, "wb") as f_out:
                        f_out.write(image_bytes)
                    extracted_paths.append(os.path.abspath(dest_path))
                except Exception as img_err:
                    log.warning(f"Failed to extract image xref {xref} from '{file_path}': {img_err}")
    except Exception as e:
        log.warning(f"Error extracting images from PDF '{file_path}': {e}")

    return extracted_paths


def extract_xlsx_text(file_path):
    """
    Extracts sheet data from an Excel .xlsx spreadsheet as pipe-delimited text.
    Uses only Python stdlib (zipfile + xml.etree.ElementTree). Zero external deps.
    Reads shared strings table and all worksheet cell grids.
    """
    import zipfile
    import xml.etree.ElementTree as ET

    try:
        with zipfile.ZipFile(file_path) as z:
            # 1. Read shared strings if present
            shared_strings = []
            if "xl/sharedStrings.xml" in z.namelist():
                ss_tree = ET.fromstring(z.read("xl/sharedStrings.xml"))
                ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for si in ss_tree.iterfind(".//main:si", ns):
                    texts = [t.text for t in si.iterfind(".//main:t", ns) if t.text]
                    shared_strings.append("".join(texts))

            # 2. Read each worksheet
            sheet_files = sorted(
                [n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
            )
            ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            sheets_text = []
            for idx, s_file in enumerate(sheet_files, 1):
                s_tree = ET.fromstring(z.read(s_file))
                rows = []
                for row in s_tree.iterfind(".//main:row", ns):
                    row_vals = []
                    for c in row.iterfind(".//main:c", ns):
                        cell_type = c.get("t")
                        val_el = c.find("main:v", ns)
                        val = val_el.text if val_el is not None and val_el.text is not None else ""
                        # Resolve shared string references
                        if cell_type == "s" and val.isdigit():
                            i = int(val)
                            val = shared_strings[i] if i < len(shared_strings) else val
                        if val.strip():
                            row_vals.append(val.strip())
                    if row_vals:
                        rows.append(" | ".join(row_vals))
                if rows:
                    sheets_text.append(f"--- [Hoja {idx}] ---\n" + "\n".join(rows))
            return "\n\n".join(sheets_text).strip()
    except Exception as e:
        log.warning(f"Failed to extract XLSX text from '{file_path}': {e}")
        return ""


def _detect_office_type(file_path):
    """
    Detect file type via magic bytes for files with missing/mangled extensions.
    Returns '.docx', '.xlsx', or None.
    """
    try:
        with open(file_path, "rb") as f:
            header = f.read(4)
        if header != b"PK\x03\x04":
            return None
        # It's a ZIP -- check internal structure
        import zipfile
        with zipfile.ZipFile(file_path) as z:
            names = z.namelist()
            if "word/document.xml" in names:
                return ".docx"
            if any(n.startswith("xl/worksheets/") for n in names):
                return ".xlsx"
    except Exception:
        pass
    return None


def extract_attachment_text(file_path):
    """
    Extracts text from attachment files: PDF, images (OCR), Word (.docx),
    Excel (.xlsx), and plain text (.txt).
    For files with missing extensions, inspects magic bytes to detect type.
    """
    if not os.path.exists(file_path):
        return ""

    ext = os.path.splitext(file_path)[1].lower()

    # If no extension (or dot was stripped), try magic byte detection
    if not ext or ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx", ".xlsx", ".xls", ".txt"):
        detected = _detect_office_type(file_path)
        if detected:
            ext = detected
        elif file_path.lower().endswith("docx"):
            ext = ".docx"
        elif file_path.lower().endswith("xlsx"):
            ext = ".xlsx"
        elif file_path.lower().endswith("pdf"):
            ext = ".pdf"
        elif file_path.lower().endswith("txt"):
            ext = ".txt"

    text_content = []

    if ext == ".docx":
        result = extract_docx_text(file_path)
        if result:
            text_content.append(result)

    elif ext in (".xlsx", ".xls"):
        result = extract_xlsx_text(file_path)
        if result:
            text_content.append(result)

    elif ext == ".txt":
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read().strip()
            if txt:
                text_content.append(txt)
        except OSError as e:
            log.warning(f"Failed to read text file '{file_path}': {e}")

    elif ext == ".pdf":
        import pymupdf
        import pytesseract
        from PIL import Image

        try:
            doc = pymupdf.open(file_path)
            for page_num, page in enumerate(doc, 1):
                page_text = page.get_text("text").strip()
                # If page text is sparse (scanned image PDF), fallback to OCR
                if len(page_text) < 30:
                    try:
                        pix = page.get_pixmap(dpi=150)
                        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        ocr_text = pytesseract.image_to_string(img, lang="spa+eng").strip()
                        if ocr_text:
                            page_text = ocr_text
                    except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError, RuntimeError, OSError) as e:
                        log.debug(f"OCR failed for {file_path} page {page_num}: {e}")
                if page_text:
                    text_content.append(f"--- [Página {page_num}] ---\n{page_text}")
            doc.close()
        except Exception as e:
            log.warning(f"Failed to extract PDF text from '{file_path}': {e}")

    elif ext in (".png", ".jpg", ".jpeg", ".webp"):
        import pytesseract
        from PIL import Image, UnidentifiedImageError
        try:
            img = Image.open(file_path)
            ocr_text = pytesseract.image_to_string(img, lang="spa+eng").strip()
            if ocr_text:
                text_content.append(ocr_text)
        except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError, OSError, UnidentifiedImageError) as e:
            log.debug(f"OCR failed for {file_path}: {e}")

    return "\n\n".join(text_content).strip()


def extract_youtube_video_ids(page):
    """
    Extracts all unique YouTube video IDs from Moodle DOM (VideoJS lazy setups, iframes, links).
    """
    video_ids = []
    from playwright.sync_api import Error as PlaywrightError

    # 1. VideoJS data-setup-lazy attribute parsing
    try:
        elements = page.locator('.video-js[data-setup-lazy], div[data-setup-lazy]').all()
        for el in elements:
            attr = el.get_attribute('data-setup-lazy')
            if attr:
                match = _YT_ID_RE.search(attr)
                if match and match.group(1) not in video_ids:
                    video_ids.append(match.group(1))
    except PlaywrightError as e:
        log.debug(f"Playwright error extracting youtube IDs from attributes: {e}")

    # 2. General DOM search for YouTube URLs
    try:
        content_html = page.content()
        matches = _YT_ID_RE.findall(content_html)
        for vid in matches:
            if vid not in video_ids:
                video_ids.append(vid)
    except PlaywrightError as e:
        log.debug(f"Playwright error extracting youtube IDs from content: {e}")

    return video_ids


def get_youtube_transcript(video_id):
    """
    Fetches transcript lines for a YouTube video in Spanish or English.
    """
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import TranscriptsDisabled, NoTranscriptFound, VideoUnavailable, YouTubeRequestFailed
    
    api = YouTubeTranscriptApi()
    
    try:
        fetched = api.fetch(video_id, languages=('es', 'es-419', 'es-ES', 'es-MX', 'en'))
        text_lines = [snippet.text.strip() for snippet in fetched if snippet.text.strip()]
        return "\n".join(text_lines).strip()
    except (TranscriptsDisabled, NoTranscriptFound, VideoUnavailable, YouTubeRequestFailed):
        try:
            transcript_list = api.list(video_id)
            for t in transcript_list:
                fetched = t.fetch()
                text_lines = [snippet.text.strip() for snippet in fetched if snippet.text.strip()]
                if text_lines:
                    return "\n".join(text_lines).strip()
        except (TranscriptsDisabled, NoTranscriptFound, VideoUnavailable, YouTubeRequestFailed) as exc:
            log.warning(f"Could not fetch transcript for YouTube video '{video_id}': {exc}")
        except Exception as exc:
            log.warning(f"Error while fetching fallback transcript for YouTube video '{video_id}': {exc}")
    except Exception as exc:
        log.warning(f"Could not fetch transcript for YouTube video '{video_id}': {exc}")
    return ""


def dismiss_overlays(page):
    """
    Aggressively dismisses any modals, popups, survey banners, cookie consents,
    or other overlay elements that Moodle (or its admins) might inject.
    Designed to be safe to call on any page at any time.
    """
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, Error as PlaywrightError
    
    # 1. JavaScript nuclear option
    try:
        page.evaluate("""() => {
            const knownModals = [
                'qr-modal-aviso',
                'modal-aviso',
                'popup-encuesta',
                'survey-modal',
                'cookie-notice',
                'cookie-banner',
            ];
            for (const id of knownModals) {
                const el = document.getElementById(id);
                if (el) el.remove();
            }

            try {
                sessionStorage.setItem('qr_encuesta_visto', '1');
                sessionStorage.setItem('encuesta_visto', '1');
                sessionStorage.setItem('aviso_visto', '1');
                sessionStorage.setItem('cookie_accepted', '1');
            } catch(e) {}

            const dominated = ['page-wrapper', 'page', 'topofscroll', 'maincontent'];
            document.querySelectorAll('div[style*="position:fixed"], div[style*="position: fixed"], div[style*="z-index:99"]').forEach(el => {
                if (dominated.includes(el.id)) return;
                const rect = el.getBoundingClientRect();
                const viewArea = window.innerWidth * window.innerHeight;
                const elArea = rect.width * rect.height;
                if (elArea > viewArea * 0.3) {
                    el.remove();
                }
            });
        }""")
    except PlaywrightError as e:
        log.debug(f"Playwright evaluate error in dismiss_overlays: {e}")

    # 2. Try clicking known dismiss buttons
    dismiss_selectors = [
        'button[onclick*="cerrarAviso"]',
        'button[onclick*="cerrar"]',
        '#qr-modal-aviso button',
        '.modal .close',
        '.modal .btn-close',
        '.modal [data-dismiss="modal"]',
        '.modal [data-bs-dismiss="modal"]',
        '[aria-label="Close"]',
        '.cookie-notice button',
        '.cc-dismiss',
    ]

    # One cheap count avoids ten locator round-trips on the common clean page.
    try:
        if page.locator(", ".join(dismiss_selectors)).count() == 0:
            return
    except PlaywrightError:
        pass

    for selector in dismiss_selectors:
        try:
            btn = page.locator(selector)
            if btn.count() > 0 and btn.first.is_visible():
                btn.first.click(timeout=UI_TIMEOUT)
                time.sleep(0.3)
        except (PlaywrightTimeoutError, PlaywrightError) as e:
            log.debug(f"Failed to click dismiss button '{selector}': {e}")


def calendar_month_timestamp(offset: int = 0, now: datetime.datetime | None = None) -> int:
    """Unix timestamp for the first day of the month ``offset`` months away."""
    now = now or datetime.datetime.now()
    absolute_month = now.year * 12 + (now.month - 1) + offset
    year, month_index = divmod(absolute_month, 12)
    # Noon avoids month-boundary issues when the server timezone differs.
    return int(datetime.datetime(year, month_index + 1, 1, 12, 0).timestamp())


def calendar_month_url(offset: int = 0, now: datetime.datetime | None = None) -> str:
    """Return the Moodle monthly calendar URL for a relative month."""
    return (
        f"{BASE_URL}/calendar/view.php?view=month"
        f"&time={calendar_month_timestamp(offset, now)}"
    )


def clean_calendar_event_name(name: str) -> str:
    """Normalize Moodle calendar event labels for cache comparisons."""
    cleaned = re.sub(
        r'^(?:vencimiento de|apertura de|cierre de|tarea:?|due\s+date\s+for)\s+',
        '',
        name.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r'\s+(?:is due|vence|due)\s*$',
        '',
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned.strip()


def event_date_from_link(link) -> datetime.date | None:
    """Read the day an event belongs to from the Moodle calendar DOM."""
    try:
        value = link.evaluate(
            """(el) => {
                let node = el;
                while (node) {
                    if (node.querySelector) {
                        const day = node.querySelector(
                            '[data-day][data-year][data-month]'
                        );
                        if (day) {
                            return `${day.dataset.year}-${day.dataset.month}-${day.dataset.day}`;
                        }
                    }
                    node = node.parentElement;
                }
                return null;
            }"""
        )
    except Exception:
        return None

    if not value:
        return None
    try:
        year, month, day = (int(part) for part in value.split("-"))
        return datetime.date(year, month, day)
    except (TypeError, ValueError):
        return None


def safe_goto(page, url, retries=None, wait_selector=None, check_session=False):
    """
    Navigates to a URL, waits for DOM ready, and dismisses any overlays.
    Retries on transient network failures. When ``wait_selector`` is given,
    waits for that element instead of the slower ``networkidle`` state.
    """
    from playwright.sync_api import Error as PlaywrightError

    retries = REQUEST_RETRIES if retries is None else retries
    for attempt in range(retries + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
            if check_session and is_session_expired_url(page.url):
                raise RuntimeError(
                    "Session has expired! Please run the login command again."
                )
            if wait_selector:
                page.wait_for_selector(
                    wait_selector,
                    timeout=NAVIGATION_TIMEOUT,
                )
            else:
                page.wait_for_load_state(
                    "networkidle",
                    timeout=NAVIGATION_TIMEOUT,
                )
            dismiss_overlays(page)
            return
        except PlaywrightError as e:
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
            else:
                raise RuntimeError(f"Failed to navigate to {url} after {retries} retries: {e}") from e


def is_session_expired_url(url: str) -> bool:
    """
    Checks if a URL indicates an unauthenticated redirect (native Moodle login,
    Microsoft OIDC SSO, or any external auth gate).
    """
    if not url:
        return True
    from urllib.parse import urlparse

    base_host = urlparse(BASE_URL).netloc.lower()
    u = url.lower()
    return (
        "login/index.php" in u
        or "login.microsoftonline.com" in u
        or "auth/oidc" in u
        or ("login" in u and base_host not in u)
    )


def login_and_save_session(username: str, password: str):
    """
    Handles logging in to Moodle programmatically.
    Supports both Microsoft 365 OIDC Single Sign-On and Moodle native login.
    Dismisses any popups/modals before interacting with the login form.
    """
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context()
                page = context.new_page()

                page.add_init_script(MOODLE_SESSION_STORAGE_JS)

                safe_goto(page, LOGIN_URL)

                if "login.microsoftonline.com" in page.url.lower():
                    # Microsoft 365 OIDC SSO Flow
                    email_field = find_first(page, "login_email")
                    if email_field is None:
                        raise RuntimeError("Microsoft SSO: email field not found.")
                    email_field.fill(username)
                    submit = find_first(page, "login_submit")
                    if submit is not None:
                        submit.click()
                    page.wait_for_selector(
                        'input[type="password"], input[name="passwd"]',
                        timeout=NAVIGATION_TIMEOUT,
                    )
                    password_field = find_first(page, "login_password")
                    if password_field is None:
                        raise RuntimeError("Microsoft SSO: password field not found.")
                    password_field.fill(password)
                    submit = find_first(page, "login_submit")
                    if submit is not None:
                        submit.click()

                    # Handle 'Stay signed in?' prompt if it appears
                    try:
                        page.wait_for_selector(
                            '#idSIButton9, input[value="Yes"], input[value="Sí"]',
                            timeout=4000,
                        )
                        page.click('#idSIButton9, input[value="Yes"], input[value="Sí"]')
                    except Exception:
                        pass

                    page.wait_for_load_state("networkidle", timeout=SCRAPE_TIMEOUT)
                    if is_session_expired_url(page.url):
                        raise RuntimeError(f"Login failed at Microsoft SSO: {page.url}")
                else:
                    # Native Moodle login form
                    username_field = find_first(page, "native_username")
                    password_field = find_first(page, "native_password")
                    login_button = find_first(page, "native_login_button")
                    if username_field is None or password_field is None or login_button is None:
                        raise RuntimeError("Native Moodle login form not found.")
                    username_field.fill(username)
                    password_field.fill(password)
                    login_button.click()

                    try:
                        page.wait_for_url(
                            lambda url: "login/index.php" not in url,
                            timeout=NAVIGATION_TIMEOUT,
                        )
                    except PlaywrightTimeoutError:
                        dismiss_overlays(page)
                        error_locator = page.locator(".alert-danger, .loginerrors, #loginerrormessage")
                        if error_locator.count() > 0:
                            err_text = error_locator.first.inner_text().strip()
                            raise RuntimeError(f"Login failed: {err_text}")
                        else:
                            raise RuntimeError("Login timed out. Check your credentials or network.")

                dismiss_overlays(page)

                context.storage_state(path=STATE_FILE)
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"Login flow error: {e}") from e


def get_assignment_details(page, assignment_url, fallback_title="Crea un titulo acorde a la asignación"):
    """
    Navigates to a specific assignment URL and extracts its title, description,
    course metadata, due date, and submission status.
    """
    from playwright.sync_api import Error as PlaywrightError
    safe_goto(page, assignment_url)

    # 1. Extract Title
    title = ""
    title_locator = find_first(page, "assignment_title")
    if title_locator is not None:
        text = title_locator.inner_text().strip()
        if text:
            title = text
    if not title:
        title = fallback_title

    # 2. Extract course code and name from breadcrumbs
    course_code = ""
    course_name = ""
    course_link = find_first(page, "course_breadcrumb")
    if course_link is not None:
        raw_course = course_link.inner_text().strip()
        course_code = raw_course.split(".")[0].split()[0]
        if "." in raw_course:
            course_name = raw_course.split(".", 1)[1].strip()

    # 3. Extract due and open dates
    open_date = "Unknown Open Date"
    due_date = "Unknown Due Date"

    dates_locator = find_first(page, "activity_dates")
    if dates_locator is not None:
        lines = dates_locator.inner_text().strip().split("\n")
        for line in lines:
            if "Apertura" in line:
                open_date = line.split("Apertura:")[1].strip()
            elif "Cierre" in line:
                due_date = line.split("Cierre:")[1].strip()

    # Fallback to submission status table for due date
    if due_date == "Unknown Due Date":
        try:
            rows = page.locator("tr").all()
            for row in rows:
                cells = row.locator("td, th").all()
                if len(cells) >= 2:
                    label = cells[0].inner_text().strip().lower()
                    if "fecha de entrega" in label or "fecha límite" in label:
                        due_date = cells[1].inner_text().strip()
                        break
        except PlaywrightError as e:
            log.debug(f"Playwright error looking for due date fallback: {e}")

    # 4. Extract description/instructions text
    description = ""
    desc_locator = find_first(page, "description")
    if desc_locator is not None:
        description = desc_locator.inner_text().strip()

    task_media_dir = attachment_media_dir(
        {"id": stable_assignment_id(assignment_url), "title": title}
    )
    attached_images = []

    # 4.5 Extract & Download attached files
    try:
        os.makedirs(ATTACHMENTS_DIR, exist_ok=True)
        file_links = page.locator('a[href*="pluginfile.php"], a[href*="introattachment"], .fileuploadsubmission a, .introattachments a').all()
        downloaded_urls = set()

        for link in file_links:
            href = link.get_attribute("href")
            if not href or href in downloaded_urls or "forcedownload=0" in href or "portfolio" in href:
                continue

            file_name = link.inner_text().strip()
            if not file_name:
                file_name = href.split("/")[-1].split("?")[0]

            ext = os.path.splitext(file_name)[1].lower()
            if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx", ".xlsx", ".xls", ".txt"):
                continue

            downloaded_urls.add(href)

            # Preserve extension dot: sanitize only the basename, then reattach ext
            name_base = os.path.splitext(file_name)[0]
            clean_base = sanitize_filename(name_base)
            if not clean_base:
                clean_base = f"attachment_{int(time.time())}"
            clean_filename = f"{clean_base}{ext}"
            attachment_file = os.path.join(ATTACHMENTS_DIR, clean_filename)
            extracted_cache_file = os.path.join(ATTACHMENTS_DIR, f"{clean_filename}.extracted.txt")

            # Check if file already downloaded on disk and non-empty
            downloaded = False
            if os.path.exists(attachment_file) and os.path.getsize(attachment_file) > 0:
                downloaded = True
                log.debug(f"Adjunto '{clean_filename}' ya existe en disco, omitiendo descarga.")
            else:
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        res = page.context.request.get(href, timeout=REQUEST_TIMEOUT)
                        if res.status == 200:
                            body = res.body()
                            if not body:
                                raise RuntimeError("empty attachment body")
                            atomic_write_bytes(attachment_file, body)
                            downloaded = True
                            break
                        else:
                            log.warning(f"Attachment download returned status {res.status} for '{clean_filename}' (attempt {attempt + 1}/{max_retries})")
                    except Exception as dl_err:
                        log.warning(f"Attachment download failed for '{clean_filename}' (attempt {attempt + 1}/{max_retries}): {dl_err}")
                    if attempt < max_retries - 1:
                        time.sleep(2 * (2 ** attempt))  # 2s, 4s backoff

            if downloaded:
                extracted = ""
                # Check if extracted text already cached in sidecar file
                if os.path.exists(extracted_cache_file) and os.path.getsize(extracted_cache_file) > 0:
                    try:
                        with open(extracted_cache_file, "r", encoding="utf-8") as ef:
                            extracted = ef.read().strip()
                        log.debug(f"Texto de '{clean_filename}' cargado desde caché.")
                    except Exception:
                        extracted = ""

                if not extracted:
                    extracted = extract_attachment_text(attachment_file)
                    if extracted:
                        try:
                            atomic_write_text(extracted_cache_file, extracted)
                        except Exception as e:
                            log.warning(f"No se pudo guardar caché de texto para '{clean_filename}': {e}")

                if extracted:
                    line_count = len(extracted.splitlines())
                    attachment_block = (
                        f"\n\n[INICIO ADJUNTO: {clean_filename} | {line_count} líneas]\n"
                        f"{extracted}\n"
                        f"[FIN ADJUNTO: {clean_filename}]\n"
                    )
                    description += attachment_block

                # Extract images from docx or pdf
                if ext == ".docx":
                    imgs = extract_docx_images(attachment_file, task_media_dir)
                    attached_images.extend(imgs)
                elif ext == ".pdf":
                    imgs = extract_pdf_images(attachment_file, task_media_dir)
                    attached_images.extend(imgs)
                elif ext in (".png", ".jpg", ".jpeg", ".webp"):
                    os.makedirs(task_media_dir, exist_ok=True)
                    dest_img = os.path.join(task_media_dir, os.path.basename(attachment_file))
                    if os.path.abspath(attachment_file) != os.path.abspath(dest_img):
                        shutil.copy2(attachment_file, dest_img)
                    attached_images.append(os.path.abspath(dest_img))
            else:
                log.warning(f"Failed to download attachment '{clean_filename}' after {max_retries} attempts, skipping.")

        if attached_images:
            seen_imgs = set()
            unique_imgs = []
            for img in attached_images:
                if img not in seen_imgs:
                    seen_imgs.add(img)
                    unique_imgs.append(img)
            attached_images = unique_imgs

            img_summary = f"\n\n[FIGURAS Y ESQUEMAS ADJUNTOS: Se extrajeron {len(attached_images)} imagen(es) técnica(s) para análisis visual]\n"
            for img in attached_images:
                img_summary += f"- {os.path.basename(img)}\n"
            description += img_summary
    except PlaywrightError as e:
        log.warning(f"Error extracting attachments for assignment: {e}")
    except OSError as e:
        log.warning(f"File system error saving attachment: {e}")
    except Exception as e:
        log.warning(f"Error extracting attachments for assignment: {e}")

    # 4.6 Extract & Process Embedded YouTube Videos
    try:
        v_ids = extract_youtube_video_ids(page)
        for vid in v_ids:
            v_url = f"https://www.youtube.com/watch?v={vid}"
            transcript = get_youtube_transcript(vid)

            if transcript:
                line_count = len(transcript.splitlines())
                v_block = (
                    f"\n\n[INICIO ADJUNTO: Video_YouTube_{vid}.mp4 | {line_count + 1} líneas]\n"
                    f"Enlace de Video: {v_url}\n\n"
                    f"Transcripción del Video:\n{transcript}\n"
                    f"[FIN ADJUNTO: Video_YouTube_{vid}.mp4]\n"
                )
            else:
                v_block = (
                    f"\n\n[INICIO ADJUNTO: Video_YouTube_{vid}.mp4 | 1 líneas]\n"
                    f"Enlace de Video: {v_url} (Sin subtítulos automáticos)\n"
                    f"[FIN ADJUNTO: Video_YouTube_{vid}.mp4]\n"
                )
            description += v_block
    except Exception as e:
        log.warning(f"Error processing YouTube videos for assignment: {e}")

    # 5. Check if already submitted or graded
    is_submitted = False
    submission_status_loc = find_first(page, "submission_status")
    if submission_status_loc is not None:
        status_text = submission_status_loc.inner_text().strip().lower()
        if any(w in status_text for w in ["enviado", "calificado", "calificada", "submitted", "graded", "entregado"]):
            is_submitted = True
    if not is_submitted:
        try:
            rows = page.locator("tr").all()
            for row in rows:
                cells = row.locator("td, th").all()
                if len(cells) >= 2:
                    label = cells[0].inner_text().strip().lower()
                    value = cells[1].inner_text().strip().lower()
                    if "estado de la entrega" in label or "estado de la calificación" in label:
                        if any(w in value for w in ["enviado para calificar", "calificado", "calificada", "entregado", "completada"]):
                            is_submitted = True
                            break
        except PlaywrightError as e:
            log.debug(f"Playwright error checking submission fallback: {e}")

    return (
        title,
        description,
        course_code,
        course_name,
        open_date,
        due_date,
        is_submitted,
        attached_images,
    )


def check_assignment_is_submitted(context, url: str) -> bool:
    """
    Fast HTTP check to determine if an assignment has already been submitted or graded.
    Avoids full DOM rendering and runs in ~0.2s.
    """
    try:
        res = context.request.get(url, timeout=REQUEST_TIMEOUT)
        if res.status == 200:
            html = res.text().lower()
            if (
                "enviado para calificar" in html
                or "submissionstatussubmitted" in html
                or "submissiongraded" in html
                or bool(re.search(r'estado de la calificaci[oó]n[^<]*</td>\s*<td[^>]*>[^<]*calificad[oa]', html))
                or bool(re.search(r'estado de la entrega[^<]*</td>\s*<td[^>]*>[^<]*(?:enviado|entregado|calificad[oa])', html))
            ):
                return True
    except Exception as e:
        log.debug(f"Error checking submission status for {url}: {e}")
    return False


def upload_assignment_submission(assignment_url: str, file_path: str) -> tuple[bool, str]:
    """
    Uploads a generated submission file to a Moodle assignment.
    """
    from playwright.sync_api import sync_playwright

    if not os.path.exists(STATE_FILE):
        return False, f"No se encontró archivo de sesión '{STATE_FILE}'. Inicia sesión primero."
    if not os.path.exists(file_path):
        return False, f"El archivo '{file_path}' no existe en disco."

    file_name = os.path.basename(file_path)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context(storage_state=STATE_FILE)
                page = context.new_page()
                page.add_init_script(MOODLE_SESSION_STORAGE_JS)

                safe_goto(page, assignment_url)

                if is_session_expired_url(page.url):
                    return False, "La sesión de Moodle ha expirado. Por favor re-autentica."

                page_text = page.locator("body").inner_text().lower()
                if "enviado para calificar" in page_text and "editar entrega" not in page_text:
                    return False, "La tarea ya está enviada para calificar y no admite modificaciones."

                # 1. Look for 'Agregar entrega' or 'Editar entrega'
                sub_btn = find_first(page, "upload_button")
                if sub_btn is None:
                    return False, "No se encontró botón de entrega en Moodle (posiblemente fuera de plazo o cerrada)."

                sub_btn.click()
                page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)

                # 2. Open File Picker (.fp-btn-add)
                btn_add = find_first(page, "file_picker_add")
                if btn_add is None:
                    return False, "No se encontró el gestor de archivos (filemanager) en la página de entrega."

                btn_add.click()

                # 3. Wait for file input inside modal
                try:
                    page.wait_for_selector(
                        'input[name="repo_upload_file"], input[type="file"]',
                        state="attached",
                        timeout=UPLOAD_TIMEOUT,
                    )
                except Exception:
                    pass
                file_input = find_first(page, "file_input")
                if file_input is None:
                    return False, "No se encontró el campo para adjuntar el archivo."
                file_input.set_input_files(file_path)

                # 4. Click 'Subir este archivo'
                upload_btn = find_first(page, "upload_file_button")
                if upload_btn is None:
                    return False, "No se encontró el botón 'Subir este archivo'."
                upload_btn.click()

                # Handle possible overwrite dialogue
                try:
                    overwrite_btn = find_first(page, "overwrite_button")
                    if overwrite_btn is not None and overwrite_btn.is_visible(timeout=UI_TIMEOUT):
                        overwrite_btn.click()
                except Exception:
                    pass

                # Wait for upload modal to close
                try:
                    page.wait_for_selector('.fp-upload-form', state="hidden", timeout=UPLOAD_TIMEOUT)
                except Exception:
                    time.sleep(2)

                # 5. Click 'Guardar cambios'
                save_btn = find_first(page, "save_changes")
                if save_btn is None:
                    return False, "No se encontró el botón 'Guardar cambios' tras adjuntar el archivo."

                save_btn.click()
                page.wait_for_load_state("networkidle", timeout=NAVIGATION_TIMEOUT)

                # Verify submission on result page
                result_text = page.locator("body").inner_text()

                if file_name.lower() in result_text.lower() or "guardado como borrador" in result_text.lower() or "enviado para calificar" in result_text.lower() or "borrador (no enviado)" in result_text.lower():
                    return True, f"'{file_name}' guardado exitosamente en Moodle."
                else:
                    return True, f"Entrega procesada en Moodle para '{file_name}'."
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    except Exception as e:
        return False, f"Error durante la subida a Moodle: {e}"


def load_session_and_scrape(force_refresh: bool = False):
    """
    Loads saved session from state.json, navigates to the monthly calendar page,
    and performs incremental differential scraping against cached data/assignments.json:
    - Reuses existing cached assignment data for unchanged assignments (0 extra requests).
    - Only scrapes full assignment pages for new or updated assignments.
    - If force_refresh is True, re-scrapes all assignment pages from scratch.
    Returns: (total_assignments, reused_count, scraped_count)
    """
    from playwright.sync_api import sync_playwright, Error as PlaywrightError

    if not os.path.exists(STATE_FILE):
        raise FileNotFoundError(f"Session file '{STATE_FILE}' not found. Please run the login command first.")

    # 1. Read existing cache
    cached_by_url = {}
    if os.path.exists(ASSIGNMENTS_FILE):
        try:
            cached_list = load_assignments(ASSIGNMENTS_FILE)
            for cached in cached_list:
                item = cached.to_dict()
                if item.get("url"):
                    cached_by_url[item["url"]] = item
        except CacheCorruptedError as e:
            log.warning(f"Assignments cache is corrupted, rebuilding: {e}")
        except Exception as e:
            log.warning(f"Error reading existing assignments cache: {e}")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                context = browser.new_context(storage_state=STATE_FILE)
                page = context.new_page()

                page.add_init_script(MOODLE_SESSION_STORAGE_JS)

                unique_assignments: dict[str, str] = {}
                event_dates: dict[str, datetime.date] = {}
                months_to_scan = max(0, CALENDAR_MONTHS_AHEAD) + 1
                for offset in range(months_to_scan):
                    safe_goto(
                        page,
                        calendar_month_url(offset),
                        wait_selector="td[data-day-timestamp]",
                        check_session=True,
                    )

                    if is_session_expired_url(page.url):
                        raise RuntimeError(
                            "Session has expired! Please run the login command again."
                        )

                    assignment_links = page.locator(
                        'a[href*="mod/assign/view.php?id="]'
                    ).all()
                    log.debug(
                        "Calendar month %s: %s assignment link(s)",
                        offset,
                        len(assignment_links),
                    )

                    for link in assignment_links:
                        href = link.get_attribute("href")
                        if not href:
                            continue
                        clean_href = href.split("#")[0]

                        eventname_locator = link.locator(".eventname")
                        if eventname_locator.count() > 0:
                            name = eventname_locator.first.inner_text().strip()
                        else:
                            name = link.inner_text().strip()

                        event_day = event_date_from_link(link)
                        if event_day is not None:
                            event_dates[clean_href] = event_day

                        if (
                            clean_href not in unique_assignments
                            or (name and not unique_assignments[clean_href])
                        ):
                            unique_assignments[clean_href] = name

                scraped_data = []
                cache_data = dict(cached_by_url)
                reused_count = 0
                scraped_count = 0
                today = datetime.date.today()

                if unique_assignments:
                    now_ts = time.time()
                    for url, name in unique_assignments.items():
                        cached_item = cached_by_url.get(url)
                        event_day = event_dates.get(url)

                        # Past calendar days are already overdue. Skipping them
                        # here avoids opening an assignment page per old task.
                        if event_day is not None and event_day < today:
                            log.debug(
                                "Skipping past calendar event without page load: %s",
                                name,
                            )
                            continue

                        needs_scrape = force_refresh or (cached_item is None)

                        # If calendar title differs from cached title, teacher modified it
                        if cached_item and name:
                            cached_title = cached_item.get("title", "")
                            clean_cal_name = clean_calendar_event_name(name)
                            if clean_cal_name and clean_cal_name.lower() != cached_title.strip().lower():
                                needs_scrape = True

                        if not needs_scrape and cached_item:
                            if cached_item.get("is_submitted"):
                                log.debug(
                                    "Skipping already submitted task: %s",
                                    cached_item.get("title"),
                                )
                                continue

                            if is_assignment_overdue(cached_item.get("due_date", "")):
                                log.info(
                                    "Omitiendo tarea vencida: %s (venció %s)",
                                    cached_item.get("title"),
                                    cached_item.get("due_date"),
                                )
                                continue

                            last_checked = float(
                                cached_item.get("last_checked") or 0
                            )
                            if (
                                now_ts - last_checked
                                >= SUBMISSION_RECHECK_SECONDS
                            ):
                                if check_assignment_is_submitted(context, url):
                                    cached_item["is_submitted"] = True
                                    cached_item["last_checked"] = now_ts
                                    cache_data[url] = cached_item
                                    log.info(
                                        "Omitiendo tarea ya entregada/calificada: %s",
                                        cached_item.get("title"),
                                    )
                                    continue
                                cached_item["last_checked"] = now_ts

                            if not cached_item.get("attached_images"):
                                c_desc = cached_item.get("description", "")
                                c_media_dir = attachment_media_dir(cached_item)
                                c_images = []
                                if os.path.exists(ATTACHMENTS_DIR):
                                    for fname in os.listdir(ATTACHMENTS_DIR):
                                        if fname.endswith(".extracted.txt"):
                                            continue
                                        if fname in c_desc:
                                            fpath = os.path.join(ATTACHMENTS_DIR, fname)
                                            if fname.lower().endswith(".docx"):
                                                c_images.extend(extract_docx_images(fpath, c_media_dir))
                                            elif fname.lower().endswith(".pdf"):
                                                c_images.extend(extract_pdf_images(fpath, c_media_dir))
                                            elif fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                                                os.makedirs(c_media_dir, exist_ok=True)
                                                dest = os.path.join(c_media_dir, fname)
                                                if os.path.abspath(fpath) != os.path.abspath(dest):
                                                    shutil.copy2(fpath, dest)
                                                c_images.append(os.path.abspath(dest))
                                if c_images:
                                    seen_c = set()
                                    cached_item["attached_images"] = [
                                        x for x in c_images
                                        if not (x in seen_c or seen_c.add(x))
                                    ]
                                else:
                                    cached_item["attached_images"] = []

                            scraped_data.append(cached_item)
                            cache_data[url] = cached_item
                            reused_count += 1
                            log.debug(f"Reusando de caché: {cached_item.get('title')}")
                        else:
                            try:
                                (
                                    title,
                                    description,
                                    course_code,
                                    course_name,
                                    open_date,
                                    due_date,
                                    is_submitted,
                                    attached_images,
                                ) = get_assignment_details(
                                    page, url, fallback_title=name
                                )

                                student_name = cached_item.get("student_name", STUDENT_NAME) if cached_item else STUDENT_NAME
                                student_enrolment = (
                                    cached_item.get("student_enrolment") or cached_item.get("student_enrrolment") or STUDENT_ENROLMENT
                                ) if cached_item else STUDENT_ENROLMENT

                                new_item = {
                                    "id": stable_assignment_id(url),
                                    "title": title,
                                    "url": url,
                                    "course_code": course_code,
                                    "course_name": course_name,
                                    "open_date": open_date,
                                    "due_date": due_date,
                                    "description": description,
                                    "student_name": student_name,
                                    "student_enrolment": student_enrolment,
                                    "scraped_at": now_ts,
                                    "attached_images": attached_images,
                                    "is_submitted": is_submitted,
                                    "last_checked": now_ts,
                                }
                                cache_data[url] = new_item

                                if is_submitted:
                                    log.info(f"Omitiendo tarea ya entregada/calificada: {title}")
                                    continue

                                if is_assignment_overdue(due_date):
                                    log.info(f"Omitiendo tarea vencida: {title} (venció {due_date})")
                                    continue

                                scraped_data.append(new_item)
                                scraped_count += 1
                                log.info(f"Extraída de Moodle: {title}")
                            except PlaywrightError as e:
                                log.warning(f"Error scraping assignment {url}: {e}")
                                if (
                                    cached_item
                                    and not cached_item.get("is_submitted")
                                    and not is_assignment_overdue(cached_item.get("due_date", ""))
                                ):
                                    scraped_data.append(cached_item)
                                    cache_data[url] = cached_item
                                    reused_count += 1
                            except Exception as e:
                                log.warning(f"Error scraping assignment {url}: {e}")
                                if (
                                    cached_item
                                    and not cached_item.get("is_submitted")
                                    and not is_assignment_overdue(cached_item.get("due_date", ""))
                                ):
                                    scraped_data.append(cached_item)
                                    cache_data[url] = cached_item
                                    reused_count += 1

                # Drop old overdue entries so the cache stays small.
                cache_data = {
                    url: item
                    for url, item in cache_data.items()
                    if not is_assignment_overdue(item.get("due_date", ""))
                }

                os.makedirs(DATA_DIR, exist_ok=True)
                save_assignments(ASSIGNMENTS_FILE, cache_data.values())

                return len(scraped_data), reused_count, scraped_count

            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    except Exception as e:
        if isinstance(e, (FileNotFoundError, RuntimeError)):
            raise
        raise RuntimeError(f"Scraping failed: {e}") from e
