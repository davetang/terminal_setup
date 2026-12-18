"""Keep tldr/terminal_setup.page.md, the list of every tool, complete.

The page is written by hand, so adding a tool to the Makefile or to 'make
check' without adding it here must fail. No tldr client is needed.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "tldr/terminal_setup.page.md").read_text()
# Rows look like `{{name}}   what it does`; the name is the command you type.
ROWS = re.findall(r"^`\{\{([\w-]+)\}\} +(\S.*)`$", PAGE, re.M)
# Targets and commands that make check does not probe by name.
NOT_PROBED = {"omz"}


def makefile_tools():
    text = (ROOT / "Makefile").read_text().replace("\\\n", " ")
    names = set()
    for group in ("BINTOOLS", "CONDATOOLS", "PIPTOOLS", "SDKTOOLS"):
        names.update(re.search(rf"^{group}\s*:=(.*)$", text, re.M)[1].split())
    return names


def status_commands():
    text = (ROOT / "scripts/status.sh").read_text()
    tools = re.search(r"^tools=\((.*?)\)", text, re.M | re.S)[1].split()
    extras = re.search(r"^extras=\((.*?)\)", text, re.M | re.S)[1]
    return set(tools) | set(re.findall(r'([\w-]+):"', extras))


class TldrPageTests(unittest.TestCase):
    def test_every_tool_is_listed(self):
        rows = " ".join(f"{name} {text}" for name, text in ROWS)
        words = set(re.findall(r"[\w-]+", rows))
        self.assertEqual(makefile_tools() - words, set(), "missing from the page")
        self.assertEqual(status_commands() - words, set(), "missing from the page")

    def test_nothing_else_is_listed(self):
        names = [name for name, _ in ROWS]
        self.assertEqual(len(names), len(set(names)), "listed twice")
        self.assertEqual(set(names) - status_commands() - NOT_PROBED, set())

    def test_tealdeer_will_show_every_line(self):
        # It silently drops a line that is none of these.
        for line in PAGE.splitlines():
            with self.subTest(line=line):
                self.assertRegex(line, r"^($|# |> |- .*:$|`.*`$)")
                shown = re.sub(r"\{\{|\}\}|`", "", line)
                self.assertLessEqual(len(shown) + 6, 80, "wraps at 80 columns")


if __name__ == "__main__":
    unittest.main()
