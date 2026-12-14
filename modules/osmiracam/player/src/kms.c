/* kms.c — DRM/KMS outputs: connectors, modes, planes, framebuffers, atomic requests. */
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <unistd.h>

#include <linux/netlink.h>

#include <libavutil/hwcontext_drm.h>

#include "kms.h"

/* ------------------------------------------------------------------ */
/* DRM/KMS display                                                     */
/* ------------------------------------------------------------------ */

struct kms_dev kd = { .fd = -1, .lock = PTHREAD_MUTEX_INITIALIZER };
struct kms_out ko[MAX_OUTPUTS];

static void load_plane(struct plane_info *p)
{
    drmModeObjectProperties *pr = drmModeObjectGetProperties(kd.fd, p->id, DRM_MODE_OBJECT_PLANE);
    if (!pr)
        return;
    for (uint32_t i = 0; i < pr->count_props; i++) {
        drmModePropertyRes *q = drmModeGetProperty(kd.fd, pr->props[i]);
        if (!q)
            continue;
        const char *n = q->name;
        uint32_t id = q->prop_id;
        if (!strcmp(n, "type")) p->type = (int)pr->prop_values[i];
        else if (!strcmp(n, "FB_ID")) p->fb_id = id;
        else if (!strcmp(n, "CRTC_ID")) p->crtc_id = id;
        else if (!strcmp(n, "SRC_X")) p->src_x = id;
        else if (!strcmp(n, "SRC_Y")) p->src_y = id;
        else if (!strcmp(n, "SRC_W")) p->src_w = id;
        else if (!strcmp(n, "SRC_H")) p->src_h = id;
        else if (!strcmp(n, "CRTC_X")) p->crtc_x = id;
        else if (!strcmp(n, "CRTC_Y")) p->crtc_y = id;
        else if (!strcmp(n, "CRTC_W")) p->crtc_w = id;
        else if (!strcmp(n, "CRTC_H")) p->crtc_h = id;
        else if (!strcmp(n, "zpos") && !(q->flags & DRM_MODE_PROP_IMMUTABLE)) {
            p->zpos = id;
            if (q->count_values >= 2) {
                p->zmin = q->values[0];
                p->zmax = q->values[1];
            }
        } else if (!strcmp(n, "COLOR_ENCODING")) {
            p->color_enc = id;
            for (int j = 0; j < q->count_enums; j++) {
                if (strstr(q->enums[j].name, "601")) { p->enc601 = q->enums[j].value; p->has_601 = true; }
                if (strstr(q->enums[j].name, "709")) { p->enc709 = q->enums[j].value; p->has_709 = true; }
                if (strstr(q->enums[j].name, "2020")) { p->enc2020 = q->enums[j].value; p->has_2020 = true; }
            }
        } else if (!strcmp(n, "COLOR_RANGE")) {
            p->color_range = id;
            for (int j = 0; j < q->count_enums; j++) {
                if (strstr(q->enums[j].name, "limited")) { p->rng_lim = q->enums[j].value; p->has_lim = true; }
                if (strstr(q->enums[j].name, "full")) { p->rng_full = q->enums[j].value; p->has_full = true; }
            }
        }
        drmModeFreeProperty(q);
    }
    drmModeFreeObjectProperties(pr);
}

static uint32_t obj_prop(uint32_t obj, uint32_t type, const char *name)
{
    drmModeObjectProperties *pr = drmModeObjectGetProperties(kd.fd, obj, type);
    uint32_t id = 0;
    if (!pr)
        return 0;
    for (uint32_t i = 0; i < pr->count_props && !id; i++) {
        drmModePropertyRes *q = drmModeGetProperty(kd.fd, pr->props[i]);
        if (q && !strcmp(q->name, name))
            id = q->prop_id;
        drmModeFreeProperty(q);
    }
    drmModeFreeObjectProperties(pr);
    return id;
}

static void add(drmModeAtomicReq *r, uint32_t obj, uint32_t prop, uint64_t v)
{
    if (prop)
        drmModeAtomicAddProperty(r, obj, prop, v);
}

void kms_plane_disable(drmModeAtomicReq *r, const struct plane_info *p)
{
    add(r, p->id, p->fb_id, 0);
    add(r, p->id, p->crtc_id, 0);
}

