#!/usr/bin/env bash
# freeze.sh — resolve the current version of every tool and write versions.lock,
# pinning the whole set for reproducible installs. Re-run any time to refresh.
# Failed lookups leave the existing lockfile unchanged and return an error, and
# so does a release with no file that the tool's installer would pick.
#
#   make freeze                      move every pin
#   make freeze TOOLS="fzf bat"      move only these (./run.sh freeze fzf bat);
#                                    every other line stays exactly as it is
#
#   forge tools   -> exact release tag_name from GitHub or Gitea (one call each)
#   git tools     -> newest commit SHA on the default branch (sendcb, notify,
#                    showimg, termcheck: they have no releases)
#   conda tools   -> conda-forge latest_version (anaconda.org API)
#   pip tools     -> latest on PyPI
#   gnu tools     -> newest source tarball on ftp.gnu.org (screen, built from source)
#   go            -> newest stable release on go.dev/dl
#   openjdk       -> the Temurin *feature* release (21, 25), not the patch
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"

# --- the tools ---------------------------------------------------------------
# name|channel|forge repo|asset regex, in the order versions.lock lists them.
# The regex comes last because it can hold a | of its own.
rows=()
while IFS=$'\t' read -r name repo re _; do
  [[ -z "$name" || "$name" == \#* ]] && continue
  rows+=("$name|gh|$repo|$re")
done < "$ROOTDIR/binaries.tsv"
# ollama and rig are not in binaries.tsv (scripts/ollama.sh installs ollama
# client-only out of a zstd bundle; scripts/rig.sh wraps and configures rig), so
# their regexes come from those scripts.
for repo in ollama/ollama r-lib/rig; do
  name="${repo#*/}"
  re="$(sed -nE "s/^ASSET_RE='([^']+)'.*/\1/p" "$ROOTDIR/scripts/$name.sh")"
  [[ -n "$re" ]] || die "freeze: found no ASSET_RE='...' line in scripts/$name.sh"
  rows+=("$name|gh|$repo|$re")
done
# These publish no releases at all (each is bash on a branch), so their pins
# are commits rather than tags, and freezing moves them to the newest.
for name in sendcb notify showimg termcheck; do rows+=("$name|git|davetang/$name"); done
for name in tmux zsh datamash parallel pv goaccess xclip ncdu tree pigz gnu-coreutils; do
  rows+=("$name|conda|")
done
# The two language toolchains are opt-in ('make sdks'), but pin them anyway:
# a lockfile that only covers what you happened to install is not a lockfile.
rows+=("visidata|pip|" "llm|pip|" "screen|gnu|" "go|go|" "openjdk|adoptium|")

# --- which of them -----------------------------------------------------------
# From the arguments or $TOOLS; none means all. Names are make targets, so
# coreutils works as well as the gnu-coreutils in versions.lock.
names="${*:-${TOOLS:-}}"
read -r -a only <<<"${names//$'\n'/ }"
bad=()
for i in ${only[@]+"${!only[@]}"}; do
  [[ "${only[i]}" == coreutils ]] && only[i]=gnu-coreutils
  printf '%s\n' "${rows[@]}" | cut -d'|' -f1 | grep -xF -- "${only[i]}" >/dev/null || bad+=("${only[i]}")
done
(( ${#bad[@]} == 0 )) || die "freeze: no tool called ${bad[*]} — use the names in versions.lock. Nothing was looked up or changed"

want() {
  (( ${#only[@]} )) || return 0
  local t
  for t in "${only[@]}"; do [[ "$t" == "$1" ]] && return 0; done
  return 1
}

# --- looking them up ---------------------------------------------------------
# openjdk is deliberately the feature release (17, 21, 25) and not the exact
# build: Temurin ships security patches quarterly and pinning past them is a
# liability, not reproducibility. scripts/openjdk.sh takes the newest patch.
#
# And unlike every other row, it is a *choice* — which feature release to track
# — rather than a version to look up. Refreshing it to whatever is newest would
# quietly undo that choice, so an existing pin wins: the current LTS is only a
# fallback for a lockfile that has no openjdk line yet. JDK_VERSION overrides both.
openjdk_feature() {
  local v="${JDK_VERSION:-$(lock_get openjdk adoptium)}"
  if [[ -n "$v" ]]; then printf '%s\n' "$v"; return; fi
  curl -fsSL "https://api.adoptium.net/v3/info/available_releases" \
    | python3 -c 'import sys,json; print(json.load(sys.stdin)["most_recent_lts"])' 2>/dev/null
}

# newest <name> <channel> <repo> <regex>: print the version to pin. For a forge
# tool, returns 2 if that release has no file matching <regex>.
newest() {
  case "$2" in
    gh)       forge_latest_tag "$3" "$4" ;;
    git)      forge_latest_commit "$3" ;;
    conda)    conda_latest_version "$1" ;;
    pip)      pypi_latest_version "$1" ;;
    gnu)      gnu_latest_version "$1" ;;
    go)       go_latest_version ;;
    adoptium) openjdk_feature ;;
  esac
}

