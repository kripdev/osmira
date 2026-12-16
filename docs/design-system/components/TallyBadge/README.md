# TallyBadge

A solid badge showing that a source is on program (ON AIR) or on preview (PREVIEW).

- Only for tally state coming from the switcher. Never for errors or success.
- Always uppercase, always solid fill. This form is what separates it from a red error badge.
- Must update instantly with the tally event; no fade or animation.
- **Compact form, a dot** (`os-dot--program`, `os-dot--preview`): where space is short, such as the rows of the RoutingGrid. Solid `tally-program` / `tally-preview`, 10px with a ring, no text; the state goes in `title`. An error is never a lone red dot: it stays a tinted badge with its icon.
- **Tally text** (`os-tally-text--program`, `os-tally-text--preview`): a text tied to a source, such as its UMD in the Sources table, coloured after its tally (red PGM, green PVW, default colour when off). Text colour only, never a fill: it does not compete with the badge, and an error stays a tinted badge with its icon.
