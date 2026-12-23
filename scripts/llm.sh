#!/usr/bin/env bash
# llm — Simon Willison's CLI for large language models: one-shot prompts, pipes,
# chat, templates, and a SQLite log of everything you asked. Talks to hosted
# APIs (OpenAI out of the box, others via plugins) and to local servers.
# Pure Python, needs >= 3.10. Prefers pipx, then uv tool, then pip --user, then
# conda-forge.
# Honours the pin in versions.lock (channel: pip).
#
# Optionally install plugins at the same time (works on an existing install too):
#   TS_LLM_PLUGINS='llm-ollama llm-anthropic' make llm
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"

ver="$(lock_get llm pip)"
pipspec="llm";        [[ -n "$ver" ]] && pipspec="llm==$ver"
condaspec="llm";      [[ -n "$ver" ]] && condaspec="llm=$ver"

# llm needs Python >= 3.10. On an older interpreter pip either refuses outright
# or quietly resolves to some ancient release, so hand those hosts to
# conda-forge, which brings its own Python.
py_ok() {
  have python3 || return 1
  python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null
}

# _llm_bin: print the llm executable, including the spots a fresh install lands
# in that aren't on PATH yet in this shell.
_llm_bin() {
  local p
  p="$(command -v llm 2>/dev/null)" && { printf '%s\n' "$p"; return 0; }
  for p in "$BIN/llm" "$HOME/.local/bin/llm" "$HOME/miniforge3/bin/llm"; do
    [[ -x "$p" ]] && { printf '%s\n' "$p"; return 0; }
  done
  return 1
}

# _plugin_args <llm>...: print the uv arguments, one per line, that ask for the
# plugins of each of these llms again: by name if they came from PyPI, otherwise
# from the same URL or checkout. It reads the metadata installed beside an llm
# and never runs it, so one that a Python upgrade broke keeps its plugins too.
_plugin_args() {
  python3 - "$@" <<'PY'
import glob, json, os, sys
from importlib.metadata import distributions
from urllib.parse import unquote, urlsplit

# <prefix>/bin/llm goes with <prefix>/lib/python3*/site-packages, whether the
# prefix is a uv or pipx venv (~/.local/bin/llm links into it), ~/.local or conda.
prefixes = {os.path.dirname(os.path.dirname(os.path.realpath(p))) for p in sys.argv[1:]}
sites = [site for prefix in prefixes
         for site in glob.glob(glob.escape(prefix) + "/lib*/python3*/site-packages")]
args = {}
for dist in distributions(path=sites):
    name = dist.metadata["Name"]
    if name == "llm" or not any(e.group == "llm" for e in dist.entry_points):
        continue
    source = json.loads(dist.read_text("direct_url.json") or "{}")  # none from PyPI
    url, vcs = source.get("url"), source.get("vcs_info")
    if not url:
        args[name] = ["--with", name]
    elif source.get("dir_info", {}).get("editable"):
        args[name] = ["--with-editable", unquote(urlsplit(url).path)]
    else:
        if vcs:
            url = vcs["vcs"] + "+" + url
            if vcs.get("requested_revision"):
                url += "@" + vcs["requested_revision"]
        if source.get("subdirectory"):
            url += "#subdirectory=" + source["subdirectory"]
        args[name] = ["--with", f"{name} @ {url}"]
for name in sorted(args):
    print(*args[name], sep="\n")
PY
}

if need llm; then
  if ! py_ok; then
    warn "python3 $(python3 -V 2>&1 | awk '{print $2}') is too old for llm (needs >= 3.10) — installing from conda-forge"
    mamba_install "$condaspec"
  elif use_pipx; then
    pipx_args=(install)
    [[ "$FORCE" == 1 ]] && pipx_args+=(--force)
    log "pipx ${pipx_args[*]} $pipspec"
    pipx "${pipx_args[@]}" "$pipspec"
  elif uv="$(uv_bin)"; then
    uv_args=(tool install)
    [[ "$FORCE" == 1 ]] && uv_args+=(--force)
    # uv builds a new venv for each version, without what 'llm install' put in
    # the old one, so ask for those plugins as well. If one can't be had, uv
    # stops before it touches the llm that is there. pipx and pip upgrade in place.
    old=() hint=
    for p in "$(_llm_bin || true)" "$HOME/.local/bin/llm"; do
      if [[ -x "$p" ]]; then old+=("$p"); fi
    done
    if (( ${#old[@]} )); then
      _plugin_args "${old[@]}" > "$TMP/plugins" \
        || die "llm: could not read which plugins ${old[0]} has, so nothing was changed — to go on without them: uv tool uninstall llm, then make llm"
      while IFS= read -r arg; do uv_args+=("$arg"); done < "$TMP/plugins"
      [[ -s "$TMP/plugins" ]] && hint=" — if a plugin is in the way, 'llm uninstall <plugin>' drops it"
    fi
    log "uv ${uv_args[*]} $pipspec"
    "$uv" "${uv_args[@]}" "$pipspec" || die "llm: uv could not install $pipspec (above)$hint"
  elif have pip3 || have pip; then
    pip="$(command -v pip3 || command -v pip)"
    log "$pip install --user $pipspec"
    "$pip" install --user "$pipspec"
  else
    warn "no pipx, uv or pip — installing llm via conda-forge"
    mamba_install "$condaspec"
  fi
  ok "llm installed ($(_llm_bin || echo 'restart shell / check ~/.local/bin on PATH'))"
fi

# --- plugins (optional) ------------------------------------------------------
# 'llm install' is pip inside llm's own environment, so it does the right thing
# whether llm came from pipx, uv, pip --user or conda (llm depends on pip, so
# a uv venv has it too). Runs even when llm was already present, so you can add
# plugins to an existing install.
if [[ -n "${TS_LLM_PLUGINS:-}" ]]; then
  if llmbin="$(_llm_bin)"; then
    for plugin in $TS_LLM_PLUGINS; do
      log "llm install $plugin"
      "$llmbin" install "$plugin"
      ok "plugin $plugin installed"
    done
  else
    warn "llm not found on PATH — skipping plugins ($TS_LLM_PLUGINS)"
  fi
fi

log "llm done — 'llm keys set openai' to add a key, or 'llm install llm-ollama' to use the models on your \$OLLAMA_HOST server"
