#!/usr/bin/env bash
# run.sh — make-free entry point. Mirrors the Makefile targets 1:1, for hosts
# without `make`, and does the work for the ones that install several tools:
# 'make install' is './run.sh install'.  Usage:  ./run.sh <target>...
#   ./run.sh deps|check|outdated|update|install|setup|uninstall
#   ./run.sh freeze [tool...]
#   ./run.sh binaries|conda-tools|pip-tools|sdks|miniforge
#   ./run.sh bat|fzf|tmux|sendcb|notify|showimg|termcheck|screen|... (any single tool)
#   ./run.sh sdks|go|openjdk|rig|ollama|ohmyzsh|tldr-pages (extras; not part of 'install')
#   FORCE=1 ./run.sh bat             (reinstall)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/lib.sh"

BINTOOLS=(bat eza fd rg sd dust duf procs btop delta hyperfine
          jq yq mlr csvtk seqkit duckdb
          fzf zoxide atuin yazi broot
          starship direnv
          just chezmoi age xh tldr lazygit uv
          shellcheck shfmt ruff air jarl
          gh tea pandoc viddy trippy tt ttyper)
CONDATOOLS=(tmux zsh datamash parallel pv goaccess xclip ncdu
            tree pigz coreutils)
PIPTOOLS=(visidata llm)
SDKTOOLS=(go openjdk)
SCRIPTTOOLS=(sendcb notify showimg termcheck screen)   # the rest of 'install'

# is_in <word> <list...>
is_in() { local x; for x in "${@:2}"; do [[ "$x" == "$1" ]] && return 0; done; return 1; }

# each <target>...: run them one after another, carrying on past any that
# fails, since the others don't need it. Three failures in a row are not about
# the tools (no network, GitHub's hourly limit, a full disk), so then leave the
# rest of these for another time. report sums it up.
failed=() cannot=() untried=()
each() {
  local t rc row=0
  # Without this, Ctrl-C ends one slow install and the loop starts the next.
  trap 'echo; die "interrupted during $t — run it again to carry on"' INT
  for t; do
    if (( row == 3 )); then untried+=("$t"); continue; fi
    rc=0; "$here/run.sh" "$t" || rc=$?
    case "$rc" in
      0)       row=0 ;;
      "$CANT") cannot+=("$t") ;;   # it said why; see cant in lib.sh
      *)       failed+=("$t"); row=$((row+1))
               if (( row < 3 )); then warn "$t failed (above) — carrying on with the rest"
               else warn "$t failed too, the third in a row — leaving the rest of this group"; fi ;;
    esac
  done
  trap - INT
}
report() {
  (( ${#cannot[@]} == 0 ))  || warn "${#cannot[@]} can't be installed on this host (each says why above): ${cannot[*]}"
  (( ${#untried[@]} == 0 )) || warn "${#untried[@]} not tried, after three failures in a row: ${untried[*]}"
  (( ${#failed[@]} == 0 ))  || die "${#failed[@]} failed (above): ${failed[*]} — run it again to retry; what is installed is skipped"
}

if (( $# > 1 )) && [[ "$1" != freeze ]]; then each "$@"; report; exit 0; fi

t="${1:-help}"
case "$t" in
  help|-h|--help)
    echo "usage: ./run.sh <target>..."
    echo "  deps check outdated update install setup uninstall"
    echo "  freeze [tool...]   (no tool: every pin)"
    echo "  binaries conda-tools pip-tools miniforge"
    echo "  sdks rig ollama ohmyzsh tldr-pages   (extras, not part of 'install')"
    echo "  <tool>   any of: ${BINTOOLS[*]} ${CONDATOOLS[*]} ${PIPTOOLS[*]} ${SDKTOOLS[*]} ${SCRIPTTOOLS[*]}" ;;
  deps)        "$here/deps.sh" ;;
  check)       "$here/scripts/status.sh" ;;
  outdated)    "$here/scripts/outdated.sh" ;;
  update)      "$here/scripts/update.sh" ;;
  freeze)      "$here/scripts/freeze.sh" "${@:2}" ;;
  setup)       "$here/scripts/setup_shell.sh" ;;
  uninstall)   "$here/scripts/uninstall.sh" ;;
  miniforge)   "$here/scripts/miniforge.sh" ;;
  binaries)    each "${BINTOOLS[@]}"; report ;;
  conda-tools) each "${CONDATOOLS[@]}"; report ;;
  pip-tools)   each "${PIPTOOLS[@]}"; report ;;
  sdks)        each "${SDKTOOLS[@]}"; report ;;
  rig)         "$here/scripts/rig.sh" ;;
  ohmyzsh)     "$here/scripts/ohmyzsh.sh" ;;
  tldr-pages)  "$here/scripts/binary.sh" tldr; "$here/scripts/tldr_pages.sh" ;;
  ollama)      "$here/scripts/ollama.sh" ;;
  install)
    "$here/deps.sh"
    # One group at a time: GitHub's limit stops the binaries, but not conda.
    each "${BINTOOLS[@]}"; each "${CONDATOOLS[@]}"; each "${PIPTOOLS[@]}"; each "${SCRIPTTOOLS[@]}"
    echo
    (( ${#failed[@]} )) || ok "Done."
    log "next: 'make setup' (or ./run.sh setup) to wire your shell, then restart it"
    report ;;
  *)
    if is_in "$t" "${BINTOOLS[@]}"; then "$here/scripts/binary.sh" "$t"
    elif is_in "$t" "${CONDATOOLS[@]}" "${PIPTOOLS[@]}" "${SDKTOOLS[@]}" "${SCRIPTTOOLS[@]}"; then "$here/scripts/$t.sh"
    else die "unknown target '$t' — try ./run.sh help"; fi ;;
esac
