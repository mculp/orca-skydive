# orca-skydive

Give an Orca agent a way to send one task to [ChatGPT Skydive](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac) on your Mac.

```sh
orca-skydive "In Calculator, calculate 47 times 19 and leave the result visible."
```

The command uses Orca's local accessibility controls to open the Skydive launcher, type your request, verify the exact text in the Instructions field, and press Return. It watches for Skydive to start working and return to idle. The [agent skill](SKILL.md) tells the calling agent to check the result in the target app. In this example, Calculator should show **893**.

## Set up

- Use a Mac with Python 3, the Orca CLI, and the ChatGPT desktop app. The bridge uses English accessibility labels.
- Run Orca and ChatGPT. Set up Skydive in ChatGPT and try a typed request manually first.
- Run `orca computer permissions --json` to check Orca's Accessibility access. The bridge requests no screenshots from Orca. Skydive itself sees the desktop.
- If Orca is installed outside `/usr/local/bin/orca`, set `ORCA_CLI_COMMAND` to the executable's absolute path.

From a fresh install, run the following to put the skill in Codex's user skills directory and link the CLI.

```sh
mkdir -p "$HOME/.agents/skills" "$HOME/.local/bin"
git clone https://github.com/mculp/orca-skydive.git "$HOME/.agents/skills/orca-skydive" &&
  ln -s "$HOME/.agents/skills/orca-skydive/scripts/orca-skydive" "$HOME/.local/bin/orca-skydive"
export PATH="$HOME/.local/bin:$PATH"
```

Keep `~/.local/bin` on your shell's PATH. For Claude Code, also run the following.

```sh
mkdir -p "$HOME/.claude/skills"
ln -s "$HOME/.agents/skills/orca-skydive" "$HOME/.claude/skills/orca-skydive"
```

Start a new agent session in Orca and ask it to “Use orca-skydive to calculate 47 × 19 in Calculator, then verify the display.” You can also run `./scripts/orca-skydive` from a checkout without installing any links.

## Try a draft first

```sh
orca-skydive --draft "In Calculator, calculate 47 times 19."
orca-skydive --status
```

Review the draft in Skydive. Submit or clear it there before sending another task. The bridge refuses to overwrite an existing draft. With the launcher closed, `--status` reports that it's unavailable. A normal or draft request can open it if the ChatGPT sidebar shows **Open Skydive**.

| Option | Behavior |
| --- | --- |
| `--draft` | Write directly to the Instructions field and verify the text. Leave it for review. |
| `--status` | Inspect the launcher without opening it. |
| `--foreground` | Let Orca bring Skydive forward for a new submission. This can move the pointer and take keyboard focus. |
| `--timeout 180` | Observe for up to 180 seconds after submission. The default is 120 seconds. |
| `-` | Read the prompt from standard input. Use one printable line of 1–500 characters. |

## Reading the result

A typical run prints one JSON object per line.

```json
{"state": "submitting"}
{"state": "working"}
{"state": "returned_to_idle", "outcome": "unverified"}
```

**Check the target app before declaring success.** The launcher can return to idle after an error, and the command doesn't capture Skydive's final answer. If the bridge misses the working state within six seconds or times out, inspect the desktop before retrying. Skydive can keep running after the command exits. Use **Stop** in Skydive to interrupt it.

If a draft stays visible after Return, check whether the task started. If the draft is correct and the task hasn't started, you can submit it manually. The command never sends a second Return. For a new task with an empty launcher, you can try `--foreground` if background input failed. macOS can still refuse to focus the floating panel.

Keep the target visible and avoid competing actions on the same desktop. Leave credentials and sensitive decisions to the person at the Mac. This is an unofficial UI integration. Changes to the launcher or Orca's accessibility output can break detection.

## Tests

Run `python3 -B -m unittest discover -s tests -v` from the repository root. The tests simulate Orca responses and never touch the desktop.
