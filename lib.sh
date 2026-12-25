#!/usr/bin/env bash
# lib.sh — shared helpers for the no-root terminal tool setup.
#
# Everything installs under $HOME (default ~/bin). No root, ever.
# Sourced by every script in scripts/. Honour these env vars:
#   PREFIX  (default $HOME)      install prefix
#   BIN     (default $PREFIX/bin) where binaries land
#   FORCE   (default 0)          set to 1 to reinstall / overwrite
#   GITHUB_TOKEN                  optional, raises the GitHub API rate limit

set -euo pipefail

# Absolute path to the repo root (this file lives there).
ROOTDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

: "${PREFIX:=$HOME}"
: "${BIN:=$PREFIX/bin}"
: "${FORCE:=0}"
: "${LOCKFILE:=$ROOTDIR/versions.lock}"
: "${RECORDFILE:=$BIN/.installed.lock}"   # what was installed; see record_install
CONDA_LINKS="$BIN/conda-tools"             # the conda-forge tools; see conda_link

# Per-process scratch dir, cleaned up on exit, along with $STAGE (see _stage).
TMP="$(mktemp -d "${TMPDIR:-/tmp}/termsetup.XXXXXX")"
STAGE=
trap 'rm -rf "$TMP" ${STAGE:+"$STAGE"}' EXIT

# --- logging -----------------------------------------------------------------
if [[ -t 1 ]]; then
  _c_blue=$'\033[1;34m'; _c_green=$'\033[1;32m'; _c_yellow=$'\033[1;33m'
  _c_red=$'\033[1;31m';  _c_reset=$'\033[0m'
else
  _c_blue=; _c_green=; _c_yellow=; _c_red=; _c_reset=
fi
log()  { printf '%s==>%s %s\n'  "$_c_blue"   "$_c_reset" "$*"; }
ok()   { printf '%s  ok%s %s\n' "$_c_green"  "$_c_reset" "$*"; }
warn() { printf '%swarn%s %s\n' "$_c_yellow" "$_c_reset" "$*" >&2; }
die()  { printf '%serror%s %s\n' "$_c_red"   "$_c_reset" "$*" >&2; exit 1; }

# cant <message>: this host can't have the tool: too old a glibc, no compiler.
# Nothing went wrong and trying again won't help, so 'make install' and 'make
# update' mention it and don't count it as a failure. They know it by its exit
# status, one that none of the commands run here use for anything else.
CANT=110
cant() { warn "$*"; exit "$CANT"; }

have() { command -v "$1" >/dev/null 2>&1; }
arch() { uname -m; }   # x86_64 on this host

# pipx_broken: pipx is on PATH but can't run. A pip --user install of pipx
# leaves its launcher in ~/.local/bin when a Python upgrade strands the package
# in the old site-packages, and every call then dies with "No module named
# 'pipx'". The tools pipx installed are usually stranded the same way.
pipx_broken() { have pipx && ! pipx --version >/dev/null 2>&1; }
pipx_fix_hint() {
  printf "pipx at %s doesn't run (usually a Python upgrade stranded it) — reinstall it, e.g. 'uv tool install --force pipx', then 'pipx reinstall-all'" \
    "$(command -v pipx)"
}

# use_pipx: 0 if pipx runs, 1 if there is none. A broken pipx is fatal rather
# than a fall-through: a second copy from pip or conda would sit behind the
# stranded pipx launcher on PATH, and 'ok installed' would point at a dead one.
use_pipx() {
  have pipx || return 1
  pipx_broken && die "$(pipx_fix_hint)"
  return 0
}

# uv_bin: print the uv to use: on PATH, or in $BIN, where 'make uv' (and the
# binaries step of 'make install') puts it before your shell has ~/bin on PATH.
# 'uv tool install' gives each tool its own venv the way pipx does, so it works
# where PEP 668 makes 'pip install --user' refuse (Debian 12+, Ubuntu 23.04+).
uv_bin() {
  command -v uv 2>/dev/null && return 0
  [[ -x "$BIN/uv" ]] && { printf '%s\n' "$BIN/uv"; return 0; }
  return 1
}

