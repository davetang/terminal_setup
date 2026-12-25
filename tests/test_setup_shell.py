"""Check 'make setup': the block it adds to your shell rc, and its repair of one
that points to where this repo used to be.

The rc files are yours, so nothing in them but that one line may change.
"""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BEGIN, END = "# >>> terminal-setup >>>\n", "# <<< terminal-setup <<<\n"


class SetupShellTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="setup-shell-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.rc = self.home / ".bashrc"
        self.repo = self.make_repo("src/repo with spaces")

    def make_repo(self, name):
        repo = self.home / name
        for folder in ("scripts", "shell"):
            (repo / folder).mkdir(parents=True)
        for file in ("lib.sh", "scripts/setup_shell.sh"):
            shutil.copy2(ROOT / file, repo / file)
        (repo / "shell/init.sh").write_text(f"loaded='{name}'\n")
        return repo

    def bash(self, *args, **env):
        result = subprocess.run(
            [shutil.which("bash"), *map(str, args)], capture_output=True, text=True, timeout=30,
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", **env})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def setup_shell(self, repo=None, **env):
        return self.bash((repo or self.repo) / "scripts/setup_shell.sh", **env)

    def loaded(self):
        """Which repo a new shell loads."""
        return self.bash("-c", '. "$HOME/.bashrc"; echo "${loaded-nothing}"').stdout.strip()

    def test_adds_one_block(self):
        self.rc.write_text("mine=1\n")
        self.assertIn("wired", self.setup_shell().stdout)
        text = self.rc.read_text()
        self.assertTrue(text.startswith("mine=1\n\n" + BEGIN) and text.endswith(END), text)
        self.assertEqual(self.loaded(), "src/repo with spaces")
        self.assertIn("already wired", self.setup_shell().stdout)
        self.assertEqual(self.rc.read_text(), text)

    def test_missing_rc_is_not_created(self):
        self.assertIn("does not exist", self.setup_shell().stderr)
        self.assertFalse(self.rc.exists())

    def test_moved_repo_is_repaired(self):
        around = ("before=1\nsource /elsewhere/shell/init.sh  # not ours\n", "after=$HOME\\t'x'\n")
        self.rc.write_text(around[0])
        self.setup_shell()
        with self.rc.open("a") as rc:
            rc.write(around[1])
        # As dotfile managers have it: a link, to a file with a mode of its own.
        real = self.home / "dotfiles-bashrc"
        self.rc.rename(real)
        real.chmod(0o600)
        self.rc.symlink_to(real)
        new = self.home / "moved here"
        self.repo.rename(new)
        self.assertEqual(self.loaded_quietly(), "nothing")
        old = self.rc.read_text().splitlines()

        result = self.setup_shell(new)
        self.assertIn("repaired", result.stdout)
        self.assertIn("src/repo with spaces/shell/init.sh, which is gone", result.stdout)
        self.assertEqual(self.loaded_quietly(), "src/repo with spaces")  # what its init.sh says
        changed = [(a, b) for a, b in zip(old, self.rc.read_text().splitlines()) if a != b]
        self.assertEqual(len(changed), 1, changed)
        self.assertEqual(len(old), len(self.rc.read_text().splitlines()))
        self.assertTrue(self.rc.is_symlink())
        self.assertEqual(real.stat().st_mode & 0o777, 0o600)
        self.assertIn("already wired", self.setup_shell(new).stdout)

    def loaded_quietly(self):
        # This rc also sources a file that isn't there.
        result = subprocess.run(
            [shutil.which("bash"), "-c", '. "$HOME/.bashrc" 2>/dev/null; echo "${loaded-nothing}"'],
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
        return result.stdout.strip()

    def test_another_copy_is_only_switched_to_on_request(self):
        self.rc.write_text("")
        self.setup_shell()
        other = self.make_repo("other")
        text = self.rc.read_text()
        self.assertIn("loads another copy", self.setup_shell(other).stderr)
        self.assertEqual(self.rc.read_text(), text)
        self.assertIn("now loads", self.setup_shell(other, FORCE="1").stdout)
        self.assertEqual(self.loaded(), "other")

    def test_a_path_of_your_own_making_is_understood(self):
        # The same block for machines with different home directories.
        for path in ('"$HOME/src/repo with spaces/shell/init.sh"',
                     "~/src/repo\\ with\\ spaces/shell/init.sh"):
            with self.subTest(path=path):
                text = f"{BEGIN}TS_STARSHIP=0\n[ -f {path} ] && source {path}\n{END}"
                self.rc.write_text(text)
                self.assertIn("already wired", self.setup_shell().stdout)
                self.assertEqual(self.rc.read_text(), text)

    def test_a_block_that_was_switched_off_stays_off(self):
        text = f"{BEGIN}# [ -f /gone/shell/init.sh ] && source /gone/shell/init.sh\n{END}"
        self.rc.write_text(text)
        self.assertIn("nothing in it loads", self.setup_shell().stderr)
        self.assertEqual(self.rc.read_text(), text)


if __name__ == "__main__":
    unittest.main()
