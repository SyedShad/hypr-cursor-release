// A stand-in window for the tests and the demo. In "game" mode it goes
// fullscreen, hides the cursor and holds a persistent pointer lock, as games
// and gamescope do. Usage: standin game|app CLASS LABEL
#define _GNU_SOURCE
#include <cairo.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include <wayland-cursor.h>
#include "pointer-constraints.h"
#include "xdg-shell.h"

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct xdg_wm_base *wm_base;
static struct wl_seat *seat;
static struct wl_pointer *pointer;
static struct zwp_pointer_constraints_v1 *constraints;
static struct wl_surface *surface;
static struct zwp_locked_pointer_v1 *lock;
static int width = 800, height = 600;
static bool game, locked, drawn;
static const char *label;
static uint32_t enter_serial;

static void draw(void) {
    int stride = width * 4, size = stride * height;
    int fd = memfd_create("standin", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, size) < 0) return;
    void *data = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (data == MAP_FAILED) { close(fd); return; }

    cairo_surface_t *cs = cairo_image_surface_create_for_data(data, CAIRO_FORMAT_RGB24, width, height, stride);
    cairo_t *cr = cairo_create(cs);
    if (game && locked) cairo_set_source_rgb(cr, 0.42, 0.13, 0.16);
    else if (game) cairo_set_source_rgb(cr, 0.10, 0.36, 0.25);
    else cairo_set_source_rgb(cr, 0.15, 0.17, 0.22);
    cairo_paint(cr);
    cairo_set_source_rgb(cr, 0.95, 0.95, 0.95);
    cairo_select_font_face(cr, "sans-serif", CAIRO_FONT_SLANT_NORMAL, CAIRO_FONT_WEIGHT_BOLD);
    const char *lines[] = { label, game ? (locked ? "mouse locked" : "mouse free") : "" };
    for (int i = 0; i < 2; i++) {
        cairo_text_extents_t e;
        cairo_set_font_size(cr, i ? 44 : 72);
        cairo_text_extents(cr, lines[i], &e);
        cairo_move_to(cr, (width - e.width) / 2 - e.x_bearing, height * 0.28 + i * 72);
        cairo_show_text(cr, lines[i]);
    }
    cairo_destroy(cr);
    cairo_surface_destroy(cs);
    munmap(data, size);

    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, size);
    struct wl_buffer *buffer = wl_shm_pool_create_buffer(pool, 0, width, height, stride, WL_SHM_FORMAT_XRGB8888);
    wl_shm_pool_destroy(pool);
    close(fd);
    wl_surface_attach(surface, buffer, 0, 0);
    wl_surface_damage_buffer(surface, 0, 0, width, height);
    wl_surface_commit(surface);
    drawn = true;
}

static void set_cursor(void) {
    static struct wl_surface *arrow;
    static struct wl_cursor_image *image;
    if (!arrow) {
        struct wl_cursor_theme *theme = wl_cursor_theme_load(NULL, 48, shm);
        struct wl_cursor *cursor = theme ? wl_cursor_theme_get_cursor(theme, "left_ptr") : NULL;
        if (!cursor) return;
        image = cursor->images[0];
        arrow = wl_compositor_create_surface(compositor);
        wl_surface_attach(arrow, wl_cursor_image_get_buffer(image), 0, 0);
        wl_surface_commit(arrow);
    }
    if (game && locked) wl_pointer_set_cursor(pointer, enter_serial, NULL, 0, 0);
    else wl_pointer_set_cursor(pointer, enter_serial, arrow, image->hotspot_x, image->hotspot_y);
}

static void set_locked(bool value) {
    locked = value;
    set_cursor();
    puts(value ? "LOCKED" : "UNLOCKED");
    fflush(stdout);
    draw();
}
static void on_locked(void *d, struct zwp_locked_pointer_v1 *l) { set_locked(true); }
static void on_unlocked(void *d, struct zwp_locked_pointer_v1 *l) { set_locked(false); }
static const struct zwp_locked_pointer_v1_listener lock_listener = { on_locked, on_unlocked };

