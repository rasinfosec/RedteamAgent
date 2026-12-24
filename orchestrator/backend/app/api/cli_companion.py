"""Authenticated, opt-in CLI companion API (no process-control endpoints)."""
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..config import settings
from ..security import CurrentUser
from ..services import cli_companion as service

router = APIRouter(prefix="/companion", tags=["cli-companion"])


def _root(request: Request, user: CurrentUser) -> Path:
    # This is deliberately local-only. The existing multi-user web service
    # cannot grant filesystem access to an arbitrary registered user.
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403, "CLI companion is available only from localhost")
    if not settings.cli_engagements_dir or not settings.cli_owner_id:
        raise HTTPException(503, "CLI companion is not configured; see the orchestrator README")
    if str(user.id) != settings.cli_owner_id:
        raise HTTPException(403, "This account is not authorized for the CLI companion")
    root = Path(settings.cli_engagements_dir).expanduser()
    if not root.is_absolute() or root.name != "engagements":
        raise HTTPException(503, "Configure the absolute CLI engagements directory")
    try:
        with service.open_directory(root):
            pass
    except OSError:
        raise HTTPException(503, "Configured CLI engagement directory is unavailable") from None
    return root


def _perform(operation, *args):
    try:
        return operation(*args)
    except service.CompanionNotFound:
        raise HTTPException(404, "Engagement or document is unavailable") from None
    except (OSError, ValueError):
        raise HTTPException(503, "Engagement data is temporarily unavailable") from None


class NotesInput(BaseModel):
    content: str = Field(max_length=20_000)


@router.get("/engagements")
def engagements(request: Request, response: Response, user: CurrentUser):
    response.headers["Cache-Control"] = "no-store"
    return _perform(service.list_engagements, _root(request, user))


@router.get("/engagements/{engagement_id}/documents/{name}")
def document(engagement_id: str, name: str, request: Request, response: Response, user: CurrentUser):
    response.headers["Cache-Control"] = "no-store"
    return _perform(service.read_document, _root(request, user), engagement_id, name)


@router.get("/engagements/{engagement_id}/notes")
def notes(engagement_id: str, request: Request, response: Response, user: CurrentUser):
    response.headers["Cache-Control"] = "no-store"
    root = _root(request, user)
    return {"content": _perform(service.read_notes, settings.data_dir, root, user.id, engagement_id)}


@router.put("/engagements/{engagement_id}/notes")
def save_notes(engagement_id: str, payload: NotesInput, request: Request, response: Response, user: CurrentUser):
    response.headers["Cache-Control"] = "no-store"
    root = _root(request, user)
    _perform(service.write_notes, settings.data_dir, root, user.id, engagement_id, payload.content)
    return {"content": payload.content}