# _uv_extras <tool> <launcher>...: print the uv arguments, one per line, that ask
# again for what was added to the <tool> that each <launcher> starts:
#   - in a venv of its own (uv's, pipx's), every package that nothing else there
#     needs, be it from --with, 'llm install' or 'uv pip install';
#   - elsewhere (pip --user, conda), among packages that have nothing to do with
#     it, only the ones that register as its plugins.
# By name if a package came from PyPI, with any version limit uv was given for it,
# otherwise from the same URL or checkout. It reads the metadata pip and uv leave
# and never runs the tool, so it works for one that a Python upgrade broke.
_uv_extras() {
  python3 - "$@" <<'PY'
import glob, json, os, re, sys
from urllib.parse import unquote, urlsplit

def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""

def key(name):
    return re.sub(r"[-_.]+", "-", name).lower()

tool, args = sys.argv[1], {}
# <prefix>/bin/<tool> goes with <prefix>/lib/python3*/site-packages. What is in
# ~/.local/bin is a link into a venv, or pip's own, and then ~/.local is the prefix.
for prefix in {os.path.dirname(os.path.dirname(os.path.realpath(p))) for p in sys.argv[2:]}:
    found, needed = {}, {key(tool), "pip", "setuptools", "wheel"}
    for info in glob.glob(glob.escape(prefix) + "/lib*/python3*/site-packages/*.dist-info"):
        head = read(info + "/METADATA").split("\n\n")[0]
        name = re.search(r"^Name: *(\S+)", head, re.M)
        if name:
            found[name.group(1)] = info
            for other, rest in re.findall(r"^Requires-Dist: *([\w.-]+)(.*)", head, re.M):
                if not re.search(r"\bextra *==", rest):
                    needed.add(key(other))
    limits = {}
    for name, rest in re.findall(r'\{ name = "([^"]+)"([^}]*)', read(prefix + "/uv-receipt.toml")):
        extras = re.search(r'extras = \[([^]]*)\]', rest)
        version = re.search(r'specifier = "([^"]*)"', rest)
        limits[key(name)] = ("[%s]" % re.sub(r'[" ]', "", extras.group(1)) if extras else "") \
            + (version.group(1) if version else "")
    own_venv = os.path.exists(prefix + "/pyvenv.cfg")
    for name, info in found.items():
        plugin = re.search(r"^\[%s[].]" % re.escape(tool), read(info + "/entry_points.txt"), re.M)
        if key(name) in needed or not (own_venv or plugin):
            continue
        source = json.loads(read(info + "/direct_url.json") or "{}")  # none from PyPI
        url, vcs = source.get("url"), source.get("vcs_info")
        if not url:
            args[key(name)] = ["--with", name + limits.get(key(name), "")]
        elif source.get("dir_info", {}).get("editable"):
            args[key(name)] = ["--with-editable", unquote(urlsplit(url).path)]
        else:
            if vcs:
                url = vcs["vcs"] + "+" + url
                if vcs.get("requested_revision"):
                    url += "@" + vcs["requested_revision"]
            if source.get("subdirectory"):
                url += "#subdirectory=" + source["subdirectory"]
            args[key(name)] = ["--with", "%s @ %s" % (name, url)]
for name in sorted(args):
    print(*args[name], sep="\n")
PY
}

