-- hypr-cursor-release: free the mouse from a game without leaving its monitor.
-- https://github.com/SyedShad/hypr-cursor-release
-- SPDX-License-Identifier: MIT
--
--   require("hypr-cursor-release").setup()
--
-- Hyprland only honours a pointer lock while the locking window has keyboard
-- focus. So this gives focus to something on another monitor, then puts the
-- pointer in the middle of the game.

local M = {}

local SETTINGS_APP = "io.github.syedshad.HyprCursorRelease"
local RECORDING_TITLE = "Press a key"
local DESCRIPTION = "Free game cursor"

-- Lua patterns, matched against the lowercase window class.
local game_patterns = { "^gamescope$", "^steam_app_", "%.exe$" }

local game            -- address of the game the pointer was last freed from
local free = false    -- the pointer is free and the game hasn't got it back
local roaming = false -- the hold key is down

-- While this is on, hovering over the game doesn't focus (and re-lock) it.
local function ignore_hover(address, on)
  if hl.get_window("address:" .. address) then
    hl.dispatch(hl.dsp.window.set_prop({
      prop = "no_follow_mouse", value = on and "1" or "unset", window = "address:" .. address,
    }))
  end
end

local function focus(address)
  hl.dispatch(hl.dsp.focus({ window = "address:" .. address }))
end

local function is_game(window)
  if window.fullscreen == 2 or window.content_type == "game" then return true end
  local class = (window.class or ""):lower()
  for _, pattern in ipairs(game_patterns) do
    if class:find(pattern) then return true end
  end
  return false
end

-- The most recently used ordinary window visible on another monitor, and
-- another monitor that shows no windows at all.
local function find_targets(from)
  local window
  local occupied = {}
  for _, w in ipairs(hl.get_windows()) do
    if w.monitor and w.monitor.name ~= from.monitor.name
      and w.visible and w.workspace and w.workspace.visible then
      occupied[w.monitor.name] = true
      if not is_game(w) and (not window or w.focus_history_id < window.focus_history_id) then
        window = w
      end
    end
  end

  for _, m in ipairs(hl.get_monitors()) do
    if m.name ~= from.monitor.name and not occupied[m.name] then
      return window, m
    end
  end
  return window
end

-- Free the pointer from the active window. Returns whether it could.
local function release(active)
  if not active.monitor then return false end
  local window, empty_monitor = find_targets(active)

  if not window then
    -- With no window to focus, Hyprland gives the game focus back as soon as
    -- the pointer is over it. All we can do is move to the empty monitor.
    if not empty_monitor then return false end
    game, free = active.address, true
    hl.dispatch(hl.dsp.focus({ monitor = empty_monitor.name }))
    return true
  end

  -- Start from the middle rather than where the pointer was captured. That is
  -- often the edge it entered by, and a monitor of a different height may not
  -- be reachable from there.
  local x = active.at.x + active.size.x // 2
  local y = active.at.y + active.size.y // 2

  game, free = active.address, true
  ignore_hover(game, true)
  focus(window.address)
  hl.dispatch(hl.dsp.cursor.move({ x = x, y = y }))
  return true
end

-- Free the pointer, or return to the game if it is already free.
function M.toggle()
  local active = hl.get_active_window()
  -- Let the settings app see this shortcut while it records a new one.
  if active and active.class == SETTINGS_APP and active.title == RECORDING_TITLE then
    return { pass_event = true }
  end

  if free and hl.get_window("address:" .. game) and (not active or active.address ~= game) then
    focus(game)
  elseif active then
    release(active)
  end
end

-- Go back to the game if the pointer is over it, and otherwise stay put.
-- Moving onto the game later returns to it.
local function let_go()
  if not roaming then return end
  roaming = false
  ignore_hover(game, false)

  local window, pos = hl.get_window("address:" .. game), hl.get_cursor_pos()
  if window and window.visible and pos
    and pos.x >= window.at.x and pos.x < window.at.x + window.size.x
    and pos.y >= window.at.y and pos.y < window.at.y + window.size.y then
    focus(game)
  end
