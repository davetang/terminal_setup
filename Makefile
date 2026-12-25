SHELL := /bin/bash
ROOT  := $(dir $(realpath $(firstword $(MAKEFILE_LIST))))
.DEFAULT_GOAL := help
.NOTPARALLEL:                 # steps share ~/bin and conda; keep it sequential

# Tools installed as prebuilt binaries into ~/bin (see binaries.tsv).
BINTOOLS := bat eza fd rg sd dust duf procs btop delta hyperfine \
            jq yq mlr csvtk seqkit duckdb \
            fzf zoxide atuin yazi broot \
            starship direnv \
            just chezmoi age xh tldr lazygit uv \
            shellcheck shfmt ruff air jarl \
            gh tea pandoc viddy trippy tt ttyper

# Tools with no clean static binary — installed from conda-forge.
# coreutils is conda-forge's gnu-coreutils: gls, gcat, gsort — g-prefixed, so
# it cannot shadow the system's (see scripts/coreutils.sh).
CONDATOOLS := tmux zsh datamash parallel pv goaccess xclip ncdu \
              tree pigz coreutils

# Pure-Python tools — installed with pipx/pip (conda-forge as a fallback).
PIPTOOLS := visidata llm

# Language toolchains, from each vendor's own tarball into ~/bin/<name>-<ver>/.
# Hundreds of MB each and useful to far fewer people than the tools above, so
# they are NOT part of 'make install' — ask for them by name.
SDKTOOLS := go openjdk

.PHONY: help deps check outdated update install setup uninstall miniforge freeze \
        binaries conda-tools pip-tools sdks rig ollama sendcb notify showimg termcheck screen ohmyzsh tldr-pages \
        $(BINTOOLS) $(CONDATOOLS) $(PIPTOOLS) $(SDKTOOLS)

help: ## Show this help
	@echo "no-root terminal setup — installs modern CLI tools under \$$HOME/bin"
	@echo
	@awk 'BEGIN{FS=":.*##"} /^[a-zA-Z0-9_-]+:.*##/{printf "  \033[36m%-12s\033[0m %s\n",$$1,$$2}' $(MAKEFILE_LIST)
	@echo
	@echo "  Groups : binaries  conda-tools  pip-tools  sdks"
	@echo "  Single : make bat   make fzf   make tmux   ...  (any tool name)"
	@echo "  Extras : make sdks (go, openjdk)   make rig   make ollama   make ohmyzsh   make tldr-pages   — not in 'make install'"
	@echo "  Reinst.: FORCE=1 make bat"

deps: ## Preflight: check prerequisites (read-only)
	@$(ROOT)deps.sh

check: ## Report install status of every tool
	@$(ROOT)scripts/status.sh

outdated: ## Report tools not at their versions.lock pin (UPSTREAM=1: and pins behind upstream)
	@$(ROOT)scripts/outdated.sh

update: ## Pull this repo, then bring the tools installed here up to their pins
	@$(ROOT)scripts/update.sh

freeze: ## Pin every tool (TOOLS="fzf bat": only these) to its newest version -> versions.lock
	@$(ROOT)scripts/freeze.sh

# The targets that install several tools are run.sh's, which carries on past one
# that fails and lists them at the end; make would stop there.
install: ## Install the whole curated set
	@$(ROOT)run.sh install

binaries: ## Install every ~/bin release-binary tool
	@$(ROOT)run.sh binaries

$(BINTOOLS):
	@$(ROOT)scripts/binary.sh $@

conda-tools: ## Install the conda-forge tools (tmux, zsh, tree, pigz, coreutils, ...)
	@$(ROOT)run.sh conda-tools

$(CONDATOOLS):
	@$(ROOT)scripts/$@.sh

pip-tools: ## Install pip/pipx tools (visidata, llm)
	@$(ROOT)run.sh pip-tools

$(PIPTOOLS):
	@$(ROOT)scripts/$@.sh

sdks: ## Install the language toolchains (go, openjdk) — not in 'make install'
	@$(ROOT)run.sh sdks

$(SDKTOOLS):
	@$(ROOT)scripts/$@.sh

rig: ## Install rig, the R version manager, in user mode (no R yet) — not in 'make install'
	@$(ROOT)scripts/rig.sh

ohmyzsh: ## Install Oh My Zsh into ~/.oh-my-zsh and wire it into ~/.zshrc
	@$(ROOT)scripts/ohmyzsh.sh

tldr-pages: tldr ## Copy tldr/ into tealdeer's custom pages dir (installs tealdeer first)
	@$(ROOT)scripts/tldr_pages.sh

ollama: ## Install the ollama CLI, client only (queries a server, can't serve) — not in 'make install'
	@$(ROOT)scripts/ollama.sh

sendcb: ## Install sendcb: copy to your local clipboard, over SSH too (OSC 52)
	@$(ROOT)scripts/sendcb.sh

notify: ## Install notify: desktop notifications on your own machine, over SSH too
	@$(ROOT)scripts/notify.sh

showimg: ## Install showimg: images in your own terminal, over SSH too
	@$(ROOT)scripts/showimg.sh

termcheck: ## Install termcheck: what gets through to your own terminal, and the fixes
	@$(ROOT)scripts/termcheck.sh

screen: ## Build GNU Screen 5 from source (24-bit colour; needs gcc + make)
	@$(ROOT)scripts/screen.sh

miniforge: ## Bootstrap Miniforge under ~/miniforge3 if you have no conda of your own
	@$(ROOT)scripts/miniforge.sh

setup: ## Wire ~/bin + tool init into your shell rc (idempotent)
	@$(ROOT)scripts/setup_shell.sh

uninstall: ## Remove the ~/bin binaries this repo installed
	@$(ROOT)scripts/uninstall.sh
