# Feuille de route

## Fait
- [x] Maquette du moteur vidéo `ptzview` : 4 flux HEVC 1080p50, bascule
  18–60 ms, calques tally/UMD/NO SIGNAL, API HTTP, reconnexion.
- [x] Choix d'architecture (voir `decisions/`).

## Étape 1 — Mise en place du dépôt
- [x] Dépôt `osmira` sur GitHub, `ptzview` dans `osmiracam/player/`.
- [x] Documentation de départ (ce dossier) + `CLAUDE.md`.
- [x] Protection de `main` (PR obligatoire, job `build` requis).
- [x] CI minimale (compilation de `ptzview`).

## Étape 2 — Conception d'OsmiraCore (sans code)
- [x] Modèle de données détaillé (`docs/data-model.md`) : site, caméra
  (média + contrôle), poste, profil de manette, droits, tally/UMD.
- [x] Spécification de l'API REST + SSE (`docs/api.md`) : incrément 1
  détaillé, SSE et signal de vie esquissés.
- [x] Pile technique du Core (ADR 0008).
- [ ] Maquettes des écrans de l'interface web.

## Étape 3 — Visualisation de bout en bout (priorité)
But : voir les caméras sur le Pi, choisir celles d'une station et la caméra
affichée depuis le Core. Pas de pilotage PTZ à cette étape.
- [x] OsmiraCore : API caméras, stations (postes) et droits.
- [x] OsmiraCore : `GET /api/stations/{id}/config` versionnée (média seul).
- [x] OsmiraCore : caméra affichée par sortie (matrice) + flux SSE (`select`,
  `config_changed`).
- [x] Agent OsmiraCam minimal : récupère sa config, la garde en local, lance
  `ptzview` et le relance quand la config change.
- [x] Agent : écoute le SSE et bascule `ptzview`.
- [x] Interface web : matrice de bascule (caméras en lignes, sorties des
  stations en colonnes, repérées par l'identifiant de la station).
- [x] Interface web : pages caméras, stations, droits.
- [x] État des postes : signal de vie de l'agent (versions, matériel, flux),
  en ligne / hors ligne dans les pages Stations et Matrice.
- [x] Paramètres média des caméras en « auto » (format reçu remonté par les
  postes ; codec via MediaMTX avec les stats SRT).
- [x] Stats SRT : collecte dans MediaMTX (2 liaisons par image), postes
  reconnus par leur streamid, codec des caméras (ADR 0010).
- [x] Historique des liaisons (paires de bouts, liaisons directes par les
  relevés des postes) et page Links (période, tableau, courbes uPlot).
- [x] Mesures système de chaque poste (CPU, température, alimentation, RAM,
  CMA, réseau, processus) et page par station avec courbes.
- [ ] Sessions de mesure (protégées de la purge) et export CSV.
- [x] `ptzview` : publier les stats SRT côté réception (ADR 0013), remontées
  par l'agent.
- [x] Core : stocker et afficher les stats SRT côté réception (pages Links,
  station).
- [x] `ptzview` : changement d'une entrée à chaud (`/input/N`), entrées
  désactivées ; l'agent ne touche que les entrées modifiées.
- [x] `ptzview` découpé en modules, indépendant du matériel (ADR 0014).
- [x] `ptzview` : nombre de caméras configurable (`cameras`, `slots` de l'agent).
- [x] `ptzview` : plusieurs sorties vidéo (`outputs`, `/output/M/select/N`),
  essayé avec un seul écran.
- [x] Agent : une caméra par sortie (sélections du Core pour chaque sortie).
- [x] Essai à deux écrans (deux sorties HDMI du Pi 4) : les deux en
  1920x1080@50 le 2026-12-07, une fois l'EDID de l'écran lu sur les deux ports.
- [x] ~~Lecteur : si le mode demandé (`hdmi_mode`) n'existe pas sur un écran,
  prendre son mode préféré~~ écarté : la sortie reste éteinte et la raison
  est remontée au Core (ADR 0030). Vu le 2026-12-07 : écran sur une autre entrée au démarrage, pas
  d'EDID, modes de secours seulement (1024x768 au mieux).
- [x] Lecteur : relire les écrans quand on en branche un (hotplug), ADR 0030 :
  événements du noyau, sortie libérée au débranchement, démarrage sans écran,
  `connector = auto` = prise fixe.
- [x] Core : état de chaque sortie dans l'interface (matrice : écran, « no screen »,
  « showing … » ; page Stations : une ligne par sortie).
- [x] Core : fermer les flux SSE à l'arrêt (l'ancien processus uvicorn
  attendait la fin des flux des postes et ne s'arrêtait pas ; constaté le
  2026-11-28).
