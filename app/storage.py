import json
import sqlite3
import uuid
from datetime import datetime, timezone

_SCHEMA = """
CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    subject TEXT NOT NULL,
    html_body TEXT NOT NULL,
    text_body TEXT,
    variables TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


class TemplateStore:
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.execute(_SCHEMA)

    def create(self, name, subject, html_body, text_body, variables) -> dict | None:
        """Insert a template. Returns None if the name is already taken."""
        record = {
            "id": str(uuid.uuid4()),
            "name": name,
            "subject": subject,
            "html_body": html_body,
            "text_body": text_body,
            "variables": variables,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO templates "
                    "(id, name, subject, html_body, text_body, variables, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        record["id"],
                        record["name"],
                        record["subject"],
                        record["html_body"],
                        record["text_body"],
                        json.dumps(variables),
                        record["created_at"],
                    ),
                )
        except sqlite3.IntegrityError:
            return None
        return record

    def get(self, template_id: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM templates WHERE id = ?", (template_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_all(self) -> list[dict]:
        rows = self._conn.execute("SELECT * FROM templates ORDER BY created_at").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def delete(self, template_id: str) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM templates WHERE id = ?", (template_id,))
        return cursor.rowcount > 0

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict:
        data = dict(row)
        data["variables"] = json.loads(data["variables"])
        return data
