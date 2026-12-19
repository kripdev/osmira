# Osmira — instructions pour Claude Code

## Le projet

Osmira est un système de production vidéo à distance, construit par modules.
Premier module : **OsmiraCam** — un Raspberry Pi par cadreur, qui affiche une
caméra PTZ choisie parmi plusieurs (latence minimale, bascule instantanée) et
pilote cette caméra avec une manette. **OsmiraCore** est le serveur central qui
configure les instances OsmiraCam et leur envoie tally et UMD.

Vision et contraintes : @docs/vision.md
Architecture : @docs/architecture.md

## Vocabulaire

Glossaire (à respecter partout : code, docs, interface, commits) :
@docs/glossary.md

- **Un node héberge, une instance fait, l'agent relie** (ADR 0019).
- Ne jamais utiliser « station » ni « poste » pour un node (une machine).
  « Poste cadreur » n'est qu'un libellé d'interface pour une instance OsmiraCam.
- Le Core n'est pas un module.

## Langue et façon de travailler

- Réponds en français. **Tout le code en anglais** : identifiants, routes
  d'API, champs JSON, commentaires, messages de commit (termes du glossaire
  ci-dessus). **Depuis le 2026-11-29, tout nouveau document du dépôt
  (`docs/`, README, ADR, mesures) et tout nom de fichier sont aussi en
  anglais.** Les documents existants en français restent tels quels tant
  qu'on ne les retraduit pas. Les échanges avec l'utilisateur restent en
  français.