- [x] Core : tally et UMD par caméra (`POST /api/tally`, `POST /api/umd`),
  événements SSE `tally` et `umd`, page Tally.
- [x] Agent : tally et UMD sur `ptzview`, barre lumineuse rouge/verte
  (`mesures/2026-11-29-tally-umd-bench.md`).
- [x] Les caméras deviennent des **sources** (ADR 0017) : type de flux (`srt`),
  `via` direct par défaut ou serveur média, source « contrôlable » = caméra ;
  Core et agent renommés ensemble (base du Core recréée).
- [x] Matrice en grille de couleurs : bleu = affichée (état remonté par le
  poste), vert = décodée et prête, orange = demandée pas encore acquittée,
  vide = non décodée, X = pas de droit ; état envoyé aussitôt après une bascule.
- [ ] Essai de l'agent renommé sur panelTest (liste complète des essais en
  attente du Pi : `bench-checklist.md`).

## Étape 4 — Pilotage PTZ (conception : `pilotage.md`, ADR 0015)
- [x] Architecture du pilotage : entrées, mappage, contrôleur, pilotes, catalogue.
- [x] Agent : actions génériques, interface `CameraDriver` et base à débit
  limité, registre, pilote `fake`, contrôleur avec sécurité « homme mort »
  (tests seuls).
- [x] Agent : pilote Panasonic (AW-UE150), testé contre un faux serveur HTTP ;
  outil en ligne de commande pour l'essayer sur une vraie caméra.
- [x] Agent : entrée DualShock 4 (`evdev`, USB), modèle de manette, outils
  `osmiracam-ptz inputs|monitor` (ADR 0016).
- [x] Essai de la DS4 sur panelTest (`osmiracam-ptz monitor`) : codes du
  modèle confirmés, zone morte nécessaire 0,15, débranchement détecté ;
  latence Pi → UE150 22–37 ms (`mesures/2026-11-28-ds4-pi.md`).
- [x] Agent : mappage par profil (zone morte, courbe, inversion, vitesse max,
  appui long = mémoriser le preset), profil DS4 par défaut, `osmiracam-ptz drive`
  (mémorisation désactivée par défaut, `--allow-store`) ; identifiant de
  manette par son numéro unique.
- [x] Banc : `drive` sur panelTest avec la DS4 et l'UE150 (sens bons, stop
  55–70 ms après un débranchement ; `mesures/2026-11-28-ds4-pi.md`).
- [x] Agent : retour manette (barre lumineuse bleu/orange, vibration sur preset
  et erreur, désactivée par défaut, `rumble` dans le profil ; règle udev pour
  les LED). Rouge/vert avec le tally : fait (2026-11-29).
- [x] Core : bibliothèque de profils et éditeur sur le dessin de la DS4
  (sensibilité des axes, vibration), profil et sortie suivie par poste, blocs
  `control` et `input` dans la config des postes.
- [x] Core : catalogue remonté par les agents (pilotes, entrées, manettes),
  menu des pilotes et champs d'options sur la page Caméras, pilote inconnu
  d'un poste signalé (PR D2).
- [x] Agent : branchement dans l'agent (`pilot.py`) ; bascule à la manette
  remontée au Core, gardée si le Core est injoignable.
