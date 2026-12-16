# osmiracam-player — lecteur multi-caméras SRT/HEVC/H.264 (Raspberry Pi 4 et autres)

Moteur vidéo (engine) du module OsmiraCam, anciennement `ptzview` (ADR 0019) :
les ADR et les mesures plus anciens gardent ce nom.

Reçoit et décode en permanence ses N caméras (réglage `cameras`, 4 par défaut ;
HEVC ou H.264, en matériel : `rpi-hevc-dec` et `bcm2835-codec` sur Pi 4, ADR 0020), affiche la caméra choisie sur la sortie
HDMI (DRM/KMS, sans GPU ni compositeur), dessine tally + UMD + NO SIGNAL sur un
plan matériel séparé, et se pilote par HTTP.

## 1. Installation (une fois)

```
sudo apt update
sudo apt install build-essential pkg-config \
  libavformat-dev libavcodec-dev libavutil-dev \
  libdrm-dev libcairo2-dev libmicrohttpd-dev libsrt-gnutls-dev fonts-dejavu-core curl
apt policy libavcodec-dev        # la version installée doit contenir "+rpt"
```

Copie du code depuis ton PC (dossiers `agent/` et `modules/` du dépôt), puis compilation
sur le Pi :

```
git archive HEAD pyproject.toml uv.lock agent modules | ssh paneltest 'tar -x -C ~/osmira'
ssh paneltest
cd ~/osmira/modules/osmiracam/player && make
```

Compilation stricte (identique à la CI) :
`CFLAGS="-O2 -g -Wall -Wextra -Werror" make`. Après un changement de
`CFLAGS`, faire `make clean` d'abord.

## 2. Lancement (à la main, depuis SSH)

Rien d'autre ne doit utiliser l'écran ni les décodeurs :

```
killall mpv ffmpeg 2>/dev/null
cd ~/osmira/modules/osmiracam/player
./osmiracam-player osmiracam-player.conf   # (copier osmiracam-player.conf.example en osmiracam-player.conf)
```

Ctrl+C arrête proprement (un 2e Ctrl+C force la sortie). La console du Pi
réapparaît sur l'écran à l'arrêt.

Au démarrage, vérifier dans le journal :

| Ligne | Signification |
|---|---|
| `DRM: HDMI-A-1 1920x1080@50, …` | sortie HDMI en 1080p50 |
| `camN: connected (srt://…)` | les 4 entrées SRT sont ouvertes |
| `DRM: frames 1920x1080 format NV12 modifier 0x…` | décodage matériel, images SAND |
| `DRM: trying video=plane …: OK` | un plan accepte la vidéo : l'image s'affiche |
| `display: first frame (cam1)` | premier affichage effectué |

Toutes les 10 s, une ligne d'état : i/s et débit par caméra, CMA libre, RAM, température.

**Si toutes les lignes « trying video=plane … » sont en erreur** (comme le mode overlay
de mpv), l'affichage sur plan matériel n'est pas possible tel quel : envoie le journal,
il faudra passer au rendu GPU.

Diagnostic sans écran : `./osmiracam-player -n osmiracam-player.conf` (décodage + API seulement).

## 3. API HTTP (`http_port`, 8080 par défaut ; 8081 quand l'agent lance le player)

GET ou POST, au choix. Chaque commande renvoie l'état complet en JSON.

