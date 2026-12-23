"""Check that reinstalling llm with uv keeps the plugins it had.

uv builds a new venv for each version of llm, so the plugins that 'llm install'
put in the old one have to be asked for again. uv is a stand-in that records its
arguments. The old llm is only the files an install leaves, and is never run.
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FAKE_UV = r'''#!/usr/bin/env bash
printf '%s\n' "$@" > "$HOME/uv-args"
'''


class LlmPluginTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="llm-plugins-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.commands = self.home / "commands"
        self.commands.mkdir()
        # An allowlist, so the host's own llm, pipx and uv can't be found.
        for command in ("bash", "dirname", "env", "mktemp", "rm", "mkdir", "awk"):
            (self.commands / command).symlink_to(shutil.which(command))
        (self.commands / "python3").symlink_to(sys.executable)
        self.script(self.commands / "uv", FAKE_UV)
        (self.home / "versions.lock").write_text("llm\tpip\t1.2.3\n")

    @staticmethod
    def script(path, text="#!/nonexistent/python\n"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    @staticmethod
    def package(prefix, name, group=None, source=None):
        """The metadata an installed package leaves under <prefix>."""
        info = prefix / f"lib/python3.12/site-packages/{name.replace('-', '_')}-1.0.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n")
        if group:
            (info / "entry_points.txt").write_text(f"[{group}]\nx = x\n")
        if source:
            (info / "direct_url.json").write_text(
                source if isinstance(source, str) else json.dumps(source))

    def uv_llm(self):
        """An llm that uv installed: a venv, and a link to its launcher."""
        venv = self.home / ".local/share/uv/tools/llm"
        self.script(venv / "bin/llm")
        (self.home / ".local/bin").mkdir(parents=True)
        (self.home / ".local/bin/llm").symlink_to(venv / "bin/llm")
        self.package(venv, "llm", "console_scripts")
        self.package(venv, "httpx")
        return venv

    def reinstall(self):
        result = subprocess.run(
            [str(self.commands / "bash"), str(ROOT / "scripts/llm.sh")],
            env={"HOME": str(self.home), "PATH": str(self.commands), "FORCE": "1",
                 "LOCKFILE": str(self.home / "versions.lock")},
            capture_output=True, text=True, timeout=30)
        args = self.home / "uv-args"
        return result, args.read_text().splitlines() if args.exists() else None

    def check_asks_for(self, *plugins):
        result, args = self.reinstall()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(args, ["tool", "install", "--force", *plugins, "llm==1.2.3"])

    def test_plugins_are_asked_for_again(self):
        venv = self.uv_llm()
        self.package(venv, "llm-ollama", "llm")
        self.package(venv, "llm-cmd", "llm", {
            "url": "https://github.com/simonw/llm-cmd",
            "vcs_info": {"vcs": "git", "requested_revision": "main", "commit_id": "c" * 40}})
        self.package(venv, "llm-local", "llm", {
            "url": "file:///src/llm%20local", "dir_info": {"editable": True}})
        self.package(venv, "llm-zip", "llm", {
            "url": "https://example.invalid/llm-zip.zip", "archive_info": {}})
        self.check_asks_for(
            "--with", "llm-cmd @ git+https://github.com/simonw/llm-cmd@main",
            "--with-editable", "/src/llm local",
            "--with", "llm-ollama",
            "--with", "llm-zip @ https://example.invalid/llm-zip.zip")

    def test_no_plugins(self):
        self.uv_llm()
        self.check_asks_for()

    def test_moving_from_pip_to_uv(self):
        # 'make llm' used pip --user on hosts without pipx before it used uv.
        self.script(self.home / ".local/bin/llm")
        self.package(self.home / ".local", "llm", "console_scripts")
        self.package(self.home / ".local", "llm-ollama", "llm")
        self.check_asks_for("--with", "llm-ollama")

    def test_refused_upgrade_says_how_to_go_on(self):
        # uv finds no version of the plugin that works with the new llm.
        self.package(self.uv_llm(), "llm-old", "llm")
        self.script(self.commands / "uv", "#!/usr/bin/env bash\nexit 1\n")
        result, _ = self.reinstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("'llm uninstall <plugin>' drops it", result.stderr)

    def test_unreadable_plugins_stop_the_install(self):
        self.package(self.uv_llm(), "llm-ollama", "llm", "{ not json")
        result, args = self.reinstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not read which plugins", result.stderr)
        self.assertIsNone(args, "uv ran, and would have dropped the plugin")


if __name__ == "__main__":
    unittest.main()
