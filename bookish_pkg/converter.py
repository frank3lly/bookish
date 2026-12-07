import os
import sys
import glob
import re
import logging

from bookish_pkg.atomic_io import atomic_write_text
from bookish_pkg.config import (
    DRAFTS_DIR,
    PDFS_DIR,
    PRESENTATIONS_DIR,
    STUDENT_NAME,
    STUDENT_ENROLMENT,
)
from bookish_pkg.utils import (
    build_cover_page_html,
    inline_images,
    open_file_async,
    sanitize_filename,
)

log = logging.getLogger(__name__)

# HTML Template with styling for academic PDF look
HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        * {{
            box-sizing: border-box;
        }}

        body {{
            font-family: 'Times New Roman', Times, serif;
            font-size: 12pt;
            line-height: 1.5;
            color: #000000;
            margin: 0;
            padding: 0;
        }}

        @page {{
            size: letter;
            margin: 1.0in 1.0in 1.0in 1.0in;
        }}

        @page :first {{
            margin: 0px !important;
        }}

        /* Cover page */
        .cover-page {{
            page-break-after: always;
            break-after: page;
            text-align: center;
            padding-top: 1.7in;
            height: 10.5in;
            width: 8.5in;
            box-sizing: border-box;
            padding-left: 1.0in;
            padding-right: 1.0in;
        }}

        .cover-page img.cover-logo {{
            max-height: 1.7in;
            margin-bottom: 0.4in;
            display: inline-block;
        }}

        /* Screenshots / evidence images */
        img.screenshot {{
            display: block;
            max-width: 100%;
            margin: 0.2in auto;
            border: 1px solid #cccccc;
        }}

        /* Image alignment utilities */
        .center, .img-center {{
            display: block;
            margin-left: auto;
            margin-right: auto;
            text-align: center;
        }}

        .left {{
            float: left;
            margin-right: 1rem;
            margin-bottom: 0.5rem;
        }}

        .right {{
            float: right;
            margin-left: 1rem;
            margin-bottom: 0.5rem;
        }}

        /* Proportional image widths */
        .w-25 {{
            width: 25%;
            max-width: 25%;
            height: auto;
        }}

        .w-50 {{
            width: 50%;
            max-width: 50%;
            height: auto;
        }}

        .w-75 {{
            width: 75%;
            max-width: 75%;
            height: auto;
        }}

        .w-100 {{
            width: 100%;
            max-width: 100%;
            height: auto;
        }}

        /* Absolute scale boundaries */
        .small {{
            max-height: 2.2in;
            width: auto;
            object-fit: contain;
        }}

        .medium {{
            max-height: 4.0in;
            width: auto;
            object-fit: contain;
        }}

        .large {{
            max-height: 6.5in;
            width: auto;
            object-fit: contain;
        }}

        /* Academic figures and captions */
        figure {{
            margin: 1.2rem auto;
            text-align: center;
            page-break-inside: avoid;
            break-inside: avoid;
        }}

        figure img {{
            display: block;
            margin: 0 auto;
        }}

        figcaption {{
            font-size: 10pt;
            font-style: italic;
            color: #444444;
            margin-top: 0.4rem;
        }}

        /* Comparative two-column image grid */
        .image-grid-2, .image-row {{
            display: flex;
            justify-content: center;
            gap: 15px;
            margin: 1rem auto;
            page-break-inside: avoid;
            break-inside: avoid;
        }}

        .image-grid-2 figure, .image-grid-2 img,
        .image-row figure, .image-row img {{
            flex: 1;
            max-width: 48%;
        }}

        /* Page breaks */
        .page-break-before {{
            page-break-before: always;
            break-before: page;
        }}

        .page-break-after {{
            page-break-after: always;
            break-after: page;
        }}

        .cover-page h1 {{
            font-family: Arial, Helvetica, sans-serif;
            font-size: 22pt;
            font-weight: bold;
            color: #000000;
            margin: 0 0 0.1in 0;
        }}

        .cover-page h2 {{
            font-family: Arial, Helvetica, sans-serif;
            font-size: 13pt;
            font-weight: bold;
            color: #000000;
            margin: 0 0 0.05in 0;
        }}

        .cover-page h3 {{
            font-family: Arial, Helvetica, sans-serif;
            font-size: 11pt;
            font-weight: normal;
            color: #333333;
            margin: 0 0 1.2in 0;
            text-transform: uppercase;
            letter-spacing: 1px;
        }}

        .cover-page p {{
            text-align: left;
            margin-left: auto;
            margin-right: auto;
            width: 4.5in;
            font-family: 'Times New Roman', Times, serif;
            font-size: 12pt;
            margin-top: 0.1in;
            margin-bottom: 0.1in;
            color: #000000;
            line-height: 1.4;
        }}

        .cover-page p strong {{
            color: #000000;
            display: inline-block;
            width: 1.4in;
            text-align: right;
            margin-right: 0.15in;
        }}

        .page-break {{
            page-break-after: always;
            break-after: page;
        }}

        /* Headings */
        h1, h2, h3, h4, h5, h6 {{
            font-family: Arial, Helvetica, sans-serif;
            color: #000000;
            font-weight: bold;
            page-break-after: avoid;
            break-after: avoid;
        }}

        h1 {{
            font-size: 16pt;
            margin-top: 0;
            margin-bottom: 0.2in;
        }}

        h2 {{
            font-size: 14pt;
            margin-top: 0.3in;
            margin-bottom: 0.1in;
        }}

        h3 {{
            font-size: 12pt;
            margin-top: 0.25in;
            margin-bottom: 0.08in;
        }}

        p {{
            margin-top: 0;
            margin-bottom: 0.15in;
            text-align: justify;
            text-justify: inter-word;
        }}

        /* Code blocks */
        pre {{
            background-color: #f5f5f5;
            border: 1px solid #cccccc;
            padding: 10px 14px;
            overflow-x: auto;
            margin: 0.15in 0;
            page-break-inside: avoid;
            break-inside: avoid;
        }}

        code {{
            font-family: 'Courier New', Courier, monospace;
            font-size: 10pt;
            color: #000000;
            padding: 1px 3px;
        }}

        pre code {{
            color: #000000;
            background-color: transparent;
            padding: 0;
            font-size: 9.5pt;
            display: block;
            line-height: 1.4;
        }}

        /* Tables */
        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 0.2in 0;
            page-break-inside: avoid;
            break-inside: avoid;
            font-size: 11pt;
        }}

        th, td {{
            border: 1px solid #000000;
            padding: 6px 10px;
            text-align: left;
        }}

        th {{
            font-weight: bold;
        }}

        /* Blockquotes */
        blockquote {{
            margin: 0.15in 0 0.15in 0.4in;
            padding: 0;
            border-left: none;
            color: #000000;
            font-style: italic;
        }}

        /* Lists */
        ul, ol {{
            margin-top: 0;
            margin-bottom: 0.15in;
            padding-left: 0.35in;
        }}

        li {{
            margin-bottom: 0.04in;
        }}
    </style>
