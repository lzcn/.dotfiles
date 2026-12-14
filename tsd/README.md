# tsd

在终端输入 `tsd` 选择节点，或用 `tsd laptop` 主动尝试直连。
横向光点表示正在等待探测结果。直连取决于两端网络条件，中继仍可通信。
默认不使用 SSH，不断开网络。使用 `TSD_LANG=en tsd --help` 查看英文帮助。

## Install independently

Use Python 3.9+ on macOS or Linux with a running, signed-in Tailscale client.
No Python runtime dependencies or dotfiles setup are needed. From this directory
choose one installation method.

- Copy the executable with `install -Dm755 tsd.py ~/.local/bin/tsd` on Linux,
  or run `mkdir -p ~/.local/bin && install -m 755 tsd.py ~/.local/bin/tsd` on macOS.
  Ensure that directory is on PATH. Remove the copied file to uninstall.
- Run `pipx install .` or `uv tool install .`. To install a built wheel,
  replace the dot with its path. Uninstall with `pipx uninstall tsd-direct`
  or `uv tool uninstall tsd-direct`.
- For a one-off run use `python3 tsd.py --help`.

Set `TSD_LANG=en` for English (default Chinese). Set `TSD_CLI` to a Tailscale
executable to override discovery. The macOS application takes precedence over
the executable on PATH. Set `NO_COLOR=1` to disable color.

## Full-screen mode

在交互终端直接运行 `tsd`。用 ↑ ↓ 或编号选择节点，回车探测，按 w 开关持续监测，
r 刷新节点，q 退出并恢复原来的终端。全屏列表显示已有直连和最近探测结果，刷新时重新读取状态。
运行 `tsd laptop` 快速探测并自动退出，`--watch` 才持续监测。

Run `tsd` in a terminal to open the full-screen picker. Select with arrows
or a number, press Enter to probe, w to toggle monitoring, r to refresh
the list, or q to return to your shell. Use `tsd --inline` for the line picker.
With a peer, `tsd laptop` prints one result and exits. Add `--watch` to repeat.
The dashboard shows existing direct paths and per-peer results until refresh. Pipes, JSON, diagnostics
and repair commands keep their line-oriented output.

## Use

```sh
tsd                       # interactive picker, or list when piped
tsd --list --json         # peers with names, online state and addresses
tsd laptop                # name, full MagicDNS name, IPv4 or IPv6
tsd laptop --map          # cached status only, no active probe
tsd laptop --watch        # repeat until q or Ctrl-C
tsd laptop --check -v     # local netcheck and peer path
tsd laptop -c 8 --json    # machine-readable diagnostics
tsd laptop --fix          # local restun and rebind if necessary
```

An initial ping sequence (default limit 5, range 1–30) gives Tailscale time
to negotiate a direct path. Quick mode exits on the first direct reply.
In the dashboard and diagnostics, at least two of
three follow-up probes must be direct. Latency is the mean of matching replies
in the final sample. A successful ping does not verify SSH or application access.
The interactive list shows device icons and online counts. Use `tsd --list -v`
to include all IPs on narrow screens. Path badges show ✓ direct, ⇄ relay,
≈ unstable and ✕ unreachable. The moving dot indicates probing activity.
Watch waits two seconds between rounds. Use `--no-animation` for plain output.
Output redirected to a file or pipe never includes animation.

Probe exit codes are 0 for direct, 1 for relay or unstable, 2 for no response
or errors, and 130 for interruption. List and map return 0 on successful lookup.
JSON diagnostics include `final_route`, `latency_ms`, `ok`, `seconds` and
`network`. Runtime errors include `error`. Argument errors go to stderr.
Do not share raw diagnostics without reviewing names and addresses.

## Optional repairs

Local repairs refresh endpoint discovery and may temporarily disrupt other
peers. They require permission to run Tailscale debug commands. Each stage is
followed by another probe. A confirmed direct path ends the process.
`--force` also attempts these steps when netcheck reports blocked UDP.
Neither mode enables the following options by default.

- `--remote` also runs debug commands on the selected IP over SSH. Requires
  noninteractive authentication, an already trusted host key and permission
  to administer that peer.
- `--reconnect` allows a final local Tailscale down/up. This can interrupt
  all Tailscale connections and may require manual recovery. Avoid it over
  a remote session.

Legacy `--local` and `--no-reconnect` remain accepted. JSON cannot trigger
repairs. Use only on devices you administer.

## Development

Run `python3 -m unittest discover -s tests -v` here. Tests simulate Tailscale
without contacting any peer. Run `uv build` for a wheel and source archive.
MIT licensed. Independent project, unaffiliated with Tailscale.
