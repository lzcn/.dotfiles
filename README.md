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

[bin/tsd-prime](bin/tsd-prime) triggers direct-path discovery without changing
any network configuration. It primes all online peers that are not already
direct, or accepts peer names and `TSD_PRIME_TARGETS`. Set preferred peers in
`~/.config/tsd/prime-targets` (one per line). On macOS the optional
`launchd/io.github.lzcn.tsd-prime.plist` agent runs it after network changes:

```bash
ln -sfn ~/.dotfiles/launchd/io.github.lzcn.tsd-prime.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/io.github.lzcn.tsd-prime.plist
```
