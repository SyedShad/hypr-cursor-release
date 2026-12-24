#!/usr/bin/env bash
# Install or update hypr-cursor-release for the current user.
set -euo pipefail

name=hypr-cursor-release
app=io.github.syedshad.HyprCursorRelease
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dir=${XDG_CONFIG_HOME:-$HOME/.config}/hypr
data=${XDG_DATA_HOME:-$HOME/.local/share}
bin=$HOME/.local/bin
config=$dir/hyprland.lua
marker="-- added by $name"

fail() { echo "Error: $*" >&2; exit 1; }

(($# == 0)) || fail "install.sh takes no options. Choose your key in the settings app afterwards."
[[ -f $config ]] || fail "$config not found. This needs Hyprland's Lua config; hyprland.conf is not supported."

install -m 644 "$here/$name.lua" "$dir/$name.lua"

if ! grep -qF -- "$marker" "$config"; then
  backup=$config.bak-$name-$(date +%Y%m%d-%H%M%S)
  cp -L "$config" "$backup"
  # Append in place rather than replacing the file, so symlinked dotfiles survive.
  [[ -z $(tail -c1 "$config") ]] || echo >>"$config"
  echo "require(\"$name\").setup() $marker" >>"$config"

  # Only errors about this module count. The offline check knows nothing about
  # plugins, so it also rejects working configs that set plugin options.
  check=$(Hyprland --verify-config -c "$config" 2>&1 | sed -n '/Config parsing result/,$p' || true)
  if [[ $check == *"$name"* ]]; then
    cat "$backup" >"$config"
    rm -f "$dir/$name.lua"
    echo "$check" >&2
    fail "Hyprland couldn't load $name, so the change was undone."
  fi
  echo "Added one line to $config (previous version: $backup)"
fi

# The settings app.
install -Dm 755 "$here/$name-settings" "$bin/$name-settings"
install -Dm 644 "$here/share/$app.svg" "$data/icons/hicolor/scalable/apps/$app.svg"
install -Dm 644 "$here/share/$app.desktop" "$data/applications/$app.desktop"
# The full path, because launchers don't always search ~/.local/bin.
sed -i "s|^Exec=.*|Exec=\"$bin/$name-settings\"|" "$data/applications/$app.desktop"

hyprctl reload >/dev/null 2>&1 || true
echo "Installed. Hold the left Alt key in a game to free the mouse."
echo "To change the key, open Game Cursor Release from your app launcher."
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' 2>/dev/null ||
  echo "The settings app also needs GTK 4, libadwaita and PyGObject. On Arch: python-gobject gtk4 libadwaita"
