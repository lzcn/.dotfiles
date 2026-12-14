import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

import tsd

DIRECT = "pong from test via 192.0.2.1:1234 in 4ms"
RELAY = "pong from test via DERP(abc) in 20ms"
PEER = dict(HostName="host", DNSName="test.example.", Online=True,
            TailscaleIPs=["100.64.0.1", "fd00::1"])


class TestTsd(unittest.TestCase):
    def setUp(self):
        self.status = dict(BackendState="Running", Peer={"a": PEER.copy()})
        self.replies = [DIRECT, DIRECT + "\n" + DIRECT]
        self.commands = []
        self.udp = True

    def fake(self, cmd, *args):
        self.commands.append(cmd)
        if cmd[1] == "status":
            return 0, json.dumps(self.status), ""
        if cmd[1] == "netcheck":
            return 0, json.dumps(dict(UDP=self.udp)), ""
        if cmd[1] == "ping":
            return 0, self.replies.pop(0), ""
        if cmd[1] == "debug":
            return 0, "", ""
        self.fail(cmd)

    def invoke(self, *argv):
        out = io.StringIO()
        with patch.dict(os.environ, TSD_CLI="fake"), patch.object(tsd, "run", self.fake), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = tsd.main(argv)
        text = out.getvalue()
        self.assertNotIn("\x1b", text)
        return code, json.loads(text) if "--json" in argv else text

    def test_direct(self):
        code, data = self.invoke("TEST.example.", "--json")
        self.assertEqual((code, data["final_route"], data["latency_ms"]), (0, "direct", 4))
        self.assertIn("--until-direct=false", self.commands[2])

    def test_ipv6(self):
        self.assertEqual(self.invoke("fd00:0::1")[0], 0)
        self.assertEqual(self.commands[1][-1], "fd00::1")

    def test_relay(self):
        self.replies = [RELAY]
        self.assertEqual(self.invoke("host", "--json")[1]["final_route"], "relay")

    def test_flaky(self):
        self.replies = [DIRECT, DIRECT]
        self.assertEqual(self.invoke("test", "--check")[0], 1)

    def test_timeout(self):
        self.replies = ["timeout"]
        self.assertEqual(self.invoke("test")[0], 2)

    def test_ambiguous(self):
        self.status["Peer"]["b"] = dict(PEER, DNSName="other.example.")
        self.assertIn("error", self.invoke("host", "--json")[1])
        self.assertEqual(len(self.commands), 1)

    def test_offline(self):
        self.status["Peer"]["a"]["Online"] = False
        self.assertEqual(self.invoke("test", "--fix")[0], 2)
        self.assertEqual(len(self.commands), 1)

    def test_empty_list(self):
        self.status["Peer"] = None
        self.assertEqual(self.invoke("--list", "--json"), (0, []))

    def test_no_repair_when_direct(self):
        self.assertEqual(self.invoke("test", "--fix", "--remote", "--reconnect")[0], 0)
        self.assertEqual([cmd[1] for cmd in self.commands], ["status", "ping", "ping"])

    def test_local_only(self):
        self.replies = [RELAY] * 3
        self.assertEqual(self.invoke("test", "--fix")[0], 1)
        self.assertEqual([cmd[2] for cmd in self.commands if cmd[1] == "debug"],
                         ["restun", "rebind", "restun"])

    def test_blocked_udp(self):
        self.udp = False
        self.replies = [RELAY]
        self.assertEqual(self.invoke("test", "--fix")[0], 1)
        self.assertEqual(len(self.commands), 3)

    def test_no_json_repair(self):
        with self.assertRaises(SystemExit):
            self.invoke("test", "--json", "--force")
        self.assertFalse(self.commands)

    def test_parsing(self):
        text = "pong from test via [fd00::2]:123 in 500µs\npong from test via peer-relay(x) in 1s"
        self.assertEqual(list(tsd.parse_pongs(text)), [("direct", .5), ("relay", 1000)])

    def test_narrow_terminal(self):
        with patch.object(tsd.sys.stdout, "isatty", return_value=True), \
                patch.object(tsd.shutil, "get_terminal_size", return_value=os.terminal_size((38, 10))), \
                patch.dict(os.environ, NO_COLOR="1", TERM="xterm"):
            frame = tsd.frame("中文" * 8, "laptop", "直连", 4)
            self.assertLess(tsd.width(frame), 38)
            self.assertIn("●", frame)

    def test_terminal_badges(self):
        with patch.object(tsd.sys.stdout, "isatty", return_value=True), \
                patch.object(tsd.shutil, "get_terminal_size", return_value=os.terminal_size((80, 24))), \
                patch.dict(os.environ, NO_COLOR="1", TERM="xterm"):
            for label, mark in [("直连", "✓"), ("relay", "⇄"), ("unstable", "≈"), ("无应答", "✕")]:
                row = tsd.frame("local", "phone", label, icon="📱")
                self.assertIn(mark, row)
                self.assertIn("📱", row)
                self.assertNotIn("\x1b", row)
            self.assertIn("··━●", tsd.frame("local", "phone", "Probing", 5))

    def test_redirected_list(self):
        with patch.object(tsd.sys.stdout, "isatty", return_value=False):
            code, text = self.invoke("--list")
        self.assertEqual(code, 0)
        self.assertIn("fd00::1", text)
        self.assertNotIn("🌐", text)

    def test_dashboard_paging(self):
        peers = [dict(PEER, DNSName=f"peer{i}.example.") for i in range(40)]
        with patch.object(tsd.sys.stdout, "isatty", return_value=True), \
                patch.dict(os.environ, NO_COLOR="1", TERM="xterm"):
            for cols, height in [(38, 12), (80, 24), (124, 36)]:
                with patch.object(tsd.shutil, "get_terminal_size", return_value=os.terminal_size((cols, height))):
                    rows = tsd.dashboard_rows(peers, 26, "local", "Probing", 5, False, "")
                    self.assertLessEqual(len(rows), height - 1)
                    self.assertIn("tsd", rows[0])
                    self.assertLess(max(map(tsd.width, rows)), cols)
                    self.assertIn("› 27", "\n".join(rows))
                    self.assertIn("q", rows[-1])

    def test_dashboard_and_quick_target(self):
        with patch.object(tsd.sys.stdout, "isatty", return_value=True), \
                patch.object(tsd.sys.stdin, "isatty", return_value=True), \
                patch.dict(os.environ, TERM="xterm", TSD_CLI="fake"), \
                patch.object(tsd, "dashboard", return_value=0) as screen, \
                patch.object(tsd.shutil, "get_terminal_size", return_value=os.terminal_size((90, 40))):
            for argv in ([], ["test", "--watch"]):
                tsd.main(argv)
            with patch.object(tsd, "run", self.fake), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(tsd.main(["test", "--no-animation"]), 0)
            self.assertIn("4 ms", out.getvalue())
            self.assertEqual([cmd[1] for cmd in self.commands], ["status", "ping"])
            self.assertEqual(screen.call_count, 2)
            rows = tsd.dashboard_rows([PEER], 0, "local", "Ready", None, False, "")
            self.assertIn("tsd", rows[0])
            self.assertLess(len(rows), 20)

    def test_peer_status_survives_selection(self):
        peers = [dict(PEER, _probe=("direct", "direct  4 ms")), dict(PEER, DNSName="other.")]
        with patch.object(tsd.shutil, "get_terminal_size", return_value=os.terminal_size((80, 24))):
            rows = tsd.dashboard_rows(peers, 1, "local", "Ready", None, False, "")
            self.assertIn("✓ direct  4 ms", "\n".join(rows))
        self.assertEqual(tsd.peer_state(dict(PEER, CurAddr="192.0.2.1:123"))[0], "direct")
        self.assertEqual(tsd.peer_state(dict(peers[0], Online=False))[0], "offline")