static void plane_full(drmModeAtomicReq *r, const struct kms_out *o, const struct plane_info *p,
                       uint32_t fb, int sw, int sh, int dx, int dy, int dw, int dh)
{
    add(r, p->id, p->fb_id, fb);
    add(r, p->id, p->crtc_id, o->crtc);
    add(r, p->id, p->src_x, 0);
    add(r, p->id, p->src_y, 0);
    add(r, p->id, p->src_w, (uint64_t)sw << 16);
    add(r, p->id, p->src_h, (uint64_t)sh << 16);
    add(r, p->id, p->crtc_x, dx);
    add(r, p->id, p->crtc_y, dy);
    add(r, p->id, p->crtc_w, dw);
    add(r, p->id, p->crtc_h, dh);
}

void kms_set_osd(drmModeAtomicReq *r, const struct kms_out *o, int op, uint32_t fb)
{
    const struct plane_info *p = &kd.pl[op];
    plane_full(r, o, p, fb, o->w, o->h, 0, 0, o->w, o->h);
    if (p->zpos)
        add(r, p->id, p->zpos, p->zmax);
}

void kms_set_video(drmModeAtomicReq *r, const struct kms_out *o, int vp, uint32_t fb,
                   const AVFrame *f)
{
    const struct plane_info *p = &kd.pl[vp];
    int sw = f->width, sh = f->height, dw, dh;
    /* keep the aspect ratio */
    if ((int64_t)sw * o->h > (int64_t)sh * o->w) {
        dw = o->w;
        dh = (int)((int64_t)o->w * sh / sw);
    } else {
        dh = o->h;
        dw = (int)((int64_t)o->h * sw / sh);
    }
    plane_full(r, o, p, fb, sw, sh, (o->w - dw) / 2, (o->h - dh) / 2, dw, dh);
    if (p->zpos)
        add(r, p->id, p->zpos, p->zmin);
    if (p->color_enc) {
        if (f->colorspace == AVCOL_SPC_BT2020_NCL && p->has_2020)
            add(r, p->id, p->color_enc, p->enc2020);
        else if ((f->colorspace == AVCOL_SPC_BT470BG || f->colorspace == AVCOL_SPC_SMPTE170M) &&
                 p->has_601)
            add(r, p->id, p->color_enc, p->enc601);
        else if (p->has_709)
            add(r, p->id, p->color_enc, p->enc709);
    }
    if (p->color_range) {
        if (f->color_range == AVCOL_RANGE_JPEG && p->has_full)
            add(r, p->id, p->color_range, p->rng_full);
        else if (p->has_lim)
            add(r, p->id, p->color_range, p->rng_lim);
    }
}

static int dumb_create(struct dumb *d, int w, int h)
{
    struct drm_mode_create_dumb c = { .width = w, .height = h, .bpp = 32 };
    if (drmIoctl(kd.fd, DRM_IOCTL_MODE_CREATE_DUMB, &c))
        return -1;
    d->handle = c.handle;
    d->pitch = c.pitch;
    d->size = c.size;
    uint32_t hd[4] = { c.handle }, p[4] = { c.pitch }, o[4] = { 0 };
    if (drmModeAddFB2(kd.fd, w, h, DRM_FORMAT_ARGB8888, hd, p, o, &d->fb, 0))
        return -1;
    struct drm_mode_map_dumb m = { .handle = c.handle };
    if (drmIoctl(kd.fd, DRM_IOCTL_MODE_MAP_DUMB, &m))
        return -1;
    d->map = mmap(NULL, c.size, PROT_READ | PROT_WRITE, MAP_SHARED, kd.fd, m.offset);
    if (d->map == MAP_FAILED) {
        d->map = NULL;
        return -1;
    }
    memset(d->map, 0, c.size);
    return 0;
}

static void dumb_destroy(struct dumb *d)
{
    if (d->map)
        munmap(d->map, d->size);
    if (d->fb)
        drmModeRmFB(kd.fd, d->fb);
    if (d->handle) {
        struct drm_mode_destroy_dumb x = { .handle = d->handle };
        drmIoctl(kd.fd, DRM_IOCTL_MODE_DESTROY_DUMB, &x);
    }
    memset(d, 0, sizeof *d);
}

static const char *conn_name(drmModeConnector *c, char *buf, size_t n)
{
    const char *t = drmModeGetConnectorTypeName(c->connector_type);
    snprintf(buf, n, "%s-%u", t ? t : "?", c->connector_type_id);
    return buf;
}

