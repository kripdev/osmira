/*
 * osmiracam-player — N x SRT/HEVC player (Raspberry Pi 4 and others)
 *
 *  - N SRT inputs (MPEG-TS/HEVC, setting cameras, 4 by default) received and
 *    decoded all the time
 *    (FFmpeg "+rpt", hwaccel drm -> DRM PRIME frames, zero copy)
 *  - atomic DRM/KMS display: the chosen camera on a video plane,
 *    tally + UMD + NO SIGNAL on an ARGB plane above (redrawn
 *    only when the state changes)
 *  - HTTP API (libmicrohttpd): selection, text, tally, JSON status
 *
 * Usage: osmiracam-player [-n] [file.conf]
 *   -n: no display (decoding + API only, for diagnosis)
 */
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

#include "player.h"

struct state g;

/* ------------------------------------------------------------------ */
/* Screens plugged and unplugged (ADR 0030)                            */
/* ------------------------------------------------------------------ */

static void output_start(int oi)
{
    struct output *out = &g.out[oi];
    out->stop = false;
    if (pthread_create(&out->th, NULL, display_thread, (void *)(intptr_t)oi) == 0)
        out->running = true;
}

static void output_stop(int oi)
{
    struct output *out = &g.out[oi];
    if (out->running) {
        pthread_mutex_lock(&g.lock);
        out->stop = true;
        pthread_cond_broadcast(&g.cond);
        pthread_mutex_unlock(&g.lock);
        pthread_join(out->th, NULL);
        out->running = false;
    }
    kms_output_release(oi);
}

/* Read the screens again and follow them: probe and retry after a kernel
 * hotplug event, cheap reading otherwise (fallback without events). */
static void rescan(bool probe, bool retry)
{
    for (int oi = 0; oi < g.cfg.outputs; oi++) {
        const char *tag = out_tag(oi);
        char was[sizeof g.out[0].desc];
        snprintf(was, sizeof was, "%s", g.out[oi].desc);
        enum screen_change ch = kms_output_check(oi, probe, retry);
        if (ch == SCREEN_GONE || ch == SCREEN_CHANGED) {
            output_stop(oi);
            logm("%sscreen %s: %s", tag, ch == SCREEN_GONE ? "unplugged" : "changed", was);
        }
        if (ch == SCREEN_NEW || ch == SCREEN_CHANGED) {
            if (kms_output_try(oi, probe) == 0) {
                output_start(oi);
                logm("%sscreen plugged: %s, cam%d", tag, g.out[oi].desc,
                     g.out[oi].selected + 1);
            } else {
                logm("%sscreen refused: %s", tag, g.out[oi].reason);
            }
        }
    }
}

/* ------------------------------------------------------------------ */
/* main                                                                */
/* ------------------------------------------------------------------ */

static void on_signal(int sig)
{
    (void)sig;
    if (g.quit)
        _exit(1);              /* 2nd Ctrl+C: exit at once */
    g.quit = 1;
}

static int parse_loglevel(const char *s)
{
    static const struct { const char *n; int v; } t[] = {
        { "quiet", AV_LOG_QUIET }, { "error", AV_LOG_ERROR }, { "warning", AV_LOG_WARNING },
        { "info", AV_LOG_INFO }, { "verbose", AV_LOG_VERBOSE }, { "debug", AV_LOG_DEBUG },
    };
    for (size_t i = 0; i < sizeof t / sizeof *t; i++)
        if (!strcasecmp(s, t[i].n))
            return t[i].v;
    return AV_LOG_ERROR;
}

