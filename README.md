# hypr-cursor-release

Hold Alt to free your mouse from a game, without leaving the game's monitor. For Hyprland.

![Holding Alt frees the mouse in the middle of the game. It moves to another monitor, stays there when Alt is let go, and returns to the game when it moves back.](assets/demo.gif)

*Recorded in a test session with a stand-in game window. The pointer is enlarged.*

Many games lock the mouse, so reaching another monitor means Alt-Tab or a jump to a fixed screen.
This works at desktop level instead, so there is nothing to set up per game:

- **Hold the left Alt key** in a game. The pointer appears in the middle of it, free to go anywhere.
- **Let go on another monitor** and you stay there, to click and type as usual. Move back onto the game to return.
- **Let go over the game** and you are back in it.

Quick Alt shortcuts still work in games, because the mouse is only freed once Alt has been held for a
moment. Outside games, Alt does what it always did.

## Requirements

- Hyprland with a **Lua config** (`~/.config/hypr/hyprland.lua`). The older `hyprland.conf` is not supported.
- Two or more monitors.
- For the settings app: GTK 4, libadwaita and PyGObject. On Arch: `python-gobject gtk4 libadwaita`.

Tested on Hyprland 0.57.2 with Omarchy 4.6. Other setups should work but haven't been tested.

## Install

```bash
git clone https://github.com/SyedShad/hypr-cursor-release.git
cd hypr-cursor-release
./install.sh
```

The installer adds one line to `hyprland.lua`, saves a backup next to it, and undoes the change if
Hyprland rejects the config. It installs for your user only and doesn't need root.

**Update:** run `git pull`, then `./install.sh`. Your key is kept.

**Uninstall:** run `./uninstall.sh`.

## Change the key

Open **Game Cursor Release** from your app launcher, click the key and press the one you want. It
applies straight away.

<img src="assets/settings.png" width="440" alt="The settings app, showing Super + R, a switch to press once instead of holding, and a button to go back to the Alt key">

You can use one key or a combination, such as Alt + R or Super + R. The app warns you if another
shortcut already uses it. Combinations and function keys can also work as a switch: press once to free
the mouse, and again to return.

## Manual install

1. Copy `hypr-cursor-release.lua` to `~/.config/hypr/`.
2. Add this line to the end of `~/.config/hypr/hyprland.lua`:

   ```lua
   require("hypr-cursor-release").setup()
   ```

To remove it, delete the line first, then the file.

`setup()` takes these options, for example `setup({ key = "SUPER + R", mode = "toggle" })`:

| Option | Default | What it does |
|---|---|---|
| `key` | `"Alt_L"` | The key or combination, in Hyprland's notation. `false` binds nothing, so you can bind `toggle` yourself. |
| `mode` | `"hold"` | `"toggle"` to press once instead. Modifiers and typing keys on their own always hold. |
| `games` | `{}` | Extra window classes to treat as games, as lowercase [Lua patterns](https://www.lua.org/manual/5.4/manual.html#6.4.1). |

A modifier on its own (`Alt_L`, `Super_R`, `Control_L`) means the key with that label, even if your
keyboard is set up to swap Alt and Super. The settings app saves to
`~/.config/hypr/hypr-cursor-release.conf`, which wins over `key` and `mode`.

## Good to know

- **The game keeps running** while the mouse is free. Pause first if that matters.
- **Typing goes to another window** while the mouse is free, not to the game.
- **Games that use Alt** still receive it, but holding it also frees the mouse. Pick another key if that gets in the way.
- **Holding works in games only.** Gamescope, Steam and `.exe` windows count, and so does anything
  fullscreen, including video. Add windowed native games with `games`.
- **Keep a window open on another monitor.** Hyprland needs somewhere to put keyboard focus. If the
  other monitors are empty, the pointer moves to one of them instead of staying on the game.
- The hold time is your keyboard's repeat delay, `input:repeat_delay` in Hyprland.

## Troubleshooting

| Problem | Try this |
|---|---|
| Nothing happens | Run `hyprctl configerrors`, then check that `hyprctl binds` lists "Free game cursor". |
| Nothing happens in one game | Its window may not count as a game. Add its class to `games`. `hyprctl clients` shows it. |
| It takes too long, or triggers too easily | Lower or raise `input:repeat_delay`. |
| The pointer stops at a side edge | The next monitor doesn't reach that height. Move up or down a little, or line the monitors up in your Hyprland config. |
| The pointer jumps to another monitor | No ordinary window was visible on the other monitors. Open one. |
| Moving back doesn't return to the game | Click it. That happens if `input:follow_mouse` is off. |

If that doesn't help, open an issue with your Hyprland version (`hyprctl version`), the game, how you
launch it, and your monitor layout (`hyprctl monitors`).

## How it works

Hyprland only honours a pointer lock while the locking window has keyboard focus. This gives focus to
the last window you used on another monitor, which releases the lock, then puts the pointer in the
middle of the game. It sets `no_follow_mouse` on the game while the mouse is free, so that passing over
it doesn't lock the mouse again.

## Tests

The tests run a private, invisible Hyprland session with four virtual monitors and simulated input, so
they don't touch your desktop. They need Python, a C compiler, `sway`, `wayland-protocols`, `cairo`,
`libxkbcommon`, `desktop-file-utils` and the settings app's requirements.

```bash
tests/build.sh && tests/run.py
```

## License

[MIT](LICENSE). The protocol files in `tests/protocols` carry their own notices.