static bool pick_mode(drmModeConnector *c, const char *m, drmModeModeInfo *out)
{
    int w = 0, h = 0, hz = 0;
    if (!strcasecmp(m, "auto")) {
        for (int i = 0; i < c->count_modes; i++)
            if (c->modes[i].type & DRM_MODE_TYPE_PREFERRED) {
                *out = c->modes[i];
                return true;
            }
        if (c->count_modes) {
            *out = c->modes[0];
            return true;
        }
        return false;
    }
    if (strspn(m, "0123456789") == strlen(m)) {
        int i = atoi(m);
        if (i >= 0 && i < c->count_modes) {
            *out = c->modes[i];
            return true;
        }
        return false;
    }
    if (sscanf(m, "%dx%d@%d", &w, &h, &hz) < 2)
        return false;
    for (int i = 0; i < c->count_modes; i++) {
        drmModeModeInfo *x = &c->modes[i];
        if (x->hdisplay == w && x->vdisplay == h && !(x->flags & DRM_MODE_FLAG_INTERLACE) &&
            (!hz || (int)x->vrefresh == hz)) {
            *out = *x;
            return true;
        }
    }
    return false;
}

/* Can output o use plane i (right CRTC, not taken by another output)? (kd.lock) */
static bool plane_usable(const struct kms_out *o, int i)
{
    const struct plane_info *p = &kd.pl[i];
    return (p->possible_crtcs & (1u << o->crtc_idx)) && (p->owner < 0 || p->owner == o->idx);
}

static int open_device(drmModeRes **res)
{
    char path[64];
    for (int i = 0; i < 8; i++) {
        if (strcmp(g.cfg.drm_device, "auto"))
            snprintf(path, sizeof path, "%s", g.cfg.drm_device);
        else
            snprintf(path, sizeof path, "/dev/dri/card%d", i);
        int fd = open(path, O_RDWR | O_CLOEXEC);
        if (fd >= 0) {
            *res = drmModeGetResources(fd);
            if (*res && (*res)->count_connectors && (*res)->count_crtcs) {
                kd.fd = fd;
                break;
            }
            if (*res)
                drmModeFreeResources(*res);
            *res = NULL;
            close(fd);
        }
        if (strcmp(g.cfg.drm_device, "auto"))
            break;
    }
    if (kd.fd < 0) {
        logm("DRM: no display card found (drm_device=%s)", g.cfg.drm_device);
        return -1;
    }
    if (drmSetClientCap(kd.fd, DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1) ||
        drmSetClientCap(kd.fd, DRM_CLIENT_CAP_ATOMIC, 1)) {
        logm("DRM: atomic mode not available");
        return -1;
    }
    return 0;
}

static void load_planes(void)
{
    drmModePlaneRes *pr = drmModeGetPlaneResources(kd.fd);
    if (!pr)
        return;
    for (uint32_t i = 0; i < pr->count_planes && kd.npl < MAX_PLANES; i++) {
        drmModePlane *p = drmModeGetPlane(kd.fd, pr->planes[i]);
        if (!p)
            continue;
        struct plane_info *pi = &kd.pl[kd.npl++];
        memset(pi, 0, sizeof *pi);
        pi->id = p->plane_id;
        pi->possible_crtcs = p->possible_crtcs;
        pi->owner = -1;
        for (uint32_t f = 0; f < p->count_formats; f++) {
            if (p->formats[f] == DRM_FORMAT_ARGB8888) pi->argb = true;
            if (pi->nformats < (int)(sizeof pi->formats / sizeof pi->formats[0]))
                pi->formats[pi->nformats++] = p->formats[f];
        }
        load_plane(pi);
        drmModeFreePlane(p);
    }
    drmModeFreePlaneResources(pr);
}

static void list_connectors(drmModeRes *res)
{
    char name[32];
    logm("DRM: connectors:");
    for (int i = 0; i < res->count_connectors; i++) {
        drmModeConnector *c = drmModeGetConnector(kd.fd, res->connectors[i]);
        if (!c)
            continue;
        logm("   %s (%s)", conn_name(c, name, sizeof name),
             c->connection == DRM_MODE_CONNECTED ? "connected" : "disconnected");
        drmModeFreeConnector(c);
    }
}

/* Free what output o holds (OSD buffers, mode blob, planes) and mark it
 * without a screen, with the reason. Its display thread must be stopped. */
