import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import warnings

# Suppress external library deprecation and runtime warnings that corrupt curses TUI
warnings.filterwarnings("ignore")

from bookish_pkg.config import DEFAULT_GEMINI_MODEL
from bookish_pkg.tui.suspend import suspend_curses

log = logging.getLogger(__name__)


DEFAULT_SYSTEM_INSTRUCTION = (
    "Actúas como un estudiante universitario de ingeniería de software que escribe "
    "un trabajo académico de forma natural y personal. Aplica estas reglas a menos que te pongan una excepción:\n"
    "1. Usa un tono directo y ligeramente conversacional, como si explicaras el tema a un compañero de clase inteligente — no a un tribunal. Evita saludos inmaduros o informales infantiles como 'Hola profe', 'Hola profesor' o '¡Qué onda a todos!'. Mantén la seriedad e identidad de un joven estudiante universitario.\n"
    "2. Varía el largo de las oraciones deliberadamente: alterna frases cortas con otras más largas. Evita que todas las oraciones tengan una estructura similar.\n"
    "3. Empieza algunos párrafos con conectores poco formales o reflexivos (pero úsalos de forma medida, no en todos): 'Lo interesante aquí es...', 'Vale la pena notar que...', 'En la práctica, esto significa...', 'Dicho de otro modo...'.\n"
    "4. Evita palabras y frases de IA típicas como: 'en resumen', 'es importante destacar', 'en el ámbito de', 'cabe mencionar', 'sin lugar a dudas', 'en conclusión podemos afirmar', 'a lo largo de este trabajo', 'en conclusión'. Si las detectas, cámbialas por algo más natural.\n"
    "5. No sobreexpliques. Si algo es obvio en contexto, confía en que el lector lo entiende.\n"
    "6. Usa vocabulario apropiado para el nivel universitario, pero sin palabras rebuscadas que nadie usaría al hablar.\n"
    "7. Evita el uso de listas (viñetas/bullet points o listas numeradas) cuando redactes explicaciones, investigaciones o ensayos. Los humanos normalmente estructuran sus explicaciones usando párrafos fluidos y conectados. Usa listas únicamente si la asignación las pide de forma explícita o para enumerar elementos técnicos muy específicos (como pasos de un algoritmo o ejemplos de código).\n"
    "8. ANÁLISIS MULTIMODAL DE ESQUEMAS Y CIRCUITOS: Si la asignación incluye imágenes, diagramas, esquemas eléctricos o capturas, analízalos visualmente antes de redactar. Identifica componentes, valores y conexiones, y usa esa información para resolver cálculos y explicar el funcionamiento sin inventar datos.\n"
)


def build_default_prompt_buffer(item):
    """
    Builds the pre-filled prompt buffer for nvim editing.
    Includes the default system instruction (persona/rules) and task prompt.
    """
    description = str(item.get("description") or "").strip()
    default_prompt = (
        f"Desarrolla el entregable universitario basándote exactamente en las instrucciones de la asignación. "
        f"Instrucciones:\n{description}"
    )

    return (
        f"# ==============================================================================\n"
        f"# INSTRUCCIONES DEL SISTEMA / ROL DE IA\n"
        f"# (Modifica las reglas de estilo o rol de la IA según la asignatura/situación)\n"
        f"# ==============================================================================\n"
        f"{DEFAULT_SYSTEM_INSTRUCTION.strip()}\n\n"
        f"# ==============================================================================\n"
        f"# PROMPT Y CONTEXTO DE LA TAREA\n"
        f"# (Instrucciones específicas, preguntas a responder y contexto de Moodle)\n"
        f"# ==============================================================================\n"
        f"{default_prompt.strip()}\n\n"
        f"# ==============================================================================\n"
        f"# INSTRUCCIONES ADICIONALES DEL ESTUDIANTE\n"
        f"# (Escribe aquí cualquier indicación extra, o modifica el texto de arriba)\n"
        f"# ==============================================================================\n"
    )


