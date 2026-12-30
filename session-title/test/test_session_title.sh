#!/usr/bin/env bash
# Tests for session_title.py with a fake tmux, a fake counter and a fake session registry. Run: bash test/test_session_title.sh
set -u
H=$(cd "$(dirname "$0")/.." && pwd)/.claude/hooks/session_title.py
T=$(mktemp -d); export HOME=$T/home; mkdir -p $HOME/.config/session-title $HOME/bin $HOME/.claude/sessions
cat > $HOME/.config/session-title/config.json <<J
{"sessions": {"backend": "Backend"}, "count_command": ["cat", "$HOME/count-{session}"]}
J
echo 0 > $HOME/count-backend; echo backend > $HOME/tmuxname; : > $HOME/field
cat > $HOME/bin/tmux <<'P'
#!/usr/bin/env bash
case "$1" in
  display-message) cat "$HOME/tmuxname";;
  capture-pane) cat "$HOME/screen" 2>/dev/null; printf '\xe2\x9d\xaf %s\n' "$(cat "$HOME/field")";;
  send-keys) echo "$*" >> "$HOME/keys.log"
    if [ "$4" = -l ] && [ -f "$HOME/user-types-meanwhile" ]; then printf 'user text %s' "$5" > "$HOME/field";
    elif [ "$4" = -l ]; then printf '%s' "$5" > "$HOME/field"; elif [ "$4" = Enter ]; then : > "$HOME/field"; fi;;
