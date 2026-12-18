# terminal_setup

> Every tool the terminal_setup repo installs, by what it is for.
> For examples of any one of them, run tldr with its name.
> More information: <https://github.com/davetang/terminal_setup>.

- Examples for one tool, or search this list:

`tldr {{rg}}`
`tldr terminal_setup | grep -i {{json}}`

- Files and disk space:

`{{eza}}         ls with colours, git status and a tree view`
`{{tree}}        the original recursive directory listing`
`{{fd}}          find, simpler and faster`
`{{bat}}         cat with syntax highlighting`
`{{yazi}}        file manager (ya is its package manager)`
`{{broot}}       fuzzy navigation of a directory tree`
`{{zoxide}}      smarter cd: z jumps to directories you use`
`{{dust}}        du as a tree`
`{{ncdu}}        browse disk usage and delete in place`
`{{duf}}         df, friendlier`
`{{pigz}}        gzip on every core (and unpigz)`
`{{gls}}         newer GNU coreutils, g-prefixed: gls, gsort, gdate`

- Searching and editing text:

`{{rg}}          ripgrep: recursive grep`
`{{fzf}}         fuzzy finder for any list`
`{{sd}}          sed for simple find and replace`
`{{pandoc}}      convert between document formats`
`{{llm}}         prompt language models, pipe text into them`

- Data:

`{{jq}}          query and transform JSON`
`{{yq}}          query and transform YAML (JSON and XML too)`
`{{mlr}}         Miller: awk and cut for CSV, TSV and JSON`
`{{csvtk}}       CSV and TSV toolkit`
`{{datamash}}    group-by statistics`
`{{duckdb}}      SQL over CSV, Parquet and JSON files`
`{{vd}}          visidata: explore tables interactively`
`{{seqkit}}      FASTA and FASTQ toolkit`

- Shell and sessions:

`{{zsh}}         the shell`
`{{starship}}    prompt for any shell`
`{{atuin}}       searchable shell history (Ctrl-R)`
`{{direnv}}      environment variables per directory`
`{{tmux}}        terminal multiplexer`
`{{screen}}      GNU Screen 5, with 24-bit colour`
`{{tldr}}        examples for a command (this client is tealdeer)`
`{{chezmoi}}     manage dotfiles across machines`

- From a remote shell to the machine you are sitting at:

`{{sendcb}}      copy to your own clipboard, over SSH too`
`{{notify}}      desktop notification when a long command ends`
`{{showimg}}     show an image or plot in your terminal`
`{{termcheck}}   report which of these get through, and the fixes`
`{{xclip}}       pipe to and from the X11 clipboard`

- Running and watching commands:

`{{btop}}        top, with graphs`
`{{procs}}       ps, with colours and search`
`{{viddy}}       watch, with diffs and a time machine`
`{{parallel}}    run jobs across cores`
`{{pv}}          progress and speed of a pipe`
`{{hyperfine}}   benchmark commands`
`{{just}}        run project tasks, friendlier than make`

- Network, web and encryption:

`{{xh}}          HTTP requests, friendlier than curl`
`{{trip}}        trippy: traceroute and ping in one`
`{{goaccess}}    web server log analyser`
`{{age}}         encrypt files (with age-keygen, age-inspect)`

- Git:

`{{lazygit}}     stage, commit, branch and rebase in a TUI`
`{{delta}}       readable git diff`
`{{gh}}          GitHub: issues, pull requests, releases`
`{{tea}}         Gitea: issues, pull requests, releases`

- Writing code:

`{{uv}}          Python packages, projects and versions (and uvx)`
`{{ruff}}        lint and format Python`
`{{air}}         format R`
`{{jarl}}        lint R`
`{{shellcheck}}  lint shell scripts`
`{{shfmt}}       format shell scripts`

- Typing practice:

`{{tt}}          typing speed test`
`{{ttyper}}      typing test with accuracy per key`

- Extras that make install leaves out (install with the command shown):

`{{go}}          Go, with gofmt: make go`
`{{java}}        openjdk, with javac: make openjdk`
`{{rig}}         R versions: make rig, then rig add release for R`
`{{ollama}}      client for an Ollama server: make ollama`
`{{omz}}         Oh My Zsh, for zsh: make ohmyzsh`

- What is installed here, and what is out of date (run in the repo):

`make check`
`make outdated`

- Pull the repo, then bring this machine up to its pinned versions:

`make update`

- Look for newer releases, then move some pins to them (no TOOLS: all):

`UPSTREAM=1 make outdated`
`make freeze TOOLS="{{fzf bat}}"`
