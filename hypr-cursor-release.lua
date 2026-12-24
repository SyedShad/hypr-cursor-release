-- hypr-cursor-release: free the mouse from a game without leaving its monitor.
-- https://github.com/SyedShad/hypr-cursor-release
-- SPDX-License-Identifier: MIT
--
--   require("hypr-cursor-release").setup({ key = "SUPER + R" })
--
-- Hyprland only honours a pointer lock while the locking window has keyboard
-- focus. So this gives focus to something on another monitor, then puts the
-- pointer in the middle of the game. Clicking the game, or pressing the key
-- again, returns to it.

local M = {}

-- Lua patterns, matched against the lowercase window class. Only used to avoid
-- handing focus to a second game, which would capture the pointer itself.
local game_patterns = { "^gamescope$", "^steam_app_", "%.exe$" }

local freed_game -- address of the game the pointer was freed from

-- While freed, hovering over the game must not focus (and re-lock) it.
local function ignore_hover(address, value)
  hl.dispatch(hl.dsp.window.set_prop({
    prop = "no_follow_mouse", value = value, window = "address:" .. address,
  }))
end

local function is_game(window)
  if window.fullscreen == 2 then return true end
  local class = (window.class or ""):lower()
  for _, pattern in ipairs(game_patterns) do
    if class:find(pattern) then return true end
  end
  return false
end

-- The most recently used ordinary window visible on another monitor, and
-- another monitor that shows no windows at all.
local function find_targets(game)
  local window
  local occupied = {}
  for _, w in ipairs(hl.get_windows()) do
    if w.monitor and w.monitor.name ~= game.monitor.name
      and w.visible and w.workspace and w.workspace.visible then
      occupied[w.monitor.name] = true
      if not is_game(w) and (not window or w.focus_history_id < window.focus_history_id) then
        window = w
      end
    end
  end

  for _, m in ipairs(hl.get_monitors()) do
    if m.name ~= game.monitor.name and not occupied[m.name] then
      return window, m
    end
  end
  return window
end

function M.toggle()
  local active = hl.get_active_window()

  if freed_game then
    local game = hl.get_window("address:" .. freed_game)
    if game and (not active or active.address ~= freed_game) then
      hl.dispatch(hl.dsp.focus({ window = "address:" .. freed_game }))
      return
    end
    freed_game = nil
  end

  if not active or not active.monitor then return end
  local window, empty_monitor = find_targets(active)

  if not window then
    -- With no window to focus, Hyprland gives the game focus back as soon as
    -- the pointer is over it. All we can do is move to the empty monitor.
    if empty_monitor then
      freed_game = active.address
      hl.dispatch(hl.dsp.focus({ monitor = empty_monitor.name }))
    end
    return
  end

  -- Start from the middle rather than where the pointer was captured. That is
  -- often the edge it entered by, and a monitor of a different height may not
  -- be reachable from there.
  local x = active.at.x + active.size.x // 2
  local y = active.at.y + active.size.y // 2

  freed_game = active.address
  ignore_hover(freed_game, "1")
  hl.dispatch(hl.dsp.focus({ window = "address:" .. window.address }))
  hl.dispatch(hl.dsp.cursor.move({ x = x, y = y }))
end

-- opts.key    the shortcut (default "SUPER + R"), or false to bind it yourself
-- opts.games  extra window class patterns to treat as games
function M.setup(opts)
  opts = opts or {}

  for _, pattern in ipairs(opts.games or {}) do
    table.insert(game_patterns, pattern)
  end

  -- Focus is back on the game: restore its normal hover behaviour.
  hl.on("window.active", function(window)
    if freed_game and window and window.address == freed_game then
      local address = freed_game
      freed_game = nil
      ignore_hover(address, "unset")
    end
  end)

  -- A reload forgets freed_game, so don't leave a window marked.
  hl.on("config.reloaded", function()
    for _, window in ipairs(hl.get_windows()) do
      ignore_hover(window.address, "unset")
    end
  end)

  if opts.key ~= false then
    hl.bind(opts.key or "SUPER + R", M.toggle, {
      description = "Free game cursor / return to game",
      dont_inhibit = true, -- keep working when a game grabs the keyboard
    })
  end

  return M
end

return M
