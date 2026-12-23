"""Check which tool has Ctrl-R once shell/init.sh has loaded them all.

fzf and atuin both bind it in their shell integration, and the last one loaded
wins. The docs promise atuin. The tools are stand-ins that print an assignment
where the real ones print a key binding, so nothing needs to be installed.
"""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ShellInitTests(unittest.TestCase):
    def test_atuin_has_ctrl_r(self):
        self.check_owner({"fzf", "atuin"}, "atuin")

    def test_fzf_has_ctrl_r_without_atuin(self):
        self.check_owner({"fzf"}, "fzf")

    def check_owner(self, tools, expected):
        for shell in ("bash", "zsh"):
            path = shutil.which(shell)
            if path is None:
                continue
            with self.subTest(shell=shell), \
                    tempfile.TemporaryDirectory(prefix="shell-init-test-") as home:
                bindir = Path(home, "bin")
                bindir.mkdir()
                for tool in tools:
                    (bindir / tool).write_text(f"#!/bin/sh\necho 'ctrl_r={tool}'\n")
                    (bindir / tool).chmod(0o755)
                # Only ~/bin on PATH, so the host's own fzf or atuin stay out.
                result = subprocess.run(
                    [path, "-c", '. "$0"; echo "$ctrl_r"', str(ROOT / "shell/init.sh")],
                    env={"HOME": home, "PATH": str(bindir)},
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual((result.stdout.strip(), result.stderr), (expected, ""))


if __name__ == "__main__":
    unittest.main()