L'API n'a pas d'authentification : elle n'écoute que sur `127.0.0.1` (`http_bind`),
donc seulement depuis le node lui-même. Pour un banc depuis une autre machine :
soit un tunnel SSH (`ssh -L 8081:127.0.0.1:8081 panelTest`, puis
`P=http://127.0.0.1:8081`), soit `http_bind = 0.0.0.0` (dans `agent.toml`,
`[osmiracam.player]`, quand l'agent lance le player), à remettre ensuite.

```
P=http://127.0.0.1:8081           # sur le node (ou par le tunnel SSH)

curl $P/status                    # état (ajouter | jq pour lire)
curl $P/select/2                  # afficher la caméra 2 (sortie 1)
curl $P/output/2/select/3         # afficher la caméra 3 sur la sortie 2
curl $P/tally/2/pgm               # tally caméra 2 : off | pvw | pgm
curl $P/tally/1/pvw
curl --data 'PLATEAU LARGE' $P/label/2              # texte de la caméra 2
curl -G --data-urlencode 'text=CAM 3 été' $P/label/3  # variante (accents, espaces)
```

Changer une entrée à chaud (sans toucher aux autres ni à l'image à l'écran) :

```
curl --data-urlencode 'url=srt://192.168.104.253:8890?mode=caller&streamid=read:cam5' $P/input/3
curl --data 'url=' $P/input/3          # URL vide : entrée désactivée (aucune connexion)
curl --data 'latency_ms=40' $P/input/3 # latence SRT de cette entrée seulement
```

Chaque entrée a sa latence SRT (`latency_ms` dans `[camN]`, sinon
`srt_latency_ms` de `[general]`) ; la changer ne reconnecte que cette entrée.

Une entrée sans URL (`url =` vide dans la configuration) est désactivée :
état `disabled`, NO SIGNAL si elle est affichée.
Changer l'URL d'une entrée (ou la vider) efface sa dernière image : une
sortie qui l'affiche passe au noir avec NO SIGNAL jusqu'à la première image
de la nouvelle source, jamais l'image figée de l'ancienne. Une simple perte
de signal garde, elle, la dernière image figée.

`/status` contient, par caméra : `url`, `state` (connecting / connected / streaming /
waiting / disabled), `signal`, `fps`, `mbps`, `connects` (nombre de connexions réussies),
`decode_errors`, `codec` (`hevc`, `h264`), `decoder` (décodeur FFmpeg utilisé,
`hevc`, `h264_v4l2m2m`…), `last_error` ; plus `last_switch_ms` et un bloc `system`
(RAM, swap, CMA libre, température).

`outputs` décrit chaque sortie vidéo : `output`, `connected` (un écran est
affiché, suivi en direct), `screen` (`"HDMI-A-1 1920x1080@50"`, `null` sans écran),
`reason` (pourquoi il n'y a pas d'écran, `null` avec un écran, ADR 0030), `active`
(entrée affichée), `last_switch_ms`. Les champs `active`, `output` et
`last_switch_ms` de la racine concernent la sortie 1.

Chaque caméra a aussi un bloc `srt` : les statistiques SRT vues par le Pi
(récepteur), lues dans libsrt (ADR 0013), ou `null` si l'entrée n'est pas
connectée. Les compteurs sont cumulés depuis la connexion.

| Champ | Sens |
|---|---|
| `rtt_ms` | aller-retour avec l'émetteur (MediaMTX ou caméra) |
| `recv_mbps` | débit reçu |
| `bandwidth_mbps` | capacité estimée de la liaison |
| `latency_ms` | latence SRT réellement négociée avec l'émetteur |
| `buffer_ms` | durée en attente dans le tampon de réception |
| `packets` | paquets reçus |
| `lost` | paquets perdus détectés (demandés à nouveau) |
| `retrans` | paquets retransmis reçus |
| `dropped` | paquets jamais arrivés à temps : **image abîmée** |
| `belated` | paquets arrivés trop tard, ignorés |

Les textes et tallies modifiés par l'API ne sont pas réécrits dans le fichier de
configuration (retour aux valeurs du fichier au prochain lancement).

## 4. Tests de bascule à la main

1. `curl $P/status | jq '.cameras[] | {cam,state,fps}'` : les 4 en `streaming`, ~50 i/s.
2. Basculer : `curl -s $P/select/3 >/dev/null`. Le journal affiche
   `switch cam1 -> cam3: X ms after the request`. Attendu : moins de 40 ms
   en 50p (une à deux trames, selon le moment de la requête par rapport au vblank).
3. Bascules rapides en boucle :
   ```
   for i in $(seq 1 50); do for c in 1 2 3 4; do curl -s $P/select/$c >/dev/null; sleep 0.2; done; done
   ```
4. Perte de flux : couper le flux d'une caméra (sortie streaming de la caméra, ou
   câble). La caméra affichée passe en NO SIGNAL sur la dernière image figée ;
   `state` passe à `waiting`, nouvel essai toutes les 2 s ; le message disparaît
   au retour du flux.
5. Endurance 30 min : laisser tourner et surveiller les lignes d'état (CMA libre,
   RAM, température) : elles ne doivent pas dériver.

## 5. Configuration (`osmiracam-player.conf`)

- `cameras` : nombre d'entrées, de 1 à 16 (défaut 4), une section `[camN]` par
  entrée. Seules ces entrées sont reçues et décodées ; la limite réelle dépend du
  matériel (CMA, décodeur : 4 flux 1080p50 sur Pi 4). `/status` donne ce nombre
  dans `inputs`, et les routes refusent un numéro hors de 1…`cameras`.
- `outputs` : nombre de sorties vidéo, de 1 à 4 (défaut 1). La sortie 1 se règle
  dans `[general]` (`connector`, `hdmi_mode`, `video_plane`, `start_camera`), les
  autres dans `[output2]`… avec les mêmes clés. `connector = auto` est une
  prise fixe (ADR 0030) : la sortie N prend le N-ième connecteur de la carte (sortie 1 =
  HDMI-A-1, sortie 2 = HDMI-A-2 sur un Pi 4), même avec une seule sortie ; un nom
  (`connector = HDMI-A-2`) choisit la prise. Les écrans sont suivis en direct
  (événements hotplug du noyau) : un écran branché est ouvert (« output 2: screen
  plugged: … »), un écran débranché libère la sortie, qui garde sa caméra choisie.
  osmiracam-player démarre même sans aucun écran. Une sortie sans image donne sa
  raison dans le journal et dans `/status` (`reason`). Sur un Pi 4, allumer ou
  éteindre une sortie fait passer l'autre écran au noir quelques secondes.
