#!/usr/bin/env bash
# uninstall.sh — remove what this repo installed in ~/bin.
#
# Goes by the install record, ~/bin/.installed.lock, not by name. People keep
# scripts of their own in ~/bin, and 'make install' leaves alone a ~/bin/notify
# or ~/bin/jq that was there first, so this has to as well. A file with a name
# this repo uses but no line in the record is left and listed, with the command
# that removes it: it is your own, or was installed before the record existed,
# or is a go, JDK or screen tree that an upgrade has replaced.
#
# screen, go and the JDK are symlinks into their own prefixes under ~/bin
# (screen-<version>/, go-<version>/, jdk-<release>/), and rig is a wrapper
# around ~/bin/rig-<version>/rig; the recorded version's tree goes too, and so
# does the record, which describes only what was in ~/bin.
# Leaves conda tools (tree, pigz, coreutils among them) and their links in
# ~/bin/conda-tools, pip tools (visidata, llm), Miniforge, ~/.oh-my-zsh and rc
# edits alone, and the R versions rig
# installed: they are rig's, and they run without it. The same goes for the
# tools and Pythons uv installed under ~/.local/share/uv.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"

# files_of <name> [<version>]: print what installing <name> puts in $BIN, one
# per line. The tree is named for its version, so it needs the <version>.
files_of() {
  local bins="$1" v="${2:-}" b row tree=
  case "$1" in
    notify)  bins="notify notify-hook.sh" ;;
    screen)  tree="screen-$v" ;;
    go)      bins="go gofmt"; tree="go-${v#go}" ;;
    # jdk-21.0.12.1+1 -> jdk-21.0.12.1+1, jdk8u504-b01 -> jdk-8u504-b01
    openjdk) bins="java javac jar jshell"; v="${v#jdk-}"; tree="jdk-${v#jdk}" ;;
    rig)     tree="rig-${v#v}" ;;
    *)       if row="$(_tsv_row "$1")"; then
               IFS=$'\t' read -r _ _ _ bins <<<"$row"; bins="${bins:-$1}"
             fi ;;
  esac
  for b in $bins; do printf '%s\n' "$b"; done
  [[ -z "$v" || -z "$tree" ]] || printf '%s\n' "$tree"
}

# --- what the record lists ----------------------------------------------------
n=0
if [[ -f "$RECORDFILE" ]]; then
  while IFS=$'\t' read -r name _ version; do
    [[ -z "$name" || "$name" == \#* ]] && continue
    while read -r f; do
      p="$BIN/$f"
      if [[ -L "$p" || -f "$p" ]]; then rm -f "$p"; n=$((n+1))
      # a directory only where files_of names one: never a ~/bin/go/ of your own
      elif [[ -d "$p" && "$f" == *-[0-9]* && "$f" != */* ]]; then rm -rf "$p"
      else continue; fi
      ok "removed $p"
    done < <(files_of "$name" "$version")
  done < "$RECORDFILE"
  rm -f "$RECORDFILE"; ok "removed $RECORDFILE"
fi
log "removed $n binaries from $BIN"

# --- the same names, but not in the record ------------------------------------
names=()
while IFS=$'\t' read -r name _; do
  [[ -z "$name" || "$name" == \#* ]] || names+=("$name")
done < "$ROOTDIR/binaries.tsv"
names+=(ollama rig sendcb notify showimg termcheck screen go openjdk)
left=()
for name in "${names[@]}"; do
  while read -r f; do
    if [[ -e "$BIN/$f" || -L "$BIN/$f" ]]; then left+=("$f"); fi
  done < <(files_of "$name")
done
for d in "$BIN"/screen-[0-9]*/ "$BIN"/go-[0-9]*/ "$BIN"/jdk-[0-9]*/ "$BIN"/rig-[0-9]*/; do
  if [[ -d "$d" ]]; then d="${d%/}"; left+=("${d##*/}"); fi
done
if (( ${#left[@]} )); then
  warn "left in $BIN, because the install record doesn't list them: ${left[*]}"
  warn "they are your own, or from an older install. If none of them is yours:"
  { printf '     cd %q && rm -rf' "$BIN"; printf ' %q' "${left[@]}"; echo; } >&2
fi

# --- what this never removes --------------------------------------------------
warn "conda tools (linked in $CONDA_LINKS), visidata, llm, Miniforge and rc edits were left in place"
warn "oh-my-zsh was left in ${ZSH:-$HOME/.oh-my-zsh} — 'uninstall_oh_my_zsh' removes it and restores ~/.zshrc"
if compgen -G "$HOME/.local/share/rig/r/*" >/dev/null; then
  warn "R, installed by rig, was left in ~/.local/share/rig/r and still runs; to remove it too: rm -rf ~/.local/share/rig $BIN/R $BIN/Rscript $BIN/R-*  (your packages are in ~/R)"
fi
if [[ -d "$HOME/.local/share/uv" ]]; then
  warn "uv's tools and Pythons were left in ~/.local/share/uv, and their commands in ~/.local/bin still run; to remove them too: make uv, then uv tool uninstall --all; uv python uninstall --all; uv cache clean"
fi
