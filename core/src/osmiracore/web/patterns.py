"""Pages of an osmirabars instance (ADR 0029): its settings and its test
patterns, each one a generated source made by the instance."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from osmiracore.api.deps import BusDep, CodecsDep, CollectorDep, SessionDep, SettingsDep
from osmiracore.models import Instance, Source
from osmiracore.schemas import PatternState
from osmiracore.services import catalog, instances, labels, mediamtx, nodes, osmirabars, sources
from osmiracore.services import status as heartbeat
from osmiracore.services.errors import ConflictError, InvalidError, NotFoundError
from osmiracore.web.forms import FormError, InstanceForm, PatternForm
from osmiracore.web.templating import TEMPLATES, back_to, next_query

router = APIRouter(include_in_schema=False)

FormErrors = (FormError, ConflictError, InvalidError, NotFoundError)

CODECS = (("hevc", "HEVC"), ("h264", "H.264"))

# `?next=/routing`: page to go back to after a form (web.templating.BACK_PAGES).
NextDep = Annotated[str | None, Query(alias="next")]


def _messages(exc: Exception) -> list[str]:
    return exc.messages if isinstance(exc, FormError) else [str(exc)]


def _done(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


@dataclass(frozen=True)
class PatternRow:
    source: Source
    picture: str
    options: str
    encoding: str
    output: str
    output_title: str
    badge: tuple[str, str, str | None]  # kind, text, title


# --- the instance ------------------------------------------------------------------


@router.get("/osmirabars/{instance_id}")
def instance_page(
    request: Request, session: SessionDep, settings: SettingsDep, instance_id: str
) -> HTMLResponse:
    instance = osmirabars.get_generator_instance(session, instance_id)
    return _instance_page(
        request, session, settings, instance, InstanceForm.from_instance(instance)
    )


@router.get("/osmirabars/{instance_id}/patterns")
def pattern_table(
    request: Request, session: SessionDep, settings: SettingsDep, instance_id: str
) -> HTMLResponse:
    """The patterns and their states, reloaded every 5 s."""
    instance = osmirabars.get_generator_instance(session, instance_id)
    return TEMPLATES.TemplateResponse(
        request, "_pattern_table.html", _table_context(session, settings, instance)
    )


@router.post("/osmirabars/{instance_id}")
def instance_save(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    bus: BusDep,
    codec_of: CodecsDep,
    instance_id: str,
    form: Annotated[InstanceForm, Form()],
) -> Response:
    instance = osmirabars.get_generator_instance(session, instance_id)
    form.id = instance_id
    form.module = osmirabars.MODULE
    try:
        instances.update_instance(session, instance_id, form.to_update(), codec_of)
    except FormErrors as exc:
        session.rollback()
        instance = osmirabars.get_generator_instance(session, instance_id)
        return _instance_page(request, session, settings, instance, form, errors=_messages(exc))
    bus.sync(session)  # a new host changes the URL of its listener patterns
    return _done("/nodes")


@router.post("/osmirabars/{instance_id}/delete")
def instance_delete(
    request: Request, session: SessionDep, settings: SettingsDep, bus: BusDep, instance_id: str
) -> Response:
    instance = osmirabars.get_generator_instance(session, instance_id)
    try:
        instances.delete_instance(session, instance_id)
    except ConflictError as exc:
        session.rollback()
        form = InstanceForm.from_instance(instance)
        return _instance_page(request, session, settings, instance, form, errors=[str(exc)])
    bus.sync(session)
    return _done("/nodes")


def _instance_page(
    request: Request,
    session: Session,
    settings: SettingsDep,
    instance: Instance,
    form: InstanceForm,
    errors: list[str] | None = None,
) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request,
        "osmirabars_form.html",
        {
            "active": "nodes",
            "form": form,
            "nodes": nodes.list_nodes(session),
            "errors": errors or [],
            "ffmpeg": _ffmpeg(session, instance),
            **_table_context(session, settings, instance),
        },
        status_code=422 if errors else 200,
    )


def _ffmpeg(session: Session, instance: Instance) -> dict[str, object]:
    """What the node's catalog says of FFmpeg and its working encoders."""
    found = catalog.node_catalog(session, instance.node_id) if instance.node_id else None
    reported = (found.catalog.osmirabars if found is not None else None) or {}
    encoders = reported.get("encoders") or {}
    return {
        "reported": bool(reported),
        "version": reported.get("ffmpeg"),
        "error": reported.get("error"),
        "encoders": [(label, encoders.get(codec) or []) for codec, label in CODECS],
    }


def _table_context(
    session: Session, settings: SettingsDep, instance: Instance
) -> dict[str, object]:
    states = heartbeat.pattern_states(session, settings.online_timeout_s)
    online = instance.node_id in heartbeat.online_node_ids(session, settings.online_timeout_s)
    server_labels = {s.id: s.label for s in mediamtx.list_servers(session)}
    rows = [
        _row(source, states.get(source.id), instance, online, server_labels)
        for source in osmirabars.generated_sources(session, instance.id)
    ]
    return {
        "instance": instance,
        "rows": rows,
        "delete_messages": {r.source.id: sources.delete_message(session, r.source) for r in rows},
    }


