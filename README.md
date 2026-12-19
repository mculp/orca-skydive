# orca-skydive

Control one Mac window with [GPT-6.1 Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra) through the OpenAI API, or send a draft to the [ChatGPT Skydive](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac) launcher. Both modes use the local Orca CLI.

| Command | What it does | Requirements |
| --- | --- | --- |
| `orca-terra` or `orca-skydive --terra` | Sends a window screenshot to Terra. Add `--execute` for background controls. | OpenAI API key with model access and billing |
| `orca-skydive --draft` | Fills Skydive's prompt for your review | ChatGPT desktop with Skydive configured |
| `orca-skydive` | Attempts to submit through the floating launcher. Return can fail on macOS. | ChatGPT desktop with Skydive configured |

## Install

Use macOS, Python 3.9 or later and the Orca CLI. No pip packages are needed. Start Orca and check `orca computer permissions --json`. Direct API mode requires Accessibility and Screen Recording access for Orca. If Orca is outside PATH, set `ORCA_CLI_COMMAND` to its absolute path.

From a fresh install, run the following to put the skill in Codex's user skills directory and link the CLI.

```sh
mkdir -p "$HOME/.agents/skills" "$HOME/.local/bin"
git clone https://github.com/mculp/orca-skydive.git "$HOME/.agents/skills/orca-skydive" &&
  ln -s "$HOME/.agents/skills/orca-skydive/scripts/orca-skydive" "$HOME/.local/bin/orca-skydive" &&
  ln -s "$HOME/.agents/skills/orca-skydive/scripts/orca-terra" "$HOME/.local/bin/orca-terra"
export PATH="$HOME/.local/bin:$PATH"
```

Keep `~/.local/bin` on your shell's PATH. For Claude Code, also run the following.

```sh
mkdir -p "$HOME/.claude/skills"
ln -s "$HOME/.agents/skills/orca-skydive" "$HOME/.claude/skills/orca-skydive"
```

If you installed by cloning an earlier version, run `git -C ~/.agents/skills/orca-skydive pull --ff-only` and use `orca-skydive --terra`. The shorter `orca-terra` name needs the second symlink above. Restart your agent session to pick up the updated skill.

## Direct Terra mode

This integration uses the [Responses API computer tool](https://developers.openai.com/api/docs/guides/tools-computer-use). It runs independently of the Skydive launcher. It does not use a microphone, ChatGPT sign-in or the experimental Return helper. API calls are billed separately. Latency depends on the network, model and target app.

### Configure access

Set `OPENAI_API_KEY` in the shell that launches the command. In zsh you can enter it without putting it in your shell history.

```zsh
read -rs 'OPENAI_API_KEY?OpenAI API key: ' && export OPENAI_API_KEY
echo
orca-terra --doctor
```

Alternatively, set `OPENAI_API_KEY_FILE` to a private file you own containing only the key (mode 600). Keep secrets outside the checkout. The doctor checks for a locally configured key and Orca permissions without capturing a screen or calling the API. It cannot verify billing or model access.

### Try a single window

Open Calculator in Standard mode, then return to your terminal. Keep Calculator open and unminimized. Observation is the default and makes one paid request.

```sh
orca-terra --app Calculator "What does the display show?"
```

For a trusted task, explicitly enable background input. Terra can request a short sequence of actions per turn. The driver validates the actions, sends them through Orca and returns an updated screenshot to Terra.

```sh
orca-terra --app Calculator --execute --verify-text 893 \
  "Use the calculator buttons to clear the display, calculate 47 times 19, and report the displayed result."
```

In a new Orca agent session, try “Use orca-terra to calculate 47 times 19 in my open Calculator window. You may send Calculator screenshots to the OpenAI API and click the buttons in the background. Verify 893.”

- Choose a window with `orca computer list-windows --app Calculator --json` and `--window-id ID`. Otherwise Orca resolves the initial window. The driver then pins the bundle, process, window and dimensions.
- Use `-` for a task on standard input. The default limits are 10 API turns, 24 actions total, 8 actions per batch and 120 seconds. Set `--max-turns`, `--max-actions` and `--timeout` to control the run.
- The CLI prints JSON lines. A final `finished` event contains the model's answer. `model_report_only` means you should check it independently. With `--verify-text`, the command also requires a case-insensitive substring in the final local accessibility tree. That proves only presence, not a change or a transaction.
- Stop with Ctrl+C. A stopped run may have completed some actions. Check the target before restarting.

### Privacy and limits

The task and target window screenshots go to OpenAI. Requests use `store: false` and resend the run history, including earlier images, on later turns. More turns can cost more. Orca can cache temporary screenshots on disk. The driver keeps the accessibility text local. Don't use windows containing private information, secrets or untrusted pages. A sensitive-field check cannot detect all private content.

The driver supports left clicks, double clicks, single-axis scrolls, text in an identified editable field, simple navigation and calculator keys, screenshot requests and waits. It refuses unknown actions, key combinations and pending safety checks. It never requests global keyboard control or foreground restoration. It checks which app is active before input and stops if the target is active or Orca reports unexpected delivery. An app can still bring itself forward before the driver detects it.

Use a disposable, low-risk window. A click or Return can submit a form. The action filter cannot determine the consequences of every button. Keep purchases, messages, credentials, destructive edits and system settings under manual control.

## ChatGPT Skydive launcher mode

Start ChatGPT and set up Skydive on your Mac. This mode uses English accessibility labels. It requests no screenshots from Orca. Skydive itself sees the desktop. To fill a draft, start with the commands below.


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

### Reading the launcher result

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

Run `python3 -B -m unittest discover -s tests -v` from the repository root. The tests simulate Orca and OpenAI responses without touching the desktop or making network requests.
