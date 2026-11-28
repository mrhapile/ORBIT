"""Authenticated organizational knowledge API and typed request contract."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from continuum.application.conversation import (
    ConversationAnswer,
    ConversationContext,
    ConversationService,
)
from continuum.application.knowledge import (
    DecisionCatalog,
    GraphView,
    HistoryView,
    KnowledgeService,
    ProjectView,
    ResourceUnavailable,
    SourceView,
)
from continuum.application.resolution import ContextResolver, DecisionAnswer, DecisionQuery
from continuum.domain.identity import Principal
from continuum.domain.query import QueryInputError
from continuum.http.dependencies import authenticated

router = APIRouter(tags=["knowledge"])
Viewer = Annotated[Principal, Depends(authenticated)]
AsOf = Annotated[str, Query(min_length=1, max_length=64)]
ProjectId = Annotated[str, Query(min_length=1, max_length=200)]


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    as_of: str = Field(min_length=1, max_length=64)
    project_id: str | None = Field(default=None, min_length=1, max_length=200)
    topic: str | None = Field(default=None, min_length=1, max_length=100)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=2000)
    as_of: str = Field(min_length=1, max_length=64)
    project_id: str = Field(min_length=1, max_length=200)
    context: ConversationContext | None = None
    allow_cloud_model: bool = False


class ChatCapabilities(BaseModel):
    gemini_available: bool


@contextmanager
def safe_read(request: Request) -> Iterator[None]:
    slots: threading.BoundedSemaphore = request.app.state.read_slots
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Service is busy.", headers={"Retry-After": "1"})
    try:
        yield
    except ResourceUnavailable as exc:
        raise HTTPException(404, "Resource unavailable.") from exc
    except QueryInputError as exc:
        raise HTTPException(422, "Invalid query parameters.") from exc
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise HTTPException(503, "Organizational knowledge is unavailable.") from exc
    finally:
        slots.release()


def _knowledge(request: Request) -> KnowledgeService:
    service: KnowledgeService = request.app.state.knowledge
    return service


@router.post("/query", response_model=DecisionAnswer)
def query(payload: QueryRequest, request: Request, viewer: Viewer) -> DecisionAnswer:
    resolver: ContextResolver = request.app.state.resolver
    with safe_read(request):
        return resolver.resolve(
            DecisionQuery(payload.question, payload.as_of, payload.project_id, payload.topic),
            viewer.role,
        )


@router.post("/chat", response_model=ConversationAnswer)
def chat(payload: ChatRequest, request: Request, viewer: Viewer) -> ConversationAnswer:
    service: ConversationService = request.app.state.conversation
    with safe_read(request):
        return service.ask(
            DecisionQuery(payload.question, payload.as_of, payload.project_id),
            viewer.role,
            payload.context,
            payload.allow_cloud_model,
        )


@router.get("/chat/capabilities", response_model=ChatCapabilities)
def chat_capabilities(request: Request, viewer: Viewer) -> ChatCapabilities:
    service: ConversationService = request.app.state.conversation
    return ChatCapabilities(
        gemini_available=service.gemini is not None and viewer.role != "External"
    )


@router.get("/projects", response_model=ProjectView)
def projects(as_of: AsOf, request: Request, viewer: Viewer) -> ProjectView:
    with safe_read(request):
        return _knowledge(request).projects(viewer.role, as_of)


@router.get("/decisions", response_model=DecisionCatalog)
def decisions(
    project_id: ProjectId, as_of: AsOf, request: Request, viewer: Viewer
) -> DecisionCatalog:
    with safe_read(request):
        return _knowledge(request).decisions(project_id, viewer.role, as_of)


@router.get("/history", response_model=HistoryView)
def history(
    project_id: ProjectId,
    topic: Annotated[str, Query(min_length=1, max_length=100)],
    as_of: AsOf,
    request: Request,
    viewer: Viewer,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
) -> HistoryView:
    with safe_read(request):
        return _knowledge(request).history(project_id, topic, viewer.role, as_of, offset, limit)


@router.get("/sources/{source_id}", response_model=SourceView)
def source(
    source_id: Annotated[str, Path(min_length=1, max_length=200)],
    project_id: ProjectId,
    as_of: AsOf,
    request: Request,
    viewer: Viewer,
) -> SourceView:
    with safe_read(request):
        return _knowledge(request).source(project_id, source_id, viewer.role, as_of)


@router.get("/graph/{project_id}", response_model=GraphView)
def graph(
    project_id: Annotated[str, Path(min_length=1, max_length=200)],
    as_of: AsOf,
    request: Request,
    viewer: Viewer,
) -> GraphView:
    with safe_read(request):
        return _knowledge(request).graph(project_id, viewer.role, as_of)
