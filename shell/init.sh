# shell/init.sh — terminal-setup shell integration.
# Sourced from ~/.bashrc / ~/.zshrc by 'make setup'. Safe for bash and zsh.

# Put our no-root install dirs first on PATH.
# ~/bin/conda-tools has a link to each conda-forge tool (conda_link in lib.sh),
# and condabin has conda and mamba. Not ~/miniforge3/bin: its python3, perl and
# openssl would replace the system's in every shell. That only happens where
# 'make update' hasn't made the links yet, so that a 'git pull' on its own
# doesn't take tmux away.
if [ -d "$HOME/bin/conda-tools" ]; then
  [ -d "$HOME/miniforge3/condabin" ] && case ":$PATH:" in *":$HOME/miniforge3/condabin:"*) ;; *) export PATH="$HOME/miniforge3/condabin:$PATH" ;; esac
  case ":$PATH:" in *":$HOME/bin/conda-tools:"*) ;; *) export PATH="$HOME/bin/conda-tools:$PATH" ;; esac
fi
case ":$PATH:" in *":$HOME/bin:"*) ;; *) export PATH="$HOME/bin:$PATH" ;; esac
[ -d "$HOME/.local/bin" ] && case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac
[ ! -d "$HOME/bin/conda-tools" ] && [ -d "$HOME/miniforge3/bin" ] && case ":$PATH:" in *":$HOME/miniforge3/bin:"*) ;; *) export PATH="$HOME/miniforge3/bin:$PATH" ;; esac

# Which shell are we in?
if [ -n "${ZSH_VERSION:-}" ]; then _ts_sh=zsh
elif [ -n "${BASH_VERSION:-}" ]; then _ts_sh=bash
else _ts_sh=; fi

if [ -n "$_ts_sh" ]; then
  # starship assigns PROMPT/RPROMPT itself, so it and an oh-my-zsh theme cannot
  # coexist: this file is sourced last, so starship would always win and the
  # theme you picked would never appear. Skip it when a theme is selected.
  # bash is unaffected — no oh-my-zsh there — so it still gets starship.
  # Override either way with TS_STARSHIP=1 (always) or TS_STARSHIP=0 (never).
  _ts_starship="${TS_STARSHIP:-}"
  if [ -z "$_ts_starship" ]; then
    if [ -n "${ZSH_THEME:-}" ]; then _ts_starship=0; else _ts_starship=1; fi
  fi
  [ "$_ts_starship" = 1 ] && command -v starship >/dev/null 2>&1 && eval "$(starship init $_ts_sh)"
  command -v zoxide   >/dev/null 2>&1 && eval "$(zoxide init $_ts_sh)"
  # fzf before atuin: both bind Ctrl-R and the last one wins. This way atuin has
  # it, and fzf keeps Ctrl-T and Alt-C (and Ctrl-R where atuin isn't installed).
  command -v fzf      >/dev/null 2>&1 && eval "$(fzf --$_ts_sh 2>/dev/null)"
  command -v atuin    >/dev/null 2>&1 && eval "$(atuin init $_ts_sh)"
  command -v direnv   >/dev/null 2>&1 && eval "$(direnv hook $_ts_sh)"
  # notify's hook: a command that runs for a minute or more notifies when it
  # finishes. Last, because in bash it has to be first in PROMPT_COMMAND to see
  # the command's exit status, and starship, atuin and direnv put themselves at
  # the front too. Needs bash 4.4+; it does nothing in older bash or
  # non-interactive shells. TS_NOTIFY_HOOK=0 above this block turns it off.
  [ "${TS_NOTIFY_HOOK:-1}" != 0 ] && [ -f "$HOME/bin/notify-hook.sh" ] && . "$HOME/bin/notify-hook.sh"
fi
unset _ts_sh _ts_starship