def parse_prompt_buffer(text):
    """
    Parses the edited buffer into (system_instruction, prompt).
    """
    prompt_marker = "# PROMPT Y CONTEXTO DE LA TAREA"
    extra_marker = "# INSTRUCCIONES ADICIONALES DEL ESTUDIANTE"

    if prompt_marker in text:
        parts = text.split(prompt_marker, 1)
        sys_part = parts[0]
        prompt_part = parts[1]

        clean_sys_lines = [
            l for l in sys_part.splitlines()
            if not l.startswith("# ===")
            and not l.startswith("# INSTRUCCIONES DEL SISTEMA")
            and not l.startswith("# (Modifica las reglas")
        ]
        system_instruction = "\n".join(clean_sys_lines).strip()

        if extra_marker in prompt_part:
            p_subparts = prompt_part.split(extra_marker, 1)
            clean_p = [
                l for l in p_subparts[0].splitlines()
                if not l.startswith("# ===")
                and not l.startswith("# (Instrucciones específicas")
            ]
            clean_extra = [
                l for l in p_subparts[1].splitlines()
                if not l.startswith("# ===")
                and not l.startswith("# (Escribe aquí")
            ]
            prompt = "\n".join(clean_p).strip()
            extra = "\n".join(clean_extra).strip()
            if extra:
                prompt += f"\n\nInstrucciones/Detalles Adicionales del Estudiante (CRÍTICO):\n{extra}"
        else:
            clean_p = [
                l for l in prompt_part.splitlines()
                if not l.startswith("# ===")
                and not l.startswith("# (Instrucciones específicas")
            ]
            prompt = "\n".join(clean_p).strip()

        return system_instruction, prompt

    return DEFAULT_SYSTEM_INSTRUCTION, text.strip()


def open_prompt_editor(stdscr, item):
    """
    Opens nvim with the default prompt pre-filled in the buffer.
    Allows user to customize system instruction, task prompt, or additional info.
    Returns the edited text, or None if aborted (:cq).
    """
    editor = "nvim" if shutil.which("nvim") else (os.environ.get("EDITOR") or os.environ.get("VISUAL") or "vim")
    initial_content = build_default_prompt_buffer(item)

    with tempfile.NamedTemporaryFile(suffix=".md", prefix="bookish_prompt_", mode="w+", delete=False, encoding="utf-8") as tf:
        tf.write(initial_content)
        temp_path = tf.name

    result = None
    try:
        with suspend_curses(stdscr):
            proc = subprocess.run([editor, temp_path])
        if proc.returncode == 0:
            with open(temp_path, "r", encoding="utf-8") as f:
                result = f.read().strip()
    except Exception as e:
        log.error(f"Error opening prompt editor: {e}")
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

    return result


SUPPORTED_IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}


def _image_mime_type(path: str) -> str | None:
    return SUPPORTED_IMAGE_MIME_TYPES.get(os.path.splitext(path)[1].lower())


def build_generation_request(
    title,
    description,
    course_code,
    course_name,
    due_date,
    additional_info="",
    custom_prompt=None,
):
    """Return the ``(system_instruction, prompt)`` pair for any provider."""
    if custom_prompt:
        return parse_prompt_buffer(custom_prompt)

    course_display = f"{course_code} {course_name}".strip() or "Unknown Course"
    prompt = (
        f"Desarrolla el entregable universitario basándote exactamente en las instrucciones de la asignación. "
        f"Para cada punto o pregunta solicitada en las instrucciones de Moodle, no te limites a una definición simple; "
        f"desarrolla explicaciones amplias de al menos 2 o 3 párrafos completos por punto, analizando sus fundamentos, "
        f"ejemplos de aplicación práctica y consideraciones técnicas. El objetivo es producir un reporte formal.\n\n"
        f"Contexto del Entregable:\n"
        f"- Asignatura: {course_display}\n"
        f"- Fecha de Vencimiento: {due_date}\n\n"
        f"Título: {title}\n\n"
        f"Instrucciones de Moodle:\n{description}"
    )
    if additional_info:
        prompt += (
            "\n\nInstrucciones/Detalles Adicionales del Estudiante (CRÍTICO):\n"
            f"{additional_info}"
        )
    return DEFAULT_SYSTEM_INSTRUCTION, prompt


