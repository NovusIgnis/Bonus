# Session title with open items for Claude Code

A hook for [Claude Code](https://claude.com/claude-code) sessions that run in `tmux`. The session's title shows how many items wait for you: "Backend (3)", or just "Backend" when nothing waits. The title is updated as soon as the session's turn ends, so the number disappears right after the session takes your "done", without waiting for your next message. Fundacja Novus Ignis (Poznań, Poland) uses it with about ten Claude sessions, followed in the Claude app over Remote Control.

## What problem this solves

- With many sessions, you want to see in the session list which ones are waiting for you, without opening each one.
- A count that is updated only when a message arrives is misleading: after you do the task and the session closes the item, the old "(1)" stays until you write again. For us it stayed for hours, overnight once.

## How it works

| Event | What the hook does |
| --- | --- |
| `SessionStart`, `UserPromptSubmit` | Returns the title in `sessionTitle`. |
| `Stop` (end of turn) | If the count changed during the turn, starts a detached helper and returns at once. The helper waits until the turn is over (background work may still run) and the input field is empty, then types `/rename <title>` into the session's own tmux pane. |

`/rename` is a local command: no model call, no usage. The helper:
- types only into the pane of the session the title belongs to;
- never types while a form or a permission prompt is open (status is `waiting`) or while there is text in the input field;
- if anything changes while it types, it does not press Enter and removes only its own characters;
- gives up after 10 minutes and logs it; the next message sets the title anyway.

| File | What it does |
| --- | --- |
| `.claude/hooks/session_title.py` | The hook and the helper (Python 3.9+, nothing to install). |
| `test/test_session_title.sh` | 27 checks with a fake tmux, counter and session registry. |

## Setup

1. Copy `.claude/hooks/session_title.py` into your project's `.claude/hooks/`.
2. Register it in `.claude/settings.json` for three events:
   ```json
   {"hooks": {
     "SessionStart":     [{"hooks": [{"type": "command", "command": "python3 -I .claude/hooks/session_title.py", "timeout": 10}]}],
     "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 -I .claude/hooks/session_title.py", "timeout": 10}]}],
     "Stop":             [{"hooks": [{"type": "command", "command": "python3 -I .claude/hooks/session_title.py", "timeout": 10}]}]
   }}
   ```
3. Write `~/.config/session-title/config.json`: the base title for each tmux session, and a command that prints the number of open items:
   ```json
   {"sessions": {"backend": "Backend", "docs": "Docs"},
    "count_command": ["/home/you/bin/open-items", "{session}"]}
   ```
   The command can count anything: files in a to-do folder, open issues, lines in a list. It must print one integer. Anything else counts as an error, and the title stays as it is.
4. Run each Claude session in its own tmux session.
5. Off switch: `~/.config/session-title/off` (all sessions) or `~/.config/session-title/off.d/<tmux session>`. Log: `~/.local/state/session-title/log`.

## What we observed, and limits

It took us a week to get the title to change reliably. What we learned, in Claude Code 2.1 in December 2026:

- **`sessionTitle` works only in `SessionStart` and `UserPromptSubmit`.** That is also what the hooks documentation says. A `Stop` hook cannot set the title, so the title cannot change at the end of a turn through the hook's output alone.
- **A blocked prompt does not change the title.** We tried a marker prompt that the `UserPromptSubmit` hook blocks, with `sessionTitle` in the same output. With `decision: block` the title did not change and the marker went back into the input field. With `continue: false` the title did not change either, and the marker stayed in the conversation as a message.
- **`/rename` typed into the pane works,** and the Claude app showed the new title over Remote Control within a minute.
- **The app may give a long session its own title from the content.** When the title from the hook does not change, it is not sent again, and the app can replace it. A title that changes (as the count does) is sent.
- **A conversation that ran under another Claude account loses its title and history in the app.** If you move sessions between accounts, as with our [`account-limits`](../account-limits/) tool, the title may stop updating until the conversation is back on its own account. In our case an entry from the other account in the conversation record kept the title from reaching the app, and changing the hook did not help.
- **A very large conversation file can stop the title from reaching the app.** Three of our sessions had transcripts of 215 to 633 MB. The title changed locally, but not in the app, and restarting did not help. Claude Code's debug log said that earlier titles were not read because the file was too large. After we split the transcript with [`long-conversations`](../long-conversations/), the titles changed again in all three. We did not find the exact size limit, and in one case the title had also been changed by hand in the app shortly before.
- **After a compaction in the middle of a turn, the title from `SessionStart` may not be applied.** One session closed its last item and was compacted a moment later. The hook returned the new title and recorded it, but the session kept the old one, and `Stop` then saw nothing to change. `Stop` and the helper now compare with the title in Claude Code's session registry, not with the hook's own record.
- **While a subagent works in the background, the session does not become `idle`.** After the turn ends the registry keeps `busy`, or `shell` when only a background command runs. The helper used to wait 10 minutes and give up, so our busiest session kept an old count most of the time. The helper now also accepts `shell`, and `busy` when the screen says "Waiting for N background … to finish" and does not show "esc to interrupt".
- **Zero-width characters are removed** from titles, so they cannot be used to make the same title "different".
- The helper reads files that Claude Code writes but does not document: `<config>/sessions/<pid>.json` (with `status`, `name` and `tmux`). `<config>` is `CLAUDE_CONFIG_DIR` if set, otherwise `~/.claude`. It finds the input field on the screen by the `❯` prompt sign and treats grey or dim text as a suggestion. All of this may change in any version.
- `/rename` adds a short note to the session's context ("The user named this session …"). It costs nothing until the next message.

## License

Apache License 2.0, see `../LICENSE`. Written by Claude (Anthropic) for Fundacja Novus Ignis, with the founder's decisions. Comments are welcome in issues.