# short <version>: for the messages only; commits shortened as git does.
short() { if [[ "$1" =~ ^[0-9a-f]{40}$ ]]; then echo "${1:0:7}"; else echo "$1"; fi; }

# Collect lookup failures, but keep errexit for file writes and other errors.
# Only publish a complete set of pins; an outage must never unpin a tool, and a
# pin that can't be installed would stop 'make install' at that tool.
failures=0 moved=() nofile=()
pins="$TMP/pins"; : > "$pins"
log "looking up the newest version of ${only[*]:-every tool}…"
for row in "${rows[@]}"; do
  IFS='|' read -r name ch repo re <<<"$row"
  want "$name" || continue
  was="$(lock_get "$name" "$ch")"
  rc=0; v="$(newest "$name" "$ch" "$repo" "$re")" || rc=$?
  if [[ "$ch" == gh && -n "$v" && $rc == 2 ]]; then
    from=binaries.tsv; [[ -e "$ROOTDIR/scripts/$name.sh" ]] && from="scripts/$name.sh"
    warn "$name: its newest release, $v, has no file matching /$re/ (from $from)"
    nofile+=("$name"); continue
  elif [[ -z "$v" || $rc != 0 ]]; then
    warn "$name: could not resolve its newest version"
    failures=$((failures+1)); continue
  fi
  printf '%s\t%s\t%s\n' "$name" "$ch" "$v" >> "$pins"
  if [[ "$v" == "$was" ]]; then ok "$name $(short "$v") (no change)"
  else ok "$name ${was:+$(short "$was") }-> $(short "$v")"; moved+=("$name"); fi
done
if (( ${#nofile[@]} )); then
  warn "nothing to install for ${nofile[*]}: fix the pattern if upstream renamed its files, or try later if they are still being uploaded"
  (( ${#moved[@]} == 0 )) || warn "to move the others now: make freeze TOOLS=\"${moved[*]}\""
  (( failures )) || die "freeze: no lockfile changes written"
fi
if (( failures )); then
  die "freeze: $failures lookup(s) failed — no lockfile changes written; retry when the services are reachable"
fi

# --- writing versions.lock ---------------------------------------------------
out="$LOCKFILE"
tmp="$TMP/versions.lock"
if (( ${#only[@]} )) && [[ -f "$out" ]]; then
  # Replace the version on the chosen lines and leave the rest of the file
  # alone; a tool with no line (unpinned until now) gets one at the end.
  awk -F'\t' -v OFS='\t' '
    NR==FNR { key[++n]=$1 FS $2; new[key[n]]=$3; next }
    !/^[[:space:]]*#/ && NF>=3 && ($1 FS $2) in new { seen[$1 FS $2]=1; $3=new[$1 FS $2] }
    { print }
    END { for (i=1; i<=n; i++) if (!(key[i] in seen)) print key[i], new[key[i]] }
  ' "$pins" "$out" > "$tmp"
else
  {
    echo "# versions.lock — pinned tool versions. Generated by 'make freeze'."
    echo "# Generated (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "# Columns: name <TAB> channel(gh|git|conda|pip|gnu|go|adoptium) <TAB> version-or-tag"
    echo "# 'gh' means a release tag from the tool's forge (GitHub, or the Gitea"
    echo "# host named in binaries.tsv), not that it came from github.com."
    echo "# 'git' is a commit SHA, for a tool that publishes no releases (sendcb,"
    echo "# notify, showimg, termcheck)."
    echo "# 'adoptium' is the one loose pin: it holds a JDK *feature* release (21,"
    echo "# 25) and openjdk.sh installs the newest patch of it, because Temurin"
    echo "# ships security fixes quarterly and pinning past them is a liability."
    echo "# Unpin a tool by deleting its line (falls back to latest); delete the"
    echo "# whole file to unpin everything."
    cat "$pins"
  } > "$tmp"
fi
mv "$tmp" "$out"

echo
ok "wrote $out (${#moved[@]} moved, $(grep -cvE '^[[:space:]]*(#|$)' "$out") tools pinned)"
(( ${#moved[@]} == 0 )) || log "next: 'make update' installs them here; commit versions.lock once you're happy, for your other machines"