# uv_tool_install <tool> <spec> <launcher>...: 'uv tool install <spec>', plus
# whatever was added to the <tool> there is now, at one of the <launcher>s that
# may exist. uv builds a new venv for each version, with only what it is asked
# for. If it can't have all of it, it stops before it touches the old one. (pipx
# and pip upgrade in place.)
uv_tool_install() {
  local tool="$1" spec="$2" uv p arg hint=; shift 2
  local -a args=(tool install) there=()
  uv="$(uv_bin)" || die "$tool: no uv"
  [[ "$FORCE" == 1 ]] && args+=(--force)
  for p; do if [[ -x "$p" ]]; then there+=("$p"); fi; done
  if (( ${#there[@]} )); then
    _uv_extras "$tool" "${there[@]}" > "$TMP/extras" \
      || die "$tool: could not read what was added to ${there[0]}, so nothing was changed — to go on without it: uv tool uninstall $tool, then make $tool"
    while IFS= read -r arg; do args+=("$arg"); done < "$TMP/extras"
    if [[ -s "$TMP/extras" ]]; then
      hint=" — if something you added is in the way, 'uv tool uninstall $tool' and then 'make $tool' leaves all of it out"
      [[ "$tool" != llm ]] || hint=" — if a plugin is in the way, 'llm uninstall <plugin>' drops it"
    fi
  fi
  log "uv ${args[*]} $spec"
  "$uv" "${args[@]}" "$spec" || die "$tool: uv could not install $spec (above)$hint"
}

# --- idempotency -------------------------------------------------------------
# need <bin>: returns 0 if <bin> should be installed, 1 if it can be skipped.
# Skips when the binary already exists in $BIN, $CONDA_LINKS or on PATH, unless
# FORCE=1.
need() {
  local bin="$1" d
  mkdir -p "$BIN"
  [[ "$FORCE" == 1 ]] && return 0
  for d in "$BIN" "$CONDA_LINKS"; do
    if [[ -x "$d/$bin" ]]; then
      ok "$bin already in $d (FORCE=1 to reinstall)"; return 1
    fi
  done
  if have "$bin"; then
    ok "$bin already on PATH: $(command -v "$bin") (FORCE=1 to shadow it in $BIN)"; return 1
  fi
  return 0
}

# --- downloading -------------------------------------------------------------
fetch() { curl -fL --retry 3 --connect-timeout 20 -o "$2" "$1"; }

# _forge_api <repo> <path>: GET a release API and print the JSON body. <repo>
# is a binaries.tsv repo field, in either of its two forms:
#   owner/repo       GitHub (the default)
#   host/owner/repo  the Gitea-compatible forge at <host> — gitea.com,
#                    codeberg.org, a self-hosted Gitea. Their API lives at
#                    /api/v1/repos/... and returns the same JSON shape GitHub
#                    does (tag_name, browser_download_url), so every caller
#                    below works against either without knowing the difference.
_forge_api() {
  local repo="$1" path="$2" url conf=
  if [[ "$repo" == */*/* ]]; then
    url="https://${repo%%/*}/api/v1/repos/${repo#*/}/$path"
  else
    url="https://api.github.com/repos/$repo/$path"
    [[ -n "${GITHUB_TOKEN:-}" ]] && conf="header = \"Authorization: Bearer $GITHUB_TOKEN\""
  fi
  # The token goes to curl as config through a pipe, never as an argument: ps
  # shows a running command's arguments to every user on the host.
  curl -fsSL -K <(printf '%s\n' "$conf") "$url" \
    || die "release API failed for $repo ($path) — rate-limited? for GitHub, export GITHUB_TOKEN"
}

# _asset_urls: print the download URL of each asset in the release JSON on stdin.
_asset_urls() {
  grep -oE '"browser_download_url":[[:space:]]*"[^"]+"' \
    | sed -E 's/.*"(https[^"]+)".*/\1/'
}

# forge_asset <repo> <regex> [<tag>]: print the browser_download_url of the
# asset whose URL matches <regex>, from release <tag> (or latest if empty).
# When several assets match — typically a musl and a glibc build of the same
# tool — prefer musl. A glibc build is linked against whatever libc its CI
# runner had, which is often newer than ours, and then dies at startup with
# "version `GLIBC_2.xx' not found". The musl builds are static and always run.
forge_asset() {
  local repo="$1" re="$2" tag="${3:-}" path urls
  if [[ -n "$tag" ]]; then path="releases/tags/$tag"
  else path="releases/latest"; fi
  urls="$(_forge_api "$repo" "$path" | _asset_urls | grep -E "$re")" || return 0
  { grep -E 'musl' <<<"$urls" || true; printf '%s\n' "$urls"; } | head -1
}

# forge_latest_tag <repo> [<regex>]: print the tag_name of the latest release.
# Given the <regex> an installer would hand forge_asset, return 2 if no asset of
# that release matches it: the release exists, but could not be installed. One
# API call either way.
forge_latest_tag() {
  local json tag
  json="$(_forge_api "$1" "releases/latest")" || return 1
  tag="$(grep -oE '"tag_name":[[:space:]]*"[^"]+"' <<<"$json" | head -1 \
    | sed -E 's/.*"([^"]+)".*/\1/')" || return 1
  printf '%s\n' "$tag"
  [[ -z "${2:-}" ]] || _asset_urls <<<"$json" | grep -E "$2" >/dev/null || return 2
}

# forge_latest_commit <repo>: print the full SHA of the newest commit on the
# default branch — the pin for a tool that publishes no releases (sendcb,
# notify, showimg, termcheck).
# GitHub only: Gitea has no commits/HEAD endpoint. The commit's own sha is the
# first one in the response; the tree and parent SHAs follow it.
forge_latest_commit() {
  _forge_api "$1" "commits/HEAD" \
    | grep -oE '"sha":[[:space:]]*"[0-9a-f]{40}"' | head -1 \
    | sed -E 's/.*"([0-9a-f]{40})".*/\1/'
}

# gnu_latest_version <pkg>: print the newest version of a GNU package from its
# ftp.gnu.org directory listing (e.g. 5.0.2 for screen). GNU publishes source
# tarballs with no release API, so the listing is all there is to read.
gnu_latest_version() {
  curl -fsSL --retry 3 --connect-timeout 20 "https://ftp.gnu.org/gnu/$1/" \
    | grep -oE "$1-[0-9]+(\.[0-9]+)*\.tar\.gz" \
    | sed -E "s/^$1-(.*)\.tar\.gz$/\1/" \
    | sort -uV | tail -1
}

# _release_tag <url>: print the tag in a release asset's download URL, which
# reads .../releases/download/<tag>/<asset> on GitHub and Gitea alike. An
# unpinned install learns the tag it got this way. Prints nothing for any other
# URL shape.
_release_tag() {
  local u="$1"
  [[ "$u" == */releases/download/*/* ]] || return 0
  u="${u%/*}"; u="${u##*/}"
  printf '%b\n' "${u//%/\\x}"   # undo percent-encoding (a '+' arrives as %2B)
}

# conda_latest_version <pkg>, pypi_latest_version <pkg>, go_latest_version,
# adoptium_latest_release <feature>: print the newest upstream version, for
# 'make freeze' and 'UPSTREAM=1 make outdated'. Print nothing if unreachable.
conda_latest_version() {
  curl -fsSL "https://api.anaconda.org/package/conda-forge/$1" \
    | python3 -c 'import sys,json; print(json.load(sys.stdin).get("latest_version",""))' 2>/dev/null
}
pypi_latest_version() {
  curl -fsSL "https://pypi.org/pypi/$1/json" \
    | python3 -c 'import sys,json; print(json.load(sys.stdin)["info"]["version"])' 2>/dev/null
}
go_latest_version() {
  curl -fsSL "https://go.dev/dl/?mode=json" \
    | python3 -c 'import sys,json; print(next(r["version"] for r in json.load(sys.stdin) if r.get("stable")))' 2>/dev/null
}
# The newest Temurin patch of a feature release (jdk-21.0.12.1+1), which is
# what scripts/openjdk.sh installs. Same platform as that script: linux/x64.
adoptium_latest_release() {
  curl -fsSL "https://api.adoptium.net/v3/assets/latest/$1/hotspot?os=linux&architecture=x64&image_type=jdk" \
    | python3 -c 'import sys,json; r=json.load(sys.stdin); print(r[0]["release_name"] if r else "")' 2>/dev/null
}

# _tsv_get <file> <name> <channel>: print the version column of the row for
# <name> in <channel>, from versions.lock or a file in its format.
_tsv_get() {
  [[ -f "$1" ]] || return 0
  awk -F'\t' -v n="$2" -v c="$3" \
    '!/^[[:space:]]*#/ && NF>=3 && $1==n && $2==c {print $3; exit}' "$1"
}

# lock_get <name> <channel>: print the pinned version/tag for <name> in
# <channel> (gh|git|conda|pip|gnu|go|adoptium) from versions.lock, or nothing if unpinned.
lock_get() { _tsv_get "$LOCKFILE" "$1" "$2"; }

# --- install record ----------------------------------------------------------
# Every installer that puts a tool in $BIN notes the version it put there in
# $RECORDFILE (~/bin/.installed.lock), in versions.lock's own columns, so
# 'make outdated' can set the two side by side without running every tool to
# ask. The record lives beside what it describes: another BIN gets its own.
# conda and pip tools aren't recorded; their package managers already know.

# record_install <name> <channel> <version>: record <version> for <name>,
# replacing any earlier line for it. Does nothing without a version.
record_install() {
  local f="$RECORDFILE" tmp="$TMP/installed.lock"
  [[ -n "$3" ]] || return 0
  {
    if [[ -s "$f" ]]; then
      awk -F'\t' -v n="$1" '$1 != n' "$f"
    else
      echo "# installed.lock — what terminal-setup installed in this directory, written"
      echo "# by its installers and read by 'make outdated'. Columns as in versions.lock:"
      echo "# name <TAB> channel <TAB> version-or-tag. openjdk holds the exact Temurin"
      echo "# release where versions.lock holds only its feature release. Channel \"old\" is"
      echo "# a version from before that is still in this directory."
    fi
    printf '%s\t%s\t%s\n' "$1" "$2" "$3"
  } > "$tmp" && mv "$tmp" "$f"
}

# installed_get <name> <channel>: print the recorded version of <name>, or
# nothing if it was installed before the record existed (or not by this repo).
installed_get() { _tsv_get "$RECORDFILE" "$1" "$2"; }

# version_dir <tool> <version>: the directory in $BIN for that version of a tool
# that has one per version.
version_dir() {
  local v="$2"
  case "$1" in
    go)      echo "go-${v#go}" ;;
    # Temurin names Java 8 its own way: jdk-21.0.12.1+1, but jdk8u504-b01.
    openjdk) v="${v#jdk-}"; echo "jdk-${v#jdk}" ;;
    screen)  echo "screen-$v" ;;
    rig)     echo "rig-${v#v}" ;;
  esac
}

