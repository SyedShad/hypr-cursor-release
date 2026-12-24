#!/usr/bin/env python3
"""End-to-end tests in a private, invisible Hyprland session.

Runs Hyprland inside headless Sway with four virtual monitors, so it never
touches the desktop you run it from. Needs hyprland, sway, wayland-protocols,
cairo and libxkbcommon. Run tests/build.sh first.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
MODULE = HERE.parent / "hypr-cursor-release.lua"

# The side monitors are shorter than the game's, so its bottom 120 px has
# nothing to the left or right.
MONITORS = {
    "LEFT": ("540x960@60", "0x0"),
    "GAME": ("1920x1080@60", "540x0"),
    "RIGHT": ("540x960@60", "2460x0"),
    "WAYLAND-1": ("1280x720@60", "860x1080"),  # below; Hyprland's nested output
}
NO_FOLLOW = "no_follow_mouse"


class Session:
    def __init__(self, setup='{ key = "SUPER + R" }'):
        self.procs = []
        # Hyprland's socket path has a length limit, so keep this short.
        self.run = Path(os.environ["XDG_RUNTIME_DIR"]) / "hcr"
        shutil.rmtree(self.run, ignore_errors=True)
        self.run.mkdir(mode=0o700)
        self.conf = self.run / "conf"
        self.conf.mkdir()
        shutil.copy(MODULE, self.conf)
        monitors = "".join(
            f'hl.monitor({{ output = "{n}", mode = "{m}", position = "{p}", scale = 1 }})\n'
            for n, (m, p) in MONITORS.items())
        (self.conf / "hyprland.lua").write_text(monitors + """