# --- bat: pin a theme so it never probes the terminal ---
# bat's default (--theme=auto) asks the terminal for its foreground/background
# colours (OSC 10/11 + DA1) to choose a light or dark theme. The terminal answers
# by writing the reply into *stdin*. Under tmux that reply is proxied, so it can
# land after bat has exited — and whoever owns the terminal next reads it as
# typed keys: zsh's vi-mode takes the leading ESC as "normal mode" and the
# "rgb:..." payload as commands, less takes the 'g' as "go to first line".
# Pinning any concrete theme skips the probe. Any name from 'bat --list-themes'
# works; 'ansi' is the fallback if you want bat to follow your terminal palette
# instead of these fixed colours.
[ -z "${BAT_THEME:-}" ] && export BAT_THEME="Monokai Extended"

# --- ollama (client only) ---
# The installed ollama can query a server but not run one. Uncomment and point
# it at yours; the default is http://127.0.0.1:11434. The llm-ollama plugin
# reads the same variable, so setting it here covers both tools.
# export OLLAMA_HOST=http://gpu-box:11434

# --- llm ---
# Keys are normally stored with 'llm keys set <name>' (in
# ~/.config/io.datasette.llm/keys.json), so nothing is needed here. Environment
# variables are the alternative if you'd rather not keep keys on disk:
# export OPENAI_API_KEY=...      # the built-in OpenAI models
# export ANTHROPIC_API_KEY=...   # needs: llm install llm-anthropic
# LLM_MODEL overrides the default model for this shell only:
# export LLM_MODEL=gpt-4.1-mini

# --- language toolchains ('make sdks'; nothing below fires if you skipped it) ---
# `go install` writes to $GOPATH/bin — ~/go/bin by default, which is NOT the
# ~/bin this repo owns. Appended, not prepended: programs you built yourself
# should not quietly shadow the curated set.
_ts_gobin="${GOPATH:-$HOME/go}/bin"
[ -d "$_ts_gobin" ] && case ":$PATH:" in *":$_ts_gobin:"*) ;; *) export PATH="$PATH:$_ts_gobin" ;; esac
unset _ts_gobin

# `java` needs nothing here — the launcher resolves ~/bin/java back to its own
# JDK. Maven, Gradle and sbt are the reason: they read JAVA_HOME instead of
# asking java where it lives, so derive it from the symlink 'make openjdk' made.
#
# Deliberately no ~/bin/jdk-*/ glob: this file is sourced by zsh too, and zsh's
# default NOMATCH makes an unmatched glob an error rather than a literal, so
# every shell without a JDK installed would start with a complaint. Following
# the symlink also picks the JDK you actually linked rather than whichever
# directory happens to sort last, if you keep more than one.
if [ -z "${JAVA_HOME:-}" ] && [ -x "$HOME/bin/java" ]; then
  _ts_java="$(readlink -f "$HOME/bin/java" 2>/dev/null)"
  case "$_ts_java" in
    */bin/java) JAVA_HOME="${_ts_java%/bin/java}"; export JAVA_HOME ;;
  esac
  unset _ts_java
fi

# --- optional aliases (uncomment the ones you want) ---
# command -v bat  >/dev/null 2>&1 && alias cat='bat --paging=never'
# command -v eza  >/dev/null 2>&1 && { alias ls='eza --group-directories-first'; alias ll='eza -lag --git'; }
# 'make tree' installs the real tree, so this one now shadows a tool you have:
# command -v eza  >/dev/null 2>&1 && alias tree='eza --tree'
# command -v fd   >/dev/null 2>&1 && alias find='fd'
# command -v rg   >/dev/null 2>&1 && alias grep='rg'
# command -v dust >/dev/null 2>&1 && alias du='dust'
# command -v duf  >/dev/null 2>&1 && alias df='duf'
# command -v procs>/dev/null 2>&1 && alias ps='procs'
# command -v btop >/dev/null 2>&1 && alias top='btop'
# 'make coreutils' installs GNU coreutils g-prefixed (gls, gsort, gdate) so it
# can't shadow the system's. Uncomment to prefer it where it is installed:
# command -v gsort >/dev/null 2>&1 && alias sort='gsort'
# command -v gdate >/dev/null 2>&1 && alias date='gdate'