# _in_use <dir>: is a program from it running on this machine? With find, because
# not every readlink goes on past a process it may not look at (Ubuntu 26.04's
# doesn't).
_in_use() {
  [[ -n "$(find /proc/[0-9]*/exe -maxdepth 0 -lname "$(readlink -f "$1")/*" 2>/dev/null)" ]]
}

# _java_feature <release>: 21 for jdk-21.0.12.1+1, 8 for jdk8u504-b01.
_java_feature() { local r="${1#jdk}"; r="${r#-}"; printf '%s' "${r%%[.u+]*}"; }

# record_tree <tool> <channel> <version>: record_install for go, openjdk and
# screen, which also clears out their old versions. The one before stays, on a
# line of its own with channel "old": something may still be running from it,
# perhaps on another machine with the same home directory (a pipeline's Java, a
# screen session). Older ones go, unless they are in use here. A JDK only takes
# the place of its own feature release: 17 stays next to 21.
record_tree() {
  local tool="$1" channel="$2" new="$3" v dir i kept=; local -a had=() keep=() strays=()
  if [[ -f "$RECORDFILE" ]]; then
    while IFS= read -r v; do had+=("$v"); done < <(awk -F'\t' -v n="$tool" '
      $1==n && $2=="old" {print $3}   $1==n && $2!="old" {last=$3}   END {if (last) print last}' "$RECORDFILE")
  fi
  record_install "$tool" "$channel" "$new"
  for (( i=${#had[@]}-1; i>=0; i-- )); do   # newest first
    v="${had[i]}"; dir="$BIN/$(version_dir "$tool" "$v")"
    [[ "$v" != "$new" && "$v" != */* && -d "$dir" ]] || continue
    if [[ "$tool" == openjdk && "$(_java_feature "$v")" != "$(_java_feature "$new")" ]]; then
      keep=("$v" ${keep[@]+"${keep[@]}"})
    elif [[ -z "$kept" ]]; then kept=1; keep=("$v" ${keep[@]+"${keep[@]}"})
    elif _in_use "$dir"; then
      keep=("$v" ${keep[@]+"${keep[@]}"}); log "$dir is old, but something is running from it, so it stays"
    else rm -rf "$dir"; ok "removed $dir  (the version before this one stays)"; fi
  done
  for v in ${keep[@]+"${keep[@]}"}; do printf '%s\told\t%s\n' "$tool" "$v" >> "$RECORDFILE"; done
  # Those that upgrades left behind before they were recorded, or your own.
  for dir in "$BIN/$(version_dir "$tool" "")"[0-9]*/; do
    [[ -d "$dir" ]] || continue
    dir="${dir%/}"
    for v in "$new" ${keep[@]+"${keep[@]}"}; do [[ "$dir" != "$BIN/$(version_dir "$tool" "$v")" ]] || continue 2; done
    strays+=("$dir")
  done
  if (( ${#strays[@]} )); then
    log "also in $BIN, but not in its install record, so left alone. If none is yours or in use:$(printf ' %q' rm -rf "${strays[@]}")"
  fi
}

# --- extraction (no unzip/bzip2/xz needed; Python fills the gaps) ------------
# _extract <file> <destdir>: 0 means extracted, 1 means an unrecognised format
# (a raw binary), and 2 means a recognised archive could not be extracted.
_extract() {
  local f="$1" d="$2"; mkdir -p "$d" || return 2
  case "$f" in
    *.tar.gz|*.tgz)          tar -xzf "$f" -C "$d" ;;
    *.tar.bz2|*.tbz|*.tbz2)  _untar_via_py bz2  "$f" "$d" ;;
    *.tar.xz|*.txz)          _untar_via_py lzma "$f" "$d" ;;
    *.tar)                   tar -xf "$f" -C "$d" ;;
    *.zip)                   _unzip "$f" "$d" ;;
    *) return 1 ;;
  esac || return 2
}

