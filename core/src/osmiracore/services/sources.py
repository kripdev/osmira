"""Source management."""

from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from osmiracore import ids
from osmiracore.models import Instance, Right, Selection, Source
from osmiracore.schemas import (
    ControlOut,
    GeneratorOut,
    Media,
    MediaOut,
    PatternState,
    ReceivedMedia,
    ServerStream,
    SourceCreate,
    SourceOut,
    SourceUpdate,
)
from osmiracore.services import catalog, labels, osmirabars
from osmiracore.services.errors import ConflictError, NotFoundError

# Names of the paths configured on a media server, from the last report of
# its agent (None: not known). Lets a pulled source be checked against them.
ConfiguredPaths = Callable[[str], list[str] | None]


def _unknown(_server_id: str) -> list[str] | None:
    return None


def to_out(
    source: Source,
    received: ReceivedMedia | None = None,
    server_stream: ServerStream | None = None,
    pattern: PatternState | None = None,
) -> SourceOut:
    """Public view of a source: the password is never returned.

    `received`: what an online instance currently receives (see services.status).
    `server_stream`: the stream as a media server sees it (see services.srt).
    `pattern`: what its osmirabars instance reports, for a generated source.
    """
    media = MediaOut(
        path=source.media_path,  # validated on write
        media_instance_id=source.media_instance_id,
        stream_id=source.media_stream_id,
        pull_url=source.media_pull_url,
        mode=source.direct_mode or "caller",
        host=source.direct_host,
        port=source.direct_port,
        srt_url=source.media_srt_url,
        srt_url_computed=computed_url(source, srt_address_of(source.media_instance)),
        srt_url_overridden=source.srt_url_override is not None,
        type=source.media_type,  # validated on write
        latency_ms=source.media_latency_ms,
        codec=source.media_codec,
    )
    return SourceOut(
        id=source.id,
        label=source.label,
        enabled=source.enabled,
        media=media,
        received=received,
        server_stream=server_stream,
        warnings=media_warnings(media, server_stream),
        control=ControlOut(
            driver=source.control_driver,
            host=source.control_host,
            port=source.control_port,
            username=source.control_username,
            options=source.control_options,
            password_set=bool(source.control_password),
        ),
        generator=generator_out(source, pattern),
    )


def generator_out(source: Source, pattern: PatternState | None = None) -> GeneratorOut | None:
    if source.generator is None:
        return None
    return GeneratorOut(
        instance_id=source.generator.instance_id, **source.generator.settings, runtime=pattern
    )


def media_warnings(media: Media, server: ServerStream | None = None) -> list[str]:
    """A declared codec (not auto) that differs from the stream the media server has."""
    warnings = []
    if media.codec and server and server.codec and media.codec != server.codec:
        warnings.append(f"declared {media.codec}, media server has {server.codec}")
    return warnings


def list_sources(session: Session) -> list[Source]:
    return list(session.scalars(select(Source).order_by(func.lower(Source.label))))


def get_source(session: Session, source_id: str) -> Source:
    source = session.get(Source, source_id)
    if source is None:
        raise NotFoundError(f"source '{source_id}' not found")
    return source


def create_source(
    session: Session,
    data: SourceCreate,
    configured: ConfiguredPaths = _unknown,
    copy_of: str | None = None,
) -> Source:
    """`copy_of`: the source duplicated (web page): its camera password, when
    none is typed, and its rights are copied too, in the same transaction."""
    original = duplicable(session, copy_of) if copy_of else None
    if data.id is not None and session.get(Source, data.id) is not None:
        raise ConflictError(f"source '{data.id}' already exists")
    labels.check_free(session, Source, data.label, "source")
    source_id = data.id or ids.new_id(ids.SOURCE, lambda i: session.get(Source, i) is not None)
    source = Source(id=source_id, control_password=None)
    _apply(session, source, data, configured)  # fill it before adding: no half-filled row
    session.add(source)
    if original is not None:
        if data.control.password is None:  # "" = cleared on purpose
            source.control_password = original.control_password
        _copy_rights(session, original.id, source_id)
    session.commit()
    return source


def duplicable(session: Session, source_id: str) -> Source:
    """A source that may be duplicated: not a test pattern (made from the page
    of its osmirabars instance, ADR 0029)."""
    source = get_source(session, source_id)
    if source.generator is not None:
        raise NotFoundError(
            f"source {labels.named(source)} is a test pattern: add patterns from the page "
            f"of {labels.named(source.generator.instance)}"
        )
    return source