esac
P
chmod +x $HOME/bin/tmux; export PATH=$HOME/bin:$PATH TMUX=/tmp/x,1,0 TMUX_PANE=%7 SESSION_TITLE_WAIT_S=6
reg() { printf '{"pid":%s,"tmux":"backend:@1.%%7","status":"%s"}' $$ "$1" > $HOME/.claude/sessions/1.json; }
OK=0; BAD=0
check() { if [ "$3" = "$2" ]; then OK=$((OK+1)); echo "OK   $1"; else BAD=$((BAD+1)); echo "BAD  $1: [$3] expected [$2]"; fi; }
hook() { local o c; o=$(printf '%s' "$1" | python3 -I "$H"); c=$?; echo "$o|$c"; }
S=$HOME/.local/state/session-title
check "prompt, 0 items: no brackets" '{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "sessionTitle": "Backend"}}|0' "$(hook '{"hook_event_name":"UserPromptSubmit"}')"
echo 2 > $HOME/count-backend
check "start, 2 items" '{"hookSpecificOutput": {"hookEventName": "SessionStart", "sessionTitle": "Backend (2)"}}|0' "$(hook '{"hook_event_name":"SessionStart","source":"resume"}')"
check "state saved" 'Backend (2)' "$(cat $S/backend.txt)"
check "Stop without change: no output, no helper" '|0' "$(hook '{"hook_event_name":"Stop"}')"
check "log has no refresh" '0' "$(grep -c refresh $S/log)"
echo 0 > $HOME/count-backend; reg idle
check "Stop after closing an item: no output" '|0' "$(hook '{"hook_event_name":"Stop"}')"
sleep 5
check "helper typed /rename Backend and Enter" 'send-keys -t %7 -l /rename Backend|send-keys -t %7 Enter' "$(paste -sd'|' $HOME/keys.log)"
check "state after /rename" 'Backend' "$(cat $S/backend.txt)"
: > $HOME/keys.log; echo 1 > $HOME/count-backend; reg busy
python3 -I "$H" --refresh backend %7
check "busy session: nothing typed" '0' "$(wc -l < $HOME/keys.log)"
reg idle; echo 'half a message' > $HOME/field; python3 -I "$H" --refresh backend %7
check "text in the input field: nothing typed" '0' "$(wc -l < $HOME/keys.log)"
: > $HOME/field; touch $HOME/user-types-meanwhile; python3 -I "$H" --refresh backend %7
check "field changed while typing: no Enter, own text removed (19 chars of /rename Backend (1))" "0 19" "$(grep -c Enter $HOME/keys.log) $(grep -c BSpace $HOME/keys.log)"
rm $HOME/user-types-meanwhile; : > $HOME/field; : > $HOME/keys.log; echo frontend > $HOME/tmuxname; python3 -I "$H" --refresh backend %7
check "pane belongs to another session: nothing" '0' "$(wc -l < $HOME/keys.log)"
echo backend > $HOME/tmuxname; python3 -I "$H" --refresh backend 'x; rm'
check "bad pane id: nothing" '0' "$(wc -l < $HOME/keys.log)"
touch $HOME/.config/session-title/off; python3 -I "$H" --refresh backend %7
check "off switch: nothing" '0' "$(wc -l < $HOME/keys.log)"
check "off switch: hook silent" '|0' "$(hook '{"hook_event_name":"UserPromptSubmit"}')"
rm $HOME/.config/session-title/off
echo nonsense > $HOME/count-backend
check "counter error: silent, exit 0" '|0' "$(hook '{"hook_event_name":"UserPromptSubmit"}')"
echo 3 > $HOME/count-backend; echo other > $HOME/tmuxname
check "session not in config: silent" '|0' "$(hook '{"hook_event_name":"UserPromptSubmit"}')"
echo backend > $HOME/tmuxname
check "outside tmux: silent" '|0' "$(printf '%s' '{"hook_event_name":"UserPromptSubmit"}' | env -u TMUX python3 -I "$H"; echo "|$?")"
check "bad JSON: silent" '|0' "$(hook 'xx')"
python3 -I "$H" --refresh backend %7
check "3 items: /rename Backend (3)" '1' "$(grep -c -- '-l /rename Backend (3)' $HOME/keys.log)"
# Compaction in the middle of a turn: our record has the new title, the session still has the old one.
regn() { printf '{"pid":%s,"tmux":"backend:@1.%%7","status":"%s","name":"%s"}' $$ "$1" "$2" > $HOME/.claude/sessions/1.json; }
echo 0 > $HOME/count-backend; regn idle 'Backend (1)'; : > $HOME/keys.log; : > $HOME/field
hook '{"hook_event_name":"SessionStart","source":"compact"}' >/dev/null
check "compaction: our record already has the new title" 'Backend' "$(cat $S/backend.txt)"
hook '{"hook_event_name":"Stop"}' >/dev/null; sleep 5
check "Stop after that: helper still renames" 'send-keys -t %7 -l /rename Backend|send-keys -t %7 Enter' "$(paste -sd'|' $HOME/keys.log)"
regn idle 'Backend'; echo 'Backend (1)' > $S/backend.txt; : > $HOME/keys.log
hook '{"hook_event_name":"Stop"}' >/dev/null; sleep 4
check "session already has the right title: nothing typed" '0' "$(wc -l < $HOME/keys.log)"
# The turn is over, only background work runs.
echo 0 > $HOME/count-backend; REN='send-keys -t %7 -l /rename Backend|send-keys -t %7 Enter'
go() { : > $HOME/keys.log; python3 -I "$H" --refresh backend %7; paste -sd'|' $HOME/keys.log; }
regn busy 'Backend (1)'; echo '✻ Waiting for 1 background agent to finish' > $HOME/screen
check "busy, waiting for a background agent: renames" "$REN" "$(go)"
regn shell 'Backend (1)'; : > $HOME/screen
check "shell, only a background command: renames" "$REN" "$(go)"
regn busy 'Backend (1)'; printf '✻ Waiting for 1 background agent to finish\n esc to interrupt\n' > $HOME/screen
check "new turn running, old notice on screen: nothing typed" '' "$(go)"
regn waiting 'Backend (1)'; echo '✻ Waiting for 1 background agent to finish' > $HOME/screen
check "form open during background work: nothing typed" '' "$(go)"
echo "RESULT: $OK OK, $BAD BAD"; rm -rf "$T"
