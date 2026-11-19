import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg
from flask import Flask, Response, g, jsonify, request
from psycopg.rows import dict_row

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = BASE_DIR / "schema.sql"

MAX_NAME_LENGTH = 80
MAX_MESSAGE_LENGTH = 1000
SCHEMA_LOCK_ID = 20261118


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL environment variable is required")
    return url


def get_db() -> psycopg.Connection:
    if "db" not in g:
        g.db = psycopg.connect(database_url(), row_factory=dict_row)
    return g.db


def init_db() -> None:
    conn = psycopg.connect(database_url(), row_factory=dict_row)
    try:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK_ID,))
            schema = SCHEMA_PATH.read_text(encoding="utf-8")
            for statement in schema.split(";"):
                statement = statement.strip()
                if statement:
                    conn.execute(statement)
    finally:
        conn.close()


def close_db(_exception: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def serialize_message(row: dict[str, Any]) -> dict[str, Any]:
    created_at = row["created_at"]
    if isinstance(created_at, datetime):
        created_at = created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "id": row["id"],
        "name": row["name"],
        "message": row["message"],
        "createdAt": created_at,
    }


def create_app() -> Flask:
    app = Flask(__name__)
    app.teardown_appcontext(close_db)
    init_db()

    @app.get("/api/health")
    def health() -> Response:
        return jsonify({"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()})

    @app.get("/api/messages")
    def list_messages() -> Response:
        rows = get_db().execute(
            "SELECT id, name, message, created_at FROM messages ORDER BY id DESC"
        ).fetchall()
        return jsonify({"messages": [serialize_message(row) for row in rows]})

    @app.post("/api/messages")
    def create_message() -> tuple[Response, int]:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": "JSON body is required"}), 400

        name = payload.get("name")
        message = payload.get("message")
        if not isinstance(name, str) or not name.strip():
            return jsonify({"error": "name is required"}), 400
        if not isinstance(message, str) or not message.strip():
            return jsonify({"error": "message is required"}), 400

        name = name.strip()[:MAX_NAME_LENGTH]
        message = message.strip()[:MAX_MESSAGE_LENGTH]

        row = get_db().execute(
            "INSERT INTO messages (name, message) VALUES (%s, %s) "
            "RETURNING id, name, message, created_at",
            (name, message),
        ).fetchone()
        get_db().commit()
        return jsonify({"message": serialize_message(row)}), 201

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
