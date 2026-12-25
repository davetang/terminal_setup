#!/usr/bin/env bash
# update.sh — bring this machine up to the repo: 'make update'.
#
#   1. git pull (fast-forward only), for the newest versions.lock
#   2. reinstall the tools that aren't at their pin, as 'make outdated' finds
#      them, and install the ones the pull added to the repo
#   3. refresh the links to the conda-forge tools (conda_link in lib.sh)
#   4. refresh this repo's tldr pages, if 'make tldr-pages' put them here before
#
# It moves no pins: 'make freeze' does that. What it leaves alone it lists at
# the end: tools never installed here, or newer than their pin. One tool
# failing doesn't stop the others; the exit status is 1 if any did. One that
# this host can't have at its pin (see cant in lib.sh) keeps the version it has.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"

# --- 1. pull -----------------------------------------------------------------
if [[ "${1:-}" != --pulled ]]; then
  old=
  if have git && [[ -e "$ROOTDIR/.git" ]]; then
    old="$(git -C "$ROOTDIR" rev-parse HEAD)"
    log "git pull --ff-only  ($ROOTDIR)"
    # --no-rebase: with pull.rebase set, git refuses to pull over an edited
    # versions.lock even when there is nothing to pull.
    git -C "$ROOTDIR" pull --ff-only --no-rebase \
      || die "update: git pull failed (above), so nothing was installed"
  else
    warn "$ROOTDIR is not a git clone — using versions.lock as it is"
  fi
  # The pull may have changed these scripts too, so the rest runs from the new
  # copy. Not exec: that would skip the trap that removes $TMP.
  rc=0; "$ROOTDIR/scripts/update.sh" --pulled "$old" || rc=$?
  exit "$rc"
fi
old="${2:-}"
no_links=; [[ -d "$CONDA_LINKS" ]] || no_links=1

# --- 2. tools ----------------------------------------------------------------
log "comparing what is installed with versions.lock…"
"$ROOTDIR/scripts/outdated.sh" --targets > "$TMP/targets" || die "update: could not compare the installed tools"
todo=() missing=() newer=() unknown=()
while IFS=$'\t' read -r kind t; do
  case "$kind" in
    outdated) todo+=("$t") ;;
    missing)  missing+=("$t") ;;
    newer)    newer+=("$t") ;;
    unknown)  unknown+=("$t") ;;
  esac
done < "$TMP/targets"

# A missing tool is new if the pull gave versions.lock a line for it. Any other
# was left out on purpose, or failed before, so it is only listed.
if [[ -n "$old" ]]; then
  git -C "$ROOTDIR" show "$old:versions.lock" > "$TMP/lock.old" 2>/dev/null || true
  git -C "$ROOTDIR" show "HEAD:versions.lock" > "$TMP/lock.new" 2>/dev/null || true
fi
# in_lock <file> <name>: does that versions.lock pin <name>?
in_lock() { awk -F'\t' -v n="$2" '$1==n {f=1} END {exit !f}' "$1"; }
skipped=()
for t in ${missing[@]+"${missing[@]}"}; do
  name="$t"; [[ "$t" == coreutils ]] && name=gnu-coreutils
  if [[ -s "$TMP/lock.old" && -s "$TMP/lock.new" ]] \
     && in_lock "$TMP/lock.new" "$name" && ! in_lock "$TMP/lock.old" "$name"; then todo+=("$t")
  else skipped+=("$t"); fi
done

# Without this, Ctrl-C ends one slow install and the loop starts the next.
t=
trap 'echo; die "update: interrupted${t:+ during $t} — run it again to carry on"' INT
updated=() failed=() cannot=()
for t in ${todo[@]+"${todo[@]}"}; do
  echo
  rc=0; FORCE=1 "$ROOTDIR/run.sh" "$t" || rc=$?
  case "$rc" in
    0)       updated+=("$t") ;;
    "$CANT") cannot+=("$t") ;;
    *)       warn "$t failed (above) — carrying on with the rest"; failed+=("$t") ;;
  esac
done
t=

# --- 3. links to the conda-forge tools ---------------------------------------
# An install refreshes them, so this is for tools that were there before them.
if base="$(_conda_find 2>/dev/null && printf '%s' "$CONDA_BASE")"; then
  ( CONDA_BASE="$base"; conda_link ) || failed+=(conda-tools)
  if [[ -n "$no_links" && -d "$CONDA_LINKS" ]]; then
    echo
    log "the conda-forge tools are now linked in $CONDA_LINKS, which new shells have on PATH"
    if [[ "$base" == "$HOME/miniforge3" ]]; then
      log "that replaces all of $base/bin, so python3, perl and openssl are the system's again. For anything else you installed there: 'conda activate', or link it into $BIN"
    fi
    if [[ "${CONDA_PREFIX:-}" == "$base" ]]; then
      warn "conda's base env is active in this shell. If 'conda init' does that in every shell, its python3 still comes first; to stop it: conda config --set auto_activate_base false"
    fi
  fi
fi

# --- 4. tldr pages -----------------------------------------------------------
echo
"$ROOTDIR/scripts/tldr_pages.sh" --refresh || failed+=(tldr-pages)

# --- what happened -----------------------------------------------------------
if (( ${#updated[@]} )); then ok "updated ${#updated[@]}: ${updated[*]}"
elif (( ${#failed[@]} + ${#cannot[@]} == 0 )); then ok "nothing to update: every tool this repo installed here is at its pin"; fi
(( ${#newer[@]} ))   && log "${#newer[@]} newer than their pin, left alone: FORCE=1 make ${newer[*]} goes back to the pin"
(( ${#unknown[@]} )) && log "${#unknown[@]} with no version to compare, left alone: FORCE=1 make ${unknown[*]} reinstalls at the pin"
(( ${#cannot[@]} ))  && log "${#cannot[@]} that this host can't have at their pin (each says why above), left as they were: ${cannot[*]}"
(( ${#skipped[@]} )) && log "${#skipped[@]} not installed here: make ${skipped[*]}"
if (( ${#failed[@]} )); then
  die "${#failed[@]} failed: FORCE=1 make ${failed[*]}"
fi
exit 0