# Decompress a bzip2/xz tarball with Python, then untar (tools not installed).
_untar_via_py() {
  local mod="$1" f="$2" d="$3"
  # Explicitly propagate failures: _extract runs in an if condition, which
  # disables errexit here too. Cleanup must not hide a decompressor/tar error.
  python3 - "$mod" "$f" > "$TMP/_decomp.tar" <<'PY' || return 1
import importlib, sys
mod, path = sys.argv[1], sys.argv[2]
data = importlib.import_module(mod).open(path, 'rb').read()
sys.stdout.buffer.write(data)
PY
  tar -xf "$TMP/_decomp.tar" -C "$d" || return 1
  rm -f "$TMP/_decomp.tar"
}

_unzip() {
  local f="$1" d="$2"
  if have unzip; then unzip -q -o "$f" -d "$d"
  else python3 -m zipfile -e "$f" "$d"; fi
}

# --- the main installer ------------------------------------------------------
# install_binary <tool>: look <tool> up in binaries.tsv, download its release
# asset, extract it, and drop the named binary/binaries into $BIN.
install_binary() {
  local want="$1" name repo re bins
  local row; row="$(_tsv_row "$want")" || die "no entry for '$want' in binaries.tsv"
  IFS=$'\t' read -r name repo re bins <<<"$row"
  bins="${bins:-$name}"
  local first="${bins%% *}"

  need "$first" || return 0
  # Label the source the way the repo field reads: "github:owner/repo", or
  # "gitea.com:owner/repo" for a host-qualified (non-GitHub) forge.
  local src="github:$repo"
  [[ "$repo" == */*/* ]] && src="${repo%%/*}:${repo#*/}"
  local tag; tag="$(lock_get "$name" gh)"
  if [[ -n "$tag" ]]; then log "installing $name $tag  ($src, pinned)"
  else log "installing $name  ($src, latest)"; fi

  local url; url="$(forge_asset "$repo" "$re" "$tag")" || true
  [[ -n "${url:-}" ]] || die "$name: no asset matched /$re/ in $repo — the release naming may have changed, or you hit the GitHub API rate limit (60/hr). Set GITHUB_TOKEN to raise it, or wait and retry."

  local file="$TMP/${url##*/}"
  fetch "$url" "$file"

  local d="$TMP/$name.d" b src extract_status
  _stage
  if _extract "$file" "$d"; then
    for b in $bins; do
      src="$(_find_bin "$d" "$b")" || die "$name: binary '$b' not found inside ${url##*/}"
      install -m 0755 "$src" "$STAGE/$b"
    done
  else
    extract_status=$?
    [[ "$extract_status" == 1 ]] || die "$name: failed to extract ${url##*/} — installation aborted"
    # Raw (uncompressed) binary asset.
    bins="$first"
    install -m 0755 "$file" "$STAGE/$first"
  fi
  # All of a tool's binaries go in, or none do.
  for b in $bins; do
    _runs_here "$STAGE/$b" || cant "$name: ${url##*/} is no use on this host, so nothing was changed"
  done
  for b in $bins; do
    mv -fT "$STAGE/$b" "$BIN/$b"
    ok "$b -> $BIN/$b"
  done
  record_install "$name" gh "${tag:-$(_release_tag "$url")}"
  log "$name done  (${url##*/})"
}

# _stage: set $STAGE to a new directory in $BIN, to put a new version in until
# _runs_here has passed it. In $BIN rather than $TMP because /tmp may forbid
# running programs (noexec), and because moving it from there into place is then
# a rename: a full disk or a Ctrl-C can't leave half a binary where a working
# one was.
_stage() {
  mkdir -p "$BIN"
  STAGE="$(mktemp -d "$BIN/.new.XXXXXX")"
}

# _runs_here <path>: 0 if this host can run the binary, otherwise 1, having said
# why. For a new version, before it replaces anything. ldd tells whether it finds
# its libraries: usually it is the glibc here that is older than the one it was
# built against. Then it is started once, for what ldd can't tell: a build for
# another architecture, a missing loader, an instruction this CPU doesn't have.
# What the tool makes of --version is its own business.
# <path> must be the file itself, not a symlink to it: ldd looks for a library
# that is $ORIGIN-relative (the JDK's libjli.so) next to the symlink.
_runs_here() {
  local p="$1" rc=0 line why=
  # shellcheck disable=SC2016  # for that bash to expand
  local -a run=(bash -c 'ulimit -c 0; exec "$0" --version' "$1")
  if have ldd; then why="$( { ldd "$p" 2>&1 || true; } | grep 'not found' || true)"; fi
  if [[ -z "$why" ]]; then
    # Through bash, because timeout would hand a foreign binary to sh as a
    # script. $TMP is $HOME, in case it writes a config file, and a crash must
    # not leave a core dump in the directory you are in.
    have timeout && run=(timeout 5 "${run[@]}")
    HOME="$TMP" "${run[@]}" </dev/null >/dev/null 2>"$TMP/run.err" || rc=$?
    case "$rc" in
      126|127)             why="$(head -n 1 "$TMP/run.err")"; why="${why:-it cannot be started}" ;;
      132|134|135|136|139) why="it crashes when started (SIG$(kill -l "$rc"))" ;;
    esac
  fi
  [[ -n "$why" ]] || return 0
  warn "this build of ${p##*/} cannot run here:"
  why=${why//"$p: "/}; why="${why#line 1: }"   # where bash says it is
  while read -r line; do printf '     %s\n' "$line" >&2; done <<<"$why"
  [[ "$why" != *GLIBC_* ]] \
    || warn "it needs a newer libc than ours ($(ldd --version 2>/dev/null | head -1)) — pin an older version in versions.lock, or install it from conda-forge"
  return 1
}

