/* Optional, input-only UAC2 function for the verified DP gadget.
 * Included after the configfs helpers. All calls hold split_lock.
 * This file never opens an audio device or starts a microphone. */
#ifndef MIPAD_USB_MIC_GADGET_H
#define MIPAD_USB_MIC_GADGET_H
#include "../microphone/UsbControl.h"

#define MIC_NAME "uac2.mipad_mic"
#define MIC_FUNC GADGET "/functions/" MIC_NAME
#define MIC_LINK CONFIG "/function4"
#define MIC_LABEL "Mipad Microphone"
#define MIC_TAG "MipadUsbMic"

#define CONTROL_FUNC GADGET "/functions/" MP_HID_NAME
#define CONTROL_LINK CONFIG "/function5"
static int mic_owned, control_owned;

static int mic_matches(const char *file, const char *expected) {
    char value[80];
    ssize_t n = gadget_read(file, value, sizeof(value));
    if (n <= 0 || n >= (ssize_t)sizeof(value)) return 0;
    if (value[n - 1] == '\n') --n;
    return (size_t)n == strlen(expected) && !memcmp(value, expected, (size_t)n);
}

static int mic_missing(const char *path) {
    struct stat st;
    return lstat(path, &st) == -1 && errno == ENOENT;
}

/* The UAC2 gadget uses "playback" for frames written on Android towards
 * the host's USB IN endpoint. No USB OUT endpoint, no software gain. */
static const struct mic_attr { const char *file; const char *value; } mic_attrs[] = {
    {MIC_FUNC "/c_chmask", "0"},
    {MIC_FUNC "/p_chmask", "1"},
    {MIC_FUNC "/p_srate", "48000"},
    {MIC_FUNC "/p_ssize", "2"},
    {MIC_FUNC "/p_mute_present", "1"},
    {MIC_FUNC "/p_volume_present", "0"},
    {MIC_FUNC "/function_name", MIC_LABEL}
};

static int mic_profile(void) {
    for (size_t i = 0; i < sizeof mic_attrs / sizeof mic_attrs[0]; ++i) {
        if (!mic_matches(mic_attrs[i].file, mic_attrs[i].value)) return 0;
    }
    return 1;
}

/* Keep control off the input devices. The host can only address this private
 * collection. Use interrupt OUT so the kernel can queue a short burst. */
static const struct mic_attr control_attrs[] = {
    {CONTROL_FUNC "/protocol", "0"},
    {CONTROL_FUNC "/subclass", "0"},
    {CONTROL_FUNC "/no_out_endpoint", "0"},
    {CONTROL_FUNC "/report_length", MP_HID_LENGTH}
};

static int control_profile(void) {
    for (size_t i = 0; i < sizeof control_attrs / sizeof control_attrs[0]; ++i) {
        if (!mic_matches(control_attrs[i].file, control_attrs[i].value)) return 0;
    }
    unsigned char desc[sizeof MPDescriptor + 1];
    return gadget_read(CONTROL_FUNC "/report_desc", desc, sizeof desc) == sizeof MPDescriptor &&
           !memcmp(desc, MPDescriptor, sizeof MPDescriptor);
}

/* A previous process may have gone away before the vendor unbound.
 * Only adopt the exact labelled profile alongside a verified pen split. */
static void mic_recover(void) {
    if (!mic_owned && owns_pen && link_is(PEN_LINK, LINK_PREFIX PEN_NAME) &&
        link_is(MIC_LINK, LINK_PREFIX MIC_NAME) && mic_profile()) mic_owned = 1;
    if (!control_owned && mic_owned && link_is(CONTROL_LINK, LINK_PREFIX MP_HID_NAME) &&
        control_profile()) control_owned = 1;
}

static int mic_remove(void) {
    if (control_owned) {
        if (!udc_unbound()) { errno = EBUSY; return -1; }
        if (link_is(CONTROL_LINK, LINK_PREFIX MP_HID_NAME)) {
            if (unlink(CONTROL_LINK)) return -1;
        } else if (!mic_missing(CONTROL_LINK)) { errno = EBUSY; return -1; }
        if (!udc_unbound() || (rmdir(CONTROL_FUNC) && errno != ENOENT)) return -1;
        control_owned = 0;
    }
    if (!mic_owned) return 0;
    if (!udc_unbound()) { errno = EBUSY; return -1; }
    if (link_is(MIC_LINK, LINK_PREFIX MIC_NAME)) {
        if (unlink(MIC_LINK)) return -1;
    } else if (!mic_missing(MIC_LINK)) { errno = EBUSY; return -1; }
    if (!udc_unbound()) { errno = EBUSY; return -1; }
    if (rmdir(MIC_FUNC) && errno != ENOENT) return -1;
    mic_owned = 0;
    return 0;
}

static int mic_add(void) {
    if (!udc_unbound() || !mic_missing(MIC_LINK) || !mic_missing(MIC_FUNC) ||
        !mic_missing(CONTROL_LINK) || !mic_missing(CONTROL_FUNC)) return -1;
    if (mkdir(MIC_FUNC, 0755)) return -1;
    mic_owned = 1;
    for (size_t i = 0; i < sizeof mic_attrs / sizeof mic_attrs[0]; ++i) {
        const struct mic_attr *a = &mic_attrs[i];
        if (gadget_write(a->file, a->value, strlen(a->value))) return -1;
    }
    if (!mic_profile() || !udc_unbound() || symlink(MIC_FUNC, MIC_LINK)) return -1;
    if (!link_is(MIC_LINK, LINK_PREFIX MIC_NAME)) { errno = EIO; return -1; }
    if (!udc_unbound() || mkdir(CONTROL_FUNC, 0755)) return -1;
    control_owned = 1;
    for (size_t i = 0; i < sizeof control_attrs / sizeof control_attrs[0]; ++i) {
        const struct mic_attr *a = &control_attrs[i];
        if (gadget_write(a->file, a->value, strlen(a->value))) return -1;
    }
    if (gadget_write(CONTROL_FUNC "/report_desc", MPDescriptor, sizeof MPDescriptor) ||
        !control_profile() || !udc_unbound() || symlink(CONTROL_FUNC, CONTROL_LINK) ||
        !link_is(CONTROL_LINK, LINK_PREFIX MP_HID_NAME)) return -1;
    return 0;
}

/* If UAC2 cannot fit the endpoint budget, remove only our function,
 * then retry the same pen/touch split before its usual combined rollback. */
static ssize_t mic_bind(int fd, const void *buf, size_t n) {
    if (!owns_pen || !link_is(PEN_LINK, LINK_PREFIX PEN_NAME))
        return bind_udc(fd, buf, n);
    if (mic_add() == 0) {
        ssize_t r = bind_udc(fd, buf, n);
        if (r == (ssize_t)n) return r;
        if (r >= 0 || !udc_unbound()) { errno = EIO; return -1; }
    }
    int saved = errno;
    if (mic_remove() || !udc_unbound() || !mic_missing(MIC_LINK) ||
        !mic_missing(CONTROL_LINK)) return -1;
    __android_log_print(ANDROID_LOG_INFO, MIC_TAG, "UAC2 unavailable (%d), retrying HID only", saved);
    return bind_udc(fd, buf, n);
}
#endif
