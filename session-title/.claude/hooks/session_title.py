#!/usr/bin/env python3
"""Session title with a count of open items for the user: "Backend (3)", or just "Backend" when nothing waits.

Claude Code hook for sessions that run in tmux. Register it for SessionStart, UserPromptSubmit and Stop.

- SessionStart and UserPromptSubmit: returns the title in `sessionTitle` (documented for these two events only).
- Stop: if the count changed during the turn (e.g. the session closed an item after the user said "done"), starts a
  detached helper. The helper waits until the turn is over (background work may still run) and its input field is empty, then types
  `/rename <title>` into the session's own tmux pane. /rename is a local command: no model call, no usage.

Configuration: ~/.config/session-title/config.json
  {"sessions": {"<tmux session name>": "<base title>", ...},
   "count_command": ["/path/to/your-counter", "{session}"]}
The count command prints one integer (open items for that session). Anything else counts as an error: no title change.
Off switch: ~/.config/session-title/off (all sessions) or ~/.config/session-title/off.d/<tmux session name>.
Log: ~/.local/state/session-title/log. An error never blocks a turn (exit code 0, no output).
"""
import fcntl, json, os, re, subprocess, sys, time
from datetime import datetime
from pathlib import Path

HOME = Path.home()
CONF = HOME / '.config/session-title'
STATE = HOME / '.local/state/session-title'
NAME = re.compile(r'^[A-Za-z0-9_-]{1,40}$')
PANE = re.compile(r'^%\d+$')
BACKGROUND = re.compile(r'Waiting for \d+ background \w+ to finish')
WAIT_S = int(os.environ.get('SESSION_TITLE_WAIT_S', '600'))


def log(text):
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        with open(STATE / 'log', 'a', encoding='utf-8') as f:
            f.write(f'{datetime.now():%Y-%m-%d %H:%M:%S} {text}\n')
    except OSError:
        pass


def config():
    return json.loads((CONF / 'config.json').read_text(encoding='utf-8'))


def switched_off(session):
    return (CONF / 'off').exists() or (CONF / 'off.d' / session).exists()


def tmux_session(pane):
    r = subprocess.run(['tmux', 'display-message', '-p', '-t', pane, '#S'], capture_output=True, text=True, timeout=5)
    s = r.stdout.strip()
    return s if r.returncode == 0 and NAME.match(s) else None


def count(cfg, session):
    cmd = [a.replace('{session}', session) for a in cfg['count_command']]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    return int(r.stdout.strip())  # anything but one integer raises: no change


def title(base, n):
    return base if n <= 0 else f'{base} ({n})'


def last_title(session):
    try:
        return (STATE / f'{session}.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def save_title(session, t):
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE / f'{session}.txt').write_text(t + '\n', encoding='utf-8')
    except OSError:
        pass


def registry(session, key):
    """One field from Claude Code's session registry (<config>/sessions/<pid>.json; undocumented, observed in 2.1)."""
    dirs = {Path(os.environ['CLAUDE_CONFIG_DIR']) / 'sessions'} if os.environ.get('CLAUDE_CONFIG_DIR') else set()
    dirs |= {HOME / '.claude/sessions'} | set(HOME.glob('.claude-*/sessions'))
    for d in dirs:
        for p in d.glob('*.json'):
            try:
                e = json.loads(p.read_text(encoding='utf-8'))
                if str(e.get('tmux') or '').split(':', 1)[0] != session:
                    continue
                os.kill(int(e['pid']), 0)
                return str(e.get(key) or '')
            except Exception:
                continue
    return ''


def status(session):
    return registry(session, 'status')


def current_title(session):
    """The title the session really has. Our own record is only a fallback: after a compaction in the middle of a turn
    Claude Code did not apply the title from SessionStart, although we had recorded it."""
    return registry(session, 'name') or last_title(session)