# _find_bin <dir> <name>: locate the right executable named <name> in an
# extracted archive. Some archives (e.g. broot) ship binaries for many targets,
# so prefer our x86_64 Linux build; fall back to the sole match otherwise.
_find_bin() {
  local d="$1" b="$2" f pat
  for pat in 'x86_64-unknown-linux-musl' 'x86_64-unknown-linux-gnu' \
             'x86_64.*linux' 'linux.*x86_64' 'x86_64' 'amd64'; do
    f="$(find "$d" -type f -name "$b" 2>/dev/null \
          | grep -E "$pat" | grep -Eiv 'android|windows|darwin|\.exe' | head -1)" || true
    [[ -n "$f" ]] && { printf '%s\n' "$f"; return 0; }
  done
  f="$(find "$d" -type f -name "$b" 2>/dev/null \
        | grep -Eiv 'android|windows|darwin|\.exe' | head -1)" || true
  [[ -n "$f" ]] && { printf '%s\n' "$f"; return 0; }
  return 1
}

# _tsv_row <name>: emit the matching, non-comment row from binaries.tsv.
_tsv_row() {
  awk -F'\t' -v n="$1" \
    '!/^[[:space:]]*#/ && NF && $1==n {print; found=1; exit} END{exit !found}' \
    "$ROOTDIR/binaries.tsv"
}

