"""Run with: python3 -m unittest discover -s tests -v.

Exercise the installers with a fake Mamba that defaults to the active
environment, so accidental writes to a project environment are observable.
No packages are downloaded or installed.
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FAKE_CONDA = r'''
import os
import sys

if sys.argv[1:] != ["info", "--base"]:
    raise SystemExit("Unexpected Conda invocation: " + repr(sys.argv[1:]))
print(os.environ["TEST_CONDA_BASE"])
'''
FAKE_MAMBA = r'''
import os
from pathlib import Path
import sys

args = sys.argv[1:]
base = Path(os.environ["TEST_CONDA_BASE"])
target = Path(os.environ.get("CONDA_PREFIX", str(base)))
for flag in ("-n", "--name"):
    if flag in args:
        name = args[args.index(flag) + 1]
        root = Path(os.environ.get("MAMBA_ROOT_PREFIX", str(base)))
        target = root if name == "base" else root / "envs" / name
for flag in ("-p", "--prefix"):
    if flag in args:
        target = Path(args[args.index(flag) + 1])

if args[0] == "install":
    (target / "installed-spec").write_text(args[-1])
else:
    raise SystemExit("Unexpected Mamba invocation: " + repr(args))
'''


class CondaBaseTests(unittest.TestCase):
    def test_installers_use_base(self):
        for active in (False, True):
            for script, package in (("tmux", "tmux"),
                                    ("visidata", "visidata"), ("llm", "llm")):
                with self.subTest(script=script, active=active):
                    self.check_installer(script, package, active)

    def check_installer(self, script, package, active):
        with tempfile.TemporaryDirectory(prefix="conda-base-test-") as tmp:
            root = Path(tmp)
            base, project, commands = (root / "base with spaces", root / "project",
                                       root / "commands with spaces")
            elsewhere = root / "other-mamba-root"
            for directory in (base / "bin", base / "conda-meta", project, commands,
                              elsewhere):
                directory.mkdir(parents=True)
            # An allowlist excludes host pip/pipx and installed tools, ensuring
            # both Python installers take their conda-forge fallback paths.
            for command in ("bash", "dirname", "mktemp", "rm", "mkdir", "awk", "sed"):
                executable = shutil.which(command)
                self.assertIsNotNone(executable, command)
                (commands / command).symlink_to(executable)
            (commands / "python3").symlink_to(sys.executable)
            for fake, source in ((commands / "conda", FAKE_CONDA),
                                 (base / "bin" / "mamba", FAKE_MAMBA)):
                fake.write_text("#!" + sys.executable + "\n" + source)
                fake.chmod(0o755)
            lock = root / "versions.lock"
            channel = "conda" if package == "tmux" else "pip"
            lock.write_text(f"{package}\t{channel}\t1.2.3\n")
            env = {
                "HOME": str(root), "PATH": str(commands), "FORCE": "1",
                "BIN": str(root / "bin"), "LOCKFILE": str(lock),
                "TEST_CONDA_BASE": str(base),
            }
            if active:
                env.update(CONDA_PREFIX=str(project), CONDA_DEFAULT_ENV="project",
                           CONDA_SHLVL="1", MAMBA_ROOT_PREFIX=str(elsewhere))
            result = subprocess.run(
                [str(commands / "bash"), str(ROOT / "scripts" / f"{script}.sh")],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((base / "installed-spec").read_text(), f"{package}=1.2.3")
            self.assertEqual(list(project.iterdir()), [], "Project environment changed")
            self.assertEqual(list(elsewhere.iterdir()), [], "Wrote to another mamba root")
            if package == "tmux":
                self.assertIn(f"from {base})", result.stdout)


if __name__ == "__main__":
    unittest.main()
