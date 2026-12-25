"""Check that 'make install' gets past a tool that fails, and says so at the end.

run.sh and lib.sh are the real ones, in a copy of the repo where every installer
is a stand-in: it logs its name, then succeeds, fails, or finds that this host
can't have the tool. Nothing is downloaded.
"""

import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
STAND_IN = r'''#!/usr/bin/env bash
dir="$(cd "$(dirname "$0")" && pwd)"
[[ -e "$dir/lib.sh" ]] || dir="${dir%/*}"
source "$dir/lib.sh"
name="$(basename "$0" .sh)"; [[ "$name" != binary ]] || name="$1"
echo "$name" >> "$HOME/log"
case " ${TEST_FAIL:-} " in *" $name "*) die "$name: pretend failure" ;; esac
case " ${TEST_CANT:-} " in *" $name "*) cant "$name: pretend old host" ;; esac
[[ "$name" != "${TEST_HANG:-}" ]] || sleep 30
'''


def tool_lists(path, pattern):
    text = (ROOT / path).read_text().replace("\\\n", " ")
    return {group: re.search(pattern % group, text, re.M | re.S)[1].split()
            for group in ("BINTOOLS", "CONDATOOLS", "PIPTOOLS", "SDKTOOLS")}


LISTS = tool_lists("run.sh", r"^%s=\((.*?)\)")
SCRIPTS = ["sendcb", "notify", "showimg", "termcheck", "screen"]
EVERYTHING = (["deps"] + LISTS["BINTOOLS"] + LISTS["CONDATOOLS"] + LISTS["PIPTOOLS"]
              + SCRIPTS)


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="install-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "repo with spaces"
        (self.repo / "scripts").mkdir(parents=True)
        for name in ("run.sh", "lib.sh", "binaries.tsv"):
            shutil.copy2(ROOT / name, self.repo / name)
        for path in [self.repo / "deps.sh"] + [
                self.repo / "scripts" / p.name for p in (ROOT / "scripts").glob("*.sh")]:
            path.write_text(STAND_IN)
            path.chmod(0o755)
        self.command = [shutil.which("bash"), str(self.repo / "run.sh")]

    def run_sh(self, *targets, **env):
        (self.home / "log").write_text("")
        result = subprocess.run(
            self.command + list(targets), capture_output=True, text=True, timeout=60,
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", **env})
        return result, (self.home / "log").read_text().split()

    def test_everything_goes_in(self):
        result, log = self.run_sh("install")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(log, EVERYTHING)
        self.assertIn("Done.", result.stdout)
        self.assertIn("'make setup'", result.stdout)

    def test_a_failure_does_not_stop_the_rest(self):
        # duckdb: what a renamed download did to every tool after it.
        result, log = self.run_sh("install", TEST_FAIL="duckdb tmux")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(log, EVERYTHING)
        self.assertIn("2 failed (above): duckdb tmux", result.stderr)
        self.assertNotIn("Done.", result.stdout)
        self.assertIn("'make setup'", result.stdout)

    def test_what_this_host_cant_have_is_no_failure(self):
        result, log = self.run_sh("install", TEST_CANT="air ttyper screen")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(log, EVERYTHING)
        self.assertIn("3 can't be installed on this host", result.stderr)
        self.assertIn("air ttyper screen", result.stderr)

    def test_three_failures_in_a_row_end_that_group(self):
        first, rest = LISTS["BINTOOLS"][:3], LISTS["BINTOOLS"][3:]
        result, log = self.run_sh("install", TEST_FAIL=" ".join(first))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(log, [name for name in EVERYTHING if name not in rest])
        self.assertIn(f"{len(rest)} not tried", result.stderr)
        self.assertIn(f"3 failed (above): {' '.join(first)}", result.stderr)

    def test_failures_apart_do_not_end_the_group(self):
        result, log = self.run_sh("binaries", TEST_FAIL=" ".join(LISTS["BINTOOLS"][::2]))
        self.assertEqual((result.returncode, log), (1, LISTS["BINTOOLS"]))

    def test_failed_preflight_installs_nothing(self):
        result, log = self.run_sh("install", TEST_FAIL="deps")
        self.assertEqual((result.returncode, log), (1, ["deps"]))

    def test_ctrl_c_stops_the_whole_install(self):
        # Its own process group, as a terminal gives a command, and Ctrl-C back
        # to its default in case the suite runs in the background.
        process = subprocess.Popen(
            self.command + ["install"], text=True, start_new_session=True,
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", "TEST_HANG": "eza"},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        log, deadline = self.home / "log", time.monotonic() + 30
        while time.monotonic() < deadline and not (
                log.exists() and "eza" in log.read_text().split()):
            time.sleep(0.05)
        time.sleep(0.2)
        os.killpg(process.pid, signal.SIGINT)
        _, stderr = process.communicate(timeout=20)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("interrupted during eza", stderr)
        self.assertEqual(log.read_text().split(), ["deps", "bat", "eza"])

    def test_several_tools_in_one_go(self):
        result, log = self.run_sh("bat", "tmux", "screen")
        self.assertEqual((result.returncode, log), (0, ["bat", "tmux", "screen"]), result.stderr)
        result, log = self.run_sh("nonsense", "bat", "eza", "fd", TEST_FAIL="eza", TEST_CANT="bat")
        self.assertEqual((result.returncode, log), (1, ["bat", "eza", "fd"]))
        self.assertIn("unknown target 'nonsense'", result.stderr)
        self.assertIn("1 can't be installed on this host (each says why above): bat", result.stderr)
        self.assertIn("2 failed (above): nonsense eza", result.stderr)

    def test_one_tools_exit_status_gets_through(self):
        # update.sh tells the two apart by it.
        self.assertEqual(self.run_sh("bat", TEST_FAIL="bat")[0].returncode, 1)
        self.assertEqual(self.run_sh("bat", TEST_CANT="bat")[0].returncode, 110)

    def test_make_and_run_sh_have_the_same_tools(self):
        # 'make install' installs run.sh's lists; 'make <tool>' uses the Makefile's.
        self.assertEqual(tool_lists("Makefile", r"^%s\s*:=(.*?)$"), LISTS)
        for target in ("install", "binaries", "conda-tools", "pip-tools", "sdks"):
            self.assertRegex((ROOT / "Makefile").read_text(),
                             rf"(?m)^{target}: ##.*\n\t@\$\(ROOT\)run\.sh {target}$")


if __name__ == "__main__":
    unittest.main()
