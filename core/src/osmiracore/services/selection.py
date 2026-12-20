"""Source shown on each instance output, chosen from the Core (ADR 0009)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from osmiracore.models import Instance, Node, Right, Selection, Source
from osmiracore.schemas import (
    CellMedia,
    CellState,
    Matrix,
    MatrixDestination,
    MatrixSource,
    OutputSelection,
    PlayerOutput,
)
from osmiracore.services import instances, labels, sources
from osmiracore.services.errors import ConflictError, NotFoundError


def set_selection(session: Session, instance_id: str, output: int, source_id: str) -> None:
    instance = instances.get_instance(session, instance_id)
    source = sources.get_source(session, source_id)
    if not 1 <= output <= instance.outputs:
        raise NotFoundError(f"instance {labels.named(instance)} has no output {output}")
    if not source.enabled:
        raise ConflictError(f"source {labels.named(source)} is disabled (ADR 0031)")
    right = session.get(Right, (instance_id, source_id))
    if right is None or not right.view:
        raise ConflictError(
            f"instance {labels.named(instance)} has no 'view' right on source "
            f"{labels.named(source)}"
        )

    selection = session.get(Selection, (instance_id, output))
    if selection is None:
        session.add(Selection(instance_id=instance_id, output=output, source_id=source_id))
    else:
        selection.source_id = source_id
    session.commit()


def output_selections(session: Session, instance: Instance) -> list[OutputSelection]:
    """One entry per output of the instance, source_id None when nothing is chosen."""
    chosen = {
        s.output: s.source_id
        for s in session.scalars(select(Selection).where(Selection.instance_id == instance.id))
    }
    return [
        OutputSelection(output=n, source_id=chosen.get(n)) for n in range(1, instance.outputs + 1)
    ]


# Player input state with pictures arriving (see modules/osmiracam/player/src/config.c).
STREAMING = "streaming"


def cell_state(
    source_id: str,
    *,
    enabled: bool = True,
    allowed: bool,
    selected: str | None,
    shown: str | None,
    decoded: dict[str, str | None],
) -> CellState:
    """State of one cell. `selected`: the Core's choice for the output;
    `shown`: what the instance reports on it (None: unknown, e.g. offline);
    `decoded`: source id -> player state, for the sources the instance decodes;
    `enabled`: False for a disabled source, whose cells are all inert (ADR 0031)."""
    if not enabled:
        return "disabled"
    if shown == source_id:
        return "shown"
    if selected == source_id:
        return "pending"  # stays so until the instance shows it, online or not
    if not allowed:
        return "forbidden"
    if source_id in decoded:
        return "ready" if decoded[source_id] == STREAMING else "no_signal"
    return "idle"


def _cell_media(instance: Instance, source: Source, reported: CellMedia | None) -> CellMedia:
    """What the instance reports for a decoded cell; without a negotiated SRT
    latency (desktop engine), the latency it asks for, shown paler."""
    cell = reported.model_copy() if reported else CellMedia()
    if cell.latency_ms is None:
        cell.requested_latency_ms = instances.srt_latency(instance, source)
    return cell


# Cells whose source the instance receives: they show its latency and codec.
DECODED_CELLS = ("shown", "ready", "no_signal")


def build_matrix(
    session: Session,
    online: set[str] | None = None,
    outputs: dict[tuple[str, int], PlayerOutput] | None = None,
    decoded: dict[str, dict[str, str | None]] | None = None,
    online_nodes: set[str] | None = None,
    media: dict[str, dict[str, CellMedia]] | None = None,
) -> Matrix:
    """`online`: ids of the instances currently online; `outputs`: what they
    report for each output (see services.status.output_states); `decoded`:
    per online instance, the sources it decodes and their state
    (services.status.decoded_sources); `online_nodes`: ids of the nodes
    currently online; `media`: per online instance, the SRT latency and codec
    it receives (services.status.decoded_media), kept for the decoded cells
    (with the requested latency when no negotiated one is reported).

    Destinations are grouped by node: online nodes first, then by node label;
    in a node, by instance label."""
    rows = list(session.scalars(select(Source).order_by(func.lower(Source.label))))
    by_id = {c.id: c for c in rows}
    sources = [MatrixSource(source_id=c.id, label=c.label, enabled=c.enabled) for c in rows]
    destinations: list[MatrixDestination] = []
    node_by_id = {n.id: n for n in session.scalars(select(Node))}
    up = online_nodes or set()

    def order(instance: Instance) -> tuple[bool, str, str, str, str]:
        node = node_by_id.get(instance.node_id or "")
        node_label = node.label if node else ""
        return (
            instance.node_id not in up,
            node_label.lower(),
            instance.node_id or "",
            instance.label.lower(),
            instance.id,
        )

    for instance in sorted(instances.list_instances(session, receiving_only=True), key=order):
        node = node_by_id.get(instance.node_id or "")
        allowed = list(
            session.scalars(
                select(Right.source_id)
                .where(Right.instance_id == instance.id, Right.view)
                .order_by(Right.position.is_(None), Right.position)
            )
        )
        for selection in output_selections(session, instance):
            state = (outputs or {}).get((instance.id, selection.output))
            shown = state.shown_source if state else None
            instance_decoded = (decoded or {}).get(instance.id, {})
            cells = {
                s.source_id: cell_state(
                    s.source_id,
                    enabled=s.enabled,
                    allowed=s.source_id in allowed,
                    selected=selection.source_id,
                    shown=shown,
                    decoded=instance_decoded,
                )
                for s in sources
            }
            instance_media = (media or {}).get(instance.id, {})
            cell_media = {
                source_id: _cell_media(instance, by_id[source_id], instance_media.get(source_id))
                for source_id, state in cells.items()
                if state in DECODED_CELLS
            }
            destinations.append(
                MatrixDestination(
                    instance_id=instance.id,
                    instance_label=instance.label,
                    node_id=instance.node_id,
                    node_label=node.label if node else None,
                    node_online=instance.node_id in up,
                    output=selection.output,
                    selected=selection.source_id,
                    allowed=allowed,
                    online=instance.id in (online or set()),
                    connected=state.connected if state else None,
                    screen=state.screen if state else None,
                    reason=state.reason if state else None,
                    shown=shown,
                    cells=cells,
                    media=cell_media,
                )
            )
    return Matrix(sources=sources, destinations=destinations)
