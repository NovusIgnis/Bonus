#!/usr/bin/env python3
"""Tests on made-up conversations in a temporary folder. Run: python3 test/test_long_conversations.py"""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent


class Case(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)
        self.config = Path(self.t.name) / 'config'; self.arch = Path(self.t.name) / 'archive'
        self.file = self.config / 'projects' / 'demo' / 'abc.jsonl'; self.file.parent.mkdir(parents=True); self.n = 0; self.prev = None

    def msg(self, text, kind='user', **more):
        self.n += 1; u = f'u{self.n}'
        d = {'type': kind, 'uuid': u, 'parentUuid': self.prev, 'timestamp': f'2026-01-01T00:{self.n:02d}:00Z', 'message': {'content': text}, **more}
        self.prev = u; return d

    def bound(self, **meta):
        self.n += 1; self.prev = f'u{self.n}'
        return {'type': 'system', 'subtype': 'compact_boundary', 'uuid': self.prev, 'parentUuid': None, 'compactMetadata': meta}

    def write(self, rows):
        self.file.write_bytes(b''.join(json.dumps(r, ensure_ascii=False).encode() + b'\n' for r in rows)); self.age()

    def age(self):
        os.utime(self.file, (time.time() - 60,) * 2)

    def standard(self, **meta):
        rows = [self.msg('first apple'), self.msg('reply', 'assistant'), self.bound(), self.msg('second pear')]
        kept = self.prev
        rows += [self.msg('kept', 'assistant'), self.bound(**(meta or {'preservedMessages': {'uuids': [kept]}})), self.msg('third plum zażółć')]
        self.write(rows); return rows

    def run_tool(self, tool, *a):
        return subprocess.run([sys.executable, '-I', str(HERE / tool), *map(str, a)], capture_output=True, text=True,
                              env={**os.environ, 'CLAUDE_CONFIG_DIR': str(self.config)})

    def split(self): return self.run_tool('split_transcript.py', 'split', self.file, self.arch)
    def join(self): return self.run_tool('split_transcript.py', 'join', self.file, self.arch)

    def refused(self, r, word):
        before = self.before
        self.assertNotEqual(r.returncode, 0); self.assertIn('Nothing changed', r.stderr); self.assertIn(word, r.stderr)
        self.assertEqual(self.file.read_bytes(), before); self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_check_changes_nothing(self):
        self.standard(); b = self.file.read_bytes(); r = self.run_tool('split_transcript.py', 'check', self.file)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(self.file.read_bytes(), b); self.assertFalse(self.arch.exists())

    def test_split_keeps_carried_over_messages(self):
        self.standard(); b = self.file.read_bytes(); r = self.split(); self.assertEqual(r.returncode, 0, r.stderr)
        full = next(self.arch.rglob('full.jsonl')); small = self.file.read_bytes()
        self.assertEqual(full.read_bytes(), b); self.assertTrue(b.endswith(small)); self.assertLess(len(small), len(b))
        self.assertIn(b'second pear', small); self.assertNotIn(b'first apple', small)
        self.assertEqual(full.stat().st_mode & 0o777, 0o600); self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_preserved_segment_form(self):
        self.standard(preservedSegment={'headUuid': 'u4', 'tailUuid': 'u5'}); self.assertEqual(self.split().returncode, 0)
        self.assertIn(b'second pear', self.file.read_bytes())

    def test_join_keeps_new_messages(self):
        self.standard(); b = self.file.read_bytes(); self.split(); extra = json.dumps(self.msg('new one')).encode() + b'\n'
        with open(self.file, 'ab') as f: f.write(extra)
        self.age(); r = self.join(); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(self.file.read_bytes(), b + extra)
        self.age(); self.before = self.file.read_bytes(); self.refused(self.join(), 'no split')

    def test_join_refuses_other_content(self):
        self.standard(); self.split(); self.file.write_bytes(self.file.read_bytes().replace(b'plum', b'PLUM')); self.age()
        self.before = self.file.read_bytes(); self.refused(self.join(), 'does not continue')

    def test_running_session_is_refused(self):
        self.standard(); (self.config / 'sessions').mkdir()
        (self.config / 'sessions' / f'{os.getpid()}.json').write_text(json.dumps({'sessionId': 'abc', 'pid': os.getpid()}))
        self.before = self.file.read_bytes(); self.refused(self.split(), 'still running')

    def test_finished_session_is_fine(self):
        p = subprocess.Popen([sys.executable, '-c', '']); p.wait(); self.standard(); (self.config / 'sessions').mkdir()
        (self.config / 'sessions' / f'{p.pid}.json').write_text(json.dumps({'sessionId': 'abc', 'pid': p.pid}))
        self.assertEqual(self.split().returncode, 0)

    def test_fresh_file_is_refused(self):
        self.standard(); os.utime(self.file); self.before = self.file.read_bytes(); self.refused(self.split(), 'a moment ago')

    def test_unsafe_files_are_refused(self):
        for rows, word in (([self.msg('a')], 'never compacted'), ([self.bound(), self.msg('b')], 'nothing before'),
                           ([self.msg('c'), self.bound(preservedMessages={'uuids': ['gone']})], 'not in this file'),
                           ([self.msg('d'), self.bound(), {**self.msg('e'), 'parentUuid': 'u-old'}], 'answers a message before')):
            with self.subTest(word):
                self.write(rows); self.before = self.file.read_bytes(); self.refused(self.split(), word)
        self.file.write_bytes(self.file.read_bytes() + b'{broken\n'); self.age(); self.before = self.file.read_bytes()
        self.refused(self.split(), 'not valid JSON')

    def test_archive_that_cannot_be_written(self):
        self.standard(); self.arch.write_text('a file, not a folder'); b = self.file.read_bytes()
        self.before = b; self.refused(self.split(), 'unfinished copy')

    def test_search_across_archive_once(self):
        self.standard(); self.split()
        r = self.run_tool('search_transcript.py', 'APPLE', self.arch, self.file); self.assertIn('1 found', r.stdout); self.assertIn('| you |', r.stdout)
        r = self.run_tool('search_transcript.py', 'pear', self.arch, self.file); self.assertIn('1 found', r.stdout)
        r = self.run_tool('search_transcript.py', 'zażółć', self.file); self.assertIn('1 found', r.stdout)
        self.assertEqual(self.run_tool('search_transcript.py', 'kiwi', self.arch, self.file).returncode, 1)

    def test_search_skips_tool_results_and_summaries(self):
        self.write([self.msg([{'type': 'tool_result', 'content': 'mango'}]), self.msg('mango summary', isCompactSummary=True),
                    self.msg([{'type': 'text', 'text': 'mango here'}], 'assistant')])
        with open(self.file, 'a') as f: f.write('{"type":"user" broken\n')
        r = self.run_tool('search_transcript.py', 'mango', self.file); self.assertIn('1 found', r.stdout); self.assertIn('1 unreadable', r.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=1)
