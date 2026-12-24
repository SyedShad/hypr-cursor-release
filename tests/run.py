#!/usr/bin/env python3
"""End-to-end tests in a private, invisible Hyprland session.

Runs Hyprland inside headless Sway with four virtual monitors, so it never
touches the desktop you run it from. Needs hyprland, sway, wayland-protocols,
cairo and libxkbcommon, plus python-gobject, gtk4 and libadwaita for the
settings app and desktop-file-utils. Run tests/build.sh first.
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
SETTINGS_APP = "io.github.syedshad.HyprCursorRelease"


class Session:
    def __init__(self, setup='{ key = "SUPER + R", mode = "toggle" }', settings=None, extra=""):
        self.procs = []
        # Hyprland's socket path has a length limit, so keep this short.
        self.run = Path(os.environ["XDG_RUNTIME_DIR"]) / "hcr"
        shutil.rmtree(self.run, ignore_errors=True)
        self.run.mkdir(mode=0o700)
        self.conf = self.run / "config/hypr"
        self.conf.mkdir(parents=True)
        self.settings = self.conf / "hypr-cursor-release.conf"
        if settings:
            self.settings.write_text(settings)
        shutil.copy(MODULE, self.conf)
        monitors = "".join(
            f'hl.monitor({{ output = "{n}", mode = "{m}", position = "{p}", scale = 1 }})\n'
            for n, (m, p) in MONITORS.items())
        (self.conf / "hyprland.lua").write_text(monitors + """
