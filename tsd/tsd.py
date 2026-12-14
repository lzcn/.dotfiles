#!/usr/bin/env python3
"""tsd — probe and troubleshoot a Tailscale peer. MIT licensed."""
import argparse
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime

VERSION = "4.5.0"
APP = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
SCALE = {"ns": 1e-6, "µs": 1e-3, "us": 1e-3, "ms": 1, "s": 1000}
LABELS = {"direct": "直连", "relay": "中继", "unstable": "不稳定", "unreachable": "无应答"}


def tr(zh, en):
    return en if os.getenv("TSD_LANG", "zh").lower().startswith("en") else zh


class Error(Exception):
    """A user-facing failure."""


def run(cmd, timeout=20):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                                stdin=subprocess.DEVNULL, timeout=timeout,
                                env=dict(os.environ, LC_ALL="C", LANG="C", TERM="dumb"))
        return result.returncode, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", tr("命令超时", "Command timed out")
    except OSError as exc:
        return 127, "", str(exc)


def read_json(cmd, optional=False):
    code, out, err = run(cmd)
    if not code:
        try:
            value = json.loads(out)
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    if optional:
        return {}
    raise Error(err or tr("无法读取 Tailscale 状态，请检查安装和登录", "Check Tailscale installation and login"))


def parse_pongs(output):
    for line in output.splitlines():
        if not line.startswith("pong from ") or " via " not in line:
            continue
        endpoint = line.split(" via ", 1)[1].split(" in ", 1)[0]
        if endpoint.lower().startswith(("derp", "peer-relay", "peer relay", "relay")):
            kind = "relay"
        else:
            try:
                host, port = endpoint.rsplit(":", 1)
                ipaddress.ip_address(host.strip("[]"))
                if not port.isdecimal():
                    continue
            except ValueError:
                continue
            kind = "direct"
        match = re.search(r" in (\d+(?:\.\d+)?)(ns|µs|us|ms|s)\b", line)
        yield kind, float(match[1]) * SCALE[match[2]] if match else None


def probe(cli, addr, count, verify=True):
    def ping(n, confirm=False):
        cmd = [cli, "ping", "--c", str(n), "--timeout", "2s"]
        if confirm:
            cmd.append("--until-direct=false")
        code, out, err = run(cmd + [addr], n * 3 + 8)
        rows = list(parse_pongs(out))
        if not rows and (code and err or "pong from " in out):
            raise Error(err or tr("无法识别 ping 路径", "Unrecognized ping path"))
        return rows

    rows = ping(count)
    if any(kind == "direct" for kind, _ in rows):
        if not verify:
            return next(row for row in rows if row[0] == "direct")
        rows = ping(3, True)
        hits = sum(kind == "direct" for kind, _ in rows)
        route = "direct" if hits >= 2 else "unstable" if hits else "relay"
    else:
        route = "relay"
    if not rows:
        route = "unreachable"
    samples = [ms for kind, ms in rows if kind == route and ms is not None]
    return route, round(sum(samples) / len(samples), 3) if samples else None


def peer_name(peer):
    return (peer.get("DNSName") or "").split(".")[0] or peer.get("HostName") or "?"


def addresses(peer):
    return peer.get("TailscaleIPs") or []


def find_peer(peers, target):
    key = target.casefold().rstrip(".")
    try:
        key = str(ipaddress.ip_address(key))
    except ValueError:
        pass
    groups = [[], [], []]
    for peer in peers:
        dns = (peer.get("DNSName") or "").casefold().rstrip(".")
        if key in addresses(peer):
            groups[0].append(peer)
        elif key and key in (dns, dns.split(".")[0]):
            groups[1].append(peer)
        elif key and key == (peer.get("HostName") or "").casefold():
            groups[2].append(peer)
    for group in groups:
        if len(group) > 1:
            raise Error(tr("名称重复，请指定 IP", "Ambiguous name, use an IP"))
        if group:
            return group[0], key if key in addresses(group[0]) else next(iter(addresses(group[0])), None)
    raise Error(tr("找不到节点，请运行 tsd --list", "Peer not found, run tsd --list"))


