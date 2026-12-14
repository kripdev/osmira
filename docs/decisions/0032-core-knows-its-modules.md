# 0032 — The Core knows its modules (for now)

- Status: Accepted
- Date: 2026-12-14
- Partly supersedes [ADR 0019](0019-nodes-agents-modules-instances.md)
  (decision 2, the Core side)

## Context
ADR 0019 (decision 2) says that adding a module "touches neither the agent
nor the heart of the Core". The audit of 2026-12-14 found it true for the
agent (it only knows `ModuleAdapter`), false for the Core: about twenty
tests on the module name (`if module == …`), and `osmirabars` named in 18
files of the Core (schemas, services, pages, table `source_generators`).
Each new module (OsmiraView, a tally module) costs as many Core files.

## Decision
- The **Core knows each module** (its settings, its pages, what it adds to
  the model) while there are three or four modules. The `if module ==` tests
  stay.
- The **agent stays generic**: no module name in it.
- A **module contract on the Core side** (each module gives the schema of its
  settings and the description of its form, like the drivers of ADR 0024)
  is decided **before OsmiraView**, in its own ADR.

## Options set aside
- **The module contract now**: the largest change of the audit, several
  PRs, for three modules that work; too early to know what OsmiraView needs.
- **Catalog sorted per module** (`{"osmiracam": {...}, ...}`): left flat, no
  conflict between the keys of the three modules (decision of 2026-12-14).

## Consequences
- Adding a module means changing the Core (schemas, services, web pages).
- To review when OsmiraView starts, or a fourth module comes, together with
  the catalog sorted per module.
