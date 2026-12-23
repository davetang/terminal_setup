"""Offline checks that a freeze can neither lose a pin nor write a useless one.

A failed lookup must not discard version pins, and a release with no file that
the tool's installer would pick must not become one.
"""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FAKE_CURL = r'''
import json, os, sys

url = sys.argv[-1]
with open(os.environ["HOME"] + "/urls", "a") as log:
    log.write(url + "\n")
match = os.environ.get("TEST_FAIL_MATCH", "")
failed = match and (match == "all" or match in url)
mode = os.environ.get("TEST_FAIL_MODE", "error")
if failed and mode != "body":
    raise SystemExit(0 if mode == "empty" else 22)
if "/commits/HEAD" in url:
    response = {"sha": "b" * 40}
elif "/releases/latest" in url:
    repo = "/".join(url.split("/")[-4:-2])
    with open(os.environ["HOME"] + "/files.json") as files:
        name = json.load(files)[repo]
    if repo in os.environ.get("TEST_RENAMED", "").split():
        name = "renamed-" + name[::-1]
    response = {"tag_name": "v9.9.9", "assets": [
        {"browser_download_url": f"https://example.invalid/{repo}/{asset}"}
        for asset in ("checksums.txt", name)]}
elif "api.anaconda.org" in url:
    response = {"latest_version": "9.9.9"}
elif "pypi.org" in url:
    response = {"info": {"version": "9.9.9"}}
elif "ftp.gnu.org" in url:
    print("screen-9.9.9.tar.gz")
    raise SystemExit(22 if failed else 0)
elif "go.dev" in url:
    response = [{"version": "go9.9.9", "stable": True}]
elif "api.adoptium.net" in url:
    response = {"most_recent_lts": 25}
else:
    raise SystemExit("Unexpected URL: " + url)
print(json.dumps(response))
raise SystemExit(22 if failed else 0)
'''


def release_files():
    """A file name per forge repo that the tool's installer would pick."""
    files = {"ollama/ollama": "ollama-linux-amd64.tar.zst",
             "r-lib/rig": "rig-linux-x86_64-9.9.9.tar.gz"}
    for line in (ROOT / "binaries.tsv").read_text().splitlines():
        if line and not line.startswith("#"):
            repo, pattern = line.split("\t")[1:3]
            name = pattern.replace("[0-9.]+", "9.9.9").rstrip("$")
            name = re.sub(r"\(([^|)]*)[^)]*\)", r"\1", name)  # (musl|gnu) -> musl
            name = re.sub(r"\[(.)[^]]*\]", r"\1", name)      # [-_] -> -
            name = name.replace("\\", "")
            assert re.search(pattern, "/" + name), (pattern, name)
            files["/".join(repo.split("/")[-2:])] = name
    return files


class FreezeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="freeze-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        commands = self.root / "commands"
        commands.mkdir()
        curl = commands / "curl"
        curl.write_text("#!" + sys.executable + "\n" + FAKE_CURL)
        curl.chmod(0o755)
        (self.root / "files.json").write_text(json.dumps(release_files()))
        self.lock = self.root / "versions.lock"
        self.original = (ROOT / "versions.lock").read_text()
        self.env = {
            "HOME": str(self.root), "PATH": str(commands) + ":/usr/bin:/bin",
            "LOCKFILE": str(self.lock),
        }

    def freeze(self, fail="", mode="error", args=(), **env):
        return subprocess.run(
            [shutil.which("bash"), str(ROOT / "scripts/freeze.sh"), *args],
            env=dict(self.env, TEST_FAIL_MATCH=fail, TEST_FAIL_MODE=mode, **env),
            capture_output=True, text=True, timeout=30,
        )

    def assert_failure(self, result, original):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("no lockfile changes written", result.stderr)
        if original is None:
            self.assertFalse(self.lock.exists())
        else:
            self.assertEqual(self.lock.read_text(), original)

    def test_offline_preserves_existing_lock(self):
        self.lock.write_text(self.original)
        self.assert_failure(self.freeze("all"), self.original)

    def test_offline_does_not_create_incomplete_lock(self):
        self.assert_failure(self.freeze("all"), None)

    def test_each_failed_source_prevents_partial_update(self):
        for endpoint in ("/repos/sharkdp/bat/", "/repos/ollama/ollama/",
                         "/repos/r-lib/rig/", "/commits/HEAD", "api.anaconda.org",
                         "pypi.org", "ftp.gnu.org", "go.dev", "api.adoptium.net"):
            with self.subTest(endpoint=endpoint):
                # Without a JDK feature pin, Adoptium must also be resolved.
                original = "\n".join(line for line in self.original.splitlines()
                                     if not line.startswith("openjdk\t")) + "\n"
                self.lock.write_text(original)
                self.assert_failure(self.freeze(endpoint), original)

    def test_failed_response_with_body_is_not_used(self):
        self.lock.write_text(self.original)
        self.assert_failure(self.freeze("/repos/sharkdp/bat/", "body"), self.original)

    def test_empty_response_is_not_used(self):
        self.lock.write_text(self.original)
        self.assert_failure(self.freeze("/repos/sharkdp/bat/", "empty"), self.original)

    def test_success_refreshes_pins_and_preserves_jdk_choice(self):
        self.lock.write_text(self.original)
        result = self.freeze()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = {"gh": "v9.9.9", "git": "b" * 40, "conda": "9.9.9",
                    "pip": "9.9.9", "gnu": "9.9.9", "go": "go9.9.9"}
        rows = [line.split("\t") for line in self.lock.read_text().splitlines()
                if line and not line.startswith("#")]
        old_rows = [line.split("\t") for line in self.original.splitlines()
                    if line and not line.startswith("#")]
        self.assertEqual({(n, c) for n, c, v in rows}, {(n, c) for n, c, v in old_rows})
        for name, channel, version in rows:
            if channel == "adoptium":
                self.assertIn([name, channel, version], old_rows)
            else:
                self.assertEqual(version, expected[channel], name)

    def check_only(self, result, changes):
        """Every line but the changed ones must be byte for byte the same."""
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = [line if line.startswith("#") or line.split("\t")[0] not in changes
                    else "\t".join(line.split("\t")[:2] + [changes[line.split("\t")[0]]])
                    for line in self.original.splitlines()]
        self.assertEqual(self.lock.read_text().splitlines(), expected)

    def test_chosen_tools_move_alone(self):
        # bat's lookup is broken, which only matters if it is looked up.
        bat = "/repos/sharkdp/bat/"
        changes = {"fzf": "v9.9.9", "gnu-coreutils": "9.9.9", "sendcb": "b" * 40}
        for how in ({"TOOLS": " fzf  coreutils\nsendcb "},
                    {"args": ("fzf", "gnu-coreutils", "sendcb")}):
            with self.subTest(how=how):
                self.lock.write_text(self.original)
                self.check_only(self.freeze(bat, **how), changes)

    def test_chosen_tool_that_fails_changes_nothing(self):
        self.lock.write_text(self.original)
        self.assert_failure(self.freeze("/repos/sharkdp/bat/", TOOLS="fzf bat"), self.original)

    def test_release_without_a_file_to_install_changes_nothing(self):
        # What duckdb 2.0 did: the release is there, under new file names.
        for repo, name, source in (("duckdb/duckdb", "duckdb", "binaries.tsv"),
                                   ("gitea/tea", "tea", "binaries.tsv"),
                                   ("ollama/ollama", "ollama", "scripts/ollama.sh"),
                                   ("r-lib/rig", "rig", "scripts/rig.sh")):
            with self.subTest(name=name):
                self.lock.write_text(self.original)
                result = self.freeze(TEST_RENAMED=repo)
                self.assert_failure(result, self.original)
                self.assertRegex(result.stderr, rf"{name}: its newest release, v9\.9\.9, "
                                                rf"has no file matching /.*/ \(from {source}\)")
                self.assertNotIn("could not resolve", result.stderr)
                self.assertNotIn("services are reachable", result.stderr)

    def test_the_others_can_be_moved_without_it(self):
        self.lock.write_text(self.original)
        result = self.freeze(TEST_RENAMED="duckdb/duckdb", TOOLS="fzf duckdb bat")
        self.assert_failure(result, self.original)
        command = re.search(r'make freeze TOOLS="(.*)"', result.stderr)
        self.assertEqual(command[1], "bat fzf")
        self.check_only(self.freeze(TOOLS=command[1], TEST_RENAMED="duckdb/duckdb"),
                        {"bat": "v9.9.9", "fzf": "v9.9.9"})

    def test_both_kinds_of_failure_are_reported(self):
        self.lock.write_text(self.original)
        result = self.freeze("/repos/sharkdp/bat/", TEST_RENAMED="duckdb/duckdb",
                             TOOLS="fzf duckdb bat")
        self.assert_failure(result, self.original)
        self.assertIn("nothing to install for duckdb", result.stderr)
        self.assertIn("1 lookup(s) failed", result.stderr)

    def test_each_tool_is_looked_up_once(self):
        # GitHub allows 60 API calls an hour, and a full freeze needs most of them.
        self.assertEqual(self.freeze().returncode, 0)
        urls = (self.root / "urls").read_text().splitlines()
        self.assertEqual(sorted(urls), sorted(set(urls)))
        self.assertLess(sum("api.github.com" in url for url in urls), 60)

    def test_unknown_tool_changes_nothing(self):
        self.lock.write_text(self.original)
        result = self.freeze("all", TOOLS="fzf fzzf")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no tool called fzzf", result.stderr)
        self.assertNotIn("could not resolve", result.stderr)
        self.assertEqual(self.lock.read_text(), self.original)

    def test_chosen_unpinned_tool_gets_a_line(self):
        self.lock.write_text("# mine\nbat\tgh\tv1\n")
        result = self.freeze(TOOLS="fzf")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.lock.read_text(), "# mine\nbat\tgh\tv1\nfzf\tgh\tv9.9.9\n")

    def test_success_can_create_complete_lock(self):
        result = self.freeze()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        contents = self.lock.read_text()
        self.assertIn("openjdk\tadoptium\t25\n", contents)
        self.assertIn("bat\tgh\tv9.9.9\n", contents)


if __name__ == "__main__":
    unittest.main()