def copy_stream_id(session: Session, source: Source) -> str:
    """A free path name for the copy of a pulled source: "cam4-copy", then
    "cam4-copy-2"... (two sources cannot pull into one path)."""
    taken = set(
        session.scalars(
            select(Source.media_stream_id).where(
                Source.media_instance_id == source.media_instance_id
            )
        )
    )
    base, n = f"{source.media_stream_id}-copy", 1
    candidate = base
    while candidate in taken:
        n += 1
        candidate = f"{base}-{n}"
    return candidate


def _copy_rights(session: Session, original_id: str, source_id: str) -> None:
    """Same rights as the original on each instance; the copy goes after the
    last position of the instance (no position stays no position, ADR 0031)."""
    for right in session.scalars(select(Right).where(Right.source_id == original_id)).all():
        position = None
        if right.position is not None:
            last = session.scalar(
                select(func.max(Right.position)).where(Right.instance_id == right.instance_id)
            )
            position = (last or 0) + 1
        session.add(
            Right(
                instance_id=right.instance_id,
                source_id=source_id,
                position=position,
                decode=right.decode,
                view=right.view,
                control=right.control,
            )
        )
        session.flush()  # the next max() sees this position


def update_source(
    session: Session, source_id: str, data: SourceUpdate, configured: ConfiguredPaths = _unknown
) -> Source:
    source = get_source(session, source_id)
    if source.generator is not None and "generator" not in data.model_fields_set:
        raise ConflictError(
            f"source {labels.named(source)} is a test pattern of "
            f"{labels.named(source.generator.instance)}: send its generator (null makes it "
            "a plain source); edit it from its instance's page"
        )
    labels.check_free(session, Source, data.label, "source", source_id)
    _apply(session, source, data, configured)
    session.commit()
    return source


def delete_source(session: Session, source_id: str) -> None:
    session.delete(get_source(session, source_id))
    session.commit()


def srt_address_of(server: Instance | None) -> str | None:
    """host:port where instances read a media server (mediamtx instance) over SRT."""
    return (server.settings or {}).get("srt_address") if server is not None else None


def computed_url(source: Source, srt_address: str | None) -> str | None:
    """SRT URL built from the source's path settings (None if something is
    missing); `srt_address`: that of its media server, for path "media_server"."""
    if source.media_path == "media_server":
        if not srt_address or not source.media_stream_id:
            return None
        return f"srt://{srt_address}?mode=caller&streamid=read:{source.media_stream_id}"
    if not source.direct_port:
        return None
    if source.direct_mode == "listener":
        # The instance waits for the source; host = local address to bind (optional).
        return f"srt://{source.direct_host or ''}:{source.direct_port}?mode=listener"
    if not source.direct_host:
        return None
    return f"srt://{source.direct_host}:{source.direct_port}?mode=caller"


def refresh_url(source: Source) -> None:
    """Recompute the effective URL (after a change of path or media server)."""
    url = source.srt_url_override or computed_url(source, srt_address_of(source.media_instance))
    if url is None:
        raise ConflictError(f"source {labels.named(source)}: no SRT URL can be computed")
    source.media_srt_url = url


def sources_of_server(session: Session, instance_id: str) -> list[Source]:
    """Sources read through this media server (instance of module mediamtx)."""
    query = (
        select(Source)
        .where(Source.media_instance_id == instance_id)
        .order_by(func.lower(Source.label))
    )
    return list(session.scalars(query))


@dataclass
class PulledPath:
    """A path a media server pulls for Osmira, and the sources asking for it."""

    path: str
    url: str
    sources: list[str] = field(default_factory=list)


# The source of a published path in MediaMTX (ADR 0029): it waits for a sender.
PUBLISHER = "publisher"


def published_paths(
    session: Session, server_id: str, *, include_disabled: bool = False
) -> list[PulledPath]:
    """Paths of the test patterns published to this server (ADR 0029), by name;
    their `url` is "publisher". Disabled patterns (ADR 0031) only with
    `include_disabled` (paths they reserve)."""
    wanted: dict[str, PulledPath] = {}
    for source in osmirabars.published_on(session, server_id):
        if source.media_stream_id and (source.enabled or include_disabled):
            entry = wanted.setdefault(
                source.media_stream_id, PulledPath(source.media_stream_id, PUBLISHER)
            )
            entry.sources.append(source.id)
    return [wanted[path] for path in sorted(wanted)]