end

-- Check for the key coming up only while it is held. A release bind would be
-- simpler, but Hyprland drops it if another shortcut runs in between.
local function watch(key)
  hl.timer(function()
    if not roaming then return end
    if hl.is_key_down(key) then watch(key) else let_go() end
  end, { timeout = 30, type = "oneshot" })
end

-- The hold key went down. Only games are affected, so that holding Alt on the
-- desktop doesn't move focus.
local function hold(key)
  local active = hl.get_active_window()
  if active and is_game(active) then
    roaming = release(active)
  elseif game then
    -- Already away from the game: let the pointer cross it to get elsewhere.
    ignore_hover(game, true)
    roaming = true
  end
  if roaming then watch(key) end
end

-- What the settings app saved, if anything: "key = SUPER + R", "mode = toggle".
local function saved_settings()
  local home = os.getenv("XDG_CONFIG_HOME") or ((os.getenv("HOME") or "") .. "/.config")
  local file = io.open(home .. "/hypr/hypr-cursor-release.conf", "r")
  local saved = {}
  if file then
    for line in file:lines() do
      local name, value = line:match("^%s*(%a+)%s*=%s*(.-)%s*$")
      if name then saved[name] = value end
    end
    file:close()
  end
  return saved
end

-- Modifiers on their own are matched by position, so these names mean the key
-- with that label even if the keyboard is set up to swap Alt and Super. It also
-- lets them work while another key, such as W, is already down.
local MODIFIER_CODES = {
  control_l = 37, shift_l = 50, shift_r = 62, alt_l = 64,
  control_r = 105, alt_r = 108, super_l = 133, super_r = 134,
}

-- What to bind, what to check for being held, and whether the key types or is
-- held in normal use: a modifier or a character on its own. Taking its press
-- away would break it everywhere else, so it can't be a toggle.
local function parse(key)
  local last = key:match("([^%s+]+)%s*$") or ""
  local code = MODIFIER_CODES[last:lower()] or tonumber(last:match("^code:(%d+)$"))
  if last == key and code then
    return "code:" .. code, code, true
  end
  local mods = key:sub(1, #key - #last):upper()
  local chord = mods:find("SUPER") or mods:find("CTRL") or mods:find("CONTROL") or mods:find("ALT")
  local types = not chord and not last:upper():match("^F%d+$") and not last:match("^XF86")
  return key, code or (#last == 1 and last:lower() or last), types
end

-- opts.key    the shortcut (default: "Alt_L", the left Alt key), or false to
--             bind M.toggle yourself
-- opts.mode   "hold" (default) or "toggle"
-- opts.games  extra window class patterns to treat as games
-- Settings saved by the settings app win over key and mode.
function M.setup(opts)
  opts = opts or {}
  for _, pattern in ipairs(opts.games or {}) do
    table.insert(game_patterns, pattern)
  end

  -- The game has focus again, so put its normal hover behaviour back.
  hl.on("window.active", function(window)
    if free and window and window.address == game then
      free, roaming = false, false
      ignore_hover(game, false)
    end
  end)

  -- A reload forgets which game was freed, so don't leave a window marked.
  hl.on("config.reloaded", function()
    for _, window in ipairs(hl.get_windows()) do
      ignore_hover(window.address, false)
    end
  end)

  if opts.key == false then return M end
  local saved = saved_settings()
  local bind, held, plain = parse(saved.key or opts.key or "Alt_L")

  -- dont_inhibit keeps these working when a game grabs the keyboard.
  if (saved.mode or opts.mode) == "toggle" and not plain then
    hl.bind(bind, M.toggle, { description = DESCRIPTION, dont_inhibit = true })
  else
    -- A long press is cancelled by any other key, so quick shortcuts that use
    -- the same modifier still work in the game.
    hl.bind(bind, function() hold(held) end, {
      description = DESCRIPTION, long_press = true, dont_inhibit = true,
      non_consuming = plain, ignore_mods = plain,
    })
  end
  return M
end

return M
