import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

VALID = {
    "name": "welcome",
    "subject": "Welcome, {{ first_name }}!",
    "html_body": "<h1>Hi {{ first_name }}</h1><p>Your plan: {{ plan }}</p>",
    "text_body": "Hi {{ first_name }}, your plan is {{ plan }}.",
}


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_path=str(tmp_path / "test.db"), max_template_bytes=5000)
    return TestClient(create_app(settings))


def create(client, **overrides):
    payload = {**VALID, **overrides}
    return client.post("/templates", json=payload)


# ---- Success cases ----

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_root_points_to_docs(client):
    body = client.get("/").json()
    assert body["docs"] == "/docs"


def test_favicon_returns_no_content(client):
    assert client.get("/favicon.ico").status_code == 204


def test_create_returns_detected_variables(client):
    response = create(client)
    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "welcome"
    assert body["variables"] == ["first_name", "plan"]


def test_list_and_get_template(client):
    template_id = create(client).json()["id"]
    assert len(client.get("/templates").json()["templates"]) == 1
    assert client.get(f"/templates/{template_id}").status_code == 200


def test_preview_renders_all_parts(client):
    template_id = create(client).json()["id"]
    response = client.post(
        f"/templates/{template_id}/preview",
        json={"variables": {"first_name": "Asha", "plan": "Pro"}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["subject"] == "Welcome, Asha!"
    assert "<p>Your plan: Pro</p>" in body["html"]
    assert body["text"] == "Hi Asha, your plan is Pro."
    assert "Nothing was sent" in body["note"]


def test_delete_template(client):
    template_id = create(client).json()["id"]
    assert client.delete(f"/templates/{template_id}").status_code == 204
    assert client.get(f"/templates/{template_id}").status_code == 404


def test_template_without_text_body(client):
    response = create(client, name="html-only", text_body=None)
    template_id = response.json()["id"]
    preview = client.post(
        f"/templates/{template_id}/preview",
        json={"variables": {"first_name": "A", "plan": "B"}},
    ).json()
    assert preview["text"] is None


# ---- Invalid requests ----

def test_invalid_name_is_rejected(client):
    response = create(client, name="Bad Name!")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_missing_required_field_is_rejected(client):
    response = client.post("/templates", json={"name": "x"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_script_tag_is_rejected(client):
    response = create(client, html_body="<p>hi</p><script>alert(1)</script>")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSAFE_TEMPLATE"


def test_event_handler_is_rejected(client):
    response = create(client, html_body='<img src="x" onerror="steal()">')
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSAFE_TEMPLATE"


def test_multiline_subject_is_rejected(client):
    response = create(client, subject="Hello\nBcc: someone@example.com")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_SUBJECT"


def test_syntax_error_is_rejected(client):
    response = create(client, html_body="<p>{{ first_name </p>")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_TEMPLATE"


def test_unknown_template_returns_404(client):
    assert client.get("/templates/does-not-exist").status_code == 404
    assert client.delete("/templates/does-not-exist").status_code == 404
    response = client.post("/templates/does-not-exist/preview", json={"variables": {}})
    assert response.status_code == 404


# ---- Business rules and repeated requests ----

def test_duplicate_name_conflicts_and_does_not_duplicate(client):
    assert create(client).status_code == 201
    second = create(client)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "TEMPLATE_EXISTS"
    assert len(client.get("/templates").json()["templates"]) == 1


def test_preview_requires_all_variables(client):
    template_id = create(client).json()["id"]
    response = client.post(
        f"/templates/{template_id}/preview", json={"variables": {"first_name": "Asha"}}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "MISSING_VARIABLES"
    assert error["details"]["missing"] == ["plan"]


def test_preview_escapes_html_in_html_body(client):
    template_id = create(client).json()["id"]
    response = client.post(
        f"/templates/{template_id}/preview",
        json={"variables": {"first_name": "<b>x</b>", "plan": "Pro"}},
    )
    html = response.json()["html"]
    assert "&lt;b&gt;x&lt;/b&gt;" in html
    assert "<b>x</b>" not in html


def test_preview_does_not_escape_subject(client):
    template_id = create(client).json()["id"]
    response = client.post(
        f"/templates/{template_id}/preview",
        json={"variables": {"first_name": "O'Brien", "plan": "Pro"}},
    )
    assert response.json()["subject"] == "Welcome, O'Brien!"


def test_preview_rejects_overlong_variable(client):
    template_id = create(client).json()["id"]
    response = client.post(
        f"/templates/{template_id}/preview",
        json={"variables": {"first_name": "a" * 1001, "plan": "Pro"}},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VARIABLE_TOO_LONG"


def test_repeated_preview_is_identical(client):
    template_id = create(client).json()["id"]
    payload = {"variables": {"first_name": "Asha", "plan": "Pro"}}
    first = client.post(f"/templates/{template_id}/preview", json=payload).json()
    second = client.post(f"/templates/{template_id}/preview", json=payload).json()
    assert first == second


# ---- Boundary cases ----

def test_template_at_size_limit_is_accepted(tmp_path):
    settings = Settings(database_path=str(tmp_path / "b.db"), max_template_bytes=200)
    client = TestClient(create_app(settings))
    # subject "Hi" is 2 bytes, so an html_body of 198 bytes totals exactly 200
    response = client.post(
        "/templates",
        json={"name": "edge", "subject": "Hi", "html_body": "x" * 198},
    )
    assert response.status_code == 201


def test_template_over_size_limit_is_rejected(tmp_path):
    settings = Settings(database_path=str(tmp_path / "b.db"), max_template_bytes=50)
    client = TestClient(create_app(settings))
    response = client.post(
        "/templates",
        json={"name": "big", "subject": "Hi", "html_body": "x" * 100},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "TEMPLATE_TOO_LARGE"


def test_name_at_max_length_is_accepted(client):
    response = create(client, name="a" * 64)
    assert response.status_code == 201


def test_name_over_max_length_is_rejected(client):
    response = create(client, name="a" * 65)
    assert response.status_code == 422