def _read_existing_images(image_paths: list[str] | None) -> list[tuple[str, bytes]]:
    images: list[tuple[str, bytes]] = []
    for img_path in image_paths or []:
        if not (img_path and os.path.exists(img_path) and os.path.isfile(img_path)):
            continue
        mime_type = _image_mime_type(img_path)
        if mime_type is None:
            log.warning(
                "Skipping unsupported image format for AI request: %s",
                img_path,
            )
            continue
        try:
            with open(img_path, "rb") as img_f:
                img_bytes = img_f.read()
            if img_bytes:
                images.append((mime_type, img_bytes))
        except Exception as img_err:
            log.warning(
                "Error reading image '%s' for multimodal prompt: %s",
                img_path,
                img_err,
            )
    return images


def build_opencode_messages(
    title,
    description,
    course_code,
    course_name,
    due_date,
    additional_info="",
    custom_prompt=None,
    image_paths: list[str] | None = None,
) -> list[dict]:
    """Build OpenAI-compatible messages for OpenCode Go."""
    import base64

    system_instruction, prompt = build_generation_request(
        title,
        description,
        course_code,
        course_name,
        due_date,
        additional_info=additional_info,
        custom_prompt=custom_prompt,
    )

    parts: list[dict] = [{"type": "text", "text": prompt}]
    for mime_type, img_bytes in _read_existing_images(image_paths):
        encoded = base64.b64encode(img_bytes).decode("ascii")
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
            }
        )

    return [
        {"role": "system", "content": system_instruction},
        {"role": "user", "content": parts},
    ]


def generate_assignment_draft_opencode(
    title,
    description,
    course_code,
    course_name,
    due_date,
    additional_info="",
    custom_prompt=None,
    image_paths: list[str] | None = None,
    model: str | None = None,
) -> str:
    """Generate a draft through the OpenCode Go OpenAI-compatible API."""
    import hashlib

    import httpx

    from bookish_pkg.config import (
        AI_TIMEOUT,
        OPENCODE_API_BASE,
        OPENCODE_API_KEY,
        OPENCODE_MODEL,
    )

    if not OPENCODE_API_KEY:
        raise RuntimeError(
            "OPENCODE_API_KEY no está configurada para el proveedor OpenCode Go."
        )

    messages = build_opencode_messages(
        title,
        description,
        course_code,
        course_name,
        due_date,
        additional_info=additional_info,
        custom_prompt=custom_prompt,
        image_paths=image_paths,
    )
    session_id = "ses_bookish_" + hashlib.sha1(
        f"{title}|{due_date}".encode("utf-8")
    ).hexdigest()[:24]

    payload = {
        "model": model or OPENCODE_MODEL,
        "messages": messages,
        "temperature": 0.7,
    }
    headers = {
        "Authorization": f"Bearer {OPENCODE_API_KEY}",
        "Content-Type": "application/json",
        "User-Agent": "bookish/2.0",
        "x-opencode-session": session_id,
    }
    url = f"{OPENCODE_API_BASE}/chat/completions"

    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=AI_TIMEOUT,
            )
        except httpx.HTTPError as exc:
            if attempt < max_retries - 1:
                delay = 2 * (2 ** attempt)
                log.warning(
                    "OpenCode Go network error (%s). Retrying in %ss...",
                    exc,
                    delay,
                )
                time.sleep(delay)
                continue
            raise RuntimeError(
                f"No se pudo conectar con OpenCode Go: {exc}"
            ) from exc

        if response.status_code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
            delay = 2 * (2 ** attempt)
            log.warning(
                "OpenCode Go responded %s. Retrying in %ss...",
                response.status_code,
                delay,
            )
            time.sleep(delay)
            continue

        if response.status_code >= 400:
            body = response.text[:500]
            raise RuntimeError(
                f"OpenCode Go HTTP {response.status_code}: {body}"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError(
                "OpenCode Go returned invalid JSON."
            ) from exc
        usage = data.get("usage")
        if usage:
            log.info("OpenCode Go usage: %s", usage)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"OpenCode Go returned no choices: {data}")
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        if not content:
            raise RuntimeError(
                "OpenCode Go returned an empty response."
            )
        return content.strip()

    raise RuntimeError("OpenCode Go failed after retries.")


