---
name: orca-skydive
description: Use Orca with GPT-6.1 Terra via orca-terra for background macOS window tasks, or hand a draft to the ChatGPT Skydive launcher. Use when the user asks for orca-terra, orca-skydive, or Skydive delegation.
---

# Orca desktop tasks

Choose the mode the user requested. The two routes have different access, billing and privacy boundaries. Never switch routes silently.

## Direct Terra mode

Use `~/.local/bin/orca-skydive --terra` or the adjacent `scripts/orca-terra`. Only use for an authorized target and task. The prompt and screenshots of the chosen window go to the separately billed OpenAI API. Keep passwords, private information, payments, external messages, deletion, system changes and untrusted pages out of this mode.

1. Check `orca-skydive --terra --doctor` for local setup. It makes no API calls. Keep the key in the user's environment or a private file referenced by OPENAI_API_KEY_FILE. Never ask for a pasted secret.
2. Select an already-open window by name or bundle ID. If ambiguous use `orca computer list-windows --app Calculator --json` and add `--window-id ID`. Keep the user's active app in front.
3. For an inspection, omit `--execute`. Only enable it for explicitly authorized low-risk inputs. For example, with permission to interact with Calculator in the background, run

       orca-skydive --terra --app Calculator --execute --verify-text 893 "Click the calculator buttons to clear the display, calculate 47 times 19 and report the display."

4. Check the final JSON. A model report is not proof of success. Verify the result in the target app. The optional text check only confirms that the text is present. If stopped, inspect the target before retrying. Never move focus to recover.

## ChatGPT Skydive mode

Use this route only when the user wants the actual Skydive desktop app. It can see and control the visible desktop. The local Orca and ChatGPT apps must be running with Skydive configured. Specify the target app in a single printable line of at most 500 characters. Use standard input with `-` for variable text.

    orca-skydive --draft "In Calculator, calculate 47 times 19 and leave the result visible."

Use `--status` for the launcher state. Omit `--draft` to attempt submission. A verified draft can remain pending after Return. A working → returned_to_idle transition means the launcher settled. Check the target app before claiming success. Never submit twice. Use `--foreground` only with explicit permission because it can steal focus. Stop with Skydive's Stop button.
