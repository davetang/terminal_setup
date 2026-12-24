"""Check that the conda-forge tools reach PATH, and nothing else in conda's base does.

~/bin/conda-tools holds a link to each command of the packages this repo
installs. All of ~/miniforge3/bin would bring conda's python3, perl and openssl
along, to replace the system's in every shell. conda and its base env are
stand-ins, so nothing is downloaded.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
LINK = 'source "$1/lib.sh"; _conda_find; conda_link'
PERL_SCRIPT = "#!/usr/bin/env perl -w\n"
PACKAGES = {
    "tmux-3.8a_-h1_0": {"bin/tmux": "", "share/man/man1/tmux.1": "", "share/doc/tmux": ""},
    "gnu-coreutils-9.12-h1_0": {"bin/gls": "", "bin/g[": ""},
    "parallel-20260922-pl5_0": {"bin/parallel": PERL_SCRIPT, "bin/sem": PERL_SCRIPT,
                                "bin/env_parallel.bash": "#!/usr/bin/env bash\n"},
    "perl-5.44.0-h1_0": {"bin/perl": '#!/bin/sh\necho "conda\'s perl:" "$@"\n'},
    "python-3.14.1-h1_0": {"bin/python3": ""},
    "tmux-plugins-1.0-h1_0": {"bin/tpm": ""},  # not tmux, whatever it begins with
}


class CondaLinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="conda-links-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home with spaces"
        self.links = self.home / "bin/conda-tools"

    def make_base(self, base):
        for package, files in PACKAGES.items():
            for name, text in files.items():
                self.script(base / name, text or "#!/bin/sh\n")
            meta = base / f"conda-meta/{package}.json"
            meta.parent.mkdir(exist_ok=True)
            meta.write_text(json.dumps({"files": list(files)}))
        for name in ("bin/conda", "condabin/conda", "condabin/mamba"):
            self.script(base / name, f"#!/bin/sh\necho '{base}'\n")
        return base

    @staticmethod
    def script(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    def run_shell(self, *command, path="/usr/bin:/bin"):
        result = subprocess.run(command, env={"HOME": str(self.home), "PATH": path},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        return result.stdout

    def link(self, **kwargs):
        self.run_shell(shutil.which("bash"), "-c", LINK, "test", str(ROOT), **kwargs)

    def linked(self):
        return sorted(str(p.relative_to(self.links)) for p in self.links.rglob("*")
                      if not p.is_dir())

    def on_path(self, *commands):
        """What each command is, in a new shell with shell/init.sh loaded."""
        found = {}
        for shell in ("bash", "zsh"):
            if shutil.which(shell):
                script = ('. "$0"; for c; do printf "%s=%s\\n" "$c" '
                          '"$(command -v "$c")"; done')
                out = self.run_shell(shutil.which(shell), "-c", script,
                                     str(ROOT / "shell/init.sh"), *commands)
                found[shell] = dict(line.split("=", 1) for line in out.splitlines())
        self.assertEqual(len({str(f) for f in found.values()}), 1, found)
        return found["bash"]

    def test_only_this_repos_tools_are_linked(self):
        base = self.make_base(self.home / "miniforge3")
        self.link()
        self.assertEqual(self.linked(), ["env_parallel.bash", "g[", "gls", "parallel", "sem",
                                         "share/man/man1/tmux.1", "tmux"])
        self.assertEqual((self.links / "tmux").resolve(), (base / "bin/tmux").resolve())

    def test_parallel_keeps_condas_perl(self):
        base = self.make_base(self.home / "miniforge3")
        self.link()
        out = self.run_shell(str(self.links / "parallel"), "a  b", path="/nonexistent")
        self.assertEqual(out, f"conda's perl: {base}/bin/parallel a  b\n")
        # Meant to be sourced, so it must stay the file itself.
        self.assertTrue((self.links / "env_parallel.bash").is_symlink())

    def test_removed_tools_lose_their_links(self):
        base = self.make_base(self.home / "miniforge3")
        self.link()
        (self.links / "mine").write_text("#!/bin/sh\n")
        for package in ("tmux-3.8a_-h1_0", "parallel-20260922-pl5_0"):
            for name in PACKAGES[package]:
                (base / name).unlink()
            (base / f"conda-meta/{package}.json").unlink()
        self.link()
        self.assertEqual(self.linked(), ["g[", "gls", "mine"])

    def test_new_shells_get_the_tools_but_not_condas_python(self):
        base = self.make_base(self.home / "miniforge3")
        self.link()
        found = self.on_path("tmux", "gls", "conda", "mamba", "python3", "perl")
        self.assertEqual(found.pop("tmux"), f"{self.links}/tmux")
        self.assertEqual(found.pop("gls"), f"{self.links}/gls")
        self.assertEqual(found.pop("conda"), f"{base}/condabin/conda")
        self.assertEqual(found.pop("mamba"), f"{base}/condabin/mamba")
        for command, path in found.items():
            self.assertNotIn(str(self.home), path, command)

    def test_tools_in_another_conda_are_found_too(self):
        base = self.make_base(self.home / "miniconda3")
        self.link(path=f"{base}/condabin:/usr/bin:/bin")
        self.assertEqual(self.on_path("tmux")["tmux"], f"{self.links}/tmux")

    def test_a_pull_without_the_links_takes_nothing_away(self):
        # shell/init.sh is read from the repo, so it changes before the links exist.
        base = self.make_base(self.home / "miniforge3")
        self.assertEqual(self.on_path("tmux")["tmux"], f"{base}/bin/tmux")

    def test_every_conda_tool_gets_linked(self):
        makefile = (ROOT / "Makefile").read_text().replace("\\\n", " ")
        tools = set(re.search(r"^CONDATOOLS\s*:=(.*)$", makefile, re.M)[1].split())
        packages = self.run_shell(shutil.which("bash"), "-c",
                                  'source "$1/lib.sh"; _conda_pkgs', "test", str(ROOT))
        self.assertEqual(set(packages.split()),
                         tools - {"coreutils"} | {"gnu-coreutils", "visidata", "llm"})


if __name__ == "__main__":
    unittest.main()
