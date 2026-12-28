#!/usr/bin/env python3
"""Search what you and Claude wrote, in the current transcript and in the archive made by split_transcript.py.

  search_transcript.py "<words>" <transcript.jsonl or folder> [more files or folders] [--max 10]

Read only. Tool results are skipped. A message that is in several files is shown once. Times are UTC."""
import argparse, json, sys
from pathlib import Path


def text_of(message):
    c = (message or {}).get('content') if isinstance(message, dict) else None
    if isinstance(c, str):
        return c
    return ' '.join(b.get('text') or '' for b in c or [] if isinstance(b, dict) and b.get('type') == 'text')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('words'); p.add_argument('places', nargs='+', type=Path); p.add_argument('--max', type=int, default=10)
    a = p.parse_args(); words = ' '.join(a.words.lower().split())
    if not words:
        p.error('give at least one word')
    files = []
    for place in a.places:
        if not place.exists():
            p.error(f'no such file or folder: {place}')
        files += sorted(place.rglob('*.jsonl')) if place.is_dir() else [place]
    seen, hits, oldest, broken = set(), [], None, 0
    for path in files:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                if '"user"' not in line and '"assistant"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    broken += 1; continue
                if not isinstance(d, dict) or d.get('type') not in ('user', 'assistant') or d.get('isCompactSummary') or d.get('uuid') in seen:
                    continue
                if d.get('uuid'):
                    seen.add(d['uuid'])
                t, when = ' '.join(text_of(d.get('message')).split()), d.get('timestamp') or ''
                if not t:
                    continue
                if when and (oldest is None or when < oldest):
                    oldest = when
                k = t.lower().find(words)
                if k >= 0:
                    hits.append((when[:16], 'you' if d['type'] == 'user' else 'Claude', t[max(0, k - 80):k + 160]))
    hits.sort()
    print(f'{len(hits)} found in {len(files)} files; oldest message {oldest or "unknown"}' + (f'; {broken} unreadable lines skipped' if broken else ''))
    for h in hits[:max(a.max, 0)]:
        print(' | '.join(h))
    return 0 if hits else 1


if __name__ == '__main__':
    sys.exit(main())
