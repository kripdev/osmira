"""Configuration sent to a node: its instances, each with its own
configuration and version, and a node version (ADR 0008, ADR 0019)."""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from osmiracore.models import InputProfile, Right, Source
from osmiracore.schemas import (
    ConfigControl,
    ConfigInput,
    ConfigInstanceHeader,
    ConfigMedia,
    ConfigNodeHeader,
    ConfigProfile,
    ConfigSource,
    InstanceConfig,
    MediaMtxConfig,
    NodeConfig,
    NodeConfigInstance,
    OsmirabarsConfig,
    PatternConfig,
    PatternOutputConfig,
    ProfileData,
    PublishedPathConfig,
    PulledPathConfig,
    RightLevels,
)
from osmiracore.services import input_profiles, instances, mediamtx, nodes, osmirabars, sources


def build_node_config(session: Session, node_id: str) -> NodeConfig:
    """The enabled instances of the node, with their configurations. The node
    version changes when the node or any of its instances changes."""
    node = nodes.get_node(session, node_id)
    items = [
        NodeConfigInstance(
            id=instance.id,
            module=instance.module,
            version=(built := build_module_config(session, instance.id)).version,
            config=built,
        )
        for instance in nodes.node_instances(session, node_id, enabled_only=True)
    ]
    header = ConfigNodeHeader(id=node.id, label=node.label)
    content = {
        "node": header.model_dump(),
        "instances": [{"id": i.id, "module": i.module, "version": i.version} for i in items],
    }
    return NodeConfig(node=header, version=fingerprint(content), instances=items)


def build_module_config(
    session: Session, instance_id: str
) -> InstanceConfig | MediaMtxConfig | OsmirabarsConfig:
    """The configuration of an instance, in the shape of its module."""
    module = instances.get_instance(session, instance_id).module
    if module == mediamtx.MODULE:
        return build_mediamtx_config(session, instance_id)
    if module == osmirabars.MODULE:
        return build_osmirabars_config(session, instance_id)
    return build_instance_config(session, instance_id)


def build_osmirabars_config(session: Session, instance_id: str) -> OsmirabarsConfig:
    """The test patterns of an osmirabars instance (ADR 0029), each one with
    where it goes: the media server's SRT address and path, or its port."""
    instance = osmirabars.get_generator_instance(session, instance_id)
    header = ConfigInstanceHeader(id=instance.id, label=instance.label, outputs=0)
    patterns = [
        _pattern(source)
        for source in osmirabars.generated_sources(session, instance_id)
        if source.enabled  # a disabled pattern is stopped (ADR 0031)
    ]
    content = {"instance": header.model_dump(), "patterns": [p.model_dump() for p in patterns]}
    return OsmirabarsConfig(instance=header, version=fingerprint(content), patterns=patterns)


def _pattern(source: Source) -> PatternConfig:
    assert source.generator is not None
    if source.media_path == "media_server":
        address = sources.srt_address_of(source.media_instance) or ""
        host, _, port = address.rpartition(":")
        output = PatternOutputConfig(
            mode="publish",
            host=host.strip("[]") or None,
            port=int(port) if port.isdigit() else 8890,
            stream_id=source.media_stream_id,
            latency_ms=source.media_latency_ms,
        )
    else:
        output = PatternOutputConfig(
            mode="listener", port=source.direct_port or 0, latency_ms=source.media_latency_ms
        )
    return PatternConfig(
        id=source.id, label=source.label, output=output, **source.generator.settings
    )


def build_mediamtx_config(session: Session, instance_id: str) -> MediaMtxConfig:
    """Where the agent reads the MediaMTX API, with the credentials, and the
    paths it keeps there for the pulled sources (ADR 0027)."""
    server = mediamtx.get_server(session, instance_id)
    header = ConfigInstanceHeader(id=server.id, label=server.label, outputs=0)
    pulled = [
        PulledPathConfig(path=p.path, url=p.url) for p in sources.pulled_paths(session, server.id)
    ]
    published = [
        PublishedPathConfig(path=p.path) for p in sources.published_paths(session, server.id)
    ]
    content = {
        "instance": header.model_dump(),
        "api_url": server.api_url,
        "api_username": server.api_username,
        "api_password": server.api_password,
        "pulled_paths": [p.model_dump() for p in pulled],
    }
    if published:  # absent when empty: the versions of existing configurations stay
        content["published_paths"] = [p.model_dump() for p in published]
    return MediaMtxConfig(
        instance=header,
        version=fingerprint(content),
        api_url=server.api_url,
        api_username=server.api_username,
        api_password=server.api_password,
        pulled_paths=pulled,
        published_paths=published,
    )


def build_instance_config(session: Session, instance_id: str) -> InstanceConfig:
    """Sources the instance may show, in position order (it decodes a window
    of them, ADR 0022), how to drive those it may control, and its gamepad
    settings, with a content version. Disabled sources (ADR 0031) are left
    out; their ids are listed so that an output choosing one shows nothing."""
    instance = instances.get_instance(session, instance_id)
    # Minimum SRT latency of the instance (fragile link): the larger one wins.
    min_latency = int((instance.settings or {}).get("min_latency_ms") or 0)
    rows = session.execute(
        select(Right, Source)
        .join(Source, Source.id == Right.source_id)
        .where(Right.instance_id == instance_id, Right.view)
        .order_by(*instances.position_order())
    ).all()

    config_sources = [
        ConfigSource(
            id=source.id,
            label=source.label,
            position=right.position,
            rights=RightLevels(decode=right.decode, view=right.view, control=right.control),
            media=ConfigMedia(
                srt_url=source.media_srt_url,
                type=source.media_type,
                latency_ms=max(source.media_latency_ms, min_latency),
                codec=source.media_codec,
            ),
            control=_control(session, source) if right.control else None,
        )
        for right, source in rows
        if source.enabled
    ]
    disabled = [source.id for _right, source in rows if not source.enabled]
    instance_out = ConfigInstanceHeader(
        id=instance.id, label=instance.label, outputs=instance.outputs
    )
    config_input = _input(session, instance_id)
    content = {
        "instance": instance_out.model_dump(),
        "sources": [c.model_dump() for c in config_sources],
        "input": config_input.model_dump(),
    }
    if disabled:  # absent when empty: the versions of existing configurations stay
        content["disabled_sources"] = disabled
    return InstanceConfig(
        instance=instance_out,
        version=fingerprint(content),
        sources=config_sources,
        input=config_input,
        disabled_sources=disabled,
    )


def _control(session: Session, source: Source) -> ConfigControl | None:
    """Sent only to instances with the "control" right (credentials included)."""
    if source.control_driver == "none":
        return None
    return ConfigControl(
        driver=source.control_driver,
        host=source.control_host,
        port=source.control_port,
        username=source.control_username,
        password=source.control_password,
        options=source.control_options or {},
    )


def _input(session: Session, instance_id: str) -> ConfigInput:
    settings = input_profiles.get_instance_control(session, instance_id)
    profile = None
    if settings.profile_id is not None:
        row = session.get(InputProfile, settings.profile_id)
        if row is not None:
            data = ProfileData.model_validate(row.data)
            profile = ConfigProfile(id=row.id, label=row.label, **data.model_dump())
    return ConfigInput(output=settings.output, profile=profile)


def fingerprint(content: dict) -> str:
    """SHA-256 of canonical JSON: same content, same version, on any machine."""
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()
