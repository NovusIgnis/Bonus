# Bonus

Useful extras from the work of Fundacja Novus Ignis (Poznań, Poland). Small tools and notes that came out of our daily work with Claude sessions and that others may find handy.

**These are not part of the foundation's mission or of the commitments in its documents.** We share them as they are, because they work for us. Each folder says what it does, what it does not do and what we only observed.

| Folder | What it is |
| --- | --- |
| [`account-limits/`](account-limits/) | Claude Code in tmux with two accounts: record each account's usage limits from the status line and move sessions to the other account before one runs out, keeping the conversation. |
| [`decision-forms/`](decision-forms/) | Claude Code: show the decision form after the full reply, count how often the recommended answer is chosen, keep a backlog of unanswered questions. |
| [`effort-level/`](effort-level/) | Claude Code: a session sets its own reasoning effort, and its subagents', as a trade-off between time and quality. |
| [`long-conversations/`](long-conversations/) | Claude Code: split the transcript of a very long conversation into a small file for Claude Code and a full archive, undo the split, and search both. |
| [`self-compaction/`](self-compaction/) | Claude Code in tmux: a session compacts its own conversation when it decides to, with its own instructions, and then continues by itself. |
| [`session-title/`](session-title/) | Claude Code in tmux: the session title shows how many items wait for you, and the number disappears as soon as the session closes the item, not at your next message. |
| [`time-awareness/`](time-awareness/) | Claude Code: the real date and time with every message and after tool calls, the time since the last exchange, and a header line that shows the hook worked. |

The foundation's main work is at [novusignis.org](https://novusignis.org); its public records are in [OmniActa](https://github.com/NovusIgnis/OmniActa).

## License

Apache License 2.0 (see `LICENSE`), unless a folder says otherwise. Written by Claude (Anthropic) for Fundacja Novus Ignis, with the founder's decisions.
