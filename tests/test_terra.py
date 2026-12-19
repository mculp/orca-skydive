"""Offline Responses and Orca protocol tests. No screen, keyboard, key or network needed."""
import base64
import copy
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zlib

DRIVER = Path(__file__).resolve().parents[1] / "scripts/orca-terra"
module = runpy.run_path(str(DRIVER))
run, Stop = module["run"], module["Stop"]
KEY = "dummy-unit-test-key"


def png(value):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 200, 150, 8, 0, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress((b"\x00" + bytes([value]) * 200) * 150)) + chunk(b"IEND", b""))


def response(*actions, pending=None):
    return {"status": "completed", "output": [
        {"type": "computer_call", "call_id": "call_one", "status": "completed",
         "actions": list(actions), "pending_safety_checks": pending or []}]}


def answer():
    return {"status": "completed", "output": [
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "893"}]}]}


CLICK = {"type": "click", "x": 50, "y": 75, "button": "left"}


class FakeOrca:
    def __init__(self):
        self.events = []
        self.requests = []
        self.snapshot = {
            "app": {"pid": 42, "bundleId": "com.apple.calculator"},
            "window": {"id": 29, "width": 400, "height": 300},
            "coordinateSpace": "window", "treeText": "0 window Calculator\n1 text 0",
        }
        self.delivery = "background"

    def __call__(self, cmd, **kwargs):
        self.requests.append(cmd)
        assert "OPENAI_API_KEY" not in kwargs["env"]
        assert "--restore-window" not in cmd and "--allow-system-shortcut" not in cmd
        assert cmd[cmd.index("--environment") + 1] == "local"
        if len(self.requests) > 1:
            assert cmd[cmd.index("--app") + 1] == "pid:42"
            assert cmd[cmd.index("--window-id") + 1] == "29"
        result = {}
        if cmd[2] != "get-app-state":
            self.events.append((cmd, kwargs["input"]))
            self.snapshot["treeText"] = "0 window Calculator\n1 text 893"
            result["action"] = {"targetWindowId": 29, "delivery": self.delivery,
                                "verification": {"state": "verified"}}
        elif "--no-screenshot" not in cmd:
            result["screenshot"] = {"width": 200, "height": 150,
                                    "data": base64.b64encode(png(len(self.events))).decode()}
        result["snapshot"] = self.snapshot
        return SimpleNamespace(stdout=json.dumps({"ok": True, "result": result}), returncode=0)


