"""Routing page (the matrix, ADR 0009). Thin layer over services, like the REST API."""

from dataclasses import dataclass, field
from typing import Annotated

from fastapi import APIRouter, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from osmiracore.api.deps import BusDep, SessionDep, SettingsDep
from osmiracore.schemas import Matrix, MatrixDestination
from osmiracore.services import selection, tally
from osmiracore.services import status as heartbeat
from osmiracore.services.errors import ConflictError, NotFoundError
from osmiracore.web.templating import STATIC_DIR, TEMPLATES

__all__ = ["STATIC_DIR", "router"]

router = APIRouter(include_in_schema=False)


@router.get("/")
def home() -> RedirectResponse:
    """No Overview page for now: the home page is Routing."""
    return RedirectResponse("/routing", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/routing")
def routing_page(request: Request, session: SessionDep, settings: SettingsDep) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request,
        "routing.html",
        {"active": "routing", "error": None, **_grid_context(session, settings)},
    )


@router.get("/matrix")
def matrix_page() -> RedirectResponse:
    """Former name of the Routing page."""
    return RedirectResponse("/routing", status_code=status.HTTP_301_MOVED_PERMANENTLY)


@router.get("/setup")
def setup_page(request: Request, settings: SettingsDep) -> HTMLResponse:
    """Core setup, read only for now: how this Core runs."""
    return TEMPLATES.TemplateResponse(
        request, "setup.html", {"active": "setup", "settings": settings}
    )


@router.get("/routing/grid")
def matrix_grid(request: Request, session: SessionDep, settings: SettingsDep) -> HTMLResponse:
    """The grid alone: htmx reloads it every few seconds."""
    return _grid(request, session, settings)


@router.post("/routing/select")
def matrix_select(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    bus: BusDep,
    instance_id: Annotated[str, Form()],
    output: Annotated[int, Form()],
    source_id: Annotated[str, Form()],
) -> HTMLResponse:
    """Click on a cell: show this source on this instance output."""
    try:
        selection.set_selection(session, instance_id, output, source_id)
    except (NotFoundError, ConflictError) as exc:
        session.rollback()
        return _grid(request, session, settings, error=str(exc))
    bus.sync(session)
    return _grid(request, session, settings)


def _matrix(session: SessionDep, settings: SettingsDep) -> Matrix:
    online = heartbeat.online_instance_ids(session, settings.online_timeout_s)
    outputs = heartbeat.output_states(session, settings.online_timeout_s)
    decoded = heartbeat.decoded_sources(session, settings.online_timeout_s)
    online_nodes = heartbeat.online_node_ids(session, settings.online_timeout_s)
    media = heartbeat.decoded_media(session, settings.online_timeout_s)
    return selection.build_matrix(session, online, outputs, decoded, online_nodes, media)


def _grid(
    request: Request, session: SessionDep, settings: SettingsDep, error: str | None = None
) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request, "_routing_grid.html", {"error": error, **_grid_context(session, settings)}
    )


def _grid_context(session: SessionDep, settings: SettingsDep) -> dict[str, object]:
    """The matrix and the tally of every source (badges in the row and column heads)."""
    tallies = {s.source_id: s.tally for s in tally.list_states(session)}
    matrix = _matrix(session, settings)
    return {"matrix": matrix, "tallies": tallies, "header": header_groups(matrix)}


@dataclass
class HeadInstance:
    """An instance in the grid head: its first destination and its columns."""

    dest: MatrixDestination
    span: int = 0


@dataclass
class HeadNode:
    """A node in the grid head, over the columns of its instances."""

    node_id: str | None
    label: str
    online: bool
    span: int = 0
    instances: list[HeadInstance] = field(default_factory=list)


def header_groups(matrix: Matrix) -> list[HeadNode]:
    """The two upper rows of the grid head: one group per node, each with its
    instances. The destinations come grouped by node then instance
    (selection.build_matrix)."""
    groups: list[HeadNode] = []
    for dest in matrix.destinations:
        if not groups or groups[-1].node_id != dest.node_id:
            label = dest.node_label or dest.node_id or ""
            groups.append(HeadNode(dest.node_id, label, dest.node_online))
        group = groups[-1]
        group.span += 1
        if not group.instances or group.instances[-1].dest.instance_id != dest.instance_id:
            group.instances.append(HeadInstance(dest))
        group.instances[-1].span += 1
    return groups
