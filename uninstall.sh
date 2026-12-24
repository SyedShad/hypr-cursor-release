#!/usr/bin/env bash
# Remove hypr-cursor-release from your Hyprland config.
set -euo pipefail

name=hypr-cursor-release
dir=${XDG_CONFIG_HOME:-$HOME/.config}/hypr
config=$dir/hyprland.lua
marker="-- added by $name"

if [[ -f $config ]] && grep -qF -- "$marker" "$config"; then
  backup=$config.bak-$name-$(date +%Y%m%d-%H%M%S)
  cp -L "$config" "$backup"
  { grep -vF -- "$marker" "$backup" || true; } >"$config"
  echo "Removed it from $config (previous version: $backup)"
fi

# A line added by hand would break the config once the module is gone.
if [[ -d $dir ]] && grep -RqF --include='*.lua' --exclude="$name.lua" "require(\"$name\")" "$dir"; then
  echo "Your config still loads $name. Remove this line, then run this again:" >&2
  grep -RnF --include='*.lua' --exclude="$name.lua" "require(\"$name\")" "$dir" >&2
  exit 1
fi

rm -f "$dir/$name.lua"
hyprctl reload >/dev/null 2>&1 || true
echo "Uninstalled."