- [x] Premier essai d'une AW-UE150 depuis le PC (`osmiracam-ptz`) : sens des
  axes, latence d'une commande 24–53 ms, stop sur Ctrl+C
  (`mesures/2026-11-28-ue150-pilotage.md`).
- [x] Banc en conditions réelles : Core (PC) + panelTest + DS4 + UE150, pilotage
  par l'agent, bascule à la croix suivie par la matrice, Core arrêté sans
  effet sur le pilotage (`mesures/2026-11-28-pilotage-agent.md`).

- [x] Pilotes déclaratifs écrits dans le Core (ADR 0018) : page Drivers,
  `/api/drivers`, moteur HTTP de l'agent, exemple Panasonic identique au pilote
  intégré, `osmiracam-ptz --definition`.
- [x] ~~Essai du pilote déclaratif Panasonic sur l'UE150~~ : abandonné, les
  pilotes déclaratifs sont retirés (ADR 0024).

## Refonte nodes / agent / modules / instances (ADR 0019)
Une PR par étape, système fonctionnel et CI verte après chacune.
- [x] 1. Vocabulaire (`glossary.md`) et ADR 0019, sans code.
- [x] 2. Réorganisation du dépôt (`core/`, `agent/`, `modules/osmiracam/`…),
  déplacements seuls, CI comprise.
- [x] 3. Agent générique (`osmira_agent`, `ModuleAdapter`, supervision par
  instance) + adapter OsmiraCam ; `ptzview` renommé `osmiracam-player` ;
  Core inchangé.
- [x] 4. Core en nodes + instances (base recréée), pages Nodes et Instances,
  agent sur `/api/nodes/...` ; architecture, modèle et API réécrits en anglais.
- [x] 5. Module MediaMTX : adapter côté Core et côté agent (ADR 0010 complété
  ou remplacé).
- [x] 6. Essai sur le banc (`bench-checklist.md`, résultats dans `mesures/`).

## Ensuite
- [x] Pilote Sony FR7 en HTTP (`sony_cgi`, `drivers/Sony_ILME-FR7.md`) ;
  focus en vitesse imité par pas `AbsoluteFocus` (`Move` sans effet même
  avec une image).
- [x] FR7 comme source (RTSP H.265 Main tiré par MediaMTX, 25 i/s : sortie
  de la caméra laissée en 1080i50) et pilotée à la DS4 sur panelTest.
- [x] FR7 en SRT/H.264 tirée par MediaMTX (`?latency=20`) et décodée par le
  Pi ; latence comparée au RTSP/H.265 (`mesures/2026-12-01-fr7-srt-h264-via-mediamtx.md`).
- [x] Sources SRT/H.264 décodées en matériel par le lecteur (`h264_v4l2m2m` ;
  sur Pi 4, au plus un H.264 1080p50 parmi 4 flux ; ADR 0020,
  `mesures/2026-12-01-h264-decode-pi4.md`).
- [x] Core : limite de décodages H.264 par node (`max_h264_decoders`, 1 par
  défaut, ADR 0020), avertissement si un codec appris ensuite la dépasse.
- [x] Fenêtre de décodage (ADR 0022) : autant de sources que voulu par
  opérateur, la source affichée et ses deux voisines décodées
  (`mesures/2026-12-07-decoding-window.md`).