static void ping(void *d, struct xdg_wm_base *b, uint32_t serial) { xdg_wm_base_pong(b, serial); }
static const struct xdg_wm_base_listener wm_base_listener = { ping };
static void surface_configure(void *d, struct xdg_surface *s, uint32_t serial) {
    xdg_surface_ack_configure(s, serial);
    draw();
}
static const struct xdg_surface_listener xdg_surface_listener = { surface_configure };
static void toplevel_configure(void *d, struct xdg_toplevel *t, int32_t w, int32_t h, struct wl_array *s) {
    if (w > 0 && h > 0) { width = w; height = h; }
}
static void toplevel_close(void *d, struct xdg_toplevel *t) { _exit(0); }
static const struct xdg_toplevel_listener toplevel_listener = { .configure = toplevel_configure, .close = toplevel_close };

static void enter(void *d, struct wl_pointer *p, uint32_t serial, struct wl_surface *s, wl_fixed_t x, wl_fixed_t y) {
    enter_serial = serial;
    set_cursor();
}
static void leave(void *d, struct wl_pointer *p, uint32_t serial, struct wl_surface *s) {}
static void motion(void *d, struct wl_pointer *p, uint32_t t, wl_fixed_t x, wl_fixed_t y) {}
static void button(void *d, struct wl_pointer *p, uint32_t serial, uint32_t t, uint32_t b, uint32_t s) {}
static void axis(void *d, struct wl_pointer *p, uint32_t t, uint32_t a, wl_fixed_t v) {}
static const struct wl_pointer_listener pointer_listener = { .enter = enter, .leave = leave, .motion = motion, .button = button, .axis = axis };

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t version) {
    if (!strcmp(iface, wl_compositor_interface.name)) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 4);
    else if (!strcmp(iface, wl_shm_interface.name)) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(iface, wl_seat_interface.name)) seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    else if (!strcmp(iface, xdg_wm_base_interface.name)) wm_base = wl_registry_bind(r, name, &xdg_wm_base_interface, 1);
    else if (!strcmp(iface, zwp_pointer_constraints_v1_interface.name)) constraints = wl_registry_bind(r, name, &zwp_pointer_constraints_v1_interface, 1);
}
static void global_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener registry_listener = { global, global_remove };

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    game = !strcmp(argv[1], "game");
    label = argv[3];
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    wl_registry_add_listener(wl_display_get_registry(display), &registry_listener, NULL);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !seat || !wm_base || !constraints) return 1;
    xdg_wm_base_add_listener(wm_base, &wm_base_listener, NULL);
    pointer = wl_seat_get_pointer(seat);
    wl_pointer_add_listener(pointer, &pointer_listener, NULL);

    surface = wl_compositor_create_surface(compositor);
    struct xdg_surface *xs = xdg_wm_base_get_xdg_surface(wm_base, surface);
    xdg_surface_add_listener(xs, &xdg_surface_listener, NULL);
    struct xdg_toplevel *top = xdg_surface_get_toplevel(xs);
    xdg_toplevel_add_listener(top, &toplevel_listener, NULL);
    xdg_toplevel_set_app_id(top, argv[2]);
    xdg_toplevel_set_title(top, label);
    if (game) xdg_toplevel_set_fullscreen(top, NULL);
    wl_surface_commit(surface);

    // Like a real game, ask for the lock once the window is on screen.
    // Hyprland ignores a lock requested for an unmapped surface.
    while (!drawn && wl_display_dispatch(display) != -1) {}
    wl_display_roundtrip(display);
    if (game) {
        lock = zwp_pointer_constraints_v1_lock_pointer(constraints, surface, pointer, NULL,
            ZWP_POINTER_CONSTRAINTS_V1_LIFETIME_PERSISTENT);
        zwp_locked_pointer_v1_add_listener(lock, &lock_listener, NULL);
    }
    while (wl_display_dispatch(display) != -1) {}
    return 0;
}
