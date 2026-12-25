"""Exercise 'make update' on a real clone of a throwaway origin.

git, outdated.sh, run.sh and update.sh are the real ones. Only binary.sh, which
would download, is a stand-in: it logs the tool and records the pinned version.
"""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
FAKE_BINARY = r'''#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib.sh"
echo "$1 FORCE=$FORCE" >> "$HOME/installs"
[[ "$1" != "${TEST_FAIL:-}" ]] || die "pretend download failure"
[[ "$1" != "${TEST_CANT:-}" ]] || cant "pretend old glibc"
# Like mamba, this catches Ctrl-C and exits with an ordinary error.
[[ "$1" != "${TEST_HANG:-}" ]] || python3 -c '
import pathlib, sys, time
pathlib.Path(sys.argv[1]).touch()
try: time.sleep(30)
except KeyboardInterrupt: sys.exit(1)' "$HOME/hanging"
printf '#!/bin/sh\n' > "$BIN/$1"; chmod +x "$BIN/$1"
record_install "$1" gh "$(lock_get "$1" gh)"
'''
FAKE_TLDR = r'''#!/usr/bin/env bash
case "$1" in
  --version) echo "tealdeer 9.9.9" ;;
  --show-paths) echo "Custom pages dir: $HOME/pages/ (OS convention)" ;;
  --update) echo updated >> "$HOME/tldr-updates" ;;
esac
'''
# An allowlist, so the host's own copies of these tools can't be found.
COMMANDS = """awk basename bash cat chmod cmp cp cut dirname env git grep head
              mkdir mktemp mv python3 rm sed sh sort tail timeout tr uname""".split()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="update-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bin = self.root / "bin"
        commands = self.root / "commands"
        for directory in (self.bin, commands):
            directory.mkdir()
        for command in COMMANDS:
            found = shutil.which(command, path="/usr/bin:/bin:/usr/local/bin")
            self.assertIsNotNone(found, command)
            (commands / command).symlink_to(found)
        self.env = {"HOME": str(self.root), "PATH": str(commands), "BIN": str(self.bin),
                    "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("config", "--global", "user.name", "Test")
        self.git("config", "--global", "user.email", "test@example.invalid")
        self.git("config", "--global", "pull.rebase", "true")  # must not matter

        self.origin, self.clone = self.root / "origin", self.root / "clone"
        self.origin.mkdir()
        for name in ("lib.sh", "run.sh", "binaries.tsv"):
            shutil.copy2(ROOT / name, self.origin / name)
        for name in ("scripts", "tldr"):
            shutil.copytree(ROOT / name, self.origin / name)
        (self.origin / "scripts/binary.sh").write_text(FAKE_BINARY)
        self.pins(fzf="v1.0", bat="v1.0", sd="v1.0", eza="v1.0")
        self.git("init", "-q", cwd=self.origin)
        self.commit("first")
        self.git("clone", "-q", str(self.origin), str(self.clone))
        self.installed(fzf="v1.0", bat="v1.0", sd="v1.0")

    def git(self, *args, cwd=None):
        subprocess.run(["git", *args], cwd=cwd or self.root, env=self.env, check=True,
                       capture_output=True, text=True)

    def commit(self, message):
        self.git("add", "-A", cwd=self.origin)
        self.git("commit", "-q", "-m", message, cwd=self.origin)

    def pins(self, where=None, **pins):
        (where or self.origin).joinpath("versions.lock").write_text(
            "".join(f"{name}\tgh\t{version}\n" for name, version in pins.items()))

    def installed(self, **tools):
        for name in tools:
            (self.bin / name).write_text("#!/bin/sh\n")
            (self.bin / name).chmod(0o755)
        (self.bin / ".installed.lock").write_text(
            "".join(f"{name}\tgh\t{version}\n" for name, version in tools.items()))

    def update(self, **env):
        (self.root / "installs").write_text("")
        result = subprocess.run(
            [str(self.root / "commands/bash"), str(self.clone / "scripts/update.sh")],
            env=dict(self.env, **env), capture_output=True, text=True, timeout=60)
        return result, (self.root / "installs").read_text().splitlines()

    def test_moved_pins_are_installed_once(self):
        self.pins(fzf="v2.0", bat="v1.0", sd="v2.0", eza="v2.0")
        self.commit("move pins")
        result, installs = self.update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # eza was never installed here, so its new pin changes nothing.
        self.assertCountEqual(installs, ["fzf FORCE=1", "sd FORCE=1"])
        self.assertRegex(result.stdout, r"not installed here: make .*\beza\b")
        result, installs = self.update()
        self.assertEqual((result.returncode, installs), (0, []), result.stderr)
        self.assertIn("nothing to update", result.stdout)

    def test_tool_new_to_the_repo_is_installed(self):
        self.pins(fzf="v1.0", bat="v1.0", sd="v1.0", eza="v1.0", duf="v1.0")
        self.commit("add duf")
        result, installs = self.update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(installs, ["duf FORCE=1"])

    def test_one_failure_does_not_stop_the_rest(self):
        self.pins(fzf="v2.0", bat="v2.0", sd="v2.0", eza="v1.0")
        self.commit("move pins")
        result, installs = self.update(TEST_FAIL="bat")
        self.assertEqual(result.returncode, 1)
        self.assertCountEqual(installs, ["bat FORCE=1", "sd FORCE=1", "fzf FORCE=1"])
        self.assertIn("1 failed: FORCE=1 make bat", result.stderr)
        self.assertIn("updated 2", result.stdout)

    def test_what_this_host_cant_have_is_left_and_is_no_failure(self):
        self.pins(fzf="v2.0", bat="v2.0", sd="v1.0", eza="v1.0")
        self.commit("move pins")
        result, installs = self.update(TEST_CANT="bat")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertCountEqual(installs, ["bat FORCE=1", "fzf FORCE=1"])
        self.assertIn("1 that this host can't have at their pin", result.stdout)
        self.assertIn("left as they were: bat", result.stdout)
        self.assertIn("updated 1: fzf", result.stdout)

    def test_ctrl_c_stops_the_whole_update(self):
        self.pins(fzf="v2.0", bat="v2.0", sd="v2.0", eza="v1.0")
        self.commit("move pins")
        # Its own process group, as a terminal gives a command, and Ctrl-C back
        # to its default in case the suite runs in the background.
        process = subprocess.Popen(
            [str(self.root / "commands/bash"), str(self.clone / "scripts/update.sh")],
            env=dict(self.env, TEST_HANG="bat"), text=True, start_new_session=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        deadline = time.monotonic() + 30
        while not (self.root / "hanging").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        os.killpg(process.pid, signal.SIGINT)
        stdout, stderr = process.communicate(timeout=20)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("interrupted during bat", stderr, stdout)
        self.assertEqual((self.root / "installs").read_text(), "bat FORCE=1\n")

    def test_unpinned_tool_is_not_taken_for_a_new_one(self):
        self.pins(fzf="v1.0", bat="v1.0", sd="v1.0")
        self.commit("unpin eza")
        result, installs = self.update()
        self.assertEqual((result.returncode, installs), (0, []), result.stderr)

    def test_failed_pull_installs_nothing(self):
        self.pins(self.clone, fzf="v2.0", bat="v1.0", sd="v1.0", eza="v1.0")
        self.git("remote", "set-url", "origin", str(self.root / "gone"), cwd=self.clone)
        result, installs = self.update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("git pull failed", result.stderr)
        self.assertEqual(installs, [])

    def test_uncommitted_pins_are_installed(self):
        # The machine that ran 'make freeze', before committing.
        self.pins(self.clone, fzf="v2.0", bat="v1.0", sd="v1.0", eza="v1.0")
        result, installs = self.update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(installs, ["fzf FORCE=1"])

    def test_newer_than_the_pin_is_left_alone(self):
        self.installed(fzf="v3.0", bat="v1.0", sd="v1.0")
        result, installs = self.update()
        self.assertEqual((result.returncode, installs), (0, []), result.stderr)
        self.assertIn("1 newer than their pin, left alone: FORCE=1 make fzf", result.stdout)

    def test_conda_tools_installed_before_the_links_get_them(self):
        base = self.root / "miniforge3"
        for name in ("bin", "conda-meta"):
            (base / name).mkdir(parents=True)
        for name, text in (("conda", f"#!/bin/sh\necho '{base}'\n"), ("tmux", "#!/bin/sh\n"),
                           ("python3", "#!/bin/sh\n")):
            (base / "bin" / name).write_text(text)
            (base / "bin" / name).chmod(0o755)
        for name in ("tmux", "python3"):
            (base / f"conda-meta/{name.rstrip('3')}-1.0-0.json").write_text(
                json.dumps({"files": [f"bin/{name}"]}))
        links = self.bin / "conda-tools"
        # As in a shell where 'conda init' has activated base.
        result, installs = self.update(CONDA_PREFIX=str(base))
        self.assertEqual((result.returncode, installs), (0, []), result.stderr)
        self.assertEqual([p.name for p in links.iterdir()], ["tmux"])
        self.assertIn("are now linked in", result.stdout)
        self.assertIn("python3, perl and openssl are the system's again", result.stdout)
        self.assertIn("conda config --set auto_activate_base false", result.stderr)
        result, _ = self.update(CONDA_PREFIX=str(base))
        self.assertNotIn("are now linked in", result.stdout, "said it twice")
        self.assertNotIn("auto_activate_base", result.stderr, "said it twice")

    def test_tldr_pages_are_refreshed_only_if_used(self):
        (self.bin / "tldr").write_text(FAKE_TLDR)
        (self.bin / "tldr").chmod(0o755)
        pages, updates = self.root / "pages", self.root / "tldr-updates"
        self.update()
        self.assertFalse(pages.exists(), "pages installed without being asked for")
        shutil.copytree(self.clone / "tldr", pages)
        self.update()
        self.assertFalse(updates.exists(), "nothing changed, yet the cache was updated")
        (self.origin / "tldr/fzf.patch.md").write_text("- changed\n")
        self.commit("edit a page")
        result, _ = self.update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((pages / "fzf.patch.md").read_text(), "- changed\n")


if __name__ == "__main__":
    unittest.main()
