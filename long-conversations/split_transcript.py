#!/usr/bin/env python3
"""Give Claude Code a small transcript again, and keep the full one in an archive.

  split_transcript.py check <transcript.jsonl>                  read only: sizes, and whether a cut is safe
  split_transcript.py split <transcript.jsonl> <archive folder>  archive the full file, leave the part since a recent compaction
  split_transcript.py join  <transcript.jsonl> <archive folder>  undo the last split; messages written since then are kept

Close the session first. Python 3.9+, nothing to install, no network."""
import hashlib, json, os, sys, time
from pathlib import Path


def fail(text):
    raise SystemExit(f'Nothing changed: {text}')


def cut(path):
    """Return (offset, size). The cut is at a compaction boundary that is early enough to keep every message the last
    compaction carried over word for word: those messages lie BEFORE the last boundary in the file."""
    offset, bounds, where = 0, [], {}
    with open(path, 'rb') as f:
        for number, line in enumerate(f, 1):
            try:
                d = json.loads(line)
            except ValueError:
                fail(f'line {number} is not valid JSON')
            if d.get('uuid'):
                where.setdefault(d['uuid'], offset)
            if d.get('subtype') == 'compact_boundary':
                bounds.append((offset, d.get('compactMetadata') or {}))
            offset += len(line)
    if not bounds:
        fail('the conversation was never compacted, so there is no safe place to cut')
    last, meta = bounds[-1]
    kept = [v for v in (meta.get('preservedSegment') or {}).values() if isinstance(v, str)]
    messages = meta.get('preservedMessages')
    kept += (messages.get('uuids') or []) if isinstance(messages, dict) else []
    if any(u not in where for u in kept):
        fail('the last compaction refers to messages that are not in this file')
    first = min([where[u] for u in kept] + [last])
    start = max([o for o, _ in bounds if o <= first], default=0)
    if start == 0:
        fail('there is nothing before the part that must stay')
    seen = set()
    with open(path, 'rb') as f:
        f.seek(start)
        for line in f:
            d = json.loads(line)
            if d.get('uuid'):
                if d.get('parentUuid') and d['parentUuid'] not in seen:
                    fail('a message after the cut answers a message before it')
                seen.add(d['uuid'])
    return start, offset


def closed(path):
    """Refuse while a running session uses this transcript."""
    home = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
    for folder in {home, path.parent.parent.parent}:
        for entry in folder.glob('sessions/*.json'):
            try:
                d = json.loads(entry.read_text())
                if d.get('sessionId') == path.stem:
                    os.kill(int(d.get('pid') or entry.stem), 0)
                    fail(f'the session is still running (process {d.get("pid") or entry.stem}); close it first')
            except (ValueError, OSError):
                continue
    if time.time() - path.stat().st_mtime < 5:
        fail('the file changed a moment ago; close the session and try again')


def copy(source, target, start=0, end=None):
    """Copy bytes to a new private file, make sure they are on disk, and return their checksum."""
    h, left = hashlib.sha256(), (end if end is not None else source.stat().st_size) - start
    with open(source, 'rb') as f, os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as g:
        f.seek(start)
        while left > 0:
            block = f.read(min(1 << 20, left))
            if not block:
                raise OSError(f'{source} ended too early')
            g.write(block); h.update(block); left -= len(block)
        g.flush(); os.fsync(g.fileno())
    return h.hexdigest()


def digest(path, start=0, size=None):
    h, left = hashlib.sha256(), size if size is not None else path.stat().st_size - start
    with open(path, 'rb') as f:
        f.seek(start)
        while left > 0:
            block = f.read(min(1 << 20, left))
            if not block:
                break
            h.update(block); left -= len(block)
    return h.hexdigest()


def split(path, archive):
    closed(path)
    start, size = cut(path)
    stamp = time.strftime('%Y-%m-%d-%H%M%S')
    folder = archive / path.stem / stamp
    full, small = folder / 'full.jsonl', path.with_name(path.name + '.split')
    try:
        folder.mkdir(parents=True, mode=0o700)
        if copy(path, full) != digest(full):
            raise OSError('the archived copy differs from the original')
        copy(full, small, start)
        (folder / 'split.json').write_text(json.dumps({'transcript': str(path), 'cut_at': start, 'size': size}) + '\n')
        if path.stat().st_size != size or digest(path) != digest(full):
            raise OSError('the transcript changed during the copy')
        os.replace(small, path)
    except OSError as e:
        small.unlink(missing_ok=True)
        fail(f'{e}. An unfinished copy may be in {folder}')
    print(f'{size / 1e6:.1f} MB -> {(size - start) / 1e6:.1f} MB. Full conversation: {full}')


def join(path, archive):
    closed(path)
    done = sorted((archive / path.stem).glob('*/split.json'))
    if not done:
        fail(f'no split of this conversation in {archive}')
    full, note = done[-1].parent / 'full.jsonl', json.loads(done[-1].read_text())
    start, tail = note['cut_at'], note['size'] - note['cut_at']
    if full.stat().st_size != note['size'] or path.stat().st_size < tail or digest(path, 0, tail) != digest(full, start):
        fail('the current transcript does not continue the archived one')
    whole = path.with_name(path.name + '.split')
    try:
        copy(full, whole, 0, start)
        with open(path, 'rb') as f, open(whole, 'ab') as g:
            for block in iter(lambda: f.read(1 << 20), b''):
                g.write(block)
            g.flush(); os.fsync(g.fileno())
        os.replace(whole, path)
        done[-1].rename(done[-1].with_name('split.undone.json'))
    except OSError as e:
        whole.unlink(missing_ok=True)
        fail(str(e))
    print(f'Joined: {path.stat().st_size / 1e6:.1f} MB. The archived copy stays in {full.parent}')


def main(a):
    if len(a) == 2 and a[0] == 'check':
        start, size = cut(Path(a[1]).resolve(strict=True))
        print(f'Safe to cut: {size / 1e6:.1f} MB -> {(size - start) / 1e6:.1f} MB. Nothing changed.')
    elif len(a) == 3 and a[0] in ('split', 'join'):
        {'split': split, 'join': join}[a[0]](Path(a[1]).resolve(strict=True), Path(a[2]).expanduser().resolve())
    else:
        print(__doc__); return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except FileNotFoundError as e:
        fail(f'no such file: {e.filename}')