def osmira_paths(
    session: Session, server_id: str, *, include_disabled: bool = False
) -> list[PulledPath]:
    """Every path Osmira keeps on this server: pulled and published, by name.
    `include_disabled`: also those of disabled sources, which keep them
    reserved (ADR 0031)."""
    return sorted(
        pulled_paths(session, server_id, include_disabled=include_disabled)
        + published_paths(session, server_id, include_disabled=include_disabled),
        key=lambda p: p.path,
    )


def pulled_paths(
    session: Session, server_id: str, *, include_disabled: bool = False
) -> list[PulledPath]:
    """Paths the agent of this media server keeps (ADR 0027), sorted by name.
    A disabled source (ADR 0031) asks for none, unless `include_disabled`."""
    wanted: dict[str, PulledPath] = {}
    for source in sources_of_server(session, server_id):
        if not (source.enabled or include_disabled):
            continue
        if source.media_pull_url and source.media_stream_id and source.generator is None:
            entry = wanted.setdefault(
                source.media_stream_id,
                PulledPath(source.media_stream_id, source.media_pull_url),
            )
            entry.sources.append(source.id)
    return [wanted[path] for path in sorted(wanted)]


def set_enabled(session: Session, source_id: str, enabled: bool) -> Source:
    """Disable or enable a source again (ADR 0031); nothing else changes."""
    source = get_source(session, source_id)
    source.enabled = enabled
    session.commit()
    return source


def disable_message(session: Session, source: Source) -> str:
    """Confirmation before disabling a source (web interface): where it is
    shown goes to NO SIGNAL, its path may leave MediaMTX (ADR 0031)."""
    text = f"Disable {source.label}? No instance receives it until it is enabled again."
    shown = shown_on(session, source)
    if shown:
        text += f" Shown on {', '.join(shown)}: NO SIGNAL there."
    note = pull_removal_note(session, source)
    if note:
        text += f" {note.split(':')[0]}."  # the path, without who reads it (said above)
    return text


def shown_on(session: Session, source: Source) -> list[str]:
    """ "<instance> output <n>" for each output the Core shows this source on."""
    return [
        f"{label} output {output}"
        for label, output in session.execute(
            select(Instance.label, Selection.output)
            .join(Selection, Selection.instance_id == Instance.id)
            .where(Selection.source_id == source.id)
            .order_by(func.lower(Instance.label), Selection.output)
        )
    ]


def delete_message(session: Session, source: Source) -> str:
    """Confirmation before deleting a source (web interface)."""
    text = f"Delete {source.label}? Its instance rights and matrix selections go with it."
    note = pull_removal_note(session, source)
    return f"{text} {note}" if note else text


def pull_removal_note(session: Session, source: Source) -> str | None:
    """What stopping the pull (or the publishing pattern) of this source cuts
    (ADR 0027, 0029): its path leaves MediaMTX, unless another source still
    asks for it. None: nothing removed."""
    published = source.generator is not None and source.media_path == "media_server"
    if not (source.media_pull_url or published) or not source.media_stream_id:
        return None
    if source.media_instance is None:
        return None
    sharing = [
        p
        for p in osmira_paths(session, source.media_instance.id)
        if p.path == source.media_stream_id and p.sources != [source.id]
    ]
    if sharing:
        return None
    readers = sorted(
        {
            right_instance.label
            for right_instance in session.scalars(
                select(Instance)
                .join(Right, Right.instance_id == Instance.id)
                .where(Right.source_id == source.id, Right.view | Right.decode)
            )
        },
        key=str.lower,
    )
    shown = shown_on(session, source)
    where = f"Path {source.media_stream_id} is removed from {source.media_instance.label}"
    read = f"read by {', '.join(readers)}" if readers else "read by no instance"
    return f"{where}: {read}" + (f"; shown on {', '.join(shown)}." if shown else ".")


