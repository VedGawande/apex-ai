"""Tests for lead capture validation, honeypot, rate limiting, and admin auth."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app.config import BASE_DIR, Settings
from app.database import get_leads
from app.main import create_app


def _make_test_settings(tmp_path: Path) -> Settings:
    return Settings(
        business_name="Test AI Academy",
        secret_key="test-secret-key-123",
        admin_password="super-secret-password",
        database_path=tmp_path / "test_leads.db",
        knowledge_base_path=BASE_DIR / "app" / "knowledge_base.json",
        gemini_api_key="",
        gemini_model="",
        gemini_model_fallbacks=[],
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="",
        smtp_password="",
        admin_email="",
    )


def test_valid_lead_saved(tmp_path: Path) -> None:
    """Valid lead payload returns 201 and persists the lead in SQLite."""
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/leads",
            json={
                "name": "Aarav Sharma",
                "email": "aarav@example.com",
                "phone": "+91 9876543210",
                "interest": "Applied AI & LLM Engineering",
                "message": "Looking for weekend cohort details.",
                "website": "",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["lead_id"] == 1

    leads = get_leads(settings.database_path)
    assert len(leads) == 1
    assert leads[0]["name"] == "Aarav Sharma"
    assert leads[0]["status"] == "new"


def test_invalid_lead_rejected(tmp_path: Path) -> None:
    """Invalid email, phone digit count, or short name returns 422 and saves nothing."""
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app) as client:
        bad_payloads = [
            {
                "name": "A",
                "email": "aarav@example.com",
                "phone": "9876543210",
                "interest": "Applied AI & LLM Engineering",
                "message": "",
            },
            {
                "name": "Aarav Sharma",
                "email": "not-an-email",
                "phone": "9876543210",
                "interest": "Applied AI & LLM Engineering",
                "message": "",
            },
            {
                "name": "Aarav Sharma",
                "email": "aarav@example.com",
                "phone": "12345",
                "interest": "Applied AI & LLM Engineering",
                "message": "",
            },
        ]
        for payload in bad_payloads:
            resp = client.post("/api/leads", json=payload)
            assert resp.status_code == 422

    assert get_leads(settings.database_path) == []


def test_honeypot_blocked(tmp_path: Path) -> None:
    """Non-empty hidden honeypot field rejects submission with 400."""
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/leads",
            json={
                "name": "Spam Bot",
                "email": "bot@example.com",
                "phone": "9876543210",
                "interest": "Applied AI & LLM Engineering",
                "message": "Buy cheap links",
                "website": "https://spam.example",
            },
        )
        assert response.status_code == 400

    assert get_leads(settings.database_path) == []


def test_rate_limit_enforced(tmp_path: Path) -> None:
    """More than 5 submissions from the same IP within an hour returns 429."""
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    valid_payload = {
        "name": "Rate Limited User",
        "email": "user@example.com",
        "phone": "9876543210",
        "interest": "Applied AI & LLM Engineering",
        "message": "Testing rate limit",
        "website": "",
    }

    with TestClient(app) as client:
        for _ in range(5):
            ok_resp = client.post("/api/leads", json=valid_payload)
            assert ok_resp.status_code == 201
        blocked_resp = client.post("/api/leads", json=valid_payload)
        assert blocked_resp.status_code == 429


def test_admin_routes_require_login_and_work_after_auth(tmp_path: Path) -> None:
    """All /api/admin/* endpoints return 401 without login and succeed after login."""
    settings = _make_test_settings(tmp_path)
    app = create_app(settings)

    protected_gets = [
        "/api/admin/stats",
        "/api/admin/leads",
        "/api/admin/leads/export",
        "/api/admin/chats",
        "/api/admin/automation-logs",
    ]

    with TestClient(app) as client:
        for path in protected_gets:
            assert client.get(path).status_code == 401
        assert client.patch("/api/admin/leads/1", json={"status": "contacted"}).status_code == 401

        # Create a lead before logging in
        create_resp = client.post(
            "/api/leads",
            json={
                "name": "Priya Nair",
                "email": "priya@example.com",
                "phone": "9876501234",
                "interest": "Full-Stack Data Science & Machine Learning",
                "message": "Please call after 5 PM.",
                "website": "",
            },
        )
        assert create_resp.status_code == 201

        # Wrong password returns 401
        bad_login = client.post(
            "/admin/login",
            data={"password": "wrong-password"},
            follow_redirects=False,
        )
        assert bad_login.status_code == 401

        # Correct password sets signed cookie and redirects to /admin
        good_login = client.post(
            "/admin/login",
            data={"password": "super-secret-password"},
            follow_redirects=False,
        )
        assert good_login.status_code == 303

        stats_resp = client.get("/api/admin/stats")
        assert stats_resp.status_code == 200
        assert stats_resp.json()["total_leads"] == 1

        patch_resp = client.patch("/api/admin/leads/1", json={"status": "contacted"})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["lead"]["status"] == "contacted"

        csv_resp = client.get("/api/admin/leads/export")
        assert csv_resp.status_code == 200
        assert "Priya Nair" in csv_resp.text
