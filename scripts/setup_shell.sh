#!/usr/bin/env bash
# setup_shell.sh — wire ~/bin and tool init into the user's shell rc.
# Idempotent: adds a single guarded block that sources shell/init.sh, and if this
# repo has moved since, points the block at where it is now.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"

mkdir -p "$BIN"
init="$ROOTDIR/shell/init.sh"
begin="# >>> terminal-setup >>>"
end="# <<< terminal-setup <<<"
line="$(printf '[ -f %q ] && source %q' "$init" "$init")"
# the line in the block that loads it, unless commented out; the path is group 2
loads='^[^#]*(source|\.)[ \t]+(.*shell/init\.sh["'\'']?)[ \t]*$'

# loaded_by <rc>: print which init.sh the block in <rc> loads. The path is quoted
# for the shell, and may have been changed to begin with $HOME or ~, so the shell
# has to read it, as it does whenever it starts.
loaded_by() {
  local path
  path="$(sed -n "/^$begin/,/^$end/p" "$1" | sed -nE "s,$loads,\\2,p" | tail -n 1)"
  [[ -z "$path" ]] || (eval "printf '%s\n' $path") 2>/dev/null
}

wire() {
  local rc="$1" now
  [[ -f "$rc" ]] || { warn "skipping $rc (does not exist — create it, then re-run 'make setup')"; return; }
  if ! grep -qF "$begin" "$rc"; then
    printf '\n%s\n%s\n%s\n' "$begin" "$line" "$end" >> "$rc"
    ok "wired terminal-setup into $rc"; return
  fi
  now="$(loaded_by "$rc" || true)"
  if [[ -z "$now" ]]; then
    warn "$rc has the terminal-setup block, but nothing in it loads shell/init.sh — left as it is; to start over, delete the block and run 'make setup' again"
  elif [[ "$now" -ef "$init" ]]; then ok "already wired: $rc"
  elif [[ -e "$now" && "$FORCE" != 1 ]]; then
    warn "$rc loads another copy of this repo, $now — left as it is; to use this one: FORCE=1 make setup"
  else
    # Written to $TMP and then copied over with cat, which keeps the file's mode
    # and any symlink it is. Only that one line changes.
    LINE="$line" LOADS="$loads" awk -v b="$begin" -v e="$end" '
      index($0, b) == 1 { on = 1 }
      index($0, e) == 1 { on = 0 }
      on && $0 ~ ENVIRON["LOADS"] { print ENVIRON["LINE"]; next }
      { print }' "$rc" > "$TMP/rc"
    (( $(wc -l < "$TMP/rc") >= $(wc -l < "$rc") )) \
      || die "the rewrite of $rc came out wrong, so it was left untouched — change the path in its terminal-setup block to $init by hand"
    cat "$TMP/rc" > "$rc"
    if [[ -e "$now" ]]; then ok "$rc now loads $init, not $now"
    else ok "repaired $rc: it loaded $now, which is gone; now it loads $init"; fi
  fi
}

wire "$HOME/.bashrc"
wire "$HOME/.zshrc"     # created after you install zsh; re-run 'make setup' then
echo
ok "setup complete — restart your shell or:  source ~/.bashrc"