def _row(
    source: Source,
    state: PatternState | None,
    instance: Instance,
    online: bool,
    server_labels: dict[str, str],
) -> PatternRow:
    settings = source.generator.settings if source.generator else {}
    options = [name for name in ("text", "flash", "beep") if settings.get(name)]
    codec = dict(CODECS).get(settings.get("codec", ""), "?")
    if source.media_path == "media_server":
        server = server_labels.get(source.media_instance_id or "", source.media_instance_id or "?")
        output = f"{server} / {source.media_stream_id}"
    else:
        output = f"Listener :{source.direct_port}"
    return PatternRow(
        source=source,
        picture=(
            f"{'Bars' if settings.get('background') == 'bars' else 'Moving'} · "
            f"{settings.get('width')}x{settings.get('height')} · {settings.get('fps')} fps"
        ),
        options=", ".join(o.capitalize() for o in options) or "Plain",
        encoding=(
            f"{codec} · {settings.get('encoder', 'auto')} · {settings.get('bitrate_kbps')} kbps"
        ),
        output=output,
        output_title=sources.computed_url(source, sources.srt_address_of(source.media_instance))
        or "",
        badge=_badge(state, instance, online, source.enabled),
    )


def _badge(
    state: PatternState | None, instance: Instance, online: bool, enabled: bool = True
) -> tuple[str, str, str | None]:
    if not enabled:
        return ("neutral", "Disabled", "the source is disabled: the pattern is stopped")
    if not instance.enabled:
        return ("neutral", "Disabled", "the instance is disabled")
    if not online:
        return ("neutral", "Node offline", "its node does not report")
    if state is None:
        return ("warning", "Not reported", "the instance has not reported it yet")
    encoder = f"encoder {state.encoder}" if state.encoder else None
    if state.state == "running":
        fps = f"{state.fps:.1f} fps" if state.fps else None
        return ("success", "Running", " · ".join(x for x in (encoder, fps) if x) or None)
    if state.state == "listening":
        return ("info", "Listening", "waiting for a reader")
    if state.state == "failed":
        return ("danger", "Failed", state.last_error or "failed")
    return ("neutral", state.state.capitalize(), state.last_error)


# --- a pattern ---------------------------------------------------------------------


@router.get("/osmirabars/{instance_id}/patterns/new")
def pattern_new(request: Request, session: SessionDep, instance_id: str) -> HTMLResponse:
    instance = osmirabars.get_generator_instance(session, instance_id)
    return _pattern_form(request, session, instance, PatternForm.new(), stored=None)


@router.post("/osmirabars/{instance_id}/patterns/new")
def pattern_create(
    request: Request,
    session: SessionDep,
    bus: BusDep,
    collector: CollectorDep,
    instance_id: str,
    form: Annotated[PatternForm, Form()],
) -> Response:
    instance = osmirabars.get_generator_instance(session, instance_id)
    try:
        sources.create_source(session, form.to_create(instance_id), collector.configured_paths)
    except FormErrors as exc:
        session.rollback()
        return _pattern_form(request, session, instance, form, None, _messages(exc))
    bus.sync(session)
    return _done(f"/osmirabars/{instance_id}")


@router.get("/osmirabars/{instance_id}/patterns/{source_id}")
def pattern_edit(
    request: Request,
    session: SessionDep,
    instance_id: str,
    source_id: str,
    next_url: NextDep = None,
) -> HTMLResponse:
    instance = osmirabars.get_generator_instance(session, instance_id)
    source = _pattern(session, instance, source_id)
    form = PatternForm.from_source(source)
    return _pattern_form(request, session, instance, form, source, next_url=next_url)


@router.post("/osmirabars/{instance_id}/patterns/{source_id}")
def pattern_update(
    request: Request,
    session: SessionDep,
    bus: BusDep,
    collector: CollectorDep,
    instance_id: str,
    source_id: str,
    form: Annotated[PatternForm, Form()],
    next_url: NextDep = None,
) -> Response:
    instance = osmirabars.get_generator_instance(session, instance_id)
    source = _pattern(session, instance, source_id)
    form.id = source_id
    try:
        sources.update_source(
            session, source_id, form.to_update(instance_id), collector.configured_paths
        )
    except FormErrors as exc:
        session.rollback()
        source = _pattern(session, instance, source_id)
        return _pattern_form(
            request, session, instance, form, source, _messages(exc), next_url=next_url
        )
    bus.sync(session)
    return _done(back_to(next_url, _instance_page_link(instance))[0])


@router.post("/osmirabars/{instance_id}/patterns/{source_id}/delete")
def pattern_delete(
    session: SessionDep, bus: BusDep, instance_id: str, source_id: str, next_url: NextDep = None
) -> RedirectResponse:
    instance = osmirabars.get_generator_instance(session, instance_id)
    _pattern(session, instance, source_id)
    sources.delete_source(session, source_id)
    bus.sync(session)
    return _done(back_to(next_url, _instance_page_link(instance))[0])


def _instance_page_link(instance: Instance) -> tuple[str, str]:
    return f"/osmirabars/{instance.id}", instance.label


def _pattern(session: Session, instance: Instance, source_id: str) -> Source:
    source = sources.get_source(session, source_id)
    if source.generator is None or source.generator.instance_id != instance.id:
        raise NotFoundError(f"{labels.named(instance)} makes no pattern '{source_id}'")
    return source


def _pattern_form(
    request: Request,
    session: Session,
    instance: Instance,
    form: PatternForm,
    stored: Source | None,
    errors: list[str] | None = None,
    next_url: str | None = None,
) -> HTMLResponse:
    # Only media servers read by an agent keep a published path (ADR 0029).
    servers = [s for s in mediamtx.list_servers(session) if s.node_id is not None]
    if form.output == "publish" and not form.media_instance_id and servers:
        form.media_instance_id = servers[0].id
    return TEMPLATES.TemplateResponse(
        request,
        "pattern_form.html",
        {
            "active": "nodes",
            "instance": instance,
            "form": form,
            "is_new": stored is None,
            "servers": servers,
            "ffmpeg": _ffmpeg(session, instance),
            "errors": errors or [],
            "delete_message": sources.delete_message(session, stored) if stored else "",
            "back": back_to(next_url, _instance_page_link(instance)),
            "next_query": next_query(next_url),
        },
        status_code=422 if errors else 200,
    )
