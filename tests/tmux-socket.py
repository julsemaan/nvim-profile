#!/usr/bin/env python3
"""Run with NVIM_TEST_BIN=/path/to/nvim python3 tests/tmux-socket.py."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
NVIM = os.environ.get("NVIM_TEST_BIN", "nvim")
OPTION = "@letee_nvim_socket"
EXECUTABLE_OPTION = "@letee_nvim_executable"


def wait_for(check):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("timed out waiting for Neovim/tmux")


with tempfile.TemporaryDirectory(prefix="nvim-tmux-") as directory:
    scratch = Path(directory)
    # A comma and space exercise right-to-left parsing and argv handling.
    socket = str(scratch / "private, socket")
    env = os.environ.copy()
    for name in ("TMUX", "TMUX_PANE", "NVIM", "NVIM_LISTEN_ADDRESS"):
        env.pop(name, None)
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        env[name] = str(scratch / name)

    def tmux(*args):
        return subprocess.run(
            ["tmux", "-S", socket, *args], env=env,
            text=True, capture_output=True, check=True,
        ).stdout.strip()

    processes = []
    try:
        pane = tmux("-f", "/dev/null", "new-session", "-d", "-P", "-F", "#{pane_id}", "/bin/sh")
        tmux_env = tmux("display-message", "-p", "-t", pane, "#{socket_path},#{pid},0")

        def option(name=OPTION):
            return tmux("show-options", "-p", "-v", "-q", "-t", pane, name)

        def launch(late=False, overrides=None):
            ready = scratch / f"ready-{len(processes)}"
            child_env = dict(env, TMUX=tmux_env, TMUX_PANE=pane)
            child_env.update(overrides or {})
            load = "require('julien.core.tmux')"
            if late:
                load = "vim.schedule(function() assert(vim.v.vim_did_enter == 1); " + load + " end)"
            command = [
                NVIM, "--headless", "-u", "NONE", "-i", "NONE",
                "--cmd", f"lua vim.opt.runtimepath:prepend({str(ROOT)!r})",
                "--cmd", "lua " + load,
                "-c", f"lua vim.schedule(function() vim.fn.writefile({{vim.v.servername}}, {str(ready)!r}) end)",
            ]
            process = subprocess.Popen(command, env=child_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            processes.append(process)

            def started():
                if process.poll() is not None:
                    raise AssertionError(process.communicate()[1].decode())
                return ready.read_text().strip() if ready.exists() else None

            return process, wait_for(started)

        def quit_nvim(process, address):
            subprocess.run(
                [NVIM, "--server", address, "--remote-send", "<Esc>:qa!<CR>"],
                env=env, check=True, capture_output=True,
            )
            _, stderr = process.communicate(timeout=5)
            assert process.returncode == 0, stderr.decode()

        for late in (False, True):
            process, address = launch(late)
            assert wait_for(option) == address
            executable = option(EXECUTABLE_OPTION)
            assert Path(executable).is_absolute(), "executable is not an absolute path"
            assert os.access(executable, os.X_OK), "registered path is not executable"
            assert Path(executable).resolve() == Path(shutil.which(NVIM)).resolve()
            quit_nvim(process, address)
            assert option() == "", "owned socket was not cleared"
            assert option(EXECUTABLE_OPTION) == "", "owned executable was not cleared"

        process, address = launch()
        assert wait_for(option) == address
        tmux("set-option", "-p", "-t", pane, OPTION, "/another/server")
        tmux("set-option", "-p", "-t", pane, EXECUTABLE_OPTION, "/another/nvim")
        quit_nvim(process, address)
        assert option() == "/another/server", "cleared another instance's socket"
        assert option(EXECUTABLE_OPTION) == "/another/nvim", "cleared another instance's executable"

        for overrides in ({"TMUX": ""}, {"TMUX_PANE": "%0; display-message bad"}):
            process, address = launch(overrides=overrides)
            quit_nvim(process, address)
            assert option() == "/another/server", "invalid tmux environment changed the option"
            assert option(EXECUTABLE_OPTION) == "/another/nvim", "invalid tmux environment changed executable"
        print("PASS: startup, late load, cleanup, replacement ownership, outside tmux, invalid pane")
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.communicate()
        tmux("kill-server")