- [x] Pilote Canon CR-N en HTTP (`canon_wvhttp`, `drivers/Canon_CR-N300.md`) :
  intégré plutôt que déclaratif, car l'API veut un mot de direction
  (`left`/`right`/`stop`) et une vitesse séparée, que le format déclaratif
  ne sait pas produire ; latence mesurée en direct
  (`mesures/2026-12-09-canon-cr-n300.md`). Réglages du flux (API de
  réglages, SRT au firmware 1.8.0, un seul lecteur SRT, audio coupé =
  ~200 ms tête → image, sortie 1080i) : `mesures/2026-12-19-canon-cr-n300-video.md`
  (#149). À faire : chemin MediaMTX → Pi, enregistrement de preset.
- [x] UE150 remesurée avec l'audio du flux coupé : aucun gain en SRT
  (piste silencieuse toujours envoyée), ~45 ms en RTSP ; RTSP H.265 1080p50
  sans audio lu en direct : ~210 ms contre ~295-315 ms en SRT
  (`mesures/2027-01-01-ue150-audio-rtsp-latency.md`).
- [ ] UE150 en RTSP sans audio à travers MediaMTX, comparée au SRT dans la
  même session, et stabilité du RTSP (pertes de paquets).
- [ ] Remesurer la FR7 avec l'audio du flux coupé.
- [x] Pilotes connus par release (ADR 0024) : paquet commun `osmira-drivers`
  lu par le Core et les modules, le Core connaît les pilotes sans agent ;
  pilotes déclaratifs retirés (aucune vraie marque n'a pu s'en servir).
- [x] Input drivers (modèle DS4, profil par défaut) dans `osmira-drivers`, à
  la place des copies du module et du Core ; « Tested with » et « test only »
  pour les camera drivers.
- [x] Nouvelle page Drivers (Camera drivers, Input drivers, Input profiles ;
  `/profiles` y renvoie), `fake` et « None » cachés dans l'interface : la
  case Controllable suffit, un driver est alors obligatoire.
- [ ] Éditeur de profil à passer au système de design (placeholders,
  « Used by » en identifiants).
- [ ] Pilote VISCA over IP (multi-marques, focus en vitesse sur la FR7).
- [ ] Pupitre du fabricant (AW-RP150…) : comme entrée d'Osmira ou en cohabitation.
- [ ] Modules de tally (mélangeur…). Avant : `bus.sync` ciblé (ne recalculer
  que les nodes concernés) ; `POST /api/tally` mesuré à 112 ms pour 60 nodes
  (audit du 2026-12-14), et la quarantaine d'appels à `bus.sync` est écrite
  à la main.
- [ ] Module de mires et signaux de test `osmirabars` (ADR 0029) :
  (1) installateurs à plusieurs modules par node [x] ; (2) module (FFmpeg,
  catalogue des encodeurs, statut par mire) [x] ; (3) chemins publiés dans
  le module mediamtx [x] ; (4) Core : bloc `generator` [x, 4a], page de l'instance [x, 4b] ;
  (5) banc sur le PC MediaMTX [x, `docs/mesures/2026-12-13-osmirabars-bench.md`,
  dérive du flash et lecture par le Pi à faire]. Une instance sur un node génère des mires animées
  (image, heure, numéro d'image) et les envoie en SRT, en listener ou
  vers MediaMTX, comme des sources. Remplace les scripts PowerShell faits
  à la main sur la machine MediaMTX. Mesure de latence : un flash
  synchronisé sur l'horloge (début de chaque seconde, NTP), vu par une
  photodiode sur l'écran du Pi (GPIO) ; filmé par une caméra, il mesure
  aussi la caméra. À préciser : encodeur selon la machine (Quick Sync,
  NVENC, CPU), H.264 ou HEVC, cadence, débit.
- [ ] Plusieurs sites, relais local.
- [x] Agent en service systemd (ADR 0026) : utilisateur `osmira`,
  `/opt/osmira`, `/etc/osmira`, `/var/lib/osmira`, `agent/linux/install.sh`,
  testé en CI (job `linux-service`).
- [x] Essai au banc du service systemd sur panelTest (reprise de l'agent
  lancé à la main, arrêt propre, relance après plantage, reboot) :
  `mesures/2026-12-11-systemd-service.md`. Manette à essayer.
- [x] Core en service systemd (ADR 0028) : service `osmira-core`,
  `/opt/osmira/core-venv`, `/etc/osmira/core.env`, `/var/lib/osmira-core`
  (sauvegarde de la base à chaque mise à jour), `core/linux/install.sh`,
  testé en CI (job `core-service`).
- [x] Core de dev passé en service (reprise de sa base, reboot) :
  `mesures/2026-12-13-core-systemd-service.md`.
- [ ] Paquets `.deb` (agent arm64 et amd64, Core) avec la même disposition.
  Avant (et avant le `.msi`) : une version commune à tout le dépôt, tags
  `v*`, version de chaque node affichée sur la page Nodes ; aujourd'hui tout
  est en 0.1.0 (mediamtx 0.3.0), sans tag (audit du 2026-12-14).
- [ ] Mesurer l'UE150 sans stop (agent tué pendant un panoramique lent).
- [ ] Déploiement : Docker pour le Core (mêmes variables `core.env`, volume
  `/var/lib/osmira-core`, ADR 0028), CD.
- [x] Agent sous Windows : décision (ADR 0025) — service Windows par Shawl,
  métriques et infos machine par `psutil` (Windows seulement), journal en
  fichier, `status.json`.
- [x] Agent sous Windows, étape 2 : métriques et infos machine (`psutil`),
  journal en fichier tournant, `state/status.json`. CI Linux + Windows.
- [x] Agent sous Windows, étape 3 : Python autonome + Shawl + service
  `OsmiraAgent` par `agent/windows/install.ps1`, testé en CI (job
  `windows-service`).
- [x] Essai au banc du service sur Windows 10 1607 (reprise de l'agent
  lancé par `wmic`, arrêt propre, relance après plantage, redémarrage) :
  `mesures/2026-12-11-windows-service.md`.
- [ ] Même essai sur Windows 11, et sur une machine sans ouverture de
  session automatique.
- [ ] Plus tard (chacun son ADR) : `.msi` WiX, icône `osmira-tray`,
  signature du code.
- [x] Essai au banc de l'API MediaMTX (chemins ajoutés à chaud, perdus au
  redémarrage et à toute modification de `mediamtx.yml`) :
  `mesures/2026-12-11-mediamtx-api-paths.md`.
- [x] Sources tirées par MediaMTX (ADR 0027) : (1) réconciliation dans le
  module `mediamtx`, (2) Core (`media.pull_url`, `pulled_paths`, états).
  Essai au banc sans caméras : `mesures/2026-12-11-pulled-paths-bench.md`.
- [x] Sources tirées, étape 3 : interface (champ URL, origine Osmira /
  MediaMTX configuration ; réglages du media server et Exposed media sur
  une seule page, rafraîchie toutes les 5 s ; Create source / Create pulled
  source ; confirmation avant de retirer un chemin).
- [ ] Sources tirées : essai avec image (caméras allumées), temps de retour
  du flux après un rechargement de `mediamtx.yml`.
- [ ] MediaMTX en service (Windows, systemd), installation séparée et
  facultative : son propre ADR.
- [x] Sources, ADR 0031 (#124 à #129) : activer / désactiver une source
  sans la supprimer (Core, module OsmiraCam, interface grisée partout) ;
  source sans position sur une instance (`-`, routable depuis le Core, hors
  du cycle de la manette) ; dans Routing, le nom d'une source ouvre son
  formulaire. Essai au banc : `mesures/2026-12-14-disabled-sources-bench.md`
  (player corrigé : #130, #132 ; Routing : #131).
- [x] Sources (demandé le 2026-12-14) : colonne UMD dans la page Sources
  (#142), dupliquer une source depuis la liste (#143).
- [x] Audit du 2026-12-14 : doc et ADR 0032 (#137), ancien code retiré et
  Python 3.13 (#138), API du player sur `127.0.0.1` par défaut
  (`http_bind`, #139), test commun des profils d'entrée Core / OsmiraCam
  (#141), mesures dans une base à part `osmiracore-measures.db` (ADR 0033,
  #144).
- [ ] Système de design, fin de la migration (audit D3) : tokens de
  couleur des courbes, pages Links, Link detail et Node metrics, puis
  suppression de `style.css`.
- [x] Moteur pour un bureau Linux `osmiracam-window` (ADR 0034, #147,
  #148, #150, #151) : une fenêtre mpv par sortie, calques, fermeture =
  arrêt de l'agent, installation sans root (`agent/linux/install-user.sh`,
  job CI `linux-user`).
- [ ] Moteur bureau : note de banc (manette sur une caméra pilotable,
  latence glass-to-glass).
- [x] Interface du Core (retours du 2026-12-20) : « Physical video
  outputs » (#152), Routing groupé par node, en-tête d'instance vers son
  formulaire (#153), latence SRT et codec dans les cellules décodées
  (#154), latence SRT minimale par instance OsmiraCam (#155), latence
  demandée en pâle quand aucune n'est négociée (#156).
- [ ] À vérifier sur panelTest : latence négociée dans les cellules
  Routing, minimum de 200 ms sur une instance.
- [ ] Routing : replier, masquer ou filtrer les nodes (plus tard).
- [x] Licence GPL-3.0-or-later (#146) et README en anglais (#145).

## Questions ouvertes
- Mires via MediaMTX vers un lecteur distant à ~92 % du temps réel
  (MediaMTX saute ~1,6 s toutes les ~19,5 s ; lecteur local sur le PC à
  50 i/s, envoi direct à 50 i/s ; caméras via le même MediaMTX à 49,8 i/s) :
  propre aux flux faits par FFmpeg, cause non trouvée (2026-12-16). Le
  player lit aussi les listeners directs à ~42,7 i/s, à creuser. Note dans
  `mesures/` une fois la cause comprise.

- Origine des pertes SRT MediaMTX → Pi : trouvée le 2026-11-28, c'était le
  tunnel NetBird fait par le Pi (7–8,5 %) ; ~0,3 % avec le VPN sur le routeur
  du site (`mesures/2026-11-28-vpn-routeur.md`). Reste à confirmer en
  endurance, et à savoir pourquoi le tunnel du Pi perdait autant.
- Latence SRT définitive : 20 ou 40 ms ? À 20 ms, beaucoup de retransmissions
  MediaMTX → Pi arrivent après l'heure de lecture (`belated` : 20 000–32 000
  par entrée en 18 min environ) et quelques dizaines de paquets sont jetés
  (`mesures/2026-11-28-srt-dropped-doublons.md`).
- Débit réel des caméras (~16 Mb/s mesurés vs 12,8 visés).
- Nombre de flux réels par Pi 4 : 6 mires 1080p ~43 i/s tiennent 25 s (CMA libre
  85 Mo), à confirmer en endurance à 50 i/s (voir `mesures/2026-11-28-nombre-de-cameras.md`).
- Latence de bout en bout à mesurer sur place.
- Latence commande PTZ → image (2026-11-29, mesurée à distance depuis le PC) :
  ~100 ms de pilotage + ~200 ms de rampe de la caméra, puis **~400 ms de
  chemin vidéo**, dont ~350 ms dans la caméra (même son MJPEG : ~200 ms).
  Piste : réglages de streaming de l'UE150 (`mesures/2026-11-29-ptz-to-picture-latency.md`).
  Réglages essayés (débit 16–24 Mb/s, 25 i/s, SRT H.264) : aucun gain, le
  réglage d'origine SRT H.265 1080p50 reste le meilleur (~350 ms)
  (`mesures/2026-11-29-ue150-streaming-settings.md`).
- Stabilité de la CMA sur une endurance de 30 min et plus. Essai du 27/11 :
  CMA libre 21–28 Mo (basse), coupure simultanée des 4 flux quand un seul cale
  (défaut libsrt 1.5.4, contourné : ADR 0012) ; voir `mesures/2026-11-27-endurance-30min.md`.
- Comportement de chaque marque de caméra si elle ne reçoit plus de commandes.
- Panasonic AW-UE150 : Digest vérifié sur le niveau Admin (2026-11-29) ; à
  confirmer pour le pilotage quand « User auth » est activé.
- ~~Nom définitif du moteur vidéo~~ : `osmiracam-player` (ADR 0019).
