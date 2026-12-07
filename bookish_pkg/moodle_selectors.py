"""
Centralized Moodle DOM selectors with fallback lists.

Moodle themes change over time. Keeping selector candidates in one place lets
Bookish try several equivalent locators before failing, and makes future
updates a one-file change.
"""

from __future__ import annotations

MOODLE_SELECTORS: dict[str, list[str]] = {
    "assignment_title": [
        "h1",
        "h2",
        ".page-header-headings h1",
        "[role='main'] h1",
    ],
    "course_breadcrumb": [
        "ol.breadcrumb li.breadcrumb-item a[href*='course/view.php?id=']",
        ".breadcrumb a[href*='course/view.php?id=']",
    ],
    "activity_dates": [
        ".activity-dates",
        "[data-region='activity-dates']",
    ],
    "description": [
        "#intro",
        ".activitydescription",
        ".no-overflow",
        ".generalbox",
        "[data-region='activity-description']",
    ],
    "submission_status": [
        ".submissionstatussubmitted",
        ".submissiongraded",
        "[data-region='submission-status']",
    ],
    "upload_button": [
        "button:has-text('Agregar entrega')",
        "input[value*='Agregar entrega']",
        "button:has-text('Editar entrega')",
        "input[value*='Editar entrega']",
        "button:has-text('Add submission')",
        "button:has-text('Edit submission')",
    ],
    "file_picker_add": [
        ".fp-btn-add a",
        ".fp-btn-add button",
        "[data-action='add-file']",
    ],
    "file_input": [
        "input[name='repo_upload_file']",
        "input[type='file']",
    ],
    "upload_file_button": [
        "button.fp-upload-btn",
        "button:has-text('Subir este archivo')",
        "button:has-text('Upload this file')",
    ],
    "overwrite_button": [
        ".fp-dlg button:has-text('Sobrescribir')",
        "button.fp-dlg-butoverwrite",
        "button:has-text('Overwrite')",
    ],
    "save_changes": [
        "#id_submitbutton",
        "input[value*='Guardar cambios']",
        "button:has-text('Guardar cambios')",
        "button:has-text('Save changes')",
    ],
    "login_email": [
        "input[type='email']",
        "input[name='loginfmt']",
    ],
    "login_password": [
        "input[type='password']",
        "input[name='passwd']",
    ],
    "login_submit": [
        "input[type='submit']",
        "button[type='submit']",
        "#idSIButton9",
    ],
    "native_username": ["input#username"],
    "native_password": ["input#password"],
    "native_login_button": ["#loginbtn"],
    "calendar_assignment_links": ['a[href*="mod/assign/view.php?id="]'],
    "event_name": [".eventname"],
}


def find_first(page, key: str, timeout: int = 0):
    """Return the first locator in ``key``'s fallback list that exists."""
    for selector in MOODLE_SELECTORS.get(key, []):
        try:
            locator = page.locator(selector)
            if locator.count() > 0:
                return locator.first
        except Exception:
            continue
    return None


def find_all(page, key: str):
    """Return all locators matching the first selector that yields results."""
    for selector in MOODLE_SELECTORS.get(key, []):
        try:
            locator = page.locator(selector)
            if locator.count() > 0:
                return locator.all()
        except Exception:
            continue
    return []