# --- conda-forge helpers (for tools with no clean static binary) -------------
# _conda_find: set the global CONDA_BASE to the base env the tools go into: that
# of the conda on PATH if it is your own, else ~/miniforge3. A conda somebody
# else set up (module load conda, /opt/conda) is read-only, or shared with people
# who didn't ask for these tools. Returns 1 if there is no conda, 2 if there is
# only somebody else's (CONDA_BASE names it). Installs nothing.
_conda_find() {
  local conda rc=1
  for conda in "$(command -v conda || true)" "$HOME/miniforge3/bin/conda"; do
    [[ -x "$conda" ]] || continue
    CONDA_BASE="$("$conda" info --base)" && [[ -d "$CONDA_BASE" ]] \
      || die "could not find the base env of $conda ('conda info --base' failed)"
    if [[ -w "$CONDA_BASE/conda-meta" ]] \
       && [[ -O "$CONDA_BASE/conda-meta" || "$CONDA_BASE" == "$HOME/miniforge3" ]]; then return 0; fi
    rc=2
  done
  return "$rc"
}

# _conda_setup: _conda_find, bootstrapping Miniforge if you have no conda of
# your own.
_conda_setup() {
  local rc=0
  _conda_find || rc=$?
  case "$rc" in
    0) return 0 ;;
    2) warn "the conda in $CONDA_BASE isn't yours to change — bootstrapping your own Miniforge under ~/miniforge3" ;;
    *) warn "no conda found — bootstrapping Miniforge under ~/miniforge3" ;;
  esac
  "$ROOTDIR/scripts/miniforge.sh"
  _conda_find || die "Miniforge bootstrap failed"
}

# _add_mamba: put mamba in a base env that has none: Miniforge before August
# 2023, or Miniconda. Their conda can't be asked to do it, because its classic
# solver is the problem: it can take minutes over one package. So a
# throwaway micromamba (mamba as one static binary) does this one install.
# Not the Miniforge installer's -u: that unpacks the new base over the old one
# and leaves two of everything (python, conda, openssl) on record.
_add_mamba() {
  local plat mm="$TMP/micromamba"
  case "$(arch)" in
    x86_64) plat=linux-64 ;;
    *)      plat="linux-$(arch)" ;;
  esac
  warn "no mamba in $CONDA_BASE — adding it once (this also updates a few base libraries)"
  fetch "https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-$plat" "$mm"
  chmod +x "$mm"
  MAMBA_ROOT_PREFIX="$CONDA_BASE" "$mm" install -y -p "$CONDA_BASE" -c conda-forge mamba
  [[ -x "$CONDA_BASE/bin/mamba" ]] || die "could not add mamba to $CONDA_BASE"
  ok "mamba added to $CONDA_BASE"
}