def terminal():
    return sys.stdout.isatty() and os.getenv("TERM") != "dumb"


def paint(text, code="1;36"):
    if not terminal() or "NO_COLOR" in os.environ:
        return text
    return f"\033[{code}m{text}\033[0m"


def device(peer):
    system = (peer.get("OS") or "").lower()
    return {"android": "📱", "ios": "📱", "linux": "🐧", "windows": "💻",
            "macos": "💻", "darwin": "💻", "tvos": "📺"}.get(system, "🔹")


def pad(text, size):
    value = shorten(text, size)
    return value + " " * (size - width(value))


def heading(icon, title, detail=""):
    columns = min(76, shutil.get_terminal_size().columns - 1)
    title = icon + "  " + title
    if width(title + detail) + 6 > columns:
        detail = ""
    rule = "─" * max(0, columns - width(title + detail) - 2)
    print(paint(title), paint(rule, "2"), paint(detail, "1"))


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def shorten(text, limit):
    text = "".join(c for c in text if c.isprintable())
    if width(text) <= limit:
        return text
    while text and width(text) >= limit:
        text = text[:-1]
    return text + "…"


def frame(source, target, label, tick=None, icon="🔹", columns=None):
    if not terminal():
        return f"{source} ─────▶ {target}  {label}"
    columns = columns or shutil.get_terminal_size().columns - 1
    styles = {"direct": ("✓", "1;32"), "relay": ("⇄", "1;33"),
              "unstable": ("≈", "1;33"), "unreachable": ("✕", "1;31"),
              "offline": ("○", "2"), "DERP": ("⇄", "1;33"), "peer-relay": ("⇄", "1;33")}
    key = label.split()[0]
    key = next((k for k, v in LABELS.items() if key == v), key)
    marker, color = styles.get(key, ("◈", "1;36"))
    badge = marker + " " + label
    icons = columns >= width(badge) + 34
    budget = (columns - width(badge) - 12 - 6 * icons) // 2
    if budget < 2:
        return paint(shorten(badge + " · " + target, max(1, columns)), color)
    left, right = shorten(source, budget), shorten(target, budget)
    if icons:
        left, right = ("🐧 " if sys.platform.startswith("linux") else "💻 ") + left, icon + " " + right
    size = min(32, columns - width(left + right + badge) - 5)
    if tick is None:
        track = paint(("┄" if marker == "⇄" else "─") * size, color)
    else:
        pos = tick % size
        tail = "··━"[max(0, 3 - pos):]
        track = (paint("─" * (pos - len(tail)), "2") + paint(tail, "36") +
                 paint("●", color) + paint("─" * (size - pos - 1), "2"))
    return f"{paint(left, '1')} {track}{paint('▶', color)} {paint(right, '1')}  {paint(badge, color)}"


