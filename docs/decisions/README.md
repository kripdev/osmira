# Décisions d'architecture (ADR)

Un **ADR** (*Architecture Decision Record*, fiche de décision d'architecture)
est une note courte qui enregistre **une** décision importante : le contexte,
le choix fait, les options écartées et pourquoi, et les conséquences.

Pourquoi c'est utile :
- dans six mois, on sait **pourquoi** on a fait ce choix, pas seulement quoi ;
- les options écartées sont écrites : ni toi ni Claude Code ne les reproposerez
  sans raison nouvelle ;
- une décision qui change ne s'efface pas : on écrit un nouvel ADR qui
  « remplace » l'ancien, et l'historique reste lisible.

Règles :
- un fichier par décision, numéroté : `0001-titre-court.md` ;
- statut : `Proposé`, `Accepté`, `Remplacé par 00XX`, `Remplacé en partie
  par 00XX`, `Abandonné` ;
- court ; le détail va dans la doc (`architecture.md`, `pilotage.md`…) ;
- un ADR accepté ne change plus sur le fond : une décision qui change fait un
  nouvel ADR, et l'ancien reçoit seulement une ligne de renvoi en tête. En
  place, seulement des corrections : liens, coquilles, statut, renvoi,
  erreur de fait.

## Index

| N° | Décision | Statut |
|---|---|---|
| [0001](0001-moteur-video-c-ffmpeg-kms.md) | Moteur vidéo en C : FFmpeg `+rpt` + DRM/KMS direct | Accepté |
| [0002](0002-decodage-permanent-de-tous-les-flux.md) | Décoder en permanence tous les flux, n'en afficher qu'un | Accepté |
| [0003](0003-python-pour-agent-et-core.md) | Python pour l'agent OsmiraCam et pour OsmiraCore | Accepté |
| [0004](0004-ptz-direct-pi-vers-camera.md) | Commandes PTZ directes Pi → caméra, jamais via le Core | Accepté |
| [0005](0005-api-rest-sse.md) | Communication Core ↔ postes : REST + SSE (pas MQTT) | Accepté |
| [0006](0006-pilotes-cameras-et-entrees-modulaires.md) | Pilotes caméras et entrées manettes modulaires | Accepté |
| [0007](0007-monorepo-github-flow-ci.md) | Monorepo, GitHub flow, CI dès le départ | Accepté |
| [0008](0008-pile-osmiracore.md) | Pile technique d'OsmiraCore (uv, SQLAlchemy, Jinja2 + htmx, version par empreinte) | Accepté |
| [0009](0009-bascule-depuis-le-core.md) | Choix de la caméra affichée depuis le Core (matrice) | Accepté |
| [0010](0010-stats-srt-depuis-mediamtx.md) | Statistiques SRT lues par le Core dans l'API MediaMTX | Accepté |
| [0011](0011-source-des-cameras.md) | Source d'une caméra : serveur média ou direct, URL calculée ou imposée | Accepté |
| [0012](0012-contournement-libsrt-cleanup.md) | Contournement du décompte srt_startup/srt_cleanup de libsrt 1.5.4 | Accepté |
| [0013](0013-stats-srt-lues-dans-ptzview.md) | Statistiques SRT côté réception lues dans ptzview | Accepté |
| [0014](0014-ptzview-en-modules-independant-du-materiel.md) | `ptzview` découpé en modules, en C, indépendant du matériel | Accepté |
| [0015](0015-architecture-pilotage.md) | Architecture du pilotage : entrées, mappage, contrôleur, pilotes, catalogue remonté | Accepté |
| [0016](0016-manette-dualshock4.md) | Manette DualShock 4 : mappage, retour et bascule | Accepté |
| [0017](0017-sources.md) | Sources instead of cameras (stream type, via, controllable source) | Accepted |
| [0018](0018-declarative-drivers.md) | Declarative camera drivers stored in the Core (HTTP engine) | Superseded by 0024 |
| [0019](0019-nodes-agents-modules-instances.md) | Nodes, agent, modules, instances (one generic agent per node, module adapters) | Accepted, partly superseded by 0032 |
| [0020](0020-h264-decoding.md) | H.264 sources decoded in hardware by the player (`h264_v4l2m2m`), limit per node | Accepted |
| [0021](0021-control-right-on-its-own.md) | The control right stands on its own (set ahead; acts only on the shown source) | Accepted |
| [0022](0022-decoding-window.md) | Decoding window: many sources per operator, three decoded (amends 0002) | Accepted |
| [0023](0023-generated-ids-unique-labels.md) | Generated ids, unique labels, nodes that announce themselves (amends 0019) | Accepted |
| [0024](0024-drivers-known-per-release.md) | Drivers known per release (shared package `osmira-drivers`), declarative drivers removed (supersedes 0018) | Accepted |
| [0025](0025-agent-windows-service.md) | The agent as a Windows service (Shawl), node metrics on Windows (`psutil`) | Accepted |
| [0026](0026-agent-systemd-service.md) | The agent as a systemd service (user `osmira`), laid out like the future .deb; no stop sent after a brutal death | Accepted |
| [0027](0027-mediamtx-pulled-paths.md) | Sources pulled by MediaMTX, added through its API and kept by the agent; origin of each path shown | Accepted |
| [0028](0028-core-systemd-service.md) | The Core as a systemd service (`osmira-core`, user `osmira`), settings in environment variables, one data folder: the layout of the future .deb and Docker image | Accepted |
| [0029](0029-osmirabars-test-patterns.md) | Module `osmirabars`: test patterns made by FFmpeg, each one a generated source (`generator` block), published to MediaMTX or direct SRT listener | Accepted |
| [0030](0030-player-screen-hotplug.md) | Player: screens followed live through kernel hotplug events, output released on unplug, start without a screen, `connector = auto` = fixed port, missing mode refused and reported | Accepted |
| [0031](0031-disabled-and-unpositioned-sources.md) | Disabled sources (kept, greyed out, given to no instance, not pulled nor generated, NO SIGNAL on outputs showing them); sources without a position (routable, out of the gamepad cycle); source name in Routing opens its form | Accepted |
| [0032](0032-core-knows-its-modules.md) | The Core knows each module while there are three or four; the agent stays generic; a module contract on the Core side before OsmiraView (partly supersedes 0019) | Accepted |
| [0033](0033-measures-database.md) | Measurements in their own SQLite file `osmiracore-measures.db` (WAL, hourly purge, neither backed up nor imported; partly supersedes 0028) | Accepted |
| [0034](0034-osmiracam-window-engine.md) | A second OsmiraCam engine, `osmiracam-window`: one mpv window per output on a Linux desktop, same local API as the player, installed without root | Accepted |

## Modèle

```markdown
# 00XX — Titre

- Statut : Proposé
- Date : AAAA-MM-JJ

## Contexte
Le problème, les contraintes, ce qui oblige à décider.

## Décision
Ce qu'on fait.

## Options écartées
- Option A : pourquoi non.
- Option B : pourquoi non.

## Conséquences
Ce que ça implique (positif et négatif), ce qu'il faudra surveiller.
```