# _conda_pkgs: print the packages whose commands belong on PATH: what each
# scripts/<tool>.sh gives conda_install, plus visidata and llm, which come from
# conda-forge where there is no pipx, uv or pip.
_conda_pkgs() {
  sed -nE 's/^conda_install ([^ ]+).*/\1/p' "$ROOTDIR"/scripts/*.sh
  printf '%s\n' visidata llm
}

# conda_link: fill $CONDA_LINKS with links to the commands and man pages of the
# _conda_pkgs that are in $CONDA_BASE. shell/init.sh puts that directory on PATH
# rather than $CONDA_BASE/bin, whose python3, perl and openssl would replace the
# system's in every shell. It always does the whole set, so it also catches the
# tools that were installed before there were any links.
conda_link() {
  # shellcheck disable=SC2046  # one argument per package
  python3 - "$CONDA_BASE" "$CONDA_LINKS" $(_conda_pkgs) <<'PY' \
    || die "could not link the conda-forge tools into $CONDA_LINKS"
import glob, json, os, re, shlex, sys

base, links, packages = sys.argv[1], sys.argv[2], sys.argv[3:]
MARKER = "# Written by terminal-setup (conda_link in lib.sh)."
perl = os.path.join(base, "bin/perl")

os.makedirs(links, exist_ok=True)  # even with nothing to link: init.sh looks for it
wanted = set()
for meta in glob.glob(glob.escape(base) + "/conda-meta/*.json"):
    if os.path.basename(meta).rsplit("-", 2)[0] not in packages:  # <name>-<version>-<build>
        continue
    with open(meta) as f:
        files = json.load(f)["files"]
    for file in files:
        folder, name = os.path.split(file)
        if folder == "bin":
            link = os.path.join(links, name)
        elif folder.startswith("share/man/"):  # where man looks, given links on PATH
            link = os.path.join(links, file)
        else:
            continue
        source, new = os.path.join(base, file), link + ".new"
        if not os.path.isfile(source):
            continue
        os.makedirs(os.path.dirname(link), exist_ok=True)
        if os.path.lexists(new):
            os.remove(new)
        with open(source, "rb") as f:
            env_perl = re.match(rb"#! ?/usr/bin/env perl\b", f.read(64))
        if env_perl and os.path.exists(perl):
            # GNU parallel and friends run the first perl on PATH. That was
            # conda's; keep it, as the system's may lack modules, or be missing.
            with open(new, "w") as f:
                f.write("#!/bin/sh\n%s\nexec %s %s \"$@\"\n"
                        % (MARKER, shlex.quote(perl), shlex.quote(source)))
            os.chmod(new, 0o755)
        else:
            os.symlink(source, new)
        os.replace(new, link)
        wanted.add(link)

# Drop what an upgrade or a removal left behind, and nothing of anybody else's.
for folder, _, names in os.walk(links):
    for name in names:
        link = os.path.join(folder, name)
        if os.path.islink(link):
            stale = not os.path.exists(link)
        else:
            with open(link, "rb") as f:
                stale = link not in wanted and MARKER.encode() in f.read(200)
        if stale:
            os.remove(link)
PY
}

# mamba_install <spec>...: install from conda-forge into the base env.
mamba_install() {
  _conda_setup
  [[ -x "$CONDA_BASE/bin/mamba" ]] || _add_mamba
  # Name the environment explicitly, and by path: an activated project must not
  # receive these tools or have its dependencies changed by this setup, and
  # what mamba calls "base" moves with $MAMBA_ROOT_PREFIX.
  log "mamba install -p $CONDA_BASE -c conda-forge $*  (the base env)"
  "$CONDA_BASE/bin/mamba" install -y -p "$CONDA_BASE" -c conda-forge "$@"
  conda_link
}

# conda_install <pkg> [<bin>]: install <pkg>, at its pin, from conda-forge.
# Called at the start of a line in scripts/<tool>.sh, where _conda_pkgs finds it.
conda_install() {
  local pkg="$1" bin="${2:-$1}"
  need "$bin" || return 0
  local ver spec="$pkg"; ver="$(lock_get "$pkg" conda)"
  [[ -n "$ver" ]] && spec="$pkg=$ver"
  mamba_install "$spec"
  ok "$pkg installed with mamba ($CONDA_LINKS/$bin, from $CONDA_BASE)"
}
