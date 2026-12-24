"""Check conda and mamba bootstrapping with isolated PATHs and fake downloads."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MiniforgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="miniforge-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.commands = self.root / "commands"
        self.commands.mkdir()
        for command in ("bash", "dirname", "mktemp", "rm", "mkdir", "awk",
                        "uname", "cp", "chmod", "tar", "gzip", "sed"):
            executable = shutil.which(command)
            self.assertIsNotNone(executable, command)
            (self.commands / command).symlink_to(executable)
        (self.commands / "python3").symlink_to(sys.executable)
        self.download = self.root / "downloaded"
        self.micromamba_download = self.root / "downloaded-micromamba"
        self.calls = self.root / "mamba-calls"
        self.base = self.root / "miniforge3"
        # Conda is only asked where its base is; installing is mamba's job.
        self.conda = self.root / "fake-conda"
        self.write_script(self.conda, '''
[[ "$*" == "info --base" ]] || { echo "Unexpected Conda call: $*" >&2; exit 1; }
printf '%s\\n' "$TEST_BASE"
''')
        self.mamba = self.root / "fake-mamba"
        self.write_script(self.mamba, 'printf "%s\\n" "$*" >> "$TEST_CALLS"\n')
        self.micromamba = self.root / "fake-micromamba"
        self.write_script(self.micromamba, '''
[[ "$*" == "install -y -p $TEST_BASE -c conda-forge mamba" ]] || exit 1
cp "$TEST_MAMBA" "$TEST_BASE/bin/mamba"
''')
        self.installer = self.root / "fake-installer.sh"
        self.write_script(self.installer, '''
[[ "$1" == -b && "$2" == -p ]] || exit 1
mkdir -p "$3/bin" "$3/conda-meta"
cp "$TEST_CONDA" "$3/bin/conda"
cp "$TEST_MAMBA" "$3/bin/mamba"
''')
        self.write_script(self.commands / "curl", '''
while (( $# )); do
  if [[ "$1" == -o ]]; then out="$2"; shift; fi
  url="$1"; shift
done
case "$url" in
  */Miniforge3-Linux-*.sh) cp "$TEST_INSTALLER" "$out"; : > "$TEST_DOWNLOAD" ;;
  */micromamba-linux-*)    cp "$TEST_MICROMAMBA" "$out"; : > "$TEST_DOWNLOAD-micromamba" ;;
  *) exit 1 ;;
esac
''')
        # Never run a Mamba found on PATH (it could belong to any environment)
        # or mistake it for Conda: only the one in the base env counts.
        self.write_script(self.commands / "mamba", 'exit 99\n')
        lock = self.root / "versions.lock"
        lock.write_text("tmux\tconda\t1.2.3\n")
        self.env = {
            "HOME": str(self.root), "PATH": str(self.commands), "FORCE": "1",
            "BIN": str(self.root / "bin"), "LOCKFILE": str(lock),
            "TEST_CONDA": str(self.conda), "TEST_INSTALLER": str(self.installer),
            "TEST_DOWNLOAD": str(self.download), "TEST_CALLS": str(self.calls),
            "TEST_BASE": str(self.base), "TEST_MAMBA": str(self.mamba),
            "TEST_MICROMAMBA": str(self.micromamba),
        }

    @staticmethod
    def write_script(path, body):
        path.write_text("#!/usr/bin/env bash\n" + body)
        path.chmod(0o755)

    @staticmethod
    def make_base(path):
        (path / "bin").mkdir(parents=True)
        (path / "conda-meta").mkdir()

    def run_script(self, script):
        result = subprocess.run(
            [str(self.commands / "bash"), str(ROOT / script)],
            env=self.env, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_mamba_only_bootstraps_and_installs(self):
        self.run_script("scripts/tmux.sh")
        self.assertTrue(self.download.exists())
        self.assertTrue((self.root / "miniforge3/bin/conda").is_file())
        self.assertFalse(self.micromamba_download.exists())
        self.check_install()

    def test_mamba_only_preflight_reports_bootstrap_without_installing(self):
        result = self.run_script("deps.sh")
        self.assertIn("will bootstrap Miniforge", result.stderr)
        self.assertNotIn("conda available", result.stdout)
        self.assertFalse(self.download.exists())

    def check_install(self):
        self.assertEqual(self.calls.read_text(),
                         f"install -y -p {self.base} -c conda-forge tmux=1.2.3\n")

    def test_conda_without_mamba_gets_it_once(self):
        self.make_base(self.base)
        shutil.copy2(self.conda, self.base / "bin/conda")
        result = self.run_script("deps.sh")
        self.assertIn("no mamba in", result.stderr)
        self.assertFalse(self.micromamba_download.exists())
        self.run_script("scripts/tmux.sh")
        self.assertTrue(self.micromamba_download.exists())
        self.assertFalse(self.download.exists(), "Miniforge reinstalled")
        self.check_install()
        self.micromamba_download.unlink()
        self.run_script("scripts/tmux.sh")
        self.assertFalse(self.micromamba_download.exists(), "mamba added twice")

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_somebody_elses_conda_is_left_alone(self):
        # 'module load conda', or an /opt/conda: on PATH, but not to be changed.
        shared = self.root / "opt/conda"
        self.make_base(shared)
        self.write_script(shared / "bin/conda", f"echo '{shared}'\n")
        self.write_script(shared / "bin/mamba", "echo changed the shared conda >&2; exit 1\n")
        (self.commands / "conda").symlink_to(shared / "bin/conda")
        (shared / "conda-meta").chmod(0o555)
        result = self.run_script("deps.sh")
        self.assertIn(f"the conda in {shared} isn't yours to change", result.stderr)
        self.assertNotIn("conda available", result.stdout)
        self.assertFalse(self.download.exists(), "the preflight installed something")
        for _ in range(2):  # the second time, ~/miniforge3 is there to be found
            self.run_script("scripts/tmux.sh")
            self.check_install()
            self.assertTrue(self.download.exists())
            self.calls.unlink()

    def test_broken_conda_does_not_end_the_preflight(self):
        self.write_script(self.commands / "conda", "exit 1\n")
        result = self.run_script("deps.sh")
        self.assertIn("'conda info --base' failed", result.stderr)
        self.assertIn("python3", result.stdout)

    def test_existing_conda_is_reused(self):
        self.make_base(self.base)
        shutil.copy2(self.mamba, self.base / "bin/mamba")
        for location in (self.commands / "conda", self.base / "bin/conda"):
            with self.subTest(location=location):
                shutil.copy2(self.conda, location)
                self.run_script("scripts/miniforge.sh")
                self.run_script("scripts/tmux.sh")
                result = self.run_script("deps.sh")
                self.assertIn("conda available", result.stdout)
                self.assertIn("mamba in", result.stdout)
                self.assertFalse(self.download.exists())
                self.assertFalse(self.micromamba_download.exists())
                self.check_install()
                location.unlink()
                self.calls.unlink()


if __name__ == "__main__":
    unittest.main()