hl.config({
  misc = { disable_hyprland_logo = true, disable_splash_rendering = true },
  animations = { enabled = false },
  input = { follow_mouse = 1 },
})
cursor_release = require("hypr-cursor-release").setup(""" + setup + ")\n")
        (self.run / "sway.conf").write_text("xwayland disable\ndefault_border none\n")
        # A copy, because file capabilities on the installed sway block LD_PRELOAD.
        shutil.copyfile(shutil.which("sway"), self.run / "sway")
        (self.run / "sway").chmod(0o755)

        drop = ("WAYLAND_DISPLAY", "DISPLAY", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")
        self.env = {k: v for k, v in os.environ.items() if k not in drop}
        self.env.update(XDG_RUNTIME_DIR=str(self.run), DBUS_SESSION_BUS_ADDRESS="disabled:",
                        HYPRLAND_NO_SD_VARS="1", HYPRLAND_NO_CRASHREPORTER="1")
        self.spawn([self.run / "sway", "--unsupported-gpu", "-c", self.run / "sway.conf"], "sway.log",
                   WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1", LD_PRELOAD=str(BUILD / "shim.so"))
        self.wait(lambda: (self.run / "wayland-1").exists(), "sway")
        self.spawn(["Hyprland", "-c", self.conf / "hyprland.lua"], "hyprland.log", WAYLAND_DISPLAY="wayland-1")
        self.wait(lambda: list(self.run.glob("hypr/*/.socket.sock")) and (self.run / "wayland-2").exists(), "hyprland")
        self.env.update(WAYLAND_DISPLAY="wayland-2",
                        HYPRLAND_INSTANCE_SIGNATURE=next(self.run.glob("hypr/*")).name)
        self.wait(lambda: self.json("monitors"), "monitors")
        for name in MONITORS:
            if name != "WAYLAND-1":
                self.ctl("output", "create", "headless", name)
        self.wait(lambda: len(self.json("monitors")) == 4, "virtual monitors")
        # Hyprland assigns no keyboard focus, and so no pointer lock, until a
        # keyboard and mouse exist.
        self.keys = subprocess.Popen([BUILD / "input"], env=self.env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, start_new_session=True)
        self.procs.append(self.keys)
        assert self.keys.stdout.readline() == "ready\n"

    def spawn(self, cmd, log, **env):
        with open(self.run / log, "w") as out:
            p = subprocess.Popen([str(c) for c in cmd], env={**self.env, **env}, stdin=subprocess.DEVNULL,
                                 stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        self.procs.append(p)
        return p

    @staticmethod
    def wait(condition, what, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if condition():
                    return
            except (ValueError, OSError):
                pass
            time.sleep(0.05)
        raise RuntimeError(f"timed out waiting for {what}")

    def ctl(self, *args):
        return subprocess.run(["hyprctl", *args], env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=10).stdout.strip()

    def json(self, what):
        return json.loads(self.ctl(what, "-j"))

    def lua(self, code):
        return self.ctl("dispatch", code)

    def input(self, *args):
        self.keys.stdin.write(" ".join(map(str, args)) + "\n")
        self.keys.stdin.flush()
        assert self.keys.stdout.readline() == "done\n"
        time.sleep(0.2)

    def press(self):
        self.input("chord", 19, "super")  # KEY_R

    def open(self, mode, cls, label, monitor):
        self.lua(f'hl.dsp.focus({{ monitor = "{monitor}" }})')
        self.spawn([BUILD / "standin", mode, cls, label], f"{cls}.log")
        self.wait(lambda: self.window(cls), cls)
        time.sleep(0.3)

    def window(self, cls):
        return next((c for c in self.json("clients") if c["class"] == cls), None)

    def focus(self, cls):
        self.lua(f'hl.dsp.focus({{ window = "address:{self.window(cls)["address"]}" }})')
        time.sleep(0.3)

    def warp(self, x, y):
        self.lua(f"hl.dsp.cursor.move({{ x = {x}, y = {y} }})")
        time.sleep(0.1)

    @property
    def active(self):
        return self.json("activewindow").get("class")

    @property
    def cursor(self):
        return tuple(int(v) for v in self.ctl("cursorpos").split(","))

    def on(self):
        """The monitor the pointer is on."""
        x, y = self.cursor
        for m in self.json("monitors"):
            if m["x"] <= x < m["x"] + m["width"] and m["y"] <= y < m["y"] + m["height"]:
                return m["name"]

    def locked(self, cls="gamescope"):
        lines = [l for l in (self.run / f"{cls}.log").read_text().splitlines() if "LOCKED" in l]
        return bool(lines) and lines[-1] == "LOCKED"

    def marked(self, cls="gamescope"):
        return self.ctl("getprop", "address:" + self.window(cls)["address"], NO_FOLLOW) == "true"

    def close(self):
        for p in reversed(self.procs):
            try:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait(5)
            except ProcessLookupError:
                pass
        shutil.rmtree(self.run, ignore_errors=True)


CENTRE = (540 + 960, 540)
failures = 0


def check(what, ok, detail=""):
    global failures
    failures += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {what}" + (f"  ({detail})" if not ok else ""))


def enter_from_below(s):
    """Move up from the bottom monitor, so the game captures at its bottom edge."""
    s.focus("chat")
    s.warp(1500, 1300)
    s.input("move", 0, -10, 40)


def test_main():
    print("With an app open on another monitor")
    s = Session()
    try:
        check("config loads", s.ctl("configerrors") in ("", "no errors"), s.ctl("configerrors"))
        s.open("app", "chat", "CHAT", "WAYLAND-1")
        s.open("game", "gamescope", "GAME", "GAME")
        for name, dx, dy, steps in (("LEFT", -10, 0, 120), ("RIGHT", 10, 0, 120), ("WAYLAND-1", 0, 10, 80)):
            enter_from_below(s)
            entered = s.cursor
            check("game captures the mouse at its bottom edge", s.locked() and entered[1] > 960, entered)
            s.press()
            check("key frees it in the middle of the game",
                  not s.locked() and s.cursor == CENTRE and s.active == "chat", (s.cursor, s.active))
            s.input("move", dx, dy, steps)
            check(f"real movement reaches {name}", s.on() == name, (s.cursor, s.on()))
            s.focus("gamescope")
        s.press()
        s.warp(200, 500)
        s.input("move", 10, 0, 250)
        check("crossing over the game does not recapture", s.on() == "RIGHT" and not s.locked(), s.cursor)
        s.warp(*CENTRE)
        s.input("move", 2, 0, 5)
        s.input("click")
        check("clicking the game returns to it", s.active == "gamescope" and s.locked(), s.active)
        check("hover protection is removed", not s.marked())
        s.press()
        s.press()
        check("pressing the key again returns to it", s.active == "gamescope" and s.locked(), s.active)
        s.press()
        check("hover protection is on while free", s.marked())
        s.ctl("reload")
        time.sleep(1)
        check("a config reload clears it", not s.marked())
        s.focus("chat")
        s.warp(1500, 300)
        s.input("move", 2, 0, 5)
        check("control: hovering captures without the shortcut", s.locked())
    finally:
        s.close()


def test_empty_monitors():
    print("With nothing open on the other monitors")
    s = Session()
    try:
        s.open("game", "gamescope", "GAME", "GAME")
        s.warp(1500, 300)
        s.input("move", 2, 0, 5)
        check("game has the mouse", s.locked())
        s.press()
        check("key moves it to an empty monitor", not s.locked() and s.on() not in ("GAME", None), s.cursor)
        s.press()
        check("pressing the key again returns to it", s.active == "gamescope" and s.locked(), s.active)
    finally:
        s.close()


def test_second_game():
    print("With a second game open, and a custom game pattern")
    s = Session('{ key = "SUPER + SHIFT + R", games = { "^othergame$" } }')
    try:
        s.open("app", "chat", "CHAT", "LEFT")
        s.open("game", "othergame", "GAME 2", "RIGHT")
        s.open("game", "gamescope", "GAME", "GAME")
        s.focus("gamescope")
        s.press()
        check("the default key is not bound", s.active == "gamescope")
        s.input("chord", 19, "super", "shift")
        check("the custom key skips the other game", s.active == "chat" and not s.locked("othergame"), s.active)
    finally:
        s.close()


def test_install():
    print("Installing and uninstalling")
    s = Session()
    home = s.run / "home"
    hypr = home / "hypr"
    hypr.mkdir(parents=True)
    config = hypr / "hyprland.lua"
    module = hypr / MODULE.name

    def run(script, *args):
        return subprocess.run([HERE.parent / script, *args], env={**s.env, "XDG_CONFIG_HOME": str(home)},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)

    def lines():
        return [l for l in config.read_text().splitlines() if "hypr-cursor-release" in l]

    try:
        r = run("install.sh")
        check("refuses without a Lua config", r.returncode == 1 and not module.exists(), r.stderr)

        original = "hl.config({ misc = { disable_hyprland_logo = true } })\n"
        real = home / "dotfiles.lua"
        real.write_text(original)
        config.symlink_to(real)
        r = run("install.sh")
        check("installs", r.returncode == 0 and module.exists() and len(lines()) == 1, r.stderr)
        check("keeps a symlinked config", config.is_symlink())
        check("saves the previous config", any(b.read_text() == original for b in hypr.glob("*.bak-*")))

        r = run("install.sh", "--key", "SUPER + SHIFT + G")
        check("changes the key without a second line", len(lines()) == 1 and "SUPER + SHIFT + G" in lines()[0], lines())
        run("install.sh")
        check("an update keeps the chosen key", len(lines()) == 1 and "SUPER + SHIFT + G" in lines()[0], lines())
        r = run("install.sh", "--key", 'R" })')
        check("rejects an unsafe key", r.returncode == 1 and "SUPER + SHIFT + G" in lines()[0], r.stderr)

        s.ctl("eval", 'hl.bind("SUPER + B", hl.dsp.window.close(), { description = "Close it" })')
        r = run("install.sh", "--key", "super + b")
        check("stops when the key is taken", r.returncode == 1 and "Close it" in r.stderr, r.stderr)
        r = run("install.sh", "--key", "SUPER + B", "--force")
        check("--force overrides that", r.returncode == 0, r.stderr)

        r = run("uninstall.sh")
        check("uninstall restores the config", r.returncode == 0 and config.read_text() == original, r.stderr)
        check("uninstall removes the module", not module.exists())

        broken = original + 'error("mine")\n'
        real.write_text(broken)
        r = run("install.sh")
        check("undoes the change if Hyprland rejects the config", r.returncode == 1 and config.read_text() == broken, r.stderr)

        real.write_text(original + 'require("hypr-cursor-release").setup()\n')
        module.write_text(MODULE.read_text())
        r = run("uninstall.sh")
        check("uninstall won't break a line added by hand", r.returncode == 1 and module.exists(), r.stderr)
    finally:
        s.close()


if __name__ == "__main__":
    if not (BUILD / "standin").exists():
        sys.exit("Run tests/build.sh first.")
    for test in (test_main, test_empty_monitors, test_second_game, test_install):
        test()
    print(f"{failures} failed" if failures else "All passed")
    sys.exit(bool(failures))