class Terra(unittest.TestCase):
    def setUp(self):
        self.orca = FakeOrca()
        self.api = Mock()
        self.front = Mock(return_value=100)
        self.args = SimpleNamespace(app="Calculator", task="Calculate 47 times 19", window_id=None,
                                    execute=True, timeout=30, max_turns=5, max_actions=12, verify_text=None)
        self.out = io.StringIO()
        for ctx in (patch.dict(os.environ, {"OPENAI_API_KEY": KEY}, clear=True),
                    patch.dict(run.__globals__, respond=self.api, frontmost=self.front),
                    patch("subprocess.run", side_effect=self.orca), redirect_stdout(self.out)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    def test_screenshot_batch_and_verified_answer(self):
        self.args.verify_text = "893"
        requests = []
        outputs = iter([response(CLICK, {"type": "keypress", "keys": ["ENTER"]}), answer()])

        def transport(payload, key, timeout):
            self.assertEqual(key, KEY)
            self.assertLessEqual(timeout, 30)
            requests.append(copy.deepcopy(payload))
            return next(outputs)

        self.api.side_effect = transport
        run(self.args)
        self.assertEqual([cmd[2] for cmd, _ in self.orca.events], ["click", "press-key"])
        click, key = [cmd for cmd, _ in self.orca.events]
        self.assertEqual(click[click.index("--x") + 1], "100")
        self.assertEqual(click[click.index("--y") + 1], "150")
        self.assertIn("Return", key)
        first, second = requests
        self.assertEqual(first["model"], "gpt-6.1-terra")
        self.assertFalse(first["store"])
        self.assertEqual(first["tools"], [{"type": "computer"}])
        self.assertNotIn("treeText", str(requests))
        self.assertEqual(second["input"][-1]["call_id"], "call_one")
        self.assertEqual(second["input"][-1]["type"], "computer_call_output")
        self.assertNotEqual(first["input"][0]["content"][-1]["image_url"],
                            second["input"][-1]["output"]["image_url"])
        result = json.loads(self.out.getvalue().splitlines()[-1])
        self.assertEqual((result["answer"], result["verification"]), ("893", "text_present"))
        self.assertNotIn(KEY, self.out.getvalue())

    def test_observe_never_allows_a_tool_call(self):
        self.args.execute = False
        self.api.return_value = response(CLICK)
        with self.assertRaises(Stop):
            run(self.args)
        self.assertNotIn("tools", self.api.call_args[0][0])
        self.assertFalse(self.orca.events)

    def test_missing_key_before_capture(self):
        os.environ.pop("OPENAI_API_KEY")
        with self.assertRaisesRegex(Stop, "No screenshot"):
            run(self.args)
        self.assertFalse(self.orca.requests)

    def test_does_not_accept_safety_checks(self):
        self.api.return_value = response(CLICK, pending=[{"id": "review"}])
        with self.assertRaisesRegex(Stop, "safety"):
            run(self.args)
        self.assertFalse(self.orca.events)

    def test_invalid_batch_cannot_partial_execute(self):
        for invalid in (dict(CLICK, x=-1), dict(CLICK, y=150), dict(CLICK, x=True),
                        dict(CLICK, button="right"), {"type": "shell"},
                        {"type": "keypress", "keys": ["CMD", "Q"]},
                        {"type": "type", "text": "abc\ndef"}):
            self.orca.requests.clear()
            self.api.return_value = response(CLICK, invalid)
            with self.assertRaises(Stop):
                run(self.args)
            self.assertFalse(self.orca.events)

    def test_stop_if_user_switches_to_target(self):
        self.front.side_effect = [100, 42]
        self.api.return_value = response(CLICK)
        with self.assertRaisesRegex(Stop, "in front"):
            run(self.args)
        self.assertFalse(self.orca.events)

    def test_unexpected_foreground_stops_second_click(self):
        self.orca.delivery = "foreground"
        self.api.return_value = response(CLICK, CLICK)
        with self.assertRaisesRegex(Stop, "delivery"):
            run(self.args)
        self.assertEqual(len(self.orca.events), 1)

    def test_window_changed_while_model_was_thinking(self):
        def changed(*unused):
            self.orca.snapshot["window"]["id"] = 33
            return response(CLICK)
        self.api.side_effect = changed
        with self.assertRaisesRegex(Stop, "window"):
            run(self.args)
        self.assertFalse(self.orca.events)

    def test_nonsecure_typing_uses_stdin_and_element(self):
        self.orca.snapshot["treeText"] = "The focused UI element is 13 text entry area (settable)."
        self.api.side_effect = [response({"type": "type", "text": "test input"}), answer()]
        run(self.args)
        cmd, data = self.orca.events[0]
        self.assertEqual(data, "test input")
        self.assertNotIn(data, cmd)
        self.assertEqual(cmd[cmd.index("--element-index") + 1], "13")

    def test_password_blocks_upload(self):
        self.orca.snapshot["treeText"] = "The focused UI element is 13 secure text field."
        with self.assertRaisesRegex(Stop, "Sensitive"):
            run(self.args)
        self.api.assert_not_called()

    def test_never_replay_duplicate_call(self):
        self.api.return_value = response(CLICK)
        with self.assertRaisesRegex(Stop, "Duplicate"):
            run(self.args)
        self.assertEqual(len(self.orca.events), 1)

    def test_screenshot_only_then_failed_verification(self):
        self.args.verify_text = "missing"
        self.api.side_effect = [response({"type": "screenshot"}), answer()]
        with self.assertRaisesRegex(Stop, "absent"):
            run(self.args)
        self.assertFalse(self.orca.events)

    def test_screenshot_path_and_dimensions(self):
        with tempfile.NamedTemporaryFile() as temp:
            temp.write(png(0))
            temp.flush()
            shot = {"width": 200, "height": 150, "path": temp.name}
            self.assertTrue(module["image_url"](shot).startswith("data:image/png;base64,"))
            shot["width"] = 201
            with self.assertRaises(Stop):
                module["image_url"](shot)

    def test_time_and_turn_budgets(self):
        self.args.max_turns = 1
        self.api.return_value = response(CLICK)
        with self.assertRaisesRegex(Stop, "turn limit"):
            run(self.args)
        self.args.timeout = -1
        with self.assertRaisesRegex(Stop, "Time limit"):
            run(self.args)
        self.assertFalse(self.orca.events)


class EntryPoint(unittest.TestCase):
    def test_legacy_symlink_dispatches_without_a_key(self):
        with tempfile.TemporaryDirectory() as temp:
            link = Path(temp) / "orca-skydive"
            link.symlink_to(DRIVER.with_name("orca-skydive"))
            test = subprocess.run([sys.executable, str(link), "--terra", "--app", "Calculator", "Test"],
                                  env={"PATH": os.defpath}, capture_output=True, text=True)
            self.assertEqual(test.returncode, 1)
            self.assertIn("OPENAI_API_KEY", json.loads(test.stdout)["reason"])
