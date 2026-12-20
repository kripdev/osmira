# RoutingGrid

Which source each instance output shows (the matrix, ADR 0009): sources in rows, instance outputs in columns. The Core commands, the instance executes.

- Cell borders are 2px `border-strong`: the grid must read at a glance.
- `os-routing` table inside an `os-table__scroll` box; the source column stays on the left while the grid scrolls.
- **Column head**, three rows, the corner cell spanning them:
  - **node row** (`os-routing__node`, `surface-2`): the node's status dot and label, over all the columns of its instances; a link (`os-routing__head-link`) to its card on the Nodes page (`/nodes#node-<id>`, the card shows as `:target`).
  - **instance row** (`os-routing__instance`): status dot and instance label over its outputs; the whole cell is a link to the instance form, which goes back to Routing. The ID in `title`.
  - **output row** (`os-routing__head`): `os-routing__meta` lines: "Out N", the screen ("HDMI-A-1 1920x1080@50"). Problems in `os-routing__meta--warning`: "No screen".
  - No tally in the column head: it would sit next to the green online dot.
- **Nodes**: columns grouped by node, online nodes first, then by node label; in a node, by instance label. The first column of each node after the first one gets `os-routing__node-start` (head and cells): a 4px border marks where a node starts.
- **Row head**: source label (`os-routing__name`, the ID in `title`) followed by its tally dot (TallyBadge, compact form): red on program, green on preview, nothing otherwise. The label is a link (`a.os-routing__name`) to the source form, which goes back to Routing.
- **Disabled source** (ADR 0031): the row gets `os-routing__row--disabled` (label in `text-muted`, still a link) with a `neutral` "Disabled" StatusBadge after it; its cells are `os-route--disabled` (flat `surface-2`), inert spans like `forbidden` ones, titled "Source disabled".
- **Cells** (`os-route`): one color per state; the state is in `title` and `aria-label`.
  - **Decoded cells** (`shown`, `ready`, `no_signal`) of an online instance carry `os-route__media`: two small mono lines, the SRT latency negotiated with the sender ("120 ms") and the codec received ("HEVC", "H264"). Laid over the cell (absolute), so the cell keeps its size and the grid never moves; `on-accent` on `shown`, `text-secondary` elsewhere. Without a negotiated latency (the desktop engine reports no SRT figures), the latency the instance asks for (the source's, or the instance's minimum when larger) shows instead, paler (`os-route__media-requested`) and marked "≥120 ms": the negotiated one is never lower. A codec not reported is left out. The same values close the cell's `title` ("requested, not negotiated").
  - `os-route--shown`: on the output now. Solid `accent`: it is the selection, never red or green, so it is never read as tally.
  - `os-route--pending`: asked, not shown yet. Solid `warning`.
  - `os-route--ready`: decoded with signal, the switch is immediate. `success-bg`.
  - `os-route--no_signal`: decoded, no signal now. `surface-3` with a dashed `success` ring.
  - `os-route--idle`: allowed, not decoded (switching waits for a key frame). Empty.
  - `os-route--forbidden`: no view right. Hatched, not a button.
  - `os-route--disabled`: the source is disabled (ADR 0031). Flat `surface-2`, not a button; in the legend only while a source is disabled.
- A legend (`os-routing__legend`) lists every state under the grid.
- **Switching is immediate**: a press on a cell routes the source (on `pointerdown`, so a grid refresh between press and release cannot lose it). This is deliberate: OsmiraCam outputs are camera operators' monitors, not the program, so principle 4 (confirm what goes to air) does not apply. An output that really feeds the air will need a confirmation or a hold.
- The grid refreshes in place: rows by source, columns by node, instance then output (a node going offline moves its columns after the online ones).
