local socket = (vim.env.TMUX or ""):match("^(.+),%d+,%d+$")
local pane = vim.env.TMUX_PANE or ""
if not socket or not pane:match("^%%%d+$") or vim.fn.executable("tmux") ~= 1 then
  return
end

local option = "@letee_nvim_socket"
local executable_option = "@letee_nvim_executable"
local group = vim.api.nvim_create_augroup("julien_tmux_socket", { clear = true })
local address

local function tmux(args)
  return vim.fn.system(vim.list_extend({ "tmux", "-S", socket }, args))
end

local function register()
  if vim.v.servername == "" or vim.v.progpath == "" then
    return
  end
  local executable = vim.fn.fnamemodify(vim.v.progpath, ":p")
  if vim.fn.executable(executable) ~= 1 then
    return
  end
  tmux({
    "set-option", "-p", "-t", pane, option, vim.v.servername,
    ";", "set-option", "-p", "-t", pane, executable_option, executable,
  })
  if vim.v.shell_error == 0 then
    address = vim.v.servername
  end
end

if vim.v.vim_did_enter == 1 then
  vim.schedule(register)
else
  vim.api.nvim_create_autocmd("VimEnter", {
    group = group,
    once = true,
    callback = function()
      vim.schedule(register)
    end,
  })
end

vim.api.nvim_create_autocmd("VimLeavePre", {
  group = group,
  callback = function()
    if not address then
      return
    end
    local current = tmux({ "show-options", "-p", "-v", "-q", "-t", pane, option })
    if vim.v.shell_error == 0 and current == address .. "\n" then
      tmux({
        "set-option", "-p", "-u", "-t", pane, option,
        ";", "set-option", "-p", "-u", "-t", pane, executable_option,
      })
    end
  end,
})
