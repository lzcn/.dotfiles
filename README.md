# Personal Dotfiles

macOS and Linux dotfiles for Zsh, tmux, Kitty, and Neovim.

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
direct connections. Run `tsd` to choose a peer, `tsd laptop` to probe once,
or `tsd laptop --watch` to keep monitoring. Run `TSD_LANG=en tsd --help`
for all options in English.

When a probe is relayed, `tsd` automatically runs matching repair steps from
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
