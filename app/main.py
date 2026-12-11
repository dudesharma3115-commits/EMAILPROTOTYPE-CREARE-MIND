from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .config import Settings, load_settings
from .errors import ServiceError
from .renderer import ensure_safe, extract_variables, render
from .schemas import PreviewRequest, TemplateCreate
from .storage import TemplateStore

MAX_VARIABLE_CHARS = 1000


def _error_response(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    body = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


def _public(record: dict) -> dict:
    keys = ("id", "name", "subject", "html_body", "text_body", "variables", "created_at")
    return {k: record[k] for k in keys}


def _byte_size(*parts: str | None) -> int:
    return sum(len(p.encode("utf-8")) for p in parts if p)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = TemplateStore(settings.database_path)

    app = FastAPI(
        title="Email Template Service",
        version="1.0.0",
        description="Creates safe email templates and renders them to a local preview. Nothing is ever sent.",
    )

    @app.exception_handler(ServiceError)
    async def handle_service_error(request, exc: ServiceError):
        return _error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in err["loc"][1:]), "problem": err["msg"]}
            for err in exc.errors()
        ]
        return _error_response(422, "VALIDATION_ERROR", "Request body is invalid.", details)

    @app.get("/")
    def root():
        return {
            "service": "Email Template Service",
            "docs": "/docs",
            "health": "/health",
            "note": "Local preview only. Nothing is sent.",
        }

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/templates", status_code=201)
    def create_template(payload: TemplateCreate):
        # Business rule: the subject is a single line, so it cannot inject email headers.
        if "\n" in payload.subject or "\r" in payload.subject:
            raise ServiceError(422, "INVALID_SUBJECT", "Subject must be a single line.")

        size = _byte_size(payload.subject, payload.html_body, payload.text_body)
        if size > settings.max_template_bytes:
            raise ServiceError(
                413,
                "TEMPLATE_TOO_LARGE",
                f"Template is {size} bytes; the limit is {settings.max_template_bytes}.",
            )

        sources = [payload.subject, payload.html_body]
        if payload.text_body:
            sources.append(payload.text_body)
        ensure_safe(sources)
        variables = extract_variables(sources)

        record = store.create(
            name=payload.name,
            subject=payload.subject,
            html_body=payload.html_body,
            text_body=payload.text_body,
            variables=variables,
        )
        if record is None:
            # Business rule: names are unique. A repeated create does not make a duplicate.
            raise ServiceError(409, "TEMPLATE_EXISTS", f"A template named '{payload.name}' already exists.")
        return _public(record)

    @app.get("/templates")
    def list_templates():
        return {"templates": [_public(r) for r in store.list_all()]}

    @app.get("/templates/{template_id}")
    def get_template(template_id: str):
        record = store.get(template_id)
        if record is None:
            raise ServiceError(404, "TEMPLATE_NOT_FOUND", "No template with that id.")
        return _public(record)

    @app.delete("/templates/{template_id}", status_code=204)
    def delete_template(template_id: str):
        if not store.delete(template_id):
            raise ServiceError(404, "TEMPLATE_NOT_FOUND", "No template with that id.")
        return Response(status_code=204)

    @app.post("/templates/{template_id}/preview")
    def preview_template(template_id: str, payload: PreviewRequest):
        record = store.get(template_id)
        if record is None:
            raise ServiceError(404, "TEMPLATE_NOT_FOUND", "No template with that id.")

        # Business rule: every variable the template uses must be supplied.
        missing = sorted(set(record["variables"]) - set(payload.variables))
        if missing:
            raise ServiceError(422, "MISSING_VARIABLES", "Required variables are missing.", {"missing": missing})

        too_long = sorted(k for k, v in payload.variables.items() if len(v) > MAX_VARIABLE_CHARS)
        if too_long:
            raise ServiceError(
                422,
                "VARIABLE_TOO_LONG",
                f"Variable values must be at most {MAX_VARIABLE_CHARS} characters.",
                {"variables": too_long},
            )

        values = payload.variables
        return {
            "template_id": record["id"],
            "subject": render(record["subject"], values, escape_html=False),
            "html": render(record["html_body"], values, escape_html=True),
            "text": render(record["text_body"], values, escape_html=False),
            "note": "Local preview only. Nothing was sent.",
        }

    return app
