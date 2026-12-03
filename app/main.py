"""FastAPI application entrypoint, routes, rate limiting, and error handlers."""

from collections import defaultdict
from contextlib import asynccontextmanager
import csv
import io
import logging
from pathlib import Path
import time
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.auth import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_token,
    is_admin_authenticated,
    require_admin_api,
    verify_admin_password,
)
from app.automation import run_lead_automation
from app.config import BASE_DIR, Settings, load_settings
from app.database import (
    create_lead,
    get_automation_logs,
    get_chat_logs,
    get_dashboard_stats,
    get_leads,
    get_recent_chat_messages,
    init_db,
    log_automation_step,
    log_chat,
    update_lead_status,
)
from app.knowledge import get_course_names, load_knowledge_base
from app.llm import generate_chat_reply
from app.models import ChatRequest, ChatResponse, LeadCreate, LeadStatusUpdate

logger = logging.getLogger(__name__)


class InMemoryRateLimiter:
    """Sliding-window per-IP rate limiter for lead submissions."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str, now: float | None = None) -> bool:
        """Record a request if under quota; return False if rate limit exceeded."""
        current = now if now is not None else time.monotonic()
        cutoff = current - self.window_seconds
        recent = [ts for ts in self._hits[key] if ts > cutoff]
        if len(recent) >= self.max_requests:
            self._hits[key] = recent
            return False
        recent.append(current)
        self._hits[key] = recent
        return True


def _get_client_ip(request: Request) -> str:
    """Resolve client IP, honoring X-Forwarded-For behind reverse proxies."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _csv_safe(value: Any) -> str:
    """Neutralize spreadsheet formula injection in exported CSV cells."""
    text = str(value if value is not None else "")
    if text and text[0] in {"=", "+", "-", "@"}:
        return f"'{text}"
    return text


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = custom_settings or load_settings()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        active_settings: Settings = fastapi_app.state.settings
        init_db(active_settings.database_path)
        fastapi_app.state.kb_data = load_knowledge_base(active_settings.knowledge_base_path)
        yield

    application = FastAPI(
        title="AI-Powered Business Automation Assistant",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.kb_data = load_knowledge_base(settings.knowledge_base_path)
    application.state.rate_limiter = InMemoryRateLimiter(
        max_requests=settings.rate_limit_max_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )

    static_dir = Path(BASE_DIR) / "static"
    templates_dir = Path(BASE_DIR) / "templates"
    application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    templates = Jinja2Templates(directory=str(templates_dir))

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Prevent raw Python tracebacks from leaking to clients."""
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected server error occurred. Please try again."},
        )

    @application.get("/health")
    async def health_check() -> dict[str, str]:
        """Lightweight health check endpoint for uptime monitors and Render."""
        return {"status": "ok"}

    @application.get("/", response_class=HTMLResponse)
    async def landing_page(request: Request) -> HTMLResponse:
        """Render the public landing page with chat widget and lead capture form."""
        active_settings: Settings = request.app.state.settings
        kb_data: dict[str, Any] = request.app.state.kb_data
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "business_name": active_settings.business_name,
                "tagline": kb_data.get("tagline", ""),
                "courses": kb_data.get("courses", []),
                "course_names": get_course_names(kb_data),
                "contact": kb_data.get("contact", {}),
            },
        )

    @application.post("/api/chat", response_model=ChatResponse)
    async def chat_endpoint(payload: ChatRequest, request: Request) -> ChatResponse:
        """Answer visitor questions via Gemini with knowledge-base fallback and logging."""
        active_settings: Settings = request.app.state.settings
        kb_data: dict[str, Any] = request.app.state.kb_data
        history = get_recent_chat_messages(
            active_settings.database_path,
            payload.session_id,
            max_messages=6,
        )
        reply_text, source = await generate_chat_reply(
            user_message=payload.message,
            history=history,
            kb_data=kb_data,
            settings=active_settings,
        )
        log_chat(
            active_settings.database_path,
            session_id=payload.session_id,
            user_message=payload.message,
            bot_reply=reply_text,
            source=source,
        )
        return ChatResponse(
            session_id=payload.session_id,
            reply=reply_text,
            source=source,  # type: ignore[arg-type]
        )

    @application.post("/api/leads", status_code=status.HTTP_201_CREATED)
    async def submit_lead(
        payload: LeadCreate,
        request: Request,
        background_tasks: BackgroundTasks,
    ) -> dict[str, Any]:
        """Validate, store, and trigger background email automation for a new lead."""
        # Honeypot spam check: real users never fill the hidden website field.
        if payload.website.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Submission rejected.",
            )

        client_ip = _get_client_ip(request)
        limiter: InMemoryRateLimiter = request.app.state.rate_limiter
        if not limiter.allow(client_ip):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded (max 5 submissions per hour). Please try again later.",
            )

        active_settings: Settings = request.app.state.settings
        lead = create_lead(
            active_settings.database_path,
            name=payload.name,
            email=str(payload.email),
            phone=payload.phone,
            interest=payload.interest,
            message=payload.message,
            source=payload.source or "web_form",
        )
        log_automation_step(
            active_settings.database_path,
            lead_id=int(lead["id"]),
            step="save_lead",
            status="success",
            detail=f"Lead #{lead['id']} saved to SQLite.",
        )

        # Run SMTP notifications in the background so the user gets an instant response.
        background_tasks.add_task(run_lead_automation, lead, active_settings)
        return {
            "message": "Thank you! Your inquiry has been received and our team will reach out shortly.",
            "lead_id": lead["id"],
        }

    @application.get("/admin/login", response_class=HTMLResponse)
    async def admin_login_page(request: Request) -> Response:
        """Show admin sign-in form or redirect if already authenticated."""
        active_settings: Settings = request.app.state.settings
        if is_admin_authenticated(request, active_settings):
            return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
        return templates.TemplateResponse(
            request=request,
            name="admin_login.html",
            context={
                "business_name": active_settings.business_name,
                "error": "",
            },
        )

    @application.post("/admin/login", response_class=HTMLResponse)
    async def admin_login_submit(
        request: Request,
        password: str = Form(default=""),
    ) -> Response:
        """Verify admin password and issue a signed HttpOnly session cookie."""
        active_settings: Settings = request.app.state.settings
        if not verify_admin_password(password, active_settings.admin_password):
            return templates.TemplateResponse(
                request=request,
                name="admin_login.html",
                context={
                    "business_name": active_settings.business_name,
                    "error": "Invalid password. Please try again.",
                },
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        token = create_session_token(active_settings.secret_key)
        response = RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=SESSION_MAX_AGE_SECONDS,
            httponly=True,
            samesite="lax",
        )
        return response

    @application.post("/admin/logout")
    async def admin_logout() -> RedirectResponse:
        """Clear the admin session cookie and return to login."""
        response = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
        response.delete_cookie(key=SESSION_COOKIE_NAME)
        return response

    @application.get("/admin", response_class=HTMLResponse)
    async def admin_dashboard(request: Request) -> Response:
        """Render the protected admin dashboard or redirect to login."""
        active_settings: Settings = request.app.state.settings
        if not is_admin_authenticated(request, active_settings):
            return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

        stats = get_dashboard_stats(active_settings.database_path)
        return templates.TemplateResponse(
            request=request,
            name="admin_dashboard.html",
            context={
                "business_name": active_settings.business_name,
                "stats": stats,
            },
        )

    @application.get("/api/admin/stats", dependencies=[Depends(require_admin_api)])
    async def admin_stats(request: Request) -> dict[str, int]:
        """Return summary KPI counts for the dashboard cards."""
        active_settings: Settings = request.app.state.settings
        return get_dashboard_stats(active_settings.database_path)

    @application.get("/api/admin/leads", dependencies=[Depends(require_admin_api)])
    async def admin_list_leads(
        request: Request,
        search: str = "",
        status_filter: str = "",
    ) -> dict[str, list[dict[str, Any]]]:
        """List leads with optional search term and status filter."""
        active_settings: Settings = request.app.state.settings
        leads = get_leads(
            active_settings.database_path,
            search=search,
            status=status_filter,
        )
        return {"leads": leads}

    @application.patch("/api/admin/leads/{lead_id}", dependencies=[Depends(require_admin_api)])
    async def admin_update_lead(
        lead_id: int,
        payload: LeadStatusUpdate,
        request: Request,
    ) -> dict[str, Any]:
        """Update a lead's pipeline status (new, contacted, or closed)."""
        active_settings: Settings = request.app.state.settings
        updated = update_lead_status(
            active_settings.database_path,
            lead_id=lead_id,
            status=payload.status,
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Lead not found.",
            )
        return {"lead": updated}

    @application.get("/api/admin/leads/export", dependencies=[Depends(require_admin_api)])
    async def admin_export_leads(
        request: Request,
        search: str = "",
        status_filter: str = "",
    ) -> Response:
        """Download filtered leads as a CSV file."""
        active_settings: Settings = request.app.state.settings
        leads = get_leads(
            active_settings.database_path,
            search=search,
            status=status_filter,
        )
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            ["ID", "Name", "Email", "Phone", "Interest", "Message", "Status", "Source", "Created At"]
        )
        for lead in leads:
            writer.writerow(
                [
                    lead["id"],
                    _csv_safe(lead["name"]),
                    _csv_safe(lead["email"]),
                    _csv_safe(lead["phone"]),
                    _csv_safe(lead["interest"]),
                    _csv_safe(lead["message"]),
                    lead["status"],
                    _csv_safe(lead["source"]),
                    lead["created_at"],
                ]
            )

        return Response(
            content=buffer.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="leads_export.csv"'},
        )

    @application.get("/api/admin/chats", dependencies=[Depends(require_admin_api)])
    async def admin_list_chats(request: Request) -> dict[str, list[dict[str, Any]]]:
        """Return recent chatbot conversation logs."""
        active_settings: Settings = request.app.state.settings
        return {"chats": get_chat_logs(active_settings.database_path)}

    @application.get("/api/admin/automation-logs", dependencies=[Depends(require_admin_api)])
    async def admin_list_automation_logs(request: Request) -> dict[str, list[dict[str, Any]]]:
        """Return recent automation workflow execution logs."""
        active_settings: Settings = request.app.state.settings
        return {"logs": get_automation_logs(active_settings.database_path)}

    return application


app = create_app()