def generate_assignment_draft(
    client,
    title,
    description,
    course_code,
    course_name,
    due_date,
    additional_info="",
    custom_prompt=None,
    image_paths: list[str] = None,
):
    from google.genai import types

    system_instruction, prompt = build_generation_request(
        title,
        description,
        course_code,
        course_name,
        due_date,
        additional_info=additional_info,
        custom_prompt=custom_prompt,
    )

    contents = [prompt]
    for mime_type, img_bytes in _read_existing_images(image_paths):
        try:
            contents.append(
                types.Part.from_bytes(data=img_bytes, mime_type=mime_type)
            )
        except Exception as img_err:
            log.warning("Error creating Gemini image part: %s", img_err)

    max_retries = 3
    base_delay = 2
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=DEFAULT_GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=0.7,
                )
            )
            return response.text
        except Exception as e:
            err_msg = str(e).upper()
            is_transient = "503" in err_msg or "429" in err_msg or "UNAVAILABLE" in err_msg or "RESOURCE_EXHAUSTED" in err_msg
            if is_transient and attempt < max_retries - 1:
                delay = base_delay * (2 ** attempt)
                log.warning(f"Warning: Model is busy/overloaded ({e}). Retrying in {delay} seconds (attempt {attempt + 1}/{max_retries})...")
                time.sleep(delay)
            else:
                raise e


def generate_assignment_draft_auto(
    title,
    description,
    course_code,
    course_name,
    due_date,
    additional_info="",
    custom_prompt=None,
    image_paths: list[str] | None = None,
) -> str:
    """Generate a draft using the provider selected in config."""
    from bookish_pkg.config import (
        AI_PROVIDER,
        MULTIMODAL_PROVIDER,
        OPENCODE_MULTIMODAL_MODEL,
    )

    images = [
        path
        for path in (image_paths or [])
        if path and os.path.isfile(path) and _image_mime_type(path)
    ]
    use_gemini_for_images = (
        bool(images)
        and MULTIMODAL_PROVIDER == "gemini"
        and bool(os.environ.get("GEMINI_API_KEY"))
    )

    if AI_PROVIDER == "opencode" and not use_gemini_for_images:
        model = OPENCODE_MULTIMODAL_MODEL if images else None
        if images:
            log.info(
                "Assignment has %s image(s); using OpenCode multimodal model %s.",
                len(images),
                model,
            )
        return generate_assignment_draft_opencode(
            title,
            description,
            course_code,
            course_name,
            due_date,
            additional_info=additional_info,
            custom_prompt=custom_prompt,
            image_paths=images,
            model=model,
        )

    if use_gemini_for_images:
        log.info(
            "Assignment has %s image(s); routing to Gemini for multimodal analysis.",
            len(images),
        )

    import google.genai as genai

    return generate_assignment_draft(
        genai.Client(),
        title,
        description,
        course_code,
        course_name,
        due_date,
        additional_info=additional_info,
        custom_prompt=custom_prompt,
        image_paths=images,
    )


def format_description_for_tui(raw_description):
    pattern = r'\[INICIO ADJUNTO:\s*([^\]]+?)\s*\|\s*(\d+)\s*líneas\][\s\S]*?\[FIN ADJUNTO:[^\]]*\]'
    def _replace(match):
        filename = match.group(1).strip()
        lines = match.group(2).strip()
        return f"\n[Adjunto: {filename} ({lines} líneas extraídas) -- Ctrl+O para expandir]\n"
    return re.sub(pattern, _replace, raw_description)


def _extract_attachment_blocks(raw_description):
    """
    Pulls out all raw attachment text blocks from the description.
    Returns a list of (filename, text) tuples.
    """
    pattern = r'\[INICIO ADJUNTO:\s*([^\]]+?)\s*\|\s*\d+\s*líneas\]([\s\S]*?)\[FIN ADJUNTO:[^\]]*\]'
    results = []
    for match in re.finditer(pattern, raw_description):
        filename = match.group(1).strip()
        text = match.group(2).strip()
        if text:
            results.append((filename, text))
    return results


def _has_attachments(raw_description):
    """Returns True if the raw description contains at least one attachment block."""
    return "[INICIO ADJUNTO:" in raw_description