static void output_free(struct kms_out *o, const char *reason)
{
    for (int i = 0; i < 2; i++)
        dumb_destroy(&o->ov[i]);
    if (o->surf)
        cairo_surface_destroy(o->surf);
    o->surf = NULL;
    if (o->mode_blob)
        drmModeDestroyPropertyBlob(kd.fd, o->mode_blob);
    o->mode_blob = 0;
    pthread_mutex_lock(&kd.lock);
    for (int i = 0; i < kd.npl; i++)
        if (kd.pl[i].owner == o->idx)
            kd.pl[i].owner = -1;
    pthread_mutex_unlock(&kd.lock);
    o->vp = o->op = o->disable_pending[0] = o->disable_pending[1] = -1;
    o->video_ok = o->osd_force = false;
    o->vfmt = 0;
    o->vmod = 0;
    o->ov_cur = 0;
    o->crtc = 0;
    o->crtc_idx = -1;
    o->on = false;
    struct output *out = &g.out[o->idx];
    pthread_mutex_lock(&g.lock);
    out->connected = false;
    out->desc[0] = 0;
    snprintf(out->reason, sizeof out->reason, "%s", reason);
    pthread_mutex_unlock(&g.lock);
}

/* Mode, CRTC, OSD plane and buffers of output o on connector conn, then modeset.
 * On failure, why is written in reason and nothing is kept. */
static int output_setup(struct kms_out *o, drmModeRes *res, drmModeConnector *conn,
                        char *reason, size_t rn)
{
    const struct output_cfg *oc = &g.cfg.out[o->idx];
    const char *tag = out_tag(o->idx);
    const char *name = o->conn_name;

    if (!pick_mode(conn, oc->hdmi_mode, &o->mode)) {
        snprintf(reason, rn, "mode %s not offered by %s", oc->hdmi_mode, name);
        logm("%sDRM: mode \"%s\" not found on %s. Available modes:", tag, oc->hdmi_mode, name);
        for (int i = 0; i < conn->count_modes; i++)
            logm("   %2d: %dx%d%s@%u", i, conn->modes[i].hdisplay, conn->modes[i].vdisplay,
                 conn->modes[i].flags & DRM_MODE_FLAG_INTERLACE ? "i" : "",
                 conn->modes[i].vrefresh);
        return -1;
    }
    o->w = o->mode.hdisplay;
    o->h = o->mode.vdisplay;

    /* a CRTC not taken by another output */
    uint32_t crtcs_used = 0;
    for (int i = 0; i < MAX_OUTPUTS; i++)
        if (ko[i].on && i != o->idx)
            crtcs_used |= 1u << ko[i].crtc_idx;
    o->crtc_idx = -1;
    for (int e = 0; e < conn->count_encoders && o->crtc_idx < 0; e++) {
        drmModeEncoder *enc = drmModeGetEncoder(kd.fd, conn->encoders[e]);
        if (!enc)
            continue;
        for (int i = 0; i < res->count_crtcs; i++)
            if ((enc->possible_crtcs & (1u << i)) && !(crtcs_used & (1u << i))) {
                o->crtc_idx = i;
                o->crtc = res->crtcs[i];
                break;
            }
        drmModeFreeEncoder(enc);
    }
    if (o->crtc_idx < 0) {
        snprintf(reason, rn, "no free CRTC for %s", name);
        logm("%sDRM: no CRTC for %s", tag, name);
        return -1;
    }

    o->conn_crtc_prop = obj_prop(o->conn, DRM_MODE_OBJECT_CONNECTOR, "CRTC_ID");
    o->crtc_mode_prop = obj_prop(o->crtc, DRM_MODE_OBJECT_CRTC, "MODE_ID");
    o->crtc_active_prop = obj_prop(o->crtc, DRM_MODE_OBJECT_CRTC, "ACTIVE");
    if (drmModeCreatePropertyBlob(kd.fd, &o->mode, sizeof o->mode, &o->mode_blob)) {
        snprintf(reason, rn, "cannot create the mode blob for %s", name);
        logm("%sDRM: cannot create the mode blob", tag);
        return -1;
    }

    /* provisional OSD plane: first ARGB overlay, else any ARGB plane */
    int nusable = 0;
    pthread_mutex_lock(&kd.lock);
    for (int i = 0; i < kd.npl; i++)
        nusable += plane_usable(o, i);
    for (int i = 0; i < kd.npl && o->op < 0; i++)
        if (plane_usable(o, i) && kd.pl[i].type == 0 && kd.pl[i].argb)
            o->op = i;
    for (int i = 0; i < kd.npl && o->op < 0; i++)
        if (plane_usable(o, i) && kd.pl[i].argb && kd.pl[i].type != 2)
            o->op = i;
    if (o->op >= 0)
        kd.pl[o->op].owner = o->idx;
    pthread_mutex_unlock(&kd.lock);
    if (o->op < 0) {
        snprintf(reason, rn, "no ARGB8888 plane left for %s", name);
        logm("%sDRM: no ARGB8888 plane available", tag);
        return -1;
    }

    for (int i = 0; i < 2; i++)
        if (dumb_create(&o->ov[i], o->w, o->h) < 0) {
            snprintf(reason, rn, "cannot create the OSD buffer for %s", name);
            logm("%sDRM: cannot create the OSD buffer: %s", tag, strerror(errno));
            return -1;
        }
    o->surf = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, o->w, o->h);

    /* first modeset: black screen + OSD; the free planes of this CRTC are switched
       off, those of the other outputs are left alone */
    drmModeAtomicReq *r = drmModeAtomicAlloc();
    add(r, o->conn, o->conn_crtc_prop, o->crtc);
    add(r, o->crtc, o->crtc_mode_prop, o->mode_blob);
    add(r, o->crtc, o->crtc_active_prop, 1);
    pthread_mutex_lock(&kd.lock);
    for (int i = 0; i < kd.npl; i++)
        if (i != o->op && plane_usable(o, i) && kd.pl[i].owner < 0)
            kms_plane_disable(r, &kd.pl[i]);
    pthread_mutex_unlock(&kd.lock);
    kms_set_osd(r, o, o->op, o->ov[0].fb);
    int ret = drmModeAtomicCommit(kd.fd, r, DRM_MODE_ATOMIC_ALLOW_MODESET, NULL);
    drmModeAtomicFree(r);
    if (ret) {
        snprintf(reason, rn, "modeset failed on %s: %s", name, strerror(errno));
        logm("%sDRM: modeset failed: %s%s", tag, strerror(errno),
             errno == EACCES ? " (another program uses the screen? mpv?)" : "");
        return -1;
    }
    o->ov_cur = 0;
    o->on = true;
    struct output *out = &g.out[o->idx];
    pthread_mutex_lock(&g.lock);
    snprintf(out->desc, sizeof out->desc, "%s %dx%d@%u", name, o->w, o->h, o->mode.vrefresh);
    out->reason[0] = 0;
    out->connected = true;
    pthread_mutex_unlock(&g.lock);
    logm("%sDRM: %s, %d usable planes, OSD on plane %u", tag, out->desc, nusable,
         kd.pl[o->op].id);
    return 0;
}