@contextmanager
def animation(enabled, source, target, label, icon="🔹"):
    if not enabled or not terminal():
        yield
        return
    stop = threading.Event()

    def draw():
        tick = 0
        while not stop.is_set():
            print("\r\033[2K" + frame(source, target, label, tick, icon), end="", flush=True)
            tick += 1
            stop.wait(0.07)

    worker = threading.Thread(target=draw, daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join()
        print("\r\033[2K", end="", flush=True)


def arguments(argv):
    parser = argparse.ArgumentParser(prog="tsd", description=tr(
        "探测并复核 Tailscale 直连。留空选节点。", "Probe a Tailscale path. Omit the target to choose a peer."))
    parser.add_argument("--version", action="version", version="tsd " + VERSION)
    parser.add_argument("target", nargs="?", help=tr("节点名、MagicDNS 或 IP", "Peer name, MagicDNS or IP"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help=tr("列出节点", "List peers"))
    mode.add_argument("--watch", action="store_true", help=tr("持续探测，Ctrl-C 退出", "Repeat until Ctrl-C"))
    mode.add_argument("--map", action="store_true", help=tr("显示路径快照", "Show cached path"))
    mode.add_argument("--check", action="store_true", help=tr("检查网络和路径", "Run network diagnostics"))
    mode.add_argument("--fix", action="store_true", help=tr("尝试本机修复", "Try local repairs"))
    mode.add_argument("--force", action="store_true", help=tr("忽略 UDP 诊断尝试修复", "Try repairs even if UDP is blocked"))
    remote = parser.add_mutually_exclusive_group()
    remote.add_argument("--remote", action="store_true", help=tr("修复时也通过 SSH 操作对端", "Also repair peer over SSH"))
    remote.add_argument("--local", action="store_true", help=argparse.SUPPRESS)
    restart = parser.add_mutually_exclusive_group()
    restart.add_argument("--reconnect", action="store_true", help=tr("允许最后断开并重连本机", "Allow local down/up as last resort"))
    restart.add_argument("--no-reconnect", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("-c", "--count", type=int, default=5, help=tr("首次探测次数上限 (1–30)", "Initial ping limit (1–30)"))
    parser.add_argument("--json", action="store_true", help=tr("输出 JSON", "Print JSON"))
    parser.add_argument("-v", "--verbose", action="store_true", help=tr("显示网络详情", "Show network details"))
    parser.add_argument("--no-animation", action="store_true", help=tr("关闭动画", "Disable animation"))
    parser.add_argument("--inline", action="store_true", help=tr("在命令行显示，不进入全屏", "Run without the full-screen UI"))
    args = parser.parse_args(argv)
    args.fix = args.fix or args.force
    if not 1 <= args.count <= 30:
        parser.error("--count 1–30")
    if (args.remote or args.reconnect) and not args.fix:
        parser.error(tr("请同时指定 --fix", "Use --fix with repair options"))
    if args.list and args.target:
        parser.error(tr("--list 不接受目标参数", "--list takes no target"))
    if args.json and (args.watch or args.fix):
        parser.error(tr("--json 不支持持续探测或修复", "--json cannot watch or repair"))
    return args


def choose(peers, args):
    items = [dict(name=peer_name(p), online=bool(p.get("Online")), ips=addresses(p)) for p in peers]
    if args.json:
        print(json.dumps(items, ensure_ascii=False))
        return None
    columns = shutil.get_terminal_size().columns - 1
    if terminal():
        count = sum(item["online"] for item in items)
        heading("🌐", tr("Tailscale 节点", "Tailscale peers"), f"{count}/{len(items)} " + tr("在线", "online"))
    names = max((width(item["name"]) for item in items), default=0)
    name_size = min(max(12, names), max(6, columns - 35), 28)
    for index, item in enumerate(items, 1):
        state = tr("在线", "online") if item["online"] else tr("离线", "offline")
        if not terminal():
            print(f"{index:2}  {state}  {item['name']}  {', '.join(item['ips'])}")
            continue
        color = "1;32" if item["online"] else "2"
        dot = "● " if item["online"] else "○ "
        prefix = f" {index:2}  {device(peers[index-1])} "
        size = min(name_size, max(3, columns - width(prefix + dot + state) - 2))
        row = paint(prefix, "36") + paint(pad(item["name"], size), "1" if item["online"] else "2")
        row += "  " + paint(dot + state, color)
        room = columns - width(prefix + dot + state) - size - 5
        ips = ", ".join(item["ips"])
        if width(ips) > room and not args.verbose:
            ips = next(iter(item["ips"]), "")
        if ips and width(ips) <= room:
            row += "   " + paint(ips, "2")
        print(row)
        if args.verbose and width(ips) > room:
            for ip in item["ips"]:
                print(paint("        " + ip, "2"))
    if not items:
        print(tr("没有可用节点", "No peers found"))
    if args.list:
        return None
    if not items:
        raise Error(tr("请指定节点", "Specify a peer"))
    value = input(paint(tr("  › 输入编号或节点名  ", "  › Peer number or name  "))).strip()
    if value.isdecimal() and len(value) <= 9 and 1 <= int(value) <= len(items):
        item = items[int(value)-1]
        return next(iter(item["ips"]), item["name"])
    return value


def repair(cli, addr, args):
    def act(cmd):
        code, _, err = run(cmd)
        print("  " + " ".join(cmd[1:] if cmd[0] == cli else cmd[-1:]),
              "✓" if not code else "✗ " + (err or str(code)))
        return not code

    for stage in ("restun", "rebind"):
        act([cli, "debug", stage])
        if stage == "rebind":
            act([cli, "debug", "restun"])
        if args.remote:
            cmd = "tailscale debug " + stage
            if stage == "rebind":
                cmd += " && tailscale debug restun"
            act(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                 "-o", "StrictHostKeyChecking=yes", addr, cmd])
        yield stage
    if args.reconnect:
        try:
            act([cli, "down"])
        finally:
            if not act([cli, "up"]) and not act([cli, "up"]):
                raise Error(tr("请手动运行 tailscale up", "Run tailscale up manually"))
        yield "reconnect"


@contextmanager
def screen():
    import termios
    import tty

    fd = sys.stdin.fileno()
    original = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        print("\033[?1049h\033[?25l\033[H\033[2J", end="", flush=True)
        yield fd
    finally:
        termios.tcsetattr(fd, termios.TCSAFLUSH, original)
        print("\033[?25h\033[?1049l", end="", flush=True)


def peer_state(peer):
    if not peer.get("Online"):
        return "offline", tr("离线", "offline")
    if "_probe" in peer:
        return peer["_probe"]
    if peer.get("CurAddr") and not peer.get("PeerRelay"):
        return "direct", tr("直连", "direct")
    return "online", tr("在线", "online")


def dashboard_rows(peers, selected, source, label, tick, watching, digits):
    cols, height = shutil.get_terminal_size()
    margin = 3 if cols >= 60 else 1
    space = max(1, min(96, cols - 2 * margin - 1))
    if height < 10 or space < 24:
        return [shorten(tr("请放大窗口 · q 退出", "Resize window · q quit"), space)]
    roomy = height >= 19
    online = sum(bool(peer.get("Online")) for peer in peers)
    count = f"{online}/{len(peers)} " + tr("在线", "online")
    title = "◈  tsd" + ("   /   Tailscale" if space >= 44 else "")
    rule = paint("─" * space, "2")
    rows = []
    rows += [paint(pad(title, space - width(count))) + paint(count, "1;32"), rule]
    if roomy:
        rows.append("")
    peer = peers[selected] if peers else None
    if peer:
        name = peer_name(peer)
        route = frame(source, name, label, tick, device(peer), columns=space)
    else:
        route = paint(shorten(label, space))
    rows.append(route)
    if roomy:
        rows.append("")
    rows.append(rule)
    if roomy:
        rows.append("")
    footer = tr("↑↓ 选择    Enter 探测    w 监测    r 刷新    q 退出",
                "↑↓ Select    Enter Probe    w Watch    r Refresh    q Quit")
    if watching:
        footer = tr("◉ 监测中    w 停止    q 退出", "◉ Watching    w Stop    q Quit")
    if width(footer) > space:
        footer = "↑↓  Enter  w  r  q"
    if digits:
        footer = tr("选择节点  ›  ", "Select  ›  ") + digits
    available = height - len(rows) - 3
    stride = 2 if roomy else 1
    page = max(1, (available + stride - 1) // stride)
    start = selected // page * page
    for index in range(start, min(len(peers), start + page)):
        item = peers[index]
        active = index == selected
        prefix = ("›" if active else " ") + f" {index + 1:2}  {device(item)}  "
        kind, detail = peer_state(item)
        symbol, color = {"direct": ("✓", "1;32"), "relay": ("⇄", "33"),
                         "unstable": ("≈", "33"), "unreachable": ("✕", "31"),
                         "online": ("●", "36"), "offline": ("○", "2")}[kind]
        state = symbol + " " + detail
        if width(prefix + state) + 6 > space:
            state = symbol + " " + detail.split()[0]
        addr = next(iter(addresses(item)), "")
        room = space - width(prefix + state)
        extra = pad(addr, min(36, room // 2)) if room >= 31 and width(addr) <= room // 2 else ""
        line = prefix + pad(peer_name(item), max(1, room - width(extra) - 1)) + " " + extra
        rows.append(paint(line, "1;36" if active else "0" if item.get("Online") else "2")
                    + paint(state, color))
        if roomy and index < start + page - 1:
            rows.append("")
    if roomy and rows[-1] and len(rows) < height - 3:
        rows.append("")
    rows += [rule, paint(footer, "1;36")]
    return [" " * margin + row if row else "" for row in rows]


def dashboard(cli, args):
    import queue
    import select

    replies = queue.Queue()
    peers, selected, source = [], 0, ""
    label, digits = "", ""
    busy = watching = False
    next_probe = 0
    initial = True
    preferred = None

    def launch(refresh=False):
        nonlocal busy, label
        if busy:
            return
        if refresh:
            label = tr("读取节点", "Loading peers")
        else:
            if not peers:
                return
            peer = peers[selected]
            if not peer.get("Online") or not addresses(peer):
                label = tr("离线", "offline")
                return
            addr = preferred if preferred in addresses(peer) else addresses(peer)[0]
            try:
                ipaddress.ip_address(addr)
            except ValueError:
                raise Error(tr("节点地址无效", "Invalid peer IP"))
            label = tr("尝试直连", "Probing")

        def task():
            try:
                if refresh:
                    status = read_json([cli, "status", "--json"])
                    if status.get("BackendState") != "Running":
                        raise Error(tr("Tailscale 未连接", "Tailscale is not connected"))
                    replies.put(("status", status))
                else:
                    replies.put(("probe", probe(cli, addr, args.count)))
            except Exception as exc:
                replies.put(("refresh_error" if refresh else "error", str(exc)))

        busy = True
        threading.Thread(target=task, daemon=True).start()

    with screen() as fd:
        launch(True)
        previous = []
        while True:
            now = time.monotonic()
            if not replies.empty():
                kind, result = replies.get()
                busy = False
                if kind == "status":
                    source = (result.get("Self") or {}).get("HostName") or tr("本机", "local")
                    prior = next(iter(addresses(peers[selected])), None) if peers else None
                    peers = sorted((result.get("Peer") or {}).values(),
                                   key=lambda p: (not p.get("Online"), peer_name(p)))
                    selected = 0
                    label = tr("待探测", "Ready") if peers else tr("没有可用节点", "No peers")
                    if initial and args.target:
                        chosen, preferred = find_peer(peers, args.target)
                        selected = peers.index(chosen)
                        watching = bool(args.watch and preferred and chosen.get("Online"))
                        launch()
                    elif prior:
                        selected = next((i for i, p in enumerate(peers) if prior in addresses(p)), 0)
                    if peers and not busy:
                        label = peer_state(peers[selected])[1]
                    initial = False
                elif kind == "probe":
                    path, ms = result
                    label = tr(LABELS[path], path) + (f"  {ms:g} ms" if ms is not None else "")
                    peers[selected]["_probe"] = (path, label)
                    next_probe = now + 2
                else:
                    watching = False
                    if peers and kind == "error":
                        peers[selected]["_probe"] = ("unreachable", tr("探测失败", "Probe failed"))
                    label = shorten(result, 50) or tr("探测失败", "Probe failed")
            if watching and not busy and now >= next_probe:
                launch()
            tick = int(now / .07) if busy and not args.no_animation else None
            rows = dashboard_rows(peers, selected, source, label, tick, watching, digits)
            clear = len(rows) != len(previous)
            output = "\033[H\033[2J" if clear else ""
            for i, row in enumerate(rows):
                if clear or row != previous[i]:
                    output += f"\033[{i+1};1H\033[2K{row}"
            if output:
                print(output, end="", flush=True)
            previous = rows
            if not select.select([fd], [], [], .07 if busy else .15)[0]:
                continue
            key = os.read(fd, 1)
            if key == b"\x1b" and select.select([fd], [], [], .05)[0]:
                key += os.read(fd, 2)
            if key in (b"", b"q", b"Q", b"\x04", b"\x1b"):
                return 0
            if key == b"w" and watching:
                watching = False
            elif busy:
                continue
            elif key == b"r":
                watching, digits = False, ""
                launch(True)
            elif peers:
                if key in (b"\x1b[A", b"k", b"\x1b[B", b"j"):
                    selected = (selected + (-1 if key in (b"\x1b[A", b"k") else 1)) % len(peers)
                elif key.isdigit():
                    digits = (digits + key.decode())[-6:]
                    if 1 <= int(digits) <= len(peers):
                        selected = int(digits) - 1
                    watching = False
                    label = peer_state(peers[selected])[1]
                    continue
                elif key in (b"\r", b"\n", b"w"):
                    if digits and not 1 <= int(digits) <= len(peers):
                        digits = ""
                        continue
                    digits = ""
                    watching = key == b"w" and bool(peers[selected].get("Online") and addresses(peers[selected]))
                    launch()
                    continue
                else:
                    continue
                watching, digits = False, ""
                label = peer_state(peers[selected])[1]


def execute(args):
    cli = os.getenv("TSD_CLI") or (APP if os.path.isfile(APP) else shutil.which("tailscale"))
    if not cli:
        raise Error(tr("找不到 tailscale，请安装或设置 TSD_CLI", "Install tailscale or set TSD_CLI"))
    if (terminal() and sys.stdin.isatty() and os.name == "posix" and
            (bool(args.target) == args.watch) and
            not any((args.list, args.fix, args.map, args.check,
                     args.json, args.verbose, args.inline))):
        return dashboard(cli, args)
    started = time.monotonic()
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    animate = not args.json and not args.no_animation
    with animation(animate, tr("本机", "local"), args.target or "Tailscale", tr("读取节点", "Loading")):
        status = read_json([cli, "status", "--json"])
    if status.get("BackendState") != "Running":
        raise Error(tr("Tailscale 未连接", "Tailscale is not connected"))
    peers = sorted((status.get("Peer") or {}).values(), key=lambda p: (not p.get("Online"), peer_name(p)))
    if not args.target:
        if not args.list and (args.json or not sys.stdin.isatty() or not sys.stdout.isatty()):
            if not (args.json or args.fix or args.watch or args.map or args.check):
                args.list = True
                choose(peers, args)
                return 0
            raise Error(tr("请指定节点", "Specify a peer"))
        args.target = choose(peers, args)
        if args.target is None:
            return 0
    peer, addr = find_peer(peers, args.target)
    source = (status.get("Self") or {}).get("HostName") or tr("本机", "local")
    target = peer_name(peer)
    icon = device(peer)
    report = dict(target=args.target, peer=target, address=addr, started=timestamp, actions=[])
    if args.map:
        path = "offline" if not peer.get("Online") else (
            "direct " + peer["CurAddr"] if peer.get("CurAddr") else
            "peer-relay " + peer["PeerRelay"] if peer.get("PeerRelay") else
            "DERP " + peer["Relay"] if peer.get("Relay") else "unknown")
        print(json.dumps(dict(report, path=path), ensure_ascii=False) if args.json else frame(source, target, path, icon=icon))
        return 0
    if not peer.get("Online"):
        raise Error(tr("节点不在线", "Peer offline") + " · " + target)
    if not addr:
        raise Error(tr("节点没有地址", "Peer has no address"))
    try:
        ipaddress.ip_address(addr)
    except ValueError:
        raise Error(tr("节点地址无效", "Invalid peer IP"))

    def measure(label):
        with animation(animate, source, target, label, icon):
            verify = args.check or args.json or args.verbose or args.fix or args.watch
            route, ms = probe(cli, addr, args.count, verify=verify)
        result = tr(LABELS[route], route) + (f"  {ms:g} ms" if ms is not None else "")
        report.update(final_route=route, latency_ms=ms, ok=route == "direct")
        if not args.json and (not args.watch or not animate or not terminal()):
            print(frame(source, target, result, icon=icon), flush=True)
        return route, result

    route, label = measure(tr("尝试直连", "Probing"))
    report["initial_route"] = route
    while args.watch:
        with animation(animate, source, target, label, icon):
            time.sleep(2)
        route, label = measure(label)

    if args.check or args.verbose or args.json or (args.fix and route != "direct"):
        with animation(animate, source, target, "netcheck", icon):
            net = read_json([cli, "netcheck", "--format", "json"], optional=True)
        report["network"] = {k: net[k] for k in ("UDP", "IPv4", "IPv6", "MappingVariesByDestIP",
                                                "UPnP", "PMP", "PCP", "PreferredDERP") if k in net}
        report["fixable"] = net.get("UDP") is not False
        if route == "direct":
            verdict = tr("已确认直连", "Direct path confirmed")
        elif not report["fixable"]:
            verdict = tr("UDP 不可用，请检查本机网络或防火墙", "UDP unavailable, check network or firewall")
        elif net.get("MappingVariesByDestIP"):
            verdict = tr("端口映射随目标变化，直连可能受限", "Destination-dependent NAT may limit direct paths")
        elif not net:
            verdict = tr("无法获取网络报告", "Network report unavailable")
        else:
            verdict = tr("未确认直连，请检查两端的 UDP 连通性", "Direct path unconfirmed, check UDP on both peers")
        report["verdict"] = verdict
        if not args.json:
            if terminal():
                heading("🔎", tr("网络诊断", "Network diagnostics"), addr)
                print(paint("  ✓ " if route == "direct" else "  ⚠ ", "32" if route == "direct" else "33") + verdict)
                if args.verbose:
                    for keys, symbol in [(("UDP", "IPv4", "IPv6"), "🌐"), (("UPnP", "PMP", "PCP"), "🔌")]:
                        values = []
                        for key in keys:
                            value = net.get(key)
                            mark = "✓" if value is True else "✕" if value is False else "?"
                            values.append(key + " " + paint(mark, "32" if value else "33"))
                        print("  " + symbol + "  " + "   ".join(values))
                    mapping = net.get("MappingVariesByDestIP")
                    detail = tr("随目标变化", "varies") if mapping else tr("稳定", "stable") if mapping is False else "?"
                    print(f"  🧭  NAT {detail}   DERP {net.get('PreferredDERP') or '—'}")
            else:
                print(verdict)
            if args.verbose and not terminal():
                print(target, addr, "·", "  ".join(f"{k}={v}" for k, v in report["network"].items()))
        if args.fix and route != "direct" and (report["fixable"] or args.force):
            if terminal():
                heading("🔧", tr("连接修复", "Repair"), target)
            for stage in repair(cli, addr, args):
                route, label = measure(stage)
                if route == "direct":
                    break

    if args.json:
        report.update(seconds=round(time.monotonic() - started, 2), stage="check")
        print(json.dumps(report, ensure_ascii=False))
    return 0 if route == "direct" else 2 if route == "unreachable" else 1


def main(argv=None):
    args = arguments(argv)
    try:
        return execute(args)
    except (Error, EOFError) as exc:
        message = str(exc) or tr("已取消", "Cancelled")
        if args.json:
            print(json.dumps(dict(target=args.target, ok=False, error=message), ensure_ascii=False))
        else:
            print("✕ tsd" if sys.stderr.isatty() else "tsd:", message, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
