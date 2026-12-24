# Personal Dotfiles

macOS and Linux dotfiles for Zsh, tmux, Kitty, Terminal, and Neovim. Terminal styling uses the shared Catppuccin Mocha palette.

## Install

Run:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/lzcn/.dotfiles/master/install.sh)" -- bootstrap
```

This prepares dependencies, clones the repo to `~/.dotfiles`, and applies the configuration. Conflicting files are backed up. Open a new Zsh session afterward.

## Maintenance

```bash
dots-update     # Update configs, Homebrew, and Zinit plugins (not Neovim)
dots-update all # Also update Zsh snippets
make setup      # Apply configuration
make check      # Check configuration
```

## Local settings

Edit `~/.zshenv`; keep secrets in `~/.config/zsh/secrets.zsh`.

- `CONDA_DEFAULT_START_ENV=name`: activate `name` in new interactive shells. Unset or empty uses `base`.
- `PROXY_HOST`, `PROXY_HTTP_PORT`, `PROXY_SOCKS_PORT`: proxy endpoints. Use `proxy` to toggle; `proxy on`, `proxy off`, and `proxy status` are also available.
- `evalcache-clear`: refresh cached tool initialization on the next shell startup.

## Tailscale

[bin/tsd](bin/tsd) is a standalone Python 3.9+ CLI for testing Tailscale
direct connections. Run `tsd` for the dashboard or `tsd laptop` to try a
direct path and exit. Use a peer name, MagicDNS name or Tailscale IP.
Add `-w` to watch, `-c` for read-only diagnostics or `-j` for JSON.
With no peer, `tsd -j` lists peers. Nothing runs in the background.

The longer flags `--watch`, `--check`, `--json`, `--list`, `--version` and
`--maintain` remain available. `tsd laptop --maintain` checks once
and only runs steps with `"maintenance": true` and explicit matching `targets`
after repeated relay replies. It skips offline, direct and unresponsive peers.
This mode never calls rebind or restun itself. Only opt in trusted, non-disruptive
commands such as renewing an existing UDP mapping.

On relay, a normal probe tries opted-in renewals first. If needed it runs other matching steps from
`~/.config/tsd/repair.json` (`TSD_REPAIR_FILE` overrides the path), resets
Tailscale discovery, and retries. Steps are generic: match the current default
route and/or target peer, then run an SSH check/fix pair or a local command:

```json
{
  "steps": [
    {
      "name": "router NAT fix",
      "match": {"interface": "en15", "gateway": "192.168.11.1"},
      "ssh": "router",
      "check": "/etc/firewall.example.sh --check",
      "fix": "/etc/firewall.example.sh --ensure"
    },
    {
      "name": "peer-specific fix",
      "targets": ["server-04"],
      "ssh": "server-04",
      "fix": "echo renew"
    },
    {
      "name": "local route fix",
      "local": ["/usr/sbin/networksetup", "-ordernetworkservices", "Wi-Fi", "Ethernet"]
    }
  ]
}
```
