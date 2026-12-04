"""Tests for the lead automation workflow and automation_logs persistence."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
import httpx

from app import automation
from app.config import BASE_DIR, Settings
from app.database import get_automation_logs, get_leads
from app.main import create_app


def _make_auto_settings(
    tmp_path: Path,
    *,
    smtp_user: str = "",
    smtp_password: str = "",
    admin_email: str = "",
) -> Settings:
    return Settings(
        business_name="Test AI Academy",
        secret_key="test-secret-key-123",
        admin_password="super-secret-password",
        database_path=tmp_path / "test_auto.db",
        knowledge_base_path=BASE_DIR / "app" / "knowledge_base.json",
        gemini_api_key="",
        gemini_model="",
        gemini_model_fallbacks=[],
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user=smtp_user,
        smtp_password=smtp_password,
        admin_email=admin_email,
    )


def test_automation_logs_created_when_smtp_not_configured(tmp_path: Path) -> None:
    """Unconfigured SMTP skips email steps gracefully and records audit logs."""
    settings = _make_auto_settings(tmp_path)
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/leads",
            json={
                "name": "Rohan Kulkarni",
                "email": "rohan@example.com",
                "phone": "9876543210",
                "interest": "AI Business Process & Workflow Automation",
                "message": "Want details on upcoming batch.",
                "website": "",
            },
        )
        assert response.status_code == 201

    logs = get_automation_logs(settings.database_path)
    by_step = {entry["step"]: entry for entry in logs}
    assert by_step["save_lead"]["status"] == "success"
    assert by_step["notify_admin"]["status"] == "skipped"
    assert by_step["send_confirmation"]["status"] == "skipped"


def test_failed_email_step_does_not_block_next_step_or_lose_lead(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """If notify_admin fails, send_confirmation still runs and lead remains saved."""
    settings = _make_auto_settings(
        tmp_path,
        smtp_user="sender@example.com",
        smtp_password="app-password",
        admin_email="admin@example.com",
    )
    app = create_app(settings)

    sent_recipients: list[str] = []

    def flaky_smtp(cfg: Settings, *, to_email: str, subject: str, body: str) -> None:
        if to_email == "admin@example.com":
            raise RuntimeError("Simulated SMTP failure for admin notification")
        sent_recipients.append(to_email)

    monkeypatch.setattr(automation, "_send_smtp_email", flaky_smtp)

    with TestClient(app) as client:
        response = client.post(
            "/api/leads",
            json={
                "name": "Meera Joshi",
                "email": "meera@example.com",
                "phone": "9123456789",
                "interest": "Applied AI & LLM Engineering",
                "message": "Calling back tomorrow.",
                "website": "",
            },
        )
        assert response.status_code == 201

    leads = get_leads(settings.database_path)
    assert len(leads) == 1
    assert sent_recipients == ["meera@example.com"]

    logs = get_automation_logs(settings.database_path)
    by_step = {entry["step"]: entry for entry in logs}
    assert by_step["save_lead"]["status"] == "success"
    assert by_step["notify_admin"]["status"] == "failed"
    assert by_step["send_confirmation"]["status"] == "success"


def test_webhook_email_used_when_configured(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """When EMAIL_WEBHOOK_URL is set, automation sends both emails via HTTPS."""
    settings = Settings(
        business_name="Test AI Academy",
        secret_key="test-secret-key-123",
        admin_password="super-secret-password",
        database_path=tmp_path / "test_webhook.db",
        knowledge_base_path=BASE_DIR / "app" / "knowledge_base.json",
        gemini_api_key="",
        gemini_model="",
        gemini_model_fallbacks=[],
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="",
        smtp_password="",
        admin_email="admin@example.com",
        email_webhook_url="https://script.google.com/macros/s/fake/exec",
    )
    app = create_app(settings)

    sent_payloads: list[dict] = []

    def mock_httpx_post(url: str, json: dict, timeout: float, follow_redirects: bool):
        assert url == "https://script.google.com/macros/s/fake/exec"
        assert follow_redirects is True
        sent_payloads.append(json)
        return httpx.Response(
            status_code=200,
            json={"ok": True},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", mock_httpx_post)

    with TestClient(app) as client:
        response = client.post(
            "/api/leads",
            json={
                "name": "Ved Gawande",
                "email": "ved@example.com",
                "phone": "9876543210",
                "interest": "Applied AI & LLM Engineering",
                "message": "Testing webhook delivery.",
                "website": "",
            },
        )
        assert response.status_code == 201

    assert [p["to"] for p in sent_payloads] == ["admin@example.com", "ved@example.com"]
    logs = get_automation_logs(settings.database_path)
    by_step = {entry["step"]: entry for entry in logs}
    assert by_step["save_lead"]["status"] == "success"
    assert by_step["notify_admin"]["status"] == "success"
    assert by_step["send_confirmation"]["status"] == "success"