int main(int argc, char **argv)
{
    const char *cfgpath = "osmiracam-player.conf";
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-n"))
            g.no_display = true;
        else if (!strcmp(argv[i], "-h") || !strcmp(argv[i], "--help")) {
            fprintf(stderr, "usage: %s [-n] [file.conf]\n  -n: no display\n", argv[0]);
            return 0;
        } else
            cfgpath = argv[i];
    }

    config_defaults();
    if (load_config(cfgpath) < 0)
        return 1;
    for (int i = 0; i < MAX_OUTPUTS; i++)
        g.out[i].selected = g.cfg.out[i].start_camera - 1;
    g.start_us = now_us();

    pthread_condattr_t ca;
    pthread_condattr_init(&ca);
    pthread_condattr_setclock(&ca, CLOCK_MONOTONIC);
    pthread_cond_init(&g.cond, &ca);
    pthread_mutex_init(&g.lock, NULL);

    struct sigaction sa = { .sa_handler = on_signal };
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);

    av_log_set_level(parse_loglevel(g.cfg.loglevel));
    avformat_network_init();

    enum AVHWDeviceType ht = av_hwdevice_find_type_by_name(g.cfg.hwaccel);
    int r = ht == AV_HWDEVICE_TYPE_NONE ? AVERROR(ENOSYS)
                                        : av_hwdevice_ctx_create(&g.hwdev, ht,
                                                                 g.cfg.hwaccel_device[0] ? g.cfg.hwaccel_device : NULL,
                                                                 NULL, 0);
    if (r < 0) {
        char e[96];
        av_strerror(r, e, sizeof e);
        logm("hwaccel \"%s\" unavailable: %s (ffmpeg -hwaccels for the list)", g.cfg.hwaccel, e);
        if (!g.no_display)
            return 1;
        logm("mode -n: going on without hardware decoding (no frame will be produced)");
    }

    if (!g.no_display && kms_init() < 0) {
        kms_close();
        return 1;
    }

    http_start(g.cfg.http_bind, g.cfg.http_port);

    for (int i = 0; i < g.cfg.outputs; i++)
        if (g.out[i].connected)
            output_start(i);
    for (int i = 0; i < g.cfg.cameras; i++)
        pthread_create(&g.cam[i].th, NULL, cam_thread, &g.cam[i]);

    for (int i = 0; i < g.cfg.outputs; i++)
        logm("%s%s, cam%d", out_tag(i),
             g.no_display ? "no display (-n)" : g.out[i].connected ? g.out[i].desc : g.out[i].reason,
             g.out[i].selected + 1);
    logm("ready: %d inputs, %d output(s), SRT latency %d ms. Ctrl+C to quit.",
         g.cfg.cameras, g.cfg.outputs, g.cfg.srt_latency_ms);

    /* screens followed through the kernel hotplug events; without them (no
     * netlink socket), read every 2 s without asking the screens */
    int hp = -1;
    if (!g.no_display && (hp = kms_hotplug_open()) < 0)
        logm("hotplug: no kernel events (%s): screens read every 2 s", strerror(errno));
    int64_t rescan_at = 0, next_read = now_us() + 2000000;

    int64_t next_stats = now_us() + (int64_t)g.cfg.stats_interval_s * 1000000;
    while (!g.quit) {
        if (hp >= 0) {
            struct pollfd p = { .fd = hp, .events = POLLIN };
            /* an HDMI plug bounces: rescan 500 ms after the last event */
            if (poll(&p, 1, 100) > 0 && kms_hotplug_read(hp))
                rescan_at = now_us() + 500000;
            if (rescan_at && now_us() >= rescan_at) {
                rescan_at = 0;
                rescan(true, true);
            }
        } else {
            usleep(100000);
            if (!g.no_display && now_us() >= next_read) {
                next_read = now_us() + 2000000;
                rescan(false, false);
            }
        }
        if (g.cfg.stats_interval_s > 0 && now_us() >= next_stats) {
            next_stats += (int64_t)g.cfg.stats_interval_s * 1000000;
            struct sbuf line = { 0 };
            int64_t t = now_us();
            pthread_mutex_lock(&g.lock);
            for (int i = 0; i < g.cfg.cameras; i++) {
                struct cam *c = &g.cam[i];
                bool sig = c->state == ST_STREAMING &&
                           t - c->last_frame_us < (int64_t)g.cfg.stall_timeout_ms * 1000;
                /* "*": shown (single output), "*2": shown on output 2 */
                sb_printf(&line, "%scam%d", i ? "| " : "", i + 1);
                for (int o = 0; o < g.cfg.outputs; o++)
                    if (g.out[o].selected == i) {
                        if (g.cfg.outputs > 1)
                            sb_printf(&line, "*%d", o + 1);
                        else
                            sb_printf(&line, "*");
                    }
                sb_printf(&line, " %s ", tally_name[c->tally]);
                if (sig)
                    sb_printf(&line, "%.1f i/s %.1f Mb/s ", c->fps, c->mbps);
                else
                    sb_printf(&line, "%s ", state_name[c->state]);
            }
            pthread_mutex_unlock(&g.lock);
            logm("%s| CMA free %ld MB | RAM available %ld MB | %.1f °C", line.b ? line.b : "",
                 meminfo_kb("CmaFree") / 1024, meminfo_kb("MemAvailable") / 1024, soc_temp());
            free(line.b);
        }
    }

    logm("stopping...");
    pthread_mutex_lock(&g.lock);
    pthread_cond_broadcast(&g.cond);
    pthread_mutex_unlock(&g.lock);
    for (int i = 0; i < g.cfg.outputs; i++)
        if (g.out[i].running)
            pthread_join(g.out[i].th, NULL);
    if (hp >= 0)
        close(hp);
    for (int i = 0; i < g.cfg.cameras; i++)
        pthread_join(g.cam[i].th, NULL);
    http_stop();
    for (int i = 0; i < MAX_CAMS; i++)
        av_frame_free(&g.cam[i].latest);
    av_buffer_unref(&g.hwdev);
    kms_close();
    avformat_network_deinit();
    logm("done.");
    return 0;
}
