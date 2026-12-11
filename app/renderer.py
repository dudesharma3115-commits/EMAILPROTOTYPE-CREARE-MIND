"""Template safety checks and local-only rendering.

Templates use Jinja2 inside a sandbox. HTML output is auto-escaped so values
supplied at preview time cannot inject markup. Subject and plain-text bodies
are rendered without escaping, because they are not HTML.
"""

import re

from jinja2 import StrictUndefined, TemplateSyntaxError, meta
from jinja2.exceptions import SecurityError, UndefinedError
from jinja2.sandbox import SandboxedEnvironment

from .errors import ServiceError

_html_env = SandboxedEnvironment(autoescape=True, undefined=StrictUndefined)
_plain_env = SandboxedEnvironment(autoescape=False, undefined=StrictUndefined)

_FORBIDDEN_PATTERNS = [
    ("<script> tag", re.compile(r"<\s*/?\s*script\b", re.IGNORECASE)),
    ("<iframe> tag", re.compile(r"<\s*/?\s*iframe\b", re.IGNORECASE)),
    ("inline event handler", re.compile(r"<[^>]*\son[a-z]+\s*=", re.IGNORECASE)),
    ("javascript: URL", re.compile(r"javascript\s*:", re.IGNORECASE)),
]


def ensure_safe(sources: list[str]) -> None:
    """Reject templates that contain active content."""
    for source in sources:
        for label, pattern in _FORBIDDEN_PATTERNS:
            if pattern.search(source):
                raise ServiceError(
                    422, "UNSAFE_TEMPLATE", f"Template contains a forbidden {label}."
                )


def extract_variables(sources: list[str]) -> list[str]:
    """Return the sorted names of every variable the templates use. Also checks syntax."""
    names: set[str] = set()
    for source in sources:
        try:
            ast = _plain_env.parse(source)
        except TemplateSyntaxError as exc:
            raise ServiceError(
                422,
                "INVALID_TEMPLATE",
                f"Template syntax error on line {exc.lineno}: {exc.message}",
            )
        names |= meta.find_undeclared_variables(ast)
    return sorted(names)


def render(source: str | None, variables: dict[str, str], escape_html: bool) -> str | None:
    if source is None:
        return None
    env = _html_env if escape_html else _plain_env
    try:
        return env.from_string(source).render(**variables)
    except (UndefinedError, SecurityError) as exc:
        raise ServiceError(422, "RENDER_FAILED", str(exc))
