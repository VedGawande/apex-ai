"""SQLite persistence layer using parameterized queries only."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any, Iterator


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_today_prefix() -> str:
    """Return today's UTC date prefix (YYYY-MM-DD) for daily stats queries."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@contextmanager
def get_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with Row mapping and foreign keys enabled."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    """Create database directory and tables on startup if they do not exist."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT NOT NULL,
                interest TEXT NOT NULL,
                message TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new', 'contacted', 'closed')),
                source TEXT NOT NULL DEFAULT 'web_form',
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                user_message TEXT NOT NULL,
                bot_reply TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS automation_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_id INTEGER NOT NULL,
                step TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('success', 'failed', 'skipped')),
                detail TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (lead_id) REFERENCES leads(id) ON DELETE CASCADE
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chat_logs_session ON chat_logs(session_id, id);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_leads_status_created ON leads(status, created_at);"
        )


def create_lead(
    db_path: Path,
    *,
    name: str,
    email: str,
    phone: str,
    interest: str,
    message: str,
    source: str = "web_form",
) -> dict[str, Any]:
    """Insert a new lead row and return the stored record."""
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO leads (name, email, phone, interest, message, status, source, created_at)
            VALUES (?, ?, ?, ?, ?, 'new', ?, ?);
            """,
            (name, email, phone, interest, message, source, created_at),
        )
        lead_id = int(cursor.lastrowid)
        row = conn.execute("SELECT * FROM leads WHERE id = ?;", (lead_id,)).fetchone()
    return dict(row)


def get_leads(
    db_path: Path,
    *,
    search: str = "",
    status: str = "",
) -> list[dict[str, Any]]:
    """Fetch leads ordered newest-first, with optional search and status filter."""
    clauses: list[str] = []
    params: list[Any] = []

    if status and status in {"new", "contacted", "closed"}:
        clauses.append("status = ?")
        params.append(status)

    cleaned_search = search.strip()
    if cleaned_search:
        like_term = f"%{cleaned_search}%"
        clauses.append("(name LIKE ? OR email LIKE ? OR phone LIKE ? OR interest LIKE ?)")
        params.extend([like_term, like_term, like_term, like_term])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"SELECT * FROM leads {where_sql} ORDER BY id DESC;"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def get_lead_by_id(db_path: Path, lead_id: int) -> dict[str, Any] | None:
    """Return a single lead by primary key, or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM leads WHERE id = ?;", (lead_id,)).fetchone()
    return dict(row) if row else None


def update_lead_status(db_path: Path, lead_id: int, status: str) -> dict[str, Any] | None:
    """Update a lead's status and return the updated row, or None if missing."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE leads SET status = ? WHERE id = ?;",
            (status, lead_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM leads WHERE id = ?;", (lead_id,)).fetchone()
    return dict(row) if row else None


def log_chat(
    db_path: Path,
    *,
    session_id: str,
    user_message: str,
    bot_reply: str,
    source: str,
) -> dict[str, Any]:
    """Persist a single user-assistant chat exchange."""
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO chat_logs (session_id, user_message, bot_reply, source, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (session_id, user_message, bot_reply, source, created_at),
        )
        chat_id = int(cursor.lastrowid)
        row = conn.execute("SELECT * FROM chat_logs WHERE id = ?;", (chat_id,)).fetchone()
    return dict(row)


def get_recent_chat_messages(
    db_path: Path,
    session_id: str,
    max_messages: int = 6,
) -> list[dict[str, str]]:
    """Return up to the last max_messages (user/assistant turns) for a session."""
    # Each chat_logs row stores 1 user message and 1 bot reply (2 messages).
    row_limit = max(1, max_messages // 2)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT user_message, bot_reply
            FROM chat_logs
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?;
            """,
            (session_id, row_limit),
        ).fetchall()

    messages: list[dict[str, str]] = []
    for row in reversed(rows):
        messages.append({"role": "user", "text": row["user_message"]})
        messages.append({"role": "model", "text": row["bot_reply"]})
    return messages[-max_messages:]


def get_chat_logs(db_path: Path, limit: int = 200) -> list[dict[str, Any]]:
    """Return recent chat logs newest-first for the admin dashboard."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM chat_logs ORDER BY id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def log_automation_step(
    db_path: Path,
    *,
    lead_id: int,
    step: str,
    status: str,
    detail: str,
) -> dict[str, Any]:
    """Record the outcome of one workflow step in automation_logs."""
    created_at = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO automation_logs (lead_id, step, status, detail, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (lead_id, step, status, detail, created_at),
        )
        log_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM automation_logs WHERE id = ?;", (log_id,)
        ).fetchone()
    return dict(row)


def get_automation_logs(db_path: Path, limit: int = 200) -> list[dict[str, Any]]:
    """Return recent automation logs joined with lead name/email newest-first."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                a.id,
                a.lead_id,
                l.name AS lead_name,
                l.email AS lead_email,
                a.step,
                a.status,
                a.detail,
                a.created_at
            FROM automation_logs a
            LEFT JOIN leads l ON l.id = a.lead_id
            ORDER BY a.id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_dashboard_stats(db_path: Path) -> dict[str, int]:
    """Compute top-level KPI metrics for the admin dashboard."""
    today_prefix = f"{utc_today_prefix()}%"
    with get_connection(db_path) as conn:
        total_leads = conn.execute("SELECT COUNT(*) FROM leads;").fetchone()[0]
        new_leads = conn.execute(
            "SELECT COUNT(*) FROM leads WHERE status = 'new';"
        ).fetchone()[0]
        leads_today = conn.execute(
            "SELECT COUNT(*) FROM leads WHERE created_at LIKE ?;",
            (today_prefix,),
        ).fetchone()[0]
        total_chats = conn.execute("SELECT COUNT(*) FROM chat_logs;").fetchone()[0]

    return {
        "total_leads": int(total_leads),
        "new_leads": int(new_leads),
        "leads_today": int(leads_today),
        "total_chats": int(total_chats),
    }
