#!/usr/bin/env bash
# Install hypr-cursor-release into your Hyprland config.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: ./install.sh [--key "SUPER + R"] [--force]

  --key KEYS   shortcut to use (default: SUPER + R)
  --force      install even if another shortcut already uses those keys

Run it again to update, or to change the key.
EOF
}

name=hypr-cursor-release
key=
force=false
while (($#)); do
  case $1 in
    --key) key=${2:?--key needs a value}; shift 2 ;;
    --force) force=true; shift ;;
    -h | --help) usage; exit ;;
    *) usage >&2; exit 2 ;;
  esac
done

fail() { echo "Error: $*" >&2; exit 1; }

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dir=${XDG_CONFIG_HOME:-$HOME/.config}/hypr
config=$dir/hyprland.lua
marker="-- added by $name"

[[ -f $config ]] || fail "$config not found. This needs Hyprland's Lua config; hyprland.conf is not supported."

# Keep the current key when updating.
current=$(sed -n "s/.*key = \"\([^\"]*\)\".*$marker\$/\1/p" "$config")
key=${key:-${current:-SUPER + R}}
[[ $key =~ ^[A-Za-z0-9_:+\ ]+$ ]] || fail "invalid key: $key"

# Print the description of any other shortcut on the same keys.
conflict() {
  hyprctl binds 2>/dev/null | awk -v want="$1" '
    BEGIN {
      bit["SHIFT"] = 1; bit["CTRL"] = bit["CONTROL"] = 4; bit["ALT"] = 8
      bit["SUPER"] = bit["WIN"] = bit["LOGO"] = 64
      n = split(toupper(want), part, /[ +]+/)
      for (i = 1; i <= n; i++)
        if (part[i] in bit) mask += bit[part[i]]
        else if (part[i] != "") wanted = part[i]
    }
    function flush() {
      if (seen && mod == mask && toupper(k) == wanted && map == "" \
          && about != "Free game cursor / return to game") {
        print (about == "" ? "an unnamed shortcut" : about)
        done = 1
        exit
      }
    }
    /^bind/ { flush(); seen = 1; mod = k = map = about = "" }
    { line = $0; sub(/^[ \t]*[a-z_ ]+: */, "", line) }
    /^[ \t]*modmask:/ { mod = line }
    /^[ \t]*submap:/ { map = line }
    /^[ \t]*key:/ { k = line }
    /^[ \t]*description:/ { about = line }
    END { if (!done) flush() }
  ' || true
}
if ! $force; then
  other=$(conflict "$key")
  [[ -z $other ]] || fail "$key is already used by: $other
Pick another with --key, or use --force to bind it as well."
fi

backup=$config.bak-$name-$(date +%Y%m%d-%H%M%S)
cp -L "$config" "$backup"
install -m 644 "$here/$name.lua" "$dir/$name.lua"

# Write through the file rather than replacing it, so symlinked dotfiles survive.
text=$(grep -vF -- "$marker" "$backup" || true)
printf '%s\n%s\n' "$text" "require(\"$name\").setup({ key = \"$key\" }) $marker" >"$config"

if command -v Hyprland >/dev/null && ! check=$(Hyprland --verify-config -c "$config" 2>&1); then
  cat "$backup" >"$config"
  echo "$check" | sed -n '/Config parsing result/,$p' >&2
  fail "Hyprland rejected the config, so the change was undone. If the errors above are not about $name, fix them first."
fi

hyprctl reload >/dev/null 2>&1 || true
echo "Installed. Press $key in a game to free the mouse, and again to return."
echo "Your previous config is saved as $backup"
