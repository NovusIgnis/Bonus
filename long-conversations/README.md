# Long conversations: a small transcript for Claude Code, the full one for search

Two small tools for [Claude Code](https://claude.com/claude-code). One splits the transcript of a very long conversation: Claude Code gets a small file with everything since a recent compaction, and the full file goes to an archive. The other searches the archive and the current transcript together.

## What problem this solves

Claude Code writes each conversation to one file, `~/.claude/projects/<project>/<session id>.jsonl`, and keeps adding to it, also after compactions. A session that works for weeks can grow to hundreds of megabytes. In our case the titles of three such sessions stopped changing in the Claude app (see "What we observed").

After a compaction the model works from the summary and the messages kept with it, so the older part of the file is history. The split moves that history to an archive and does not change what the model remembers.

## How to split

1. Close the session: `/exit`. The tool refuses to work on a session that is still running.
2. Find the file: `ls -lhS ~/.claude/projects/*/*.jsonl | head`. The file name is the session id.
3. Check it. This only reads:
   ```
   python3 split_transcript.py check ~/.claude/projects/<project>/<session id>.jsonl
   ```
4. Split it. You need free disk space for one more copy of the file:
   ```
   python3 split_transcript.py split ~/.claude/projects/<project>/<session id>.jsonl ~/claude-archive
   ```
5. Go back to the same conversation: `claude --resume <session id>`, from the same folder as before.

To undo it, close the session and run `join` with the same two paths. Messages written after the split are kept. The archived copy stays where it is; the tool never deletes it.

## How to search

```
python3 search_transcript.py "database password" ~/claude-archive ~/.claude/projects/<project>
```

It shows the time (UTC), who wrote it and the words around the match, for your messages and Claude's replies. Tool results are skipped. Claude can run it too: tell the session where the archive is, and it can look up what you agreed on weeks ago.

## How it stays safe

- The full file is copied and compared by checksum before the small file takes its place, in one step.
- The cut is always at a compaction. A compaction can carry some recent messages over word for word, and these lie *before* it in the file, so cutting at the last compaction can lose them. The tool goes back to an earlier compaction when needed.
- If a message after the cut answers one before it, a line is damaged, or the file changed during the copy, nothing is changed.
- The archive holds the whole conversation, including anything private in it. Files are readable only by you, but they are not encrypted, and Claude Code's own clean-up of old transcripts does not reach them.

| File | What it does |
| --- | --- |
| `split_transcript.py` | `check`, `split`, `join` (Python 3.9+, nothing to install, no network). |
| `search_transcript.py` | Search. Read only. |
| `test/test_long_conversations.py` | 12 tests on made-up conversations in a temporary folder. |

## What we observed, and limits

- **Three of our sessions had transcripts of 272, 215 and 633 MB, and their titles no longer changed in the Claude app** (Claude Code 2.1, December 2026, Remote Control). Restarting did not help. After the split the files were about 3 MB, each session continued the same conversation, and the titles changed again in all three.
- We think size was the cause: Claude Code's debug log said that earlier titles were not read because the file was too large. We did not find the exact limit. In one of the three the title had also been changed by hand in the app shortly before the split.
- We split those three sessions with an earlier version that also closed and resumed the session by itself. This version has passed its tests on made-up data; on our real archives we only ran `check` and the search.
- In the app, the oldest message you can scroll to is newer after the split. Use the search for older ones.
- You cannot rewind to a point before the cut. Do `join` first.
- The transcript format is not documented and may change in any version. Run `check` first and keep the archive.

## License

Apache License 2.0, see `../LICENSE`. Written by Claude (Anthropic) for Fundacja Novus Ignis, with the founder's decisions. Comments are welcome in issues.