/* The connector of each output, chosen once: the given name, or with "auto"
 * the N-th connector of the card for output N (writeback ones left out), so
 * that output 2 is always HDMI-A-2 on a Pi 4 (ADR 0030). */
static void pick_connectors(drmModeRes *res)
{
    char name[32];
    for (int oi = 0; oi < g.cfg.outputs; oi++) {
        struct kms_out *o = &ko[oi];
        const char *want = g.cfg.out[oi].connector;
        bool is_auto = !want[0] || !strcasecmp(want, "auto");
        int n = 0;
        for (int i = 0; i < res->count_connectors && !o->conn; i++) {
            drmModeConnector *c = drmModeGetConnectorCurrent(kd.fd, res->connectors[i]);
            if (!c)
                continue;
            if (c->connector_type != DRM_MODE_CONNECTOR_WRITEBACK) {
                conn_name(c, name, sizeof name);
                if (is_auto ? n == oi : !strcmp(name, want)) {
                    o->conn = c->connector_id;
                    snprintf(o->conn_name, sizeof o->conn_name, "%s", name);
                }
                n++;
            }
            drmModeFreeConnector(c);
        }
        for (int j = 0; j < oi && o->conn; j++)
            if (ko[j].conn == o->conn) {
                snprintf(g.out[oi].reason, sizeof g.out[oi].reason,
                         "%s already used by output %d", o->conn_name, j + 1);
                o->conn = 0;
            }
        if (!o->conn && !g.out[oi].reason[0]) {
            if (is_auto)
                snprintf(g.out[oi].reason, sizeof g.out[oi].reason,
                         "no connector %d on this card", oi + 1);
            else
                snprintf(g.out[oi].reason, sizeof g.out[oi].reason, "connector %s not found",
                         want);
        }
        if (!o->conn)
            logm("%sDRM: %s", out_tag(oi), g.out[oi].reason);
    }
}

/* The connector of output o, read again (probe: ask the screen, slower),
 * or NULL when no usable screen is plugged on it. */
static drmModeConnector *screen_of(const struct kms_out *o, bool probe)
{
    if (!o->conn)
        return NULL;
    drmModeConnector *c = probe ? drmModeGetConnector(kd.fd, o->conn)
                                : drmModeGetConnectorCurrent(kd.fd, o->conn);
    if (c && (c->connection != DRM_MODE_CONNECTED || !c->count_modes)) {
        drmModeFreeConnector(c);
        c = NULL;
    }
    return c;
}