hl.config({
  misc = { disable_hyprland_logo = true, disable_splash_rendering = true },
  animations = { enabled = false },
  input = { follow_mouse = 1, repeat_delay = 250 },
})
cursor_release = require("hypr-cursor-release").setup(""" + setup + ")\n" + extra)
        (self.run / "sway.conf").write_text("xwayland disable\ndefault_border none\n")
        # A copy, because file capabilities on the installed sway block LD_PRELOAD.
        shutil.copyfile(shutil.which("sway"), self.run / "sway")
        (self.run / "sway").chmod(0o755)

        drop = ("WAYLAND_DISPLAY", "DISPLAY", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")
        self.env = {k: v for k, v in os.environ.items() if k not in drop}
        self.env.update(XDG_RUNTIME_DIR=str(self.run), XDG_CONFIG_HOME=str(self.conf.parent), DBUS_SESSION_BUS_ADDRESS="disabled:",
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

    def hold(self, key=56, mask=8):  # KEY_LEFTALT
        self.input("down", key, mask)
        time.sleep(0.35)

    def let_go(self, key=56, mask=0):
        self.input("up", key, mask)
        time.sleep(0.1)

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


def test_hold():
    print("Holding Alt, the default")
    s = Session("", extra='hl.bind("ALT + K", function() pressed = true end)\n')
    try:
        check("config loads", s.ctl("configerrors") in ("", "no errors"), s.ctl("configerrors"))
        s.open("app", "chat", "CHAT", "WAYLAND-1")
        s.open("app", "music", "MUSIC", "LEFT")
        s.focus("chat")
        before = s.cursor
        s.hold()
        s.let_go()
        check("holding Alt outside a game does nothing", s.active == "chat" and s.cursor == before, (s.active, s.cursor))

        s.open("game", "gamescope", "GAME", "GAME")
        for name, dx, dy, steps in (("LEFT", -10, 0, 120), ("RIGHT", 10, 0, 120), ("WAYLAND-1", 0, 10, 80)):
            enter_from_below(s)
            check("game has the mouse", s.locked())
            s.hold()
            check("holding Alt frees it in the middle of the game", not s.locked() and s.cursor == CENTRE, s.cursor)
            s.input("move", dx, dy, steps)
            check(f"real movement reaches {name}", s.on() == name, s.cursor)
            where = s.cursor
            s.let_go()
            check("letting go there leaves the pointer there",
                  s.cursor == where and not s.locked() and not s.marked(), (s.cursor, s.active))
            s.focus("gamescope")

        s.hold()
        s.input("move", 5, 0, 20)
        s.let_go()
        check("letting go over the game returns to it", s.locked() and s.active == "gamescope" and not s.marked(), s.active)

        s.hold()
        s.input("move", -10, 0, 120)
        s.let_go()
        s.hold()
        s.input("move", 10, 0, 240)
        check("holding again crosses the game", s.on() == "RIGHT" and not s.locked(), s.cursor)
        s.let_go()
        s.input("move", -10, 0, 60)
        check("moving back onto the game returns to it", s.locked() and s.active == "gamescope", s.active)

        s.input("down", 56, 8)
        s.input("down", 37, 8)  # KEY_K, before the hold delay
        s.input("up", 37, 8)
        time.sleep(0.4)
        check("a quick Alt shortcut runs and the game keeps the mouse",
              s.locked() and s.ctl("repl", "return tostring(pressed)") == "true", s.ctl("repl", "return tostring(pressed)"))
        s.let_go()
        s.input("down", 17, 0)  # KEY_W, walking
        s.hold()
        check("works while another key is held", not s.locked())
        s.let_go()
        s.input("up", 17, 0)
        check("and returns", s.locked())
        s.hold()
        s.input("down", 37, 8)
        s.input("up", 37, 8)
        s.let_go()
        check("letting go still returns after another key", s.locked() and not s.marked())
    finally:
        s.close()


def test_hold_keys():
    print("Other keys")
    for label, setup, extra, settings, key, mask in (
        ("swapped Alt and Super: the key labelled Alt", "", 'hl.config({ input = { kb_options = "altwin:swap_alt_win" } })', None, 56, 64),
        ("a function key", '{ key = "F9" }', "", None, 67, 0),
        ("Caps Lock by code", '{ key = "code:66" }', "", None, 58, 0),
        ("a letter on its own", '{ key = "G" }', "", None, 34, 0),
        ("saved settings win", '{ key = "F9" }', "", "key = F8\nmode = hold\n", 66, 0),
    ):
        # Input options must be set before setup() reads them.
        s = Session(setup, settings=settings, extra="")
        try:
            if extra:
                conf = s.conf / "hyprland.lua"
                conf.write_text(extra + "\n" + conf.read_text())
                s.ctl("reload")
                time.sleep(1)
            s.open("app", "chat", "CHAT", "LEFT")
            s.open("game", "gamescope", "GAME", "GAME")
            had = s.locked()
            s.hold(key, mask)
            check(label + " frees the mouse", had and not s.locked() and s.cursor == CENTRE, (had, s.cursor))
            s.let_go(key)
            check(label + " returns", s.locked())
        finally:
            s.close()


def test_hold_combination():
    print("Holding a combination")
    s = Session('{ key = "SUPER + R" }')
    try:
        s.open("app", "chat", "CHAT", "LEFT")
        s.open("game", "gamescope", "GAME", "GAME")
        s.input("down", 125, 64)
        s.hold(19, 64)
        check("Super + R frees the mouse", not s.locked())
        s.input("up", 125, 0)
        s.let_go(19)
        check("letting go in either order returns", s.locked())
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
    s = Session('{ key = "SUPER + SHIFT + R", mode = "toggle", games = { "^othergame$" } }')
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


def test_settings_app():
    print("The settings app")
    s = Session("", extra='hl.bind("SUPER + B", function() browser = true end, { description = "Browser" })\n')

    def saved():
        lines = s.settings.read_text().splitlines()[1:] if s.settings.exists() else []
        return tuple(l.split(" = ")[1] for l in lines)

    def record(*chord):
        s.input("chord", 28)  # KEY_ENTER on the focused key button
        time.sleep(0.3)
        s.input("chord", *chord)
        time.sleep(1)

    try:
        s.open("app", "chat", "CHAT", "LEFT")
        s.open("game", "gamescope", "GAME", "GAME")
        s.lua('hl.dsp.focus({ monitor = "WAYLAND-1" })')
        s.spawn([HERE.parent / "hypr-cursor-release-settings"], "settings.log", GDK_BACKEND="wayland")
        s.wait(lambda: s.window(SETTINGS_APP), "the settings app")
        s.focus(SETTINGS_APP)
        time.sleep(1)

        record(66)  # KEY_F8
        check("records a single key", saved() == ("F8", "hold"), saved())
        s.focus("gamescope")
        s.hold(66, 0)
        check("which works straight away", not s.locked())
        s.let_go(66)
        check("and returns", s.locked())

        s.focus(SETTINGS_APP)
        record(19, "super")
        check("records a combination", saved() == ("SUPER + R", "hold"), saved())
        record(48, "super")  # KEY_B
        check("asks before reusing another shortcut, without running it",
              saved()[0] == "SUPER + R" and s.ctl("repl", "return tostring(browser)") == "nil", saved())
        s.input("chord", 1)  # KEY_ESC closes the question
        time.sleep(0.5)
        record(1)
        check("Escape cancels recording", saved()[0] == "SUPER + R", saved())

        s.input("chord", 15)  # KEY_TAB to the switch
        s.input("chord", 28)
        time.sleep(1)
        check("switches to pressing once", saved() == ("SUPER + R", "toggle"), saved())
        s.focus("gamescope")
        s.press()
        check("which frees the mouse", not s.locked() and s.cursor == CENTRE, s.cursor)
        s.press()
        check("and returns when pressed again", s.locked())

        s.focus(SETTINGS_APP)
        s.input("chord", 15, "shift")
        record(20, "super", "shift")  # KEY_T, while its own toggle is bound
        check("records over its own toggle", saved() == ("SUPER + SHIFT + T", "toggle"), saved())
        record(56)  # KEY_LEFTALT
        check("records a modifier alone, as hold", saved() == ("Alt_L", "hold"), saved())
        log = [l for l in (s.run / "settings.log").read_text().splitlines() if l and "session bus" not in l]
        check("logs no errors", not log, log)
    finally:
        s.close()


def test_install():
    print("Installing and uninstalling")
    s = Session()
    home = s.run / "home"
    hypr = home / ".config/hypr"
    hypr.mkdir(parents=True)
    config = hypr / "hyprland.lua"
    module = hypr / MODULE.name
    env = {k: v for k, v in s.env.items() if not k.startswith("XDG_DATA") and k != "XDG_CONFIG_HOME"}
    env["HOME"] = str(home)

    def run(script, *args):
        return subprocess.run([HERE.parent / script, *args], env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=30)

    def installed():
        return sorted(p.name for p in home.rglob("*") if p.is_file() and (
            "HyprCursorRelease" in p.name or p.name.startswith("hypr-cursor-release")))

    try:
        r = run("install.sh")
        check("refuses without a Lua config", r.returncode == 1 and not installed(), r.stderr)

        original = "hl.config({ misc = { disable_hyprland_logo = true } })\n"
        real = home / "dotfiles.lua"
        real.write_text(original)
        config.symlink_to(real)
        r = run("install.sh")
        check("installs the module and the app", r.returncode == 0 and len(installed()) == 4, (r.stderr, installed()))
        check("adds one line", config.read_text().startswith(original) and config.read_text().count("\n") == 2)
        check("keeps a symlinked config", config.is_symlink())
        check("saves the previous config", any(b.read_text() == original for b in hypr.glob("*.bak-*")))
        entry = next(home.rglob("*.desktop"))
        r = subprocess.run(["desktop-file-validate", entry], capture_output=True, text=True)
        check("the launcher entry is valid and points at the app",
              r.returncode == 0 and f'Exec="{home}/.local/bin/hypr-cursor-release-settings"' in entry.read_text(), r.stdout)

        settings = hypr / "hypr-cursor-release.conf"
        settings.write_text("key = F8\nmode = hold\n")
        before = config.read_text()
        r = run("install.sh")
        check("updating keeps the config and the chosen key",
              r.returncode == 0 and config.read_text() == before and "F8" in settings.read_text(), r.stderr)

        r = run("uninstall.sh")
        check("uninstall restores the config", r.returncode == 0 and config.read_text() == original, r.stderr)
        check("uninstall removes every file", not installed(), installed())

        broken = original + "hl.get_windows = nil\nhl.on = nil\n"
        real.write_text(broken)
        r = run("install.sh")
        check("undoes the change if Hyprland can't load it",
              r.returncode == 1 and config.read_text() == broken and not installed(), r.stderr)

        plugin = original + 'hl.window_rule({ match = { class = "x" }, ["someplugin:option"] = true })\n'
        real.write_text(plugin)
        r = run("install.sh")
        check("installs next to options the offline check doesn't know",
              r.returncode == 0 and len(installed()) == 4, r.stderr)
        run("uninstall.sh")
        check("and uninstalls", config.read_text() == plugin and not installed(), installed())

        real.write_text(original + 'require("hypr-cursor-release").setup()\n')
        module.write_text(MODULE.read_text())
        r = run("uninstall.sh")
        check("uninstall won't break a line added by hand", r.returncode == 1 and module.exists(), r.stderr)
    finally:
        s.close()


if __name__ == "__main__":
    if not (BUILD / "standin").exists():
        sys.exit("Run tests/build.sh first.")
    for test in (test_hold, test_hold_keys, test_hold_combination, test_main, test_empty_monitors, test_second_game, test_settings_app, test_install):
        test()
    print(f"{failures} failed" if failures else "All passed")
    sys.exit(bool(failures))