</head>
<body>
    {content}
</body>
</html>
"""


def preprocess_markdown(md_content):
    """
    Cleans and preprocesses draft content.
    1. Removes any references to "Enlace Moodle" or Moodle URLs.
    2. Converts old markdown-style UCE headers to standard HTML cover-page format.
    3. Trims redundant second header separators if they exist in the body.
    """
    lines = md_content.splitlines()
    
    # Clean up Moodle links
    clean_lines = []
    for line in lines:
        if "Enlace Moodle" in line or "moodle.uce.edu.do" in line:
            continue
        clean_lines.append(line)
        
    content_no_moodle = "\n".join(clean_lines)

    # Process extended markdown image syntax: ![Caption|classes](path)
    def _format_markdown_image(m):
        full_alt = m.group(1).strip()
        raw_src = m.group(2).strip()

        if "|" in full_alt:
            parts = [p.strip() for p in full_alt.split("|")]
            caption = parts[0]
            classes = " ".join([p for p in parts[1:] if p])
        else:
            caption = full_alt
            classes = "center"

        caption_tag = f"<figcaption>{caption}</figcaption>" if caption else ""
        class_attr = f' class="{classes}"' if classes else ""
        return f'<figure{class_attr}><img src="{raw_src}"{class_attr} alt="{caption}" />{caption_tag}</figure>'

    content_no_moodle = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', _format_markdown_image, content_no_moodle)
    
    # Remove any <div class="page-break"></div> that directly follows </div> of the cover page
    content_no_moodle = re.sub(
        r'</div>\s*<div\s+class=["\']page-break["\']>\s*</div>',
        '</div>',
        content_no_moodle,
        flags=re.IGNORECASE
    )
    
    # Replace existing text headers with the logo image for backwards compatibility
    content_no_moodle = content_no_moodle.replace(
        '<h1>UNIVERSIDAD CENTRAL DEL ESTE (UCE)</h1>',
        '<img src="logo.jpeg" alt="Universidad Central del Este" class="cover-logo" />'
    )
    
    # Check if we need to convert old markdown-style header to new HTML format
    has_html_cover = "<div class=\"cover-page\"" in content_no_moodle or "<div class='cover-page'" in content_no_moodle
    
    if not has_html_cover and content_no_moodle.strip().startswith("# UNIVERSIDAD CENTRAL DEL ESTE"):
        # Split old header from body at the first horizontal rule
        header_lines = []
        body_lines = []
        is_header = True
        
        for line in clean_lines:
            if is_header:
                if line.strip() == "---":
                    is_header = False
                    continue
                header_lines.append(line)
            else:
                body_lines.append(line)
                
        # Parse details
        details = {
            "Asignatura": "",
            "Asignación": "",
            "Estudiante": "",
            "Matrícula": "",
            "Fecha Límite": ""
        }
        
        for line in header_lines:
            line_str = line.strip()
            for key in details.keys():
                if f"**{key}:**" in line_str:
                    val = line_str.split(f"**{key}:**")[1].strip()
                    details[key] = val
                    break
                    
        # Construct cover page
        new_header = build_cover_page_html(
            course_code=details['Asignatura'],
            title=details['Asignación'],
            student_name=details['Estudiante'],
            student_enrolment=details['Matrícula'],
            due_date=details['Fecha Límite']
        )
        # build_cover_page_html returns the block ending with \n</div>\n
        # Append an extra newline to match original behavior
        new_header += "\n"
        
        # Clean redundant headers in first few body lines
        clean_body = []
        for i, line in enumerate(body_lines):
            if i < 10 and ("**Asignatura:**" in line or "**Título:**" in line or "**Fecha:**" in line):
                continue
            if i < 10 and line.strip() == "---":
                continue
            clean_body.append(line)
            
        return new_header + "\n".join(clean_body)
        
    return content_no_moodle


def convert_md_to_pdf(target=None, output_dest=None):
    """
    Converts Markdown files to PDF using Playwright.
    - If target is None: processes all .md files in DRAFTS_DIR -> DEFAULT_OUTPUT_DIR.
    - If target is a directory: processes all .md files in that directory.
    - If target is a single file: processes that specific .md file.
    Each PDF is opened automatically after conversion.
    """
    import markdown  # pyright: ignore[reportMissingModuleSource]
    from playwright.sync_api import sync_playwright

    md_files = []
    
    if target is None:
        if not os.path.exists(DRAFTS_DIR):
            raise FileNotFoundError(f"Error: Drafts directory not found at '{DRAFTS_DIR}'. Please run generator first.")
        os.makedirs(PDFS_DIR, exist_ok=True)
        md_files = glob.glob(os.path.join(DRAFTS_DIR, "*.md"))
        default_out_dir = PDFS_DIR
    elif os.path.isdir(target):
        target_dir = os.path.abspath(target)
        default_out_dir = os.path.abspath(output_dest) if output_dest else target_dir
        os.makedirs(default_out_dir, exist_ok=True)
        md_files = glob.glob(os.path.join(target_dir, "*.md"))
    elif os.path.isfile(target):
        target_file = os.path.abspath(target)
        default_out_dir = PDFS_DIR
        if output_dest:
            destination = os.path.abspath(output_dest)
            if destination.lower().endswith(".pdf"):
                default_out_dir = os.path.dirname(destination)
            else:
                default_out_dir = destination
        os.makedirs(default_out_dir, exist_ok=True)
        md_files = [target_file]
    else:
        raise ValueError(f"Error: Target route '{target}' does not exist.")

    if not md_files:
        log.warning("No Markdown files found to convert.")
        return

    log.info(f"Found {len(md_files)} file(s). Starting PDF conversion...")

    failures: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            
            for md_path in md_files:
                file_name = os.path.basename(md_path)
                title_base = os.path.splitext(file_name)[0]
                
                if (
                    target is not None
                    and os.path.isfile(target)
                    and output_dest
                    and os.path.abspath(output_dest).lower().endswith(".pdf")
                ):
                    pdf_path = os.path.abspath(output_dest)
                else:
                    pdf_path = os.path.join(default_out_dir, f"{title_base}.pdf")

                os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
                base_dir = os.path.dirname(os.path.abspath(md_path))
                
                try:
                    log.info(f"Converting '{file_name}' to PDF...")
                    
                    with open(md_path, "r", encoding="utf-8") as f:
                        raw_content = f.read()
                    
                    # Preprocess content to sanitize links and standardise formatting
                    md_content = preprocess_markdown(raw_content)
                    
                    # Write the clean markdown back atomically to keep them in sync
                    if md_content != raw_content:
                        atomic_write_text(md_path, md_content)
                    
                    # Convert markdown to html, enabling tables and code blocks
                    html_body = markdown.markdown(md_content, extensions=['fenced_code', 'tables'])
                    
                    # Render inside our styled template
                    full_html = HTML_TEMPLATE.format(title=title_base.replace("_", " ").title(), content=html_body)
                    
                    # Inline all images (logo, screenshots, relative/absolute images) as Base64 Data URIs
                    full_html = inline_images(full_html, base_dir=base_dir)
                    
                    # Set page content
                    page.set_content(full_html)
                    
                    # Render to PDF using Chromium's engine without header/footer overlays
                    page.pdf(
                        path=pdf_path,
                        format="Letter",
                        print_background=True,
                        display_header_footer=False,
                        margin={"top": "1.0in", "bottom": "1.0in", "left": "1.0in", "right": "1.0in"}
                    )
                    log.info(f"✓ Saved PDF: {pdf_path}")
                    open_file_async(pdf_path)
                    
                except Exception as e:
                    failures.append(f"{file_name}: {e}")
                    log.error(f"✗ Error converting '{file_name}': {e}")

            if failures:
                raise RuntimeError(
                    f"{len(failures)} PDF conversion(s) failed: "
                    + "; ".join(failures[:3])
                )
            log.info("PDF conversion completed successfully!")
        finally:
            try:
                browser.close()
            except Exception:
                pass


def render_presentation_png(item, output_path=None):
    """
    Renders an assignment cover page / presentation sheet as a PNG image.
    Output defaults to the configured output directory.
    'item' dict keys: title, course_code, student_name, student_enrolment, due_date.
    Opens the PNG automatically after rendering.
    """
    from playwright.sync_api import sync_playwright

    os.makedirs(PRESENTATIONS_DIR, exist_ok=True)
    
    title = item.get("title", "Presentacion")
    course_code = item.get("course_code", "")
    student_name = item.get("student_name", STUDENT_NAME)
    student_enrolment = item.get("student_enrolment") or item.get("student_enrrolment") or STUDENT_ENROLMENT
    due_date = item.get("due_date", "Sin fecha límite")

    if not output_path:
        safe_title = sanitize_filename(title)
        output_path = os.path.join(PRESENTATIONS_DIR, f"{safe_title}.png")

    header_html = build_cover_page_html(
        course_code=course_code,
        title=title,
        student_name=student_name,
        student_enrolment=student_enrolment,
        due_date=due_date
    )

    full_html = HTML_TEMPLATE.format(title=title, content=header_html)
    full_html = inline_images(full_html)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 816, "height": 1056})
            page.set_content(full_html)
            page.locator(".cover-page").screenshot(path=output_path)
        finally:
            try:
                browser.close()
            except Exception:
                pass

    open_file_async(output_path)
    return output_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    target_route = sys.argv[1] if len(sys.argv) > 1 else None
    output_route = sys.argv[2] if len(sys.argv) > 2 else None
    try:
        convert_md_to_pdf(target=target_route, output_dest=output_route)
    except Exception as exc:
        print(f"Conversion failed: {exc}", file=sys.stderr)
        sys.exit(1)
