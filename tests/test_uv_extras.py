"""Check that upgrading llm or visidata with uv keeps what was added to them.

uv builds a new venv for each version, so the plugins that 'llm install' put in
the old one, or an openpyxl for visidata, have to be asked for again. uv is a
stand-in that records its arguments. The old tool is only the files an install
leaves, and is never run.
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


class UvExtrasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="uv-extras-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.commands = self.home / "commands"
        self.commands.mkdir()
        # An allowlist, so the host's own llm, vd, pipx and uv can't be found.
        for command in ("bash", "dirname", "env", "mktemp", "rm", "mkdir", "awk", "sed"):
            (self.commands / command).symlink_to(shutil.which(command))
        (self.commands / "python3").symlink_to(sys.executable)
        self.script(self.commands / "uv", FAKE_UV)
        (self.home / "versions.lock").write_text(
            "llm\tpip\t1.2.3\nvisidata\tpip\t1.2.3\n")

    @staticmethod
    def script(path, text="#!/nonexistent/python\n"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    @staticmethod
    def package(prefix, name, group=None, source=None, needs=()):
        """The metadata an installed package leaves under <prefix>."""
        info = prefix / f"lib/python3.12/site-packages/{name.replace('-', '_')}-1.0.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n"
            + "".join(f"Requires-Dist: {need}\n" for need in needs)
            + "\nRequires-Dist: is-only-text-down-here\n")
        if group:
            (info / "entry_points.txt").write_text(f"[{group}]\nx = x\n")
        if source:
            (info / "direct_url.json").write_text(
                source if isinstance(source, str) else json.dumps(source))

    def uv_tool(self, tool="llm", command=None, needs=("httpx",), receipt=""):
        """A tool that uv installed: a venv, and a link to its launcher."""
        venv = self.home / f".local/share/uv/tools/{tool}"
        self.script(venv / "bin" / (command or tool))
        (venv / "pyvenv.cfg").write_text("")
        (venv / "uv-receipt.toml").write_text(receipt)
        (self.home / ".local/bin").mkdir(parents=True)
        (self.home / ".local/bin" / (command or tool)).symlink_to(venv / "bin" / (command or tool))
        self.package(venv, tool, "console_scripts", needs=needs)
        self.package(venv, "httpx")
        return venv

    def reinstall(self, tool="llm"):
        result = subprocess.run(
            [str(self.commands / "bash"), str(ROOT / f"scripts/{tool}.sh")],
            env={"HOME": str(self.home), "PATH": str(self.commands), "FORCE": "1",
                 "LOCKFILE": str(self.home / "versions.lock")},
            capture_output=True, text=True, timeout=30)
        args = self.home / "uv-args"
        return result, args.read_text().splitlines() if args.exists() else None

    def check_asks_for(self, *extras, tool="llm"):
        result, args = self.reinstall(tool)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(args, ["tool", "install", "--force", *extras, f"{tool}==1.2.3"])

    def test_plugins_are_asked_for_again(self):
        venv = self.uv_tool()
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
        self.uv_tool()
        self.check_asks_for()

    def test_visidata_keeps_what_was_added(self):
        # Its own metadata names openpyxl too, but only as something for its tests.
        venv = self.uv_tool("visidata", "vd", ("httpx", "openpyxl ; extra == 'test'"), receipt='''
[tool]
requirements = [
    { name = "visidata", specifier = "==1.0" },
    { name = "openpyxl" },
    { name = "Pandas", extras = ["excel", "xml"], specifier = ">=2,<3" },
]
entrypoints = [{ name = "vd", install-path = "/x/vd", from = "visidata" }]
''')
        self.package(venv, "openpyxl", needs=("et-xmlfile",))
        self.package(venv, "et_xmlfile")
        self.package(venv, "pandas", needs=("numpy>=1.26; python_version < '3.12'",))
        self.package(venv, "numpy")
        self.package(venv, "tabulate")  # 'uv pip install' leaves it off the receipt
        self.check_asks_for("--with", "openpyxl", "--with", "pandas[excel,xml]>=2,<3",
                            "--with", "tabulate", tool="visidata")

    def test_llm_keeps_packages_that_are_no_plugins(self):
        self.package(self.uv_tool(), "sqlite-utils")
        self.check_asks_for("--with", "sqlite-utils")

    def test_moving_from_pip_to_uv(self):
        # 'make llm' used pip --user on hosts without pipx before it used uv.
        self.script(self.home / ".local/bin/llm")
        self.package(self.home / ".local", "llm", "console_scripts")
        self.package(self.home / ".local", "llm-ollama", "llm")
        self.package(self.home / ".local", "jupyter")  # nothing to do with llm
        self.check_asks_for("--with", "llm-ollama")

    def test_refused_upgrade_says_how_to_go_on(self):
        # uv finds no version of the plugin that works with the new llm.
        self.package(self.uv_tool(), "llm-old", "llm")
        self.script(self.commands / "uv", "#!/usr/bin/env bash\nexit 1\n")
        result, _ = self.reinstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("'llm uninstall <plugin>' drops it", result.stderr)

    def test_unreadable_plugins_stop_the_install(self):
        self.package(self.uv_tool(), "llm-ollama", "llm", "{ not json")
        result, args = self.reinstall()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not read what was added", result.stderr)
        self.assertIsNone(args, "uv ran, and would have dropped the plugin")


if __name__ == "__main__":
    unittest.main()
