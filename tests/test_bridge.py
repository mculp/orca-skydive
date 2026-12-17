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


def snapshot(prompt="", working=False, window=7):
    field = FIELD.format(" " + prompt if prompt else "")
    tree = [
        "0 system dialog Skydive Launcher",
        "1 text Control computer",
        "2 scroll area",
        field,
        "4 button Stop Skydive",
        "5 button Speak to Skydive",
    ]
    if working:
        tree.append("6 container Working")
    if prompt:
        tree.append(f"The focused UI element is {field}.")
    return {
        "window": {"id": window, "title": "Skydive Launcher"},
        "treeText": "\n".join(tree),
        "elementCount": len(tree),
    }


class Handoff(unittest.TestCase):
    def setUp(self):
        self.call = Mock()
        self.output = io.StringIO()
        self.args = SimpleNamespace(status=False, prompt=PROMPT, draft=False, timeout=120)
        for ctx in (patch.dict(run.__globals__, call=self.call),
                    patch("time.sleep"), redirect_stdout(self.output)):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    def states(self):
        return [json.loads(line)["state"] for line in self.output.getvalue().splitlines()]

    def actions(self):
        return [args[0] for args, _ in self.call.call_args_list if args]

    def test_working_then_idle(self):
        self.call.side_effect = [snapshot(), snapshot(), snapshot(), snapshot(PROMPT),
                                 snapshot(PROMPT), snapshot(working=True), snapshot()]
        run(self.args)
        self.assertEqual(self.actions(), ["click", "type-text", "press-key"])
        self.assertEqual(self.states(), ["submitting", "working", "returned_to_idle"])
        self.assertEqual(json.loads(self.output.getvalue().splitlines()[-1])["outcome"],
                         "unverified")

    def test_draft_never_submits(self):
        self.args.draft = True
        self.call.side_effect = [snapshot(), snapshot(), snapshot(), snapshot(PROMPT),
                                 snapshot(PROMPT)]
        run(self.args)
        self.assertEqual(self.actions(), ["click", "type-text"])
        self.assertEqual(self.states(), ["draft_verified"])

    def test_existing_draft_and_active_task_are_left_alone(self):
        for state in (snapshot("Existing draft"), snapshot(working=True)):
            self.call.return_value = state
            with self.assertRaisesRegex(RuntimeError, "No text sent"):
                run(self.args)
            self.assertEqual(self.actions(), [])

    def test_mismatch_never_submits(self):
        for state in (snapshot("Other text"), snapshot(PROMPT, window=8)):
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
        self.call.assert_called_once_with()
