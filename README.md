# hypr-cursor-release

Free your mouse from a game with one key, without leaving the game's monitor.

![Super + R frees the mouse in the middle of the game, it moves to the other monitors, and Super + R returns to the game](assets/demo.gif)

*Recorded in a test session with a stand-in game window. The pointer is enlarged.*

Many games lock the mouse, so reaching another monitor means Alt-Tab or a jump to a fixed screen.
With this, press **Super + R** and the pointer appears in the middle of the game, free to move to any
monitor. Click the game or press **Super + R** again to go back. It works at desktop level, so there is
nothing to set up per game.

## Requirements

- Hyprland with a **Lua config** (`~/.config/hypr/hyprland.lua`). The older `hyprland.conf` is not supported.
- Two or more monitors.

Tested on Hyprland 0.57.2 with Omarchy 4.6. Other setups should work but haven't been tested.

## Install

```bash
git clone https://github.com/SyedShad/hypr-cursor-release.git
cd hypr-cursor-release
./install.sh
```

To use a different key:

```bash
./install.sh --key "SUPER + SHIFT + G"
```

The installer copies one file into `~/.config/hypr/`, adds one line to `hyprland.lua` and saves a backup
next to it. It stops if the key is already taken, and undoes the change if Hyprland rejects the config.

**Update:** run `git pull`, then `./install.sh`. Your key is kept.

**Uninstall:** run `./uninstall.sh`.

### Manual install

1. Copy `hypr-cursor-release.lua` to `~/.config/hypr/`.
2. Add this line to the end of `~/.config/hypr/hyprland.lua`:

   ```lua
   require("hypr-cursor-release").setup({ key = "SUPER + R" })
   ```

To remove it, delete the line first, then the file.

## Settings

| Option | Default | What it does |
|---|---|---|
| `key` | `"SUPER + R"` | The shortcut. Set it to `false` to bind it yourself. |
| `games` | `{}` | Extra window classes to treat as games, as lowercase [Lua patterns](https://www.lua.org/manual/5.4/manual.html#6.4.1). |

`games` only matters if you run two games at once. It stops the shortcut from handing focus to the
second one. Gamescope, Steam and `.exe` windows, and anything fullscreen, are already covered.

The installer rewrites its own line when you run it again, so if you set `games`, use the manual
install. To bind it yourself:

```lua
local cursor_release = require("hypr-cursor-release").setup({ key = false })
hl.bind("SUPER + G", cursor_release.toggle)
```

## Good to know

- **The game keeps running** while the mouse is free. Pause first if that matters.
- **Typing goes to another window** while the mouse is free, not to the game.
- **Keep a window open on another monitor.** Hyprland needs somewhere to put keyboard focus. If the
  other monitors are empty, the pointer moves to one of them instead of staying on the game.
- It acts on whichever window is active, whether or not it is a game.

## Troubleshooting

| Problem | Try this |
|---|---|
| Nothing happens | Run `hyprctl configerrors`, then check that `hyprctl binds` lists "Free game cursor". |
| Nothing happens, but it is listed | Something else may use the key. Reinstall with a different `--key`. |
| The pointer stops at a side edge | The next monitor doesn't reach that height. Move up or down a little, or line the monitors up in your Hyprland config. |
| The pointer jumps to another monitor | No ordinary window was visible on the other monitors. Open one. |
| Nothing happens with two games open | The other monitors show only games. Open an ordinary window on one of them. |
| A second game grabs the mouse | Add its class to `games`. `hyprctl clients` shows it. |

If that doesn't help, open an issue with your Hyprland version (`hyprctl version`), the game, how you
launch it, and your monitor layout (`hyprctl monitors`).

## How it works

Hyprland only honours a pointer lock while the locking window has keyboard focus. The shortcut gives
focus to the last window you used on another monitor, which releases the lock, then puts the pointer in
the middle of the game. It also sets `no_follow_mouse` on the game so that passing over it doesn't lock
the mouse again, and removes that when you return.

## Tests

The tests run a private, invisible Hyprland session with four virtual monitors and simulated input, so
they don't touch your desktop. They need Python, a C compiler, `sway`, `wayland-protocols`, `cairo` and
`libxkbcommon`.

```bash
tests/build.sh && tests/run.py
```

## License

[MIT](LICENSE). The protocol files in `tests/protocols` carry their own notices.
