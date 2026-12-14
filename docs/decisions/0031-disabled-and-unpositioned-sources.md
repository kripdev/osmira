# 0031 — Disabled sources, sources without a position

- Status: Accepted
- Date: 2026-12-14

## Context
A source that is not used for a while (a camera switched off, a test
pattern, a pulled stream not needed today) can only be deleted, which
loses its settings, its rights and the matrix choices. The user wants to
put it aside and bring it back in one click.

On an OsmiraCam instance every viewable source has a position: the gamepad
cycles through all of them. Some sources (a program feed, a multiviewer, a
test pattern) should be routable from the Core without being reached by the
gamepad.

From the Routing page, the user also wants to open a source by clicking its
name.

## Decision
1. **A source can be disabled** (`enabled: false`, editable through
   `PUT /api/sources/{id}` like `enabled` of an instance). For the rest of the
   system it is as if it no longer existed, but it stays in the database
   and in every list, greyed out with a neutral "Disabled" badge (Sources,
   Routing, instance page, Tally and UMD, Links). It is switched on and off
   from a toggle on each row of the Sources page, or in its form.
2. **Instances**: a disabled source is left out of the configuration of the
   instances: not decoded, not driven. Its id is sent in
   `disabled_sources` (only to instances with the `view` right on it; left
   out of the version while empty). An output showing it goes to NO SIGNAL,
   not to another source; the gamepad skips it; if it was the controlled
   camera, the camera gets a stop (ADR 0026).
3. **Kept**: rights, position, matrix choices, tally and UMD. When the
   source is enabled again, the outputs that showed it show it again.
4. **Pulled and generated sources**: the path of a disabled pulled source is
   removed from MediaMTX by its agent (ADR 0027), the FFmpeg of a disabled
   test pattern is stopped (ADR 0029). A source published to MediaMTX by a
   sender is no longer given to the instances; Osmira cannot stop it.
5. **Supervision**: no SRT statistics or links are shown for a disabled
   source. The tally received for it is kept but not shown.
6. **API**: a selection on a disabled source is refused (`409`). In the
   Routing grid its cells are inert ("Source disabled").
7. **Sources without a position.** The position of a right may be empty
   (`null`; typed `-` in the form, an empty field still takes the next free
   position). Such a source is viewable and routable from the Core, but out
   of the gamepad cycle (previous / next / n-th). When it is shown on the
   output the gamepad follows, nothing is preloaded around it and the
   gamepad starts again from the first positioned source. With the
   `control` right, the gamepad drives it while it is shown. In lists it
   comes after the positioned sources, by label.
8. **Routing**: the name of a source opens its form, and saving goes back to
   Routing.

## Options set aside
- Deleting and creating the source again: settings, rights and matrix
  choices lost.
- Switching an output that showed a disabled source to another source:
  surprising on air; NO SIGNAL says what happened.
- Refusing to disable a source on air: the user decides, the interface
  warns.
- A separate "Gamepad" checkbox for the position: one field is enough
  (`-` = none).
- Database migrations for these columns: the dev database is created again
  (ADR 0008, no migrations yet).

## Consequences
- New columns `sources.enabled` and nullable `rights.position`: an existing
  database must be created again.
- Agent contract: `position` may be `null` and `disabled_sources` is new;
  OsmiraCam modules are updated with the Core.
- A selection kept on a disabled source shows NO SIGNAL on the instance
  until the source is enabled again or another one is chosen.
