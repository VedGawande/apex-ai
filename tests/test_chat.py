"""Tests for the AI chatbot endpoint, Gemini mocking, fallbacks, and KB retrieval."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
import httpx

from app.config import BASE_DIR, Settings
from app.database import get_chat_logs
from app.knowledge import retrieve_relevant_entries
from app.main import create_app


def _make_chat_settings(tmp_path: Path, api_key: str = "fake-key") -> Settings:
    return Settings(
        business_name="Test AI Academy",
        secret_key="test-secret-key-123",
        admin_password="super-secret-password",
        database_path=tmp_path / "test_chat.db",
        knowledge_base_path=BASE_DIR / "app" / "knowledge_base.json",
        gemini_api_key=api_key,
        gemini_model="gemini-primary",
        gemini_model_fallbacks=["gemini-fallback"],
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="",
        smtp_password="",
        admin_email="",
    )


def test_chat_works_with_mocked_llm_and_model_fallback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Primary 429 falls back to secondary Gemini model and records history."""
    settings = _make_chat_settings(tmp_path, api_key="fake-key")
    app = create_app(settings)

    seen_requests: list[tuple[str, dict]] = []

    async def mock_post(self, url: str, json: dict, headers: dict):
        seen_requests.append((url, json))
        if "gemini-primary" in url:
            return httpx.Response(status_code=429, json={"error": "rate limited"})
        return httpx.Response(
            status_code=200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "The Applied AI & LLM Engineering course fee is INR 34,999.\nWould you like to fill out the inquiry form?"
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with TestClient(app) as client:
        first = client.post(
            "/api/chat",
            json={"session_id": "sess-1", "message": "What is the fee for Applied AI?"},
        )
        assert first.status_code == 200
        body = first.json()
        assert body["source"] == "gemini"
        assert "INR 34,999" in body["reply"]

        # Second turn should pass previous exchange in contents history
        second = client.post(
            "/api/chat",
            json={"session_id": "sess-1", "message": "Are EMIs available?"},
        )
        assert second.status_code == 200
        last_payload = seen_requests[-1][1]
        assert len(last_payload["contents"]) == 3  # 1 prior user + 1 prior model + 1 current user

    logs = get_chat_logs(settings.database_path)
    assert len(logs) == 2
    assert logs[0]["source"] == "gemini"


def test_chat_falls_back_to_knowledge_base_without_key(tmp_path: Path) -> None:
    """Missing GEMINI_API_KEY answers from knowledge_base.json without crashing."""
    settings = _make_chat_settings(tmp_path, api_key="")
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": "sess-kb", "message": "Tell me about course fees and duration"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "knowledge_base"
        assert "INR" in data["reply"]


def test_chat_falls_back_to_knowledge_base_when_all_models_fail(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """When all Gemini models return 503, chatbot falls back to knowledge_base."""
    settings = _make_chat_settings(tmp_path, api_key="fake-key")
    app = create_app(settings)

    async def failing_post(self, url: str, json: dict, headers: dict):
        return httpx.Response(status_code=503, json={"error": "service unavailable"})

    monkeypatch.setattr(httpx.AsyncClient, "post", failing_post)

    with TestClient(app) as client:
        response = client.post(
            "/api/chat",
            json={"session_id": "sess-err", "message": "What is the refund policy?"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "knowledge_base"
        assert "refund" in data["reply"].lower()


def test_general_question_sent_to_gemini_even_without_kb_match(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """General AI/programming questions still reach Gemini when KB has no match."""
    settings = _make_chat_settings(tmp_path, api_key="fake-key")
    app = create_app(settings)

    seen_payloads: list[dict] = []

    async def mock_post(self, url: str, json: dict, headers: dict):
        seen_payloads.append(json)
        return httpx.Response(
            status_code=200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "Yes, Python is the top language for AI thanks to libraries like PyTorch and scikit-learn."
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with TestClient(app) as client:
        # Use a KB with zero overlapping keywords for "Is Python good for AI?"
        app.state.kb_data = {
            "courses": [
                {
                    "id": "cloud-ops",
                    "name": "Cloud Infrastructure",
                    "duration": "8 weeks",
                    "fee_inr": "INR 20,000",
                    "eligibility": "Any graduate",
                    "syllabus": ["Docker containers", "Kubernetes orchestration"],
                }
            ],
            "faqs": [],
            "contact": {"email": "team@example.com", "phone": "+91 9000000000"},
        }
        assert retrieve_relevant_entries("Is Python good for AI?", app.state.kb_data) == []

        response = client.post(
            "/api/chat",
            json={"session_id": "sess-general", "message": "Is Python good for AI?"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "gemini"
        assert "Python" in data["reply"]

    assert len(seen_payloads) == 1
    sys_text = seen_payloads[0]["system_instruction"]["parts"][0]["text"]
    assert "You MAY use your own general knowledge" in sys_text
    assert seen_payloads[0]["contents"][-1]["parts"][0]["text"] == "Is Python good for AI?"
