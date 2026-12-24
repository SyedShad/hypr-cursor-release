// Simulated keyboard and mouse for the tests. Stays attached and reads commands
// from stdin, because removing a mouse makes Hyprland drop the pointer lock.
//   move DX DY STEPS | click | chord KEYCODE [super] [shift]
//   down KEYCODE MODS | up KEYCODE MODS   (MODS: modifier mask held afterwards)
#define _GNU_SOURCE
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>
#include "virtual-keyboard.h"
#include "virtual-pointer.h"

static struct zwlr_virtual_pointer_manager_v1 *pointers;
static struct zwp_virtual_keyboard_manager_v1 *keyboards;
static struct wl_seat *seat;

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t version) {
    if (!strcmp(iface, zwlr_virtual_pointer_manager_v1_interface.name)) pointers = wl_registry_bind(r, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
    else if (!strcmp(iface, zwp_virtual_keyboard_manager_v1_interface.name)) keyboards = wl_registry_bind(r, name, &zwp_virtual_keyboard_manager_v1_interface, 1);
    else if (!strcmp(iface, wl_seat_interface.name)) seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
}
static void global_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener listener = { global, global_remove };

static uint32_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static struct zwp_virtual_keyboard_v1 *keyboard(void) {
    struct xkb_context *ctx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    struct xkb_rule_names names = { .layout = "us" };
    struct xkb_keymap *map = xkb_keymap_new_from_names(ctx, &names, XKB_KEYMAP_COMPILE_NO_FLAGS);
    char *text = xkb_keymap_get_as_string(map, XKB_KEYMAP_FORMAT_TEXT_V1);
    size_t size = strlen(text) + 1;
    int fd = memfd_create("keymap", MFD_CLOEXEC);
    if (fd < 0 || write(fd, text, size) != (ssize_t)size) exit(1);
    struct zwp_virtual_keyboard_v1 *k = zwp_virtual_keyboard_manager_v1_create_virtual_keyboard(keyboards, seat);
    zwp_virtual_keyboard_v1_keymap(k, WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1, fd, size);
    return k;
}

static void chord(struct wl_display *display, struct zwp_virtual_keyboard_v1 *k, int key, bool super, bool shift) {
    int keys[3], n = 0;
    if (super) keys[n++] = 125; // KEY_LEFTMETA
    if (shift) keys[n++] = 42;  // KEY_LEFTSHIFT
    keys[n++] = key;
    for (int i = 0; i < 2 * n; i++) {
        bool down = i < n;
        if (i == n - 1 || i == n + 1)
            zwp_virtual_keyboard_v1_modifiers(k, down ? super * 64 + shift : 0, 0, 0, 0);
        zwp_virtual_keyboard_v1_key(k, now(), keys[down ? i : 2 * n - 1 - i], down);
        wl_display_roundtrip(display);
        usleep(20000);
    }
    zwp_virtual_keyboard_v1_modifiers(k, 0, 0, 0, 0);
    wl_display_roundtrip(display);
}

int main(void) {
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    wl_registry_add_listener(wl_display_get_registry(display), &listener, NULL);
    wl_display_roundtrip(display);
    if (!pointers || !keyboards || !seat) return 1;
    struct zwlr_virtual_pointer_v1 *p = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(pointers, seat);
    struct zwp_virtual_keyboard_v1 *k = keyboard();
    wl_display_roundtrip(display);

    char line[128];
    int a, b, n;
    puts("ready");
    fflush(stdout);
    while (fgets(line, sizeof line, stdin)) {
        if (sscanf(line, "move %d %d %d", &a, &b, &n) == 3) {
            for (int i = 0; i < n; i++) {
                zwlr_virtual_pointer_v1_motion(p, now(), wl_fixed_from_int(a), wl_fixed_from_int(b));
                zwlr_virtual_pointer_v1_frame(p);
                wl_display_roundtrip(display);
                usleep(8000);
            }
        } else if (!strncmp(line, "click", 5)) {
            for (int down = 1; down >= 0; down--) {
                zwlr_virtual_pointer_v1_button(p, now(), 272, down); // BTN_LEFT
                zwlr_virtual_pointer_v1_frame(p);
                wl_display_roundtrip(display);
                usleep(40000);
            }
        } else if (sscanf(line, "chord %d", &a) == 1) {
            chord(display, k, a, strstr(line, "super"), strstr(line, "shift"));
        } else if (sscanf(line, "down %d %d", &a, &b) == 2 || sscanf(line, "up %d %d", &a, &b) == 2) {
            zwp_virtual_keyboard_v1_key(k, now(), a, line[0] == 'd');
            zwp_virtual_keyboard_v1_modifiers(k, b, 0, 0, 0);
            wl_display_roundtrip(display);
        }
        puts("done");
        fflush(stdout);
    }
    return 0;
}