- Les manuels constructeurs ne sont pas versionnés (droits d'auteur, poids) :
  ils restent en local dans `docs/PTZ_manuals/` (ignoré par git) ; le dépôt
  garde une fiche de synthèse par marque dans `docs/drivers/`.
- L'utilisateur est technicien broadcast, à l'aise en Linux et ligne de commande,
  débutant en git et peu à l'aise en C. Explique les commandes git avant de les
  lancer, en une ligne.
- Commence chaque fonctionnalité en plan mode : propose un plan, attends la
  validation avant de modifier des fichiers.
- Petites étapes testables. Une fonctionnalité = une branche = une PR.
- Pas de nouvelle dépendance ni de changement d'architecture sans le proposer d'abord.

## Règles d'architecture (ne pas enfreindre)

- Les commandes PTZ vont **directement du node à la caméra** (l'instance
  OsmiraCam qui la pilote). Elles ne passent jamais par le Core.
- La vidéo va émetteurs (caméras, mires…) → (MediaMTX) → node. Elle ne passe
  jamais par le Core.
- Le Core sert uniquement à la configuration, aux droits, au tally, à l'UMD,
  au choix de la source affichée par sortie (matrice, ADR 0009 ; une source
  est un flux reçu, caméra ou non, ADR 0017) et à la supervision (état des
  nodes et des instances, stats SRT lues dans MediaMTX, ADR 0010). Il peut
  être loin : rien ne doit **s'arrêter** s'il tombe (image, pilotage,
  bascule locale). Le Core commande, l'instance exécute.
- Si le Core est injoignable, l'agent garde sa dernière configuration
  enregistrée et ses instances continuent (image + pilotage caméra).
- Communication agent ↔ Core : API REST + flux d'événements SSE. L'agent
  initie toujours la connexion. Pas de MQTT (ADR 0005).
- Pas encore d'authentification : le Core, l'agent et le player restent sur
  un réseau de confiance (réseau local ou VPN). Ne pas exposer le Core sur
  Internet (décision du 2026-12-14).
- Les commandes PTZ sont des vitesses : toute perte de manette, tout
  changement de caméra pilotée et tout arrêt de l'agent ou d'une instance
  doivent envoyer un **stop** à la caméra pilotée. Un agent tué brutalement
  ne peut plus rien envoyer, et rien ne le fait à sa place : un stop envoyé
  de l'extérieur couperait un autre opérateur (ADR 0026).
- Les marques de caméras et les types de manettes sont des modules
  interchangeables (pilotes, profils) : ajouter une marque ne doit pas
  toucher au reste du code.
- L'agent ne connaît aucun module (interface `ModuleAdapter`). Le Core, lui,
  connaît chaque module tant qu'il y en a 3 ou 4 (ADR 0032).
- Le moteur vidéo (`osmiracam-player`, en C) est une boîte noire pilotée en
  HTTP local. On le modifie rarement et seulement si nécessaire.
- Avant de reproposer une piste, vérifier qu'elle n'a pas été écartée dans
  `docs/decisions/`.

## Interface web du Core : système de design « Osmira Graphite »

Référence : `docs/design-system/` — `README.md` (principes, couleurs, typo,
contenu ; **à lire en premier**), `tokens.json`/`tokens.css` (tous les
tokens), `components.css` (composants `os-…`, sans framework), `fonts.css`,
`components/<Nom>/README.md` (règles d'usage) et `preview.html` (rendu de
référence). Le Core en sert des copies (`core/src/osmiracore/web/static/`,
polices dans `static/fonts/`) : modifier la référence puis recopier ;
`tests/test_design_system.py` échoue tant qu'elles diffèrent.

1. **Interface entièrement en anglais.** Les échanges restent en français.
2. Aucune couleur, taille ou police en dur dans l'interface : seulement les
   variables de `tokens.css` et les classes de `components.css`. S'il manque
   quelque chose, proposer un nouveau token ou composant (ajouté dans
   `docs/design-system/` puis copié) au lieu de le contourner.
3. Vocabulaire du glossaire : Node, Instance, Agent, Module, Adapter,
   Source, Output. Jamais « station ».
4. Navigation, dans cet ordre : Routing (page d'accueil), Sources, Nodes,
   Tally and UMD, Drivers ; puis, séparés en bas : Metrics, Core setup, API.
   Pas de page Overview pour l'instant (peut-être plus tard). **Pas de
   page Instances** : la page Nodes affiche chaque node avec ses instances
   (composant `NodeGroup`). **Pas de page Profiles** : la page Drivers
   montre Camera drivers, Input drivers (lecture seule, ceux de la
   release) et Input profiles ; les drivers de test (`fake`) n'apparaissent
   jamais dans l'interface.
5. Le Core ne reçoit pas de vidéo : aucune vignette ni zone vidéo. Les
   sorties s'affichent sous forme de données (`OutputTile`).
6. Champs de formulaire : jamais d'exemple pré-rempli ni de placeholder ;
   l'aide passe par le bouton « ? » (`os-info` et `os-popover`). Les valeurs
   en lecture seule utilisent `os-field--readonly`.
7. Tally ON AIR (badge plein) et erreurs (badge teinté avec icône) ne
   doivent jamais se ressembler.
8. Aucune ressource depuis Internet (CDN, polices) : l'interface doit
   marcher hors ligne.
9. Simplicité : pas de paragraphe d'explication en haut des pages ni de
   ligne d'aide sous les champs ; l'aide passe par le « ? ». Afficher le
   label, l'ID au survol (`title`). Pas de sous-menu « Advanced ».

Migration en cours, une page par PR : `style.css` met encore en forme les
pages pas encore passées au système de design.

## Organisation du dépôt

```
core/                      OsmiraCore : serveur central (Python, FastAPI) + interface web
drivers/                   paquet commun osmira-drivers (Python, osmira_drivers) : description
                           des pilotes de la release, lue par le Core et les modules (ADR 0024)
agent/                     agent générique du node (Python, osmira_agent) : lien Core,
                           config locale, supervision des instances, ModuleAdapter
modules/osmiracam/         module OsmiraCam (Python, osmiracam) : adapter, instance,
                           pilotage (manette, pilotes caméras), outil osmiracam-ptz
modules/osmiracam/player/  osmiracam-player (C : FFmpeg +rpt, DRM/KMS, cairo, libmicrohttpd)
modules/osmiracam/udev/    règle udev des LED de la manette
modules/mediamtx/          module mediamtx (Python, osmira_mediamtx) : adapter qui lit
                           l'API MediaMTX locale pour le Core (mode « through an agent »)
modules/osmirabars/        module osmirabars (Python) : mires de test faites par FFmpeg
                           (installé à part), une source générée par mire (ADR 0029)
docs/                      vision, architecture, decisions/ (ADR), mesures/, roadmap
```

## Commandes

- Moteur vidéo : `cd modules/osmiracam/player && make` (sur le Pi : paquets listés dans
  son README ; doit compiler sans avertissement).
- Compilation stricte, identique à la CI :
  `cd modules/osmiracam/player && CFLAGS="-O2 -g -Wall -Wextra -Werror" make`
  (CFLAGS par l'environnement, pas en argument de `make`).
- CI GitHub : un seul workflow, `.github/workflows/ci.yml`. Sur une PR, le
  job `changes` regarde les fichiers modifiés et ne lance que les jobs des
  parties touchées et de celles qui en dépendent (`drivers/` → Core,
  drivers, OsmiraCam ; `agent/` ou `uv.lock` racine → agent, OsmiraCam,
  mediamtx ; `.github/` → tout ; doc seule → rien). Sur `main`, tout est
  testé. Jobs : `core`, `drivers`, `agent` (Linux et Windows), `osmiracam`,
  `mediamtx` (Linux et Windows), `osmirabars` (Linux et Windows), `player`, `windows-service` (agent installé
  en service Windows par `agent/windows/install.ps1`), `linux-service` (agent
  installé en service systemd par `agent/linux/install.sh`), `linux-user` (agent
  et OsmiraCam installés sans root sur un bureau par `agent/linux/install-user.sh`), `core-service`
  (Core installé en service systemd par `core/linux/install.sh`, ADR 0028). **Seul check obligatoire de
  `main` : `ci-ok`** (échoue si un job lancé a échoué ; un job sauté compte
  comme réussi). Nouvelle partie ou nouveau job : l'ajouter au filtre de
  `changes` et aux `needs` de `ci-ok`.
- Le job `player` compile `osmiracam-player` sur ubuntu-latest. FFmpeg y est
  standard (sans `+rpt`) : la CI vérifie la compilation, pas le
  fonctionnement sur le Pi.
- OsmiraCore (`cd core`, outil `uv`) :
  - `uv sync` : installe l'environnement et les dépendances figées (`uv.lock`) ;
  - `uv run pytest` : tests ;
  - `uv run ruff check` et `uv run ruff format --check` : style (la CI échoue
    sinon ; `uv run ruff format` corrige la mise en forme) ;
  - `uv run uvicorn osmiracore.main:app --reload` : serveur de dev sur
    http://localhost:8000 (interface web sur `/`, doc interactive de l'API sur
    `/docs`). Ajouter `--host 0.0.0.0` pour qu'un Pi puisse le joindre.
- Agent et modules : un **workspace uv** (`pyproject.toml` et `uv.lock` à la
  racine), un seul environnement. Mêmes commandes que le Core
  (`uv sync`, `uv run pytest`, `uv run ruff check`, `uv run ruff format`),
  dans `agent/` (agent seul, faux adapters), `drivers/` (description des
  pilotes) ou `modules/osmiracam/` (module avec l'agent). Le Core dépend de
  `drivers/` par un chemin (`core/pyproject.toml`). Lancement depuis `modules/osmiracam` :
  `uv run osmira-agent -c ../../agent/agent.toml` (voir les READMEs) ;
  pour mediamtx, lancer l'agent depuis `modules/mediamtx` sur la machine
  MediaMTX ; pour osmirabars, depuis `modules/osmirabars` (FFmpeg dans le PATH).

## Conventions

- Python 3.13+ (version des cibles : Trixie, Debian, Python embarqué
  Windows), typage (type hints) partout, `ruff` pour le style, `pytest`.
- Séparer la logique du matériel : fausse caméra et fausse manette pour les
  tests, afin que la CI GitHub tourne sans Pi ni caméra.
- Commits au format Conventional Commits : `feat:`, `fix:`, `docs:`,
  `refactor:`, `test:`, `ci:`, `chore:`.
- Aucun secret dans git (identifiants caméras, jetons des Pi) : fichier
  `.example` versionné, vrai fichier dans `.gitignore`.
- Quand une décision change, écrire un nouvel ADR dans la même PR (un ADR
  accepté ne change pas sur le fond, voir `docs/decisions/README.md`).
- Les résultats de tests sur le matériel vont dans `docs/mesures/`.

## Matériel de référence

Raspberry Pi 4, 1 Go de RAM, Raspberry Pi OS Trixie sans bureau. Mémoire CMA
limitée : chaque décodeur (HEVC ou H.264) coûte de l'ordre de 85 à 90 Mo de
CMA. Capacité : 4 flux 1080p50 maximum, dont au plus un en H.264 (bloc
`bcm2835-codec`, ADR 0020 ; surchargé, il peut se bloquer jusqu'à empêcher le
reboot). Détails : `docs/environnement-de-test.md` et `docs/mesures/`.