int kms_output_try(int oi, bool probe)
{
    struct kms_out *o = &ko[oi];
    char reason[sizeof g.out[0].reason];
    if (!o->conn || o->on)
        return o->on ? 0 : -1;
    drmModeConnector *c = screen_of(o, probe);
    if (!c) {
        snprintf(reason, sizeof reason, "no screen on %s", o->conn_name);
        output_free(o, reason);
        return -1;
    }
    drmModeRes *res = drmModeGetResources(kd.fd);
    int ret = -1;
    if (!res)
        snprintf(reason, sizeof reason, "cannot read the DRM resources");
    else
        ret = output_setup(o, res, c, reason, sizeof reason);
    if (res)
        drmModeFreeResources(res);
    drmModeFreeConnector(c);
    o->refused = ret < 0;
    if (ret < 0)
        output_free(o, reason);
    return ret;
}

static bool same_mode(const drmModeModeInfo *a, const drmModeModeInfo *b)
{
    return a->hdisplay == b->hdisplay && a->vdisplay == b->vdisplay &&
           a->vrefresh == b->vrefresh && a->clock == b->clock && a->flags == b->flags;
}

enum screen_change kms_output_check(int oi, bool probe, bool retry)
{
    struct kms_out *o = &ko[oi];
    drmModeConnector *c = screen_of(o, probe);
    enum screen_change ch = SCREEN_SAME;
    if (o->on) {
        drmModeModeInfo m;
        if (!c)
            ch = SCREEN_GONE;
        else if (!pick_mode(c, g.cfg.out[oi].hdmi_mode, &m) || !same_mode(&m, &o->mode))
            ch = SCREEN_CHANGED;
    } else if (!c) {
        o->refused = false;    /* a screen plugged later is tried again */
        if (o->conn) {
            pthread_mutex_lock(&g.lock);
            snprintf(g.out[oi].reason, sizeof g.out[oi].reason, "no screen on %s", o->conn_name);
            pthread_mutex_unlock(&g.lock);
        }
    } else if (!o->refused || retry) {
        ch = SCREEN_NEW;
    }
    if (c)
        drmModeFreeConnector(c);
    return ch;
}

void kms_output_off(int oi)
{
    struct kms_out *o = &ko[oi];
    drmModeAtomicReq *r = drmModeAtomicAlloc();
    pthread_mutex_lock(&kd.lock);
    for (int i = 0; i < kd.npl; i++)
        if (kd.pl[i].owner == o->idx)
            kms_plane_disable(r, &kd.pl[i]);
    pthread_mutex_unlock(&kd.lock);
    add(r, o->conn, o->conn_crtc_prop, 0);
    add(r, o->crtc, o->crtc_mode_prop, 0);
    add(r, o->crtc, o->crtc_active_prop, 0);
    if (drmModeAtomicCommit(kd.fd, r, DRM_MODE_ATOMIC_ALLOW_MODESET, NULL))
        logm("%sDRM: cannot switch the output off: %s", out_tag(oi), strerror(errno));
    drmModeAtomicFree(r);
}

void kms_output_release(int oi)
{
    char reason[sizeof g.out[0].reason];
    snprintf(reason, sizeof reason, "no screen on %s", ko[oi].conn_name);
    output_free(&ko[oi], reason);
}

int kms_init(void)
{
    drmModeRes *res = NULL;

    for (int i = 0; i < MAX_OUTPUTS; i++) {
        struct kms_out *o = &ko[i];
        memset(o, 0, sizeof *o);
        o->idx = i;
        o->crtc_idx = -1;
        o->vp = o->op = o->disable_pending[0] = o->disable_pending[1] = -1;
    }
    if (open_device(&res) < 0) {
        if (res)
            drmModeFreeResources(res);
        return -1;
    }
    load_planes();
    pick_connectors(res);

    /* without any screen the player starts all the same and waits for one */
    int on = 0;
    for (int o = 0; o < g.cfg.outputs; o++)
        on += kms_output_try(o, true) == 0;
    if (!on)
        list_connectors(res);
    drmModeFreeResources(res);
    return 0;
}

int kms_hotplug_open(void)
{
    int fd = socket(AF_NETLINK, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, NETLINK_KOBJECT_UEVENT);
    if (fd < 0)
        return -1;
    struct sockaddr_nl a = { .nl_family = AF_NETLINK, .nl_groups = 1 };  /* kernel events */
    if (bind(fd, (struct sockaddr *)&a, sizeof a) < 0) {
        int e = errno;
        close(fd);
        errno = e;
        return -1;
    }
    return fd;
}

