"""Exercise the handoff against synthetic Orca accessibility snapshots."""

import io
import json
import runpy
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

bridge = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/orca-skydive"))
run = bridge["run"]
PROMPT = "Calculate 47 times 19."
FIELD = "3 text entry area (settable) Instructions{}, Placeholder: Control computer"


def snapshot(prompt="", working=False, window=7, hover=False, focused=False):
    field = FIELD.format(" " + prompt if prompt else "")
    tree = [
        "0 system dialog Skydive Launcher",
        "2 scroll area",
        "\t\t" + field,
        "4 button Stop Skydive",
        "5 button Speak to Skydive",
    ]
    if not prompt:
        tree.insert(1, "1 text Control computer")
    if hover:
        tree.append("6 button Stop and hide composer")
    if working:
        tree.append("7 container Working")
    footer = f"The focused UI element is {field}." if focused else "No UI element is currently focused."
    return {
        "window": {"id": window, "title": "Skydive Launcher"},
        "treeText": "\n".join([*tree, "", footer]),
        "elementCount": len(tree),
        "focusedElementId": 3 if focused else None,
    }


class Handoff(unittest.TestCase):
    def setUp(self):
        self.call = Mock()
        self.output = io.StringIO()
        self.args = SimpleNamespace(status=False, prompt=PROMPT, draft=False, timeout=120,
                                    foreground=False)
        for ctx in (patch.dict(run.__globals__, call=self.call),
                    patch("time.sleep"), redirect_stdout(self.output)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    def states(self):
        return [json.loads(line)["state"] for line in self.output.getvalue().splitlines()]

    def actions(self):
        return [args[0] for args, _ in self.call.call_args_list if args]

    def test_working_then_idle(self):
        self.call.side_effect = [snapshot(), snapshot(hover=True), snapshot(hover=True),
                                 snapshot(PROMPT), snapshot(PROMPT), snapshot(working=True),
                                 snapshot(hover=True)]
        run(self.args)
        self.assertEqual(self.actions(), ["click", "type-text", "press-key"])
        self.assertEqual(self.states(), ["submitting", "working", "returned_to_idle"])
        self.assertEqual(json.loads(self.output.getvalue().splitlines()[-1])["outcome"],
                         "unverified")

    def test_idle_uses_the_controls_even_with_hover_chrome(self):
        state = snapshot(hover=True)
        self.assertEqual(bridge["status"](state), "idle")
        del state["elementCount"]
        state["treeText"] = state["treeText"].replace("1 text Control computer", "11 image")
        self.assertEqual(bridge["status"](state), "idle")
        self.assertEqual(bridge["status"](snapshot(working=True, hover=True)), "working")

    def test_incomplete_or_ambiguous_tree_is_not_idle(self):
        for state in (dict(snapshot(), treeDiff=True),
                      dict(snapshot(), truncation={"truncated": True}),
                      dict(snapshot(), disabledElementIndexes=[3]),
                      dict(snapshot(), treeText=snapshot()["treeText"] + "\n10 button Retry"),
                      dict(snapshot(), window={"title": "Another panel"}),
                      dict(snapshot(), treeText=snapshot()["treeText"] + "\n" + FIELD.format("")),
                      dict(snapshot(), treeText=snapshot()["treeText"].replace("Speak to Skydive", "Retry"))):
            self.assertNotEqual(bridge["status"](state), "idle")

    def test_draft_never_submits(self):
        self.args.draft = True
        self.call.side_effect = [snapshot(hover=True), snapshot(PROMPT), snapshot(PROMPT)]
        run(self.args)
        self.assertEqual(self.actions(), ["type-text"])
        self.assertEqual(self.states(), ["draft_verified"])

    def test_recheck_before_typing(self):
        for state in (snapshot("Other text"), snapshot(window=8), snapshot(working=True)):
            self.call.reset_mock()
            self.call.side_effect = [snapshot(), snapshot(), state]
            with self.assertRaisesRegex(RuntimeError, "before typing"):
                run(self.args)
            self.assertEqual(self.actions(), ["click"])

    def test_never_retry_return_or_infer_success_from_idle(self):
        for after in (snapshot(PROMPT), snapshot()):
            self.call.reset_mock()
            self.call.side_effect = [snapshot(), snapshot(), snapshot(), snapshot(PROMPT),
                                     snapshot(PROMPT), after]
            with patch("time.monotonic", side_effect=[0, 7]):
                with self.assertRaisesRegex(RuntimeError, "Inspect"):
                    run(self.args)
            self.assertEqual(self.actions().count("press-key"), 1)
            self.assertNotIn("returned_to_idle", self.states())

    def test_foreground_refusal_does_not_retry(self):
        self.args.foreground = True
        self.call.side_effect = [snapshot(), snapshot(), snapshot(), snapshot(PROMPT),
                                 snapshot(PROMPT), RuntimeError("window_not_focused")]
        with self.assertRaisesRegex(RuntimeError, "Inspect the draft"):
            run(self.args)
        self.assertEqual(self.actions(), ["click", "type-text", "press-key"])
        self.assertEqual(self.states(), ["submitting"])

    def test_field_matches_exact_text_even_when_prompt_looks_like_ui(self):
        self.args.draft = True
        self.args.prompt = "Example: container Working, Placeholder: Control computer [a+b]?"
        typed = snapshot(self.args.prompt, focused=True)
        self.call.side_effect = [snapshot(), typed, typed]
        run(self.args)
        self.assertEqual(self.states(), ["draft_verified"])

    def test_existing_draft_and_active_task_are_left_alone(self):
        for state in (snapshot("Existing draft"), snapshot(working=True)):
            self.call.return_value = state
            with self.assertRaisesRegex(RuntimeError, "No text sent"):
                run(self.args)
            self.assertEqual(self.actions(), [])

    def test_mismatch_never_submits(self):
        stale = snapshot("Other text")
        stale["treeText"] += "\nThe focused UI element is " + FIELD.format(" " + PROMPT) + "."
        for state in (snapshot("Other text"), snapshot(PROMPT, window=8), stale,
                      snapshot(PROMPT, working=True), snapshot(PROMPT[:-1])):
            self.call.side_effect = [snapshot(), snapshot(), snapshot(), snapshot(PROMPT), state]
            with self.assertRaisesRegex(RuntimeError, "Return was not pressed"):
                run(self.args)
            self.assertNotIn("press-key", self.actions())

    def test_multiline_prompt_is_rejected_before_ui_access(self):
        self.args.prompt = "First\nSecond"
        with self.assertRaisesRegex(RuntimeError, "one printable line"):
            run(self.args)
        self.call.assert_not_called()

    def test_status_does_not_open_launcher(self):
        self.args.status = True
        self.call.side_effect = RuntimeError("window_not_found")
        with self.assertRaisesRegex(RuntimeError, "Launcher unavailable"):
            run(self.args)
        self.call.assert_called_once_with(wid=None)


class OrcaCommand(unittest.TestCase):
    """Check the actual CLI arguments at the subprocess boundary."""

    @staticmethod
    def result(state, app=bridge["sky"]):
        s = dict(state, app={"bundleId": app})
        return SimpleNamespace(stdout=json.dumps({"ok": True, "result": {"snapshot": s}}))

    def test_pinned_windows_and_full_action_trees(self):
        fresh = snapshot(hover=True)
        fresh["treeText"] = fresh["treeText"].replace("3 text entry", "23 text entry")
        for foreground in (False, True):
            args = SimpleNamespace(status=False, draft=False, prompt=PROMPT,
                                   foreground=foreground, timeout=10)
            states = [snapshot(), snapshot(hover=True), fresh, snapshot(PROMPT),
                      snapshot(PROMPT), snapshot(working=True), snapshot(hover=True)]
            with patch("subprocess.run", side_effect=list(map(self.result, states))) as sub, \
                    patch("time.sleep"), redirect_stdout(io.StringIO()):
                run(args)
            for index, (args, kwargs) in enumerate(sub.call_args_list):
                cmd = args[0]
                if index > 0:
                    self.assertEqual(cmd[cmd.index("--window-id") + 1], "7")
                self.assertEqual("--full-tree" in cmd, cmd[2] != "get-app-state")
                self.assertEqual("--restore-window" in cmd, foreground and cmd[2] in ("click", "press-key"))
                if cmd[2] == "type-text":
                    self.assertEqual(cmd[cmd.index("--element-index") + 1], "23")
                    self.assertIn("--text-stdin", cmd)
                    self.assertEqual(kwargs["input"], PROMPT)

    def test_sidebar_click_uses_chatgpt_window(self):
        sidebar = {"window": {"id": 42}, "treeText": "  15 button Open Skydive"}
        chat = self.result(sidebar, bridge["chat"])
        with patch("subprocess.run", side_effect=[RuntimeError("window_not_found"), chat,
                                                 chat, self.result(snapshot())]) as sub:
            bridge["launcher"](True)
        cmd = sub.call_args_list[2][0][0]
        self.assertEqual(cmd[2], "click")
        self.assertEqual(cmd[cmd.index("--window-id") + 1], "42")
        self.assertIn("--full-tree", cmd)
