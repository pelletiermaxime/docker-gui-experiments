/* Stream only the selected KWin window, and time the synthetic input we send. */
#define _POSIX_C_SOURCE 200809L
#include <linux/input-event-codes.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>
#include "fake-input.h"
#include "zkde-screencast-unstable-v1.h"

static struct zkde_screencast_unstable_v1 *cast;
static struct org_kde_kwin_fake_input *input;
static int ready, stopped;

static void global(void *data, struct wl_registry *registry, uint32_t name,
                   const char *interface, uint32_t version) {
    if (!strcmp(interface, zkde_screencast_unstable_v1_interface.name) && version >= 6)
        cast = wl_registry_bind(registry, name, &zkde_screencast_unstable_v1_interface, 6);
    if (!strcmp(interface, org_kde_kwin_fake_input_interface.name) && version >= 5)
        input = wl_registry_bind(registry, name, &org_kde_kwin_fake_input_interface, 5);
}

static void removed(void *data, struct wl_registry *registry, uint32_t name) {}
static const struct wl_registry_listener registry_listener = {.global = global, .global_remove = removed};

static void closed(void *data, struct zkde_screencast_stream_unstable_v1 *stream) { stopped = 1; }
static void created(void *data, struct zkde_screencast_stream_unstable_v1 *stream, uint32_t node) {}
static void failed(void *data, struct zkde_screencast_stream_unstable_v1 *stream, const char *message) {
    fprintf(stderr, "%s\n", message);
    stopped = 1;
}
static void serial(void *data, struct zkde_screencast_stream_unstable_v1 *stream, uint32_t hi, uint32_t lo) {
    printf("%llu\n", ((unsigned long long)hi << 32) | lo);
    ready = 1;
}
static const struct zkde_screencast_stream_unstable_v1_listener stream_listener = {
    .closed = closed, .created = created, .failed = failed, .serial = serial,
};

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    setvbuf(stdout, NULL, _IOLBF, 0);
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, NULL);
    if (wl_display_roundtrip(display) < 0 || !cast || !input) {
        fprintf(stderr, "KWin window screencast or fake input is unavailable\n");
        return 1;
    }
    org_kde_kwin_fake_input_authenticate(input, "FerryDock benchmark", "Replay input into the synthetic list");
    struct zkde_screencast_stream_unstable_v1 *stream =
        zkde_screencast_unstable_v1_stream_window(cast, argv[1], ZKDE_SCREENCAST_UNSTABLE_V1_POINTER_HIDDEN);
    zkde_screencast_stream_unstable_v1_add_listener(stream, &stream_listener, NULL);
    while (!ready && !stopped && wl_display_dispatch(display) >= 0) {}

    struct pollfd fds[] = {{.fd = 0, .events = POLLIN}, {.fd = wl_display_get_fd(display), .events = POLLIN}};
    while (ready && !stopped && poll(fds, 2, -1) > 0) {
        if (fds[1].revents && wl_display_dispatch(display) < 0) break;
        if (!fds[0].revents) continue;
        char line[96];
        if (!fgets(line, sizeof line, stdin)) break;
        struct timespec time;
        clock_gettime(CLOCK_MONOTONIC, &time);
        int key, x, y;
        if (sscanf(line, "M %d %d", &x, &y) == 2) {
            org_kde_kwin_fake_input_pointer_motion_absolute(input, wl_fixed_from_int(x), wl_fixed_from_int(y));
        } else if (sscanf(line, "K %d", &key) == 1) {
            org_kde_kwin_fake_input_keyboard_key(input, key, 1);
            org_kde_kwin_fake_input_keyboard_key(input, key, 0);
        } else if (line[0] == 'B') {
            org_kde_kwin_fake_input_button(input, BTN_LEFT, 1);
            org_kde_kwin_fake_input_button(input, BTN_LEFT, 0);
        } else {
            break;
        }
        if (wl_display_flush(display) < 0) break;
        printf("%lld\n", (long long)time.tv_sec * 1000000000LL + time.tv_nsec);
    }
    if (ready && !stopped) zkde_screencast_stream_unstable_v1_close(stream);
    wl_display_disconnect(display);
    return !ready;
}
