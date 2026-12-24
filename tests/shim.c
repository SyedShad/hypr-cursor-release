// Lets Hyprland run inside headless Sway for the tests. Hyprland asks for version
// 6 of xdg_wm_base and Sway offers 5; version 6 only adds an optional state.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <string.h>
#include <wayland-server-core.h>
struct wl_global *wl_global_create(struct wl_display *d, const struct wl_interface *i, int v, void *data, wl_global_bind_func_t b){
  static struct wl_global *(*real)(struct wl_display*,const struct wl_interface*,int,void*,wl_global_bind_func_t);
  if(!real) real=dlsym(RTLD_NEXT,"wl_global_create");
  if(!strcmp(i->name,"xdg_wm_base")&&v<6&&i->version>=6) v=6;
  return real(d,i,v,data,b);
}