def input_text(pane):
    """Text typed after the prompt sign on the screen; grey or dim text is a suggestion, not typed text."""
    r = subprocess.run(['tmux', 'capture-pane', '-e', '-p', '-t', pane], capture_output=True, text=True, timeout=5)
    if r.returncode != 0:
        return None
    lines = [l for l in r.stdout.splitlines() if '❯' in l]
    if not lines:
        return None
    seen = dim = grey = False
    out = []
    for part in re.split(r'(\x1b\[[0-9;]*m)', lines[-1]):
        m = re.fullmatch(r'\x1b\[([0-9;]*)m', part)
        if not m:
            if not seen:
                if '❯' not in part:
                    continue
                seen, part = True, part.split('❯', 1)[1]
            if not dim and not grey:
                out.append(part)
            continue
        c = [x for x in m.group(1).split(';') if x] or ['0']
        i = 0
        while i < len(c):
            x = c[i]
            if x == '0':
                dim = grey = False
            elif x == '2':
                dim = True
            elif x == '22':
                dim = False
            elif x == '39':
                grey = False
            elif x in ('90', '37'):
                grey = True
            elif x in ('38', '48') and i + 2 < len(c) and c[i + 1] == '5':
                if x == '38':
                    grey = 232 <= int(c[i + 2]) <= 255 or int(c[i + 2]) in (7, 8)
                i += 2
            elif x in ('38', '48') and i + 4 < len(c) and c[i + 1] == '2':
                if x == '38':
                    rr, gg, bb = (int(v) for v in c[i + 2:i + 5])
                    grey = abs(rr - gg) < 16 and abs(gg - bb) < 16 and 60 < rr < 200
                i += 4
            elif x.isdigit() and 30 <= int(x) <= 97:
                grey = False
            i += 1
    return ''.join(out).replace('\xa0', ' ').strip()


def turn_over(session, pane):
    """The turn has ended: idle, shell (only a background command runs), or busy with the screen saying that the session
    waits for background work. While a subagent works, the registry keeps "busy" although the turn is over."""
    s = status(session)
    if s in ('idle', 'shell'):
        return True
    if s != 'busy':
        return False
    r = subprocess.run(['tmux', 'capture-pane', '-p', '-t', pane], capture_output=True, text=True, timeout=5)
    return r.returncode == 0 and bool(BACKGROUND.search(r.stdout)) and 'esc to interrupt' not in r.stdout.lower()


def ready(session, pane):
    if not turn_over(session, pane) or input_text(pane) != '':
        return False
    time.sleep(2)
    return turn_over(session, pane) and input_text(pane) == ''


def refresh(session, pane):
    """Detached helper started at Stop: type /rename once the session is idle with an empty input field."""
    cfg = config()
    if session not in cfg.get('sessions', {}) or not PANE.match(pane) or tmux_session(pane) != session:
        return 0
    STATE.mkdir(parents=True, exist_ok=True)
    lock = open(STATE / f'{session}.lock', 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # one helper per session; a later Stop finds it waiting
    except OSError:
        return 0
    deadline = time.monotonic() + WAIT_S
    while not ready(session, pane):
        if time.monotonic() > deadline:
            log(f'{session}: skipped, not idle with an empty input field for {WAIT_S} s')
            return 0
        time.sleep(3)
    if switched_off(session):
        return 0
    want = title(cfg['sessions'][session], count(cfg, session))
    if current_title(session) == want:
        return 0
    command = f'/rename {want}'
    subprocess.run(['tmux', 'send-keys', '-t', pane, '-l', command], timeout=5)
    time.sleep(0.8)
    if input_text(pane) != command or not turn_over(session, pane):
        for _ in command:  # no Enter; remove only what we typed
            subprocess.run(['tmux', 'send-keys', '-t', pane, 'BSpace'], timeout=5)
        log(f'{session}: aborted, input field or session state changed; own text removed')
        return 0
    subprocess.run(['tmux', 'send-keys', '-t', pane, 'Enter'], timeout=5)
    save_title(session, want)
    log(f'{session}: /rename -> {want}')
    return 0


def hook():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    event = data.get('hook_event_name', '')
    pane = os.environ.get('TMUX_PANE', '')
    if event not in ('SessionStart', 'UserPromptSubmit', 'Stop') or not os.environ.get('TMUX') or not PANE.match(pane):
        return 0
    session = tmux_session(pane)
    cfg = config()
    if not session or session not in cfg.get('sessions', {}) or switched_off(session):
        return 0
    try:
        want = title(cfg['sessions'][session], count(cfg, session))
    except Exception as e:
        log(f'{session}: counter error {type(e).__name__}')
        return 0
    if event == 'Stop':
        if current_title(session) != want:
            subprocess.Popen([sys.executable, '-I', str(Path(__file__).resolve()), '--refresh', session, pane],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            log(f'{session}: Stop, {current_title(session) or "-"} -> {want}, refresh started')
        return 0
    print(json.dumps({'hookSpecificOutput': {'hookEventName': event, 'sessionTitle': want}}, ensure_ascii=False))
    if last_title(session) != want:
        log(f'{session}: {event} -> {want}')
        save_title(session, want)
    return 0


if __name__ == '__main__':
    try:
        if len(sys.argv) == 4 and sys.argv[1] == '--refresh':
            sys.exit(refresh(sys.argv[2], sys.argv[3]))
        sys.exit(hook())
    except Exception:
        sys.exit(0)