bool kms_hotplug_read(int fd)
{
    char buf[8192];
    bool hit = false;
    for (;;) {
        struct sockaddr_nl from;
        struct iovec iov = { .iov_base = buf, .iov_len = sizeof buf - 1 };
        struct msghdr m = { .msg_name = &from, .msg_namelen = sizeof from,
                            .msg_iov = &iov, .msg_iovlen = 1 };
        ssize_t n = recvmsg(fd, &m, 0);
        if (n <= 0)
            break;                 /* EAGAIN: all read */
        if (from.nl_pid != 0)
            continue;              /* only messages of the kernel */
        buf[n] = 0;
        /* "change@/devices/...\0ACTION=change\0...\0SUBSYSTEM=drm\0HOTPLUG=1\0..." */
        bool drm = false, hotplug = false;
        for (char *p = buf; p < buf + n; p += strlen(p) + 1) {
            drm |= !strcmp(p, "SUBSYSTEM=drm");
            hotplug |= !strcmp(p, "HOTPLUG=1");
        }
        hit |= drm && hotplug;
    }
    return hit;
}

void kms_close(void)
{
    if (kd.fd < 0)
        return;
    for (int o = 0; o < MAX_OUTPUTS; o++) {
        for (int i = 0; i < 2; i++)
            dumb_destroy(&ko[o].ov[i]);
        if (ko[o].surf)
            cairo_surface_destroy(ko[o].surf);
        ko[o].surf = NULL;
        if (ko[o].mode_blob)
            drmModeDestroyPropertyBlob(kd.fd, ko[o].mode_blob);
        ko[o].mode_blob = 0;
    }
    close(kd.fd);
    kd.fd = -1;
}

void frame_format(const AVFrame *f, uint32_t *fmt, uint64_t *mod)
{
    const AVDRMFrameDescriptor *d = (const AVDRMFrameDescriptor *)f->data[0];
    *fmt = 0;
    *mod = DRM_FORMAT_MOD_INVALID;
    if (!d || d->nb_layers < 1 || d->nb_objects < 1)
        return;
    *fmt = d->layers[0].format;
    *mod = d->objects[d->layers[0].planes[0].object_index].format_modifier;
}

int fb_from_frame(const AVFrame *f, uint32_t *fb)
{
    const AVDRMFrameDescriptor *d = (const AVDRMFrameDescriptor *)f->data[0];
    uint32_t bo[AV_DRM_MAX_PLANES] = { 0 };
    uint32_t handles[4] = { 0 }, pitches[4] = { 0 }, offsets[4] = { 0 };
    uint64_t mods[4] = { 0 };
    static uint32_t logged_fmt;
    static uint64_t logged_mod;
    int ret = -1;

    if (!d || d->nb_layers < 1)
        return -1;
    pthread_mutex_lock(&kd.lock);
    for (int i = 0; i < d->nb_objects; i++)
        if (drmPrimeFDToHandle(kd.fd, d->objects[i].fd, &bo[i])) {
            logm("DRM: dmabuf import failed: %s", strerror(errno));
            goto out;
        }
    const AVDRMLayerDescriptor *L = &d->layers[0];
    if (d->nb_layers != 1 || L->nb_planes > 4) {
        logm("DRM: unexpected descriptor (%d layers)", d->nb_layers);
        goto out;
    }
    for (int p = 0; p < L->nb_planes; p++) {
        int o = L->planes[p].object_index;
        handles[p] = bo[o];
        pitches[p] = L->planes[p].pitch;
        offsets[p] = L->planes[p].offset;
        mods[p] = d->objects[o].format_modifier;
    }
    bool usemod = mods[0] != DRM_FORMAT_MOD_INVALID;
    if (L->format != logged_fmt || mods[0] != logged_mod) {
        logged_fmt = L->format;
        logged_mod = mods[0];
        logm("DRM: frames %dx%d format %.4s modifier 0x%016llx", f->width, f->height,
             (const char *)&L->format, (unsigned long long)mods[0]);
    }
    if (drmModeAddFB2WithModifiers(kd.fd, f->width, f->height, L->format, handles, pitches,
                                   offsets, usemod ? mods : NULL, fb,
                                   usemod ? DRM_MODE_FB_MODIFIERS : 0)) {
        logm("DRM: AddFB2 refused: %s", strerror(errno));
        goto out;
    }
    ret = 0;
out:
    /* the framebuffer keeps its own reference: the GEM handles can be closed */
    for (int i = 0; i < d->nb_objects; i++) {
        if (!bo[i])
            continue;
        bool dup = false;
        for (int j = 0; j < i; j++)
            dup |= bo[j] == bo[i];
        if (!dup) {
            struct drm_gem_close gc = { .handle = bo[i] };
            drmIoctl(kd.fd, DRM_IOCTL_GEM_CLOSE, &gc);
        }
    }
    pthread_mutex_unlock(&kd.lock);
    return ret;
}