def _check_pull(
    session: Session, source: Source, server: Instance, media: Media, configured: ConfiguredPaths
) -> None:
    """A pulled source (ADR 0027): its server is read by an agent, and its
    path is neither a path of the MediaMTX configuration nor pulled from
    another URL."""
    path = media.stream_id
    if server.node_id is None:
        raise ConflictError(
            f"media server {labels.named(server)} is read directly by the Core: a pulled "
            "source needs a media server read through the agent of its machine"
        )
    _check_osmira_path(session, source, server, path or "", media.pull_url or "", configured)


def _check_osmira_path(
    session: Session,
    source: Source,
    server: Instance,
    path: str,
    wanted: str,
    configured: ConfiguredPaths,
) -> None:
    """A path Osmira keeps (pulled from `wanted`, or "publisher"): no other
    source asks it another way, and it is not a path of the MediaMTX configuration."""
    others = [p for p in osmira_paths(session, server.id, include_disabled=True) if p.path == path]
    mine = [p for p in others if p.sources == [source.id]]
    # One sender per path: two patterns never publish to the same one.
    clashing = [p for p in others if p not in mine and (p.url != wanted or wanted == PUBLISHER)]
    if clashing:
        if wanted == PUBLISHER:
            how = "already kept by Osmira for another source"
        elif any(p.url == PUBLISHER for p in clashing):
            how = "published by a test pattern"
        else:
            how = "already pulled from another URL by another source"
        raise ConflictError(f"path {path} of media server {labels.named(server)} is {how}")
    if not others and path in (configured(server.id) or []):
        raise ConflictError(
            f"path {path} is in the MediaMTX configuration of media server "
            f"{labels.named(server)}: choose another path name"
            + ("" if wanted == PUBLISHER else ", or read it without pull_url")
        )


def _check_publish(
    session: Session, source: Source, server: Instance, media: Media, configured: ConfiguredPaths
) -> None:
    """A pattern published to a media server (ADR 0029): like a pulled source,
    the server is read by an agent and the path is Osmira's alone."""
    if server.node_id is None:
        raise ConflictError(
            f"media server {labels.named(server)} is read directly by the Core: a published "
            "pattern needs a media server read through the agent of its machine"
        )
    _check_osmira_path(session, source, server, media.stream_id or "", PUBLISHER, configured)


def _apply(
    session: Session, source: Source, data: SourceUpdate, configured: ConfiguredPaths = _unknown
) -> None:
    """Copy request data onto the table row (full replacement, except the password)."""
    media = data.media
    generator = data.generator
    maker = osmirabars.get_generator_instance(session, generator.instance_id) if generator else None
    source.label = data.label.strip()
    source.enabled = data.enabled
    source.media_path = media.path
    if media.path == "media_server":
        server = session.get(Instance, media.media_instance_id)
        if server is None or server.module != "mediamtx":
            raise NotFoundError(f"media server '{media.media_instance_id}' not found")
        if media.pull_url:
            _check_pull(session, source, server, media, configured)
        if maker is not None:
            _check_publish(session, source, server, media, configured)
        source.media_instance = server
        source.media_stream_id = media.stream_id
        source.media_pull_url = media.pull_url
        source.direct_mode = source.direct_host = source.direct_port = None
    else:
        source.media_instance = None
        source.media_stream_id = None
        source.media_pull_url = None
        source.direct_mode = media.mode
        source.direct_host = media.host
        source.direct_port = media.port
        if maker is not None:  # a listener pattern: the readers call its instance
            osmirabars.check_listener(session, source, maker, media.port or 0)
            source.direct_host = osmirabars.host_of(maker)
    computed = computed_url(source, srt_address_of(source.media_instance))
    # Sending back the computed URL (e.g. copied from a GET) is not an override.
    source.srt_url_override = media.srt_url if media.srt_url != computed else None
    refresh_url(source)
    source.media_type = media.type
    source.media_latency_ms = media.latency_ms
    source.media_codec = media.codec
    if maker is not None and generator is not None:
        osmirabars.check_encoder(session, maker, generator)
        source.media_codec = generator.codec  # the readers know what comes
    osmirabars.apply_generator(session, source, generator)
    source.control_driver = data.control.driver
    source.control_host = data.control.host
    source.control_port = data.control.port
    source.control_username = data.control.username
    source.control_options = catalog.check_options(
        session, data.control.driver, data.control.options
    )
    if data.control.password is not None:
        source.control_password = data.control.password or None