- `srt_latency_ms` : latence par défaut des entrées (`latency_ms` dans `[camN]` la remplace), en **millisecondes** (converti pour FFmpeg, qui attend des µs).
  Ne pas mettre `latency=` dans les URL. Côté MediaMTX : `srtMinLatency: 20ms`.
- `hdmi_mode` : `1920x1080@50`, un numéro de mode, ou `auto` (mode préféré de l'écran).
  Un écran qui n'offre pas le mode demandé reste sans image (`reason`). 50 Hz conseillé
  aussi pour les flux 25p (moins d'attente du vblank).
- `video_plane` : `auto` essaie le plan primaire puis les overlays.
- `extra_hw_frames` : images en plus par décodeur (~3 Mo de CMA chacune).
- `h264_decoder` (défaut `h264_v4l2m2m`) et `hevc_decoder` (défaut vide : décodeur
  par défaut de FFmpeg avec `hwaccel`) : décodeur FFmpeg de chaque codec, à changer
  sur une autre carte. Un nom absent retombe sur le décodeur par défaut. Seuls HEVC
  et H.264 sont acceptés, et seulement si les images sortent en DRM PRIME. Sur Pi 4 :
  **4 flux au total, dont au plus un H.264 1080p50** (3 HEVC + 1 H.264 tiennent,
  4 HEVC + 1 H.264 non) ; seul, le bloc H.264 tient environ 75 i/s de 1080p. Le
  H.264 retient 1 à 2 images (~40 ms, contre ~5 ms en HEVC) :
  `docs/mesures/2026-12-01-h264-decode-pi4.md`.
- `rt_priority = 10` (en root) : threads temps réel, si des saccades apparaissent.

## 6. Dépannage

| Message | Cause probable |
|---|---|
| `modeset failed: Permission denied` | mpv ou un autre programme tient l'écran |
| `hwaccel "drm" unavailable` | ffmpeg/libav non `+rpt` (`apt policy libavcodec-dev`) |
| `Cannot allocate memory` à la reconnexion | CMA saturée : baisser `extra_hw_frames` à 0 ou 1 |
| `connection: Input/output error` | MediaMTX injoignable ou chemin `camN` pas prêt |
| `codec not supported` | ni HEVC ni H.264 (`codec` dans `/status`) |
| `the decoder does not offer DRM_PRIME` | flux que le bloc matériel refuse (4:4:4, 10 bits en H.264…) ou décodeur logiciel |
| entrées H.264 bloquées, `reboot` qui ne finit pas | bloc `bcm2835-codec` surchargé : couper l'alimentation, rester sous ~75 i/s de 1080p H.264 |
| `no more data (timeout)` | flux coupé plus de `stall_timeout_ms` |

## 7. Organisation du code (`src/`)

Un module par sujet (ADR 0014). `player.h` décrit l'état partagé (`g` :
configuration, caméras, verrou `g.lock`) et les fonctions appelées d'un module
à l'autre ; ce qui n'est utilisé que dans un fichier y reste `static`.

| Fichier | Rôle |
|---|---|
| `main.c` | démarrage, ligne de stats périodique, arrêt |
| `util.c` | horloge, journal, priorité temps réel, tampon de texte, chaînes JSON |
| `sysinfo.c` | chiffres du matériel (RAM, CMA, température) : seul endroit propre à la machine |
| `config.c` | valeurs par défaut, lecture de `osmiracam-player.conf` |
| `srt_hooks.c` | contournements libsrt (ADR 0012) et stats SRT côté réception (ADR 0013) |
| `input.c` | un thread par entrée : réception SRT, décodage matériel, dernière image |
| `kms.h`, `kms.c` | sorties DRM/KMS : connecteurs, modes, plans (un plan = une sortie), framebuffers, écrans branchés à chaud (ADR 0030) |
| `osd.h`, `osd.c` | calques cairo : bordure tally, UMD, NO SIGNAL |
| `display.c` | un thread d'affichage par sortie : montre sa caméra, mesure la bascule |
| `http.c` | API HTTP locale (`/status`, `/select`, `/tally`, `/label`, `/input`) |

Où intervenir :
- **nouvelle route HTTP** : `http_cb()` dans `http.c` ;
- **nouveau champ de `/status`** : `status_json()` dans `http.c` ;
- **nouveau réglage `osmiracam-player.conf`** : `struct config` (`player.h`),
  `config_defaults()` et `set_general()` (`config.c`) ;
- **nouveau calque** : `struct osd_state` (`osd.h`), `osd_differs()` et
  `osd_render()` (`osd.c`), état rempli dans `display_thread()`.

## Points connus

- Le démultiplexeur MPEG-TS de FFmpeg livre une image quand la suivante commence :
  environ une trame de latence (20 ms en 50p, 40 ms en 25p).
- Si les caméras envoyaient des images B, le décodeur retiendrait des images :
  à vérifier si la latence mesurée est plus haute que prévu.
