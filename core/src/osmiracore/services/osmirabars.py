"""Test patterns (ADR 0029): osmirabars instances and their generated sources.

A pattern is a source with a generator: the osmirabars instance that makes
it, and its picture and encoding. Where it goes comes from the source's
media block: published to a media server (path "media_server"), or an SRT
listener on its node (path "direct", the readers call the instance's host).
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from osmiracore.models import Instance, Source, SourceGenerator
from osmiracore.schemas import Generator, OsmirabarsSettings
from osmiracore.services import catalog, labels
from osmiracore.services.errors import ConflictError, NotFoundError

MODULE = "osmirabars"


def stored_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return OsmirabarsSettings.model_validate(settings).model_dump()


def host_of(instance: Instance) -> str | None:
    """Address the readers of its listener patterns call."""
    return (instance.settings or {}).get("host") or None


def get_generator_instance(session: Session, instance_id: str) -> Instance:
    instance = session.get(Instance, instance_id)
    if instance is None or instance.module != MODULE:
        raise NotFoundError(f"osmirabars instance '{instance_id}' not found")
    return instance


def generated_sources(session: Session, instance_id: str) -> list[Source]:
    """The patterns of an osmirabars instance, by label."""
    query = (
        select(Source)
        .join(SourceGenerator, SourceGenerator.source_id == Source.id)
        .where(SourceGenerator.instance_id == instance_id)
        .order_by(func.lower(Source.label))
    )
    return list(session.scalars(query).unique())


def published_on(session: Session, server_id: str) -> list[Source]:
    """Generated sources published to this media server, by label."""
    query = (
        select(Source)
        .join(SourceGenerator, SourceGenerator.source_id == Source.id)
        .where(Source.media_instance_id == server_id)
        .order_by(func.lower(Source.label))
    )
    return list(session.scalars(query).unique())


def check_encoder(session: Session, instance: Instance, generator: Generator) -> None:
    """A named encoder must be one the node reported working for this codec."""
    if generator.encoder == "auto":
        return
    found = catalog.node_catalog(session, instance.node_id) if instance.node_id else None
    reported = (found.catalog.osmirabars or {}) if found is not None else {}
    working = (reported.get("encoders") or {}).get(generator.codec) or []
    if generator.encoder not in working:
        where = f"node of {labels.named(instance)}"
        known = ", ".join(working) or "none reported"
        raise ConflictError(
            f"encoder {generator.encoder} does not work on the {where} for "
            f"{generator.codec} (working: {known}); use auto or one of them"
        )


def check_listener(session: Session, source: Source, instance: Instance, port: int) -> None:
    """A listener pattern: the instance has a host, its port is free on the node."""
    if not host_of(instance):
        raise ConflictError(
            f"osmirabars instance {labels.named(instance)} has no host: set the address "
            "the nodes reach it at, or publish the pattern to a media server"
        )
    query = (
        select(Source)
        .join(SourceGenerator, SourceGenerator.source_id == Source.id)
        .join(Instance, Instance.id == SourceGenerator.instance_id)
        .where(
            Instance.node_id == instance.node_id,
            Source.media_path == "direct",
            Source.direct_port == port,
            Source.id != source.id,
        )
    )
    taken = session.scalars(query).unique().first()
    if taken is not None:
        raise ConflictError(
            f"port {port} is already used by pattern {labels.named(taken)} on this node"
        )


def apply_generator(session: Session, source: Source, generator: Generator | None) -> None:
    """Store (or remove) the generator of a source; the caller checked it."""
    if generator is None:
        source.generator = None
        return
    settings = generator.model_dump(exclude={"instance_id"})
    if source.generator is None:
        source.generator = SourceGenerator(instance_id=generator.instance_id, settings=settings)
    else:
        source.generator.instance_id = generator.instance_id
        source.generator.settings = settings
    source.generator.instance = get_generator_instance(session, generator.instance_id)