static bool plane_has_format(const struct plane_info *p, uint32_t fmt)
{
    for (int i = 0; i < p->nformats; i++)
        if (p->formats[i] == fmt)
            return true;
    return false;
}

static bool vplane_allowed(const struct kms_out *o, int i, uint32_t fmt)
{
    const char *v = g.cfg.out[o->idx].video_plane;
    if (!plane_has_format(&kd.pl[i], fmt) || !plane_usable(o, i))
        return false;
    if (!strcasecmp(v, "primary"))
        return kd.pl[i].type == 1;
    if (!strcasecmp(v, "overlay"))
        return kd.pl[i].type == 0;
    if (isdigit((unsigned char)v[0]))
        return kd.pl[i].id == (uint32_t)atoi(v);
    return kd.pl[i].type != 2;
}

int kms_pick_planes(struct kms_out *o, uint32_t fb, const AVFrame *f)
{
    const char *tag = out_tag(o->idx);
    int order[MAX_PLANES], n = 0;
    uint32_t fmt;
    uint64_t mod;
    frame_format(f, &fmt, &mod);
    pthread_mutex_lock(&kd.lock);
    /* the current video plane first (new format, same plane: nothing moves),
     * then the primary, then the overlays */
    if (o->vp >= 0 && vplane_allowed(o, o->vp, fmt))
        order[n++] = o->vp;
    for (int pass = 0; pass < 2; pass++)
        for (int i = 0; i < kd.npl; i++)
            if (i != o->vp && vplane_allowed(o, i, fmt) && ((pass == 0) == (kd.pl[i].type == 1)))
                order[n++] = i;
    for (int a = 0; a < n; a++) {
        int vp = order[a];
        int ocand[MAX_PLANES], no = 0;
        if (o->op != vp)
            ocand[no++] = o->op;
        for (int i = 0; i < kd.npl; i++)
            if (i != vp && i != o->op && kd.pl[i].argb && kd.pl[i].type != 2 &&
                plane_usable(o, i))
                ocand[no++] = i;
        for (int b = 0; b < no; b++) {
            int op = ocand[b];
            drmModeAtomicReq *r = drmModeAtomicAlloc();
            kms_set_video(r, o, vp, fb, f);
            kms_set_osd(r, o, op, o->ov[o->ov_cur].fb);
            /* old OSD plane switched off, unless it becomes the video plane */
            if (op != o->op && o->op != vp)
                kms_plane_disable(r, &kd.pl[o->op]);
            /* old video plane switched off, unless it becomes the OSD plane */
            bool drop_vp = o->vp >= 0 && o->vp != vp && o->vp != op;
            if (drop_vp)
                kms_plane_disable(r, &kd.pl[o->vp]);
            int ret = drmModeAtomicCommit(kd.fd, r, DRM_MODE_ATOMIC_TEST_ONLY, NULL);
            int err = errno;
            drmModeAtomicFree(r);
            logm("%sDRM: trying video=plane %u (%s) + OSD=plane %u: %s", tag, kd.pl[vp].id,
                 kd.pl[vp].type == 1 ? "primary" : "overlay", kd.pl[op].id,
                 ret ? strerror(err) : "OK");
            if (!ret) {
                if (op != o->op) {
                    /* the old OSD plane stays with this output until it is switched off */
                    if (o->op != vp)
                        o->disable_pending[0] = o->op;
                    o->op = op;
                    o->osd_force = true;
                }
                if (drop_vp)
                    o->disable_pending[1] = o->vp;
                kd.pl[vp].owner = kd.pl[op].owner = o->idx;
                o->vp = vp;
                o->vfmt = fmt;
                o->vmod = mod;
                o->video_ok = true;
                pthread_mutex_unlock(&kd.lock);
                return 0;
            }
        }
    }
    pthread_mutex_unlock(&kd.lock);
    logm("%sDRM: no plane accepts these frames (see video_plane in the config)", tag);
    return -1;
}
