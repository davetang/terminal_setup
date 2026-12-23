"""Check that 'make uninstall' removes what the install record lists, and only that.

~/bin also holds people's own files, some with the name of a tool here, and an
install leaves those alone. Nothing is downloaded.
"""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class UninstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="uninstall-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin with spaces"
        self.bin.mkdir()

    def put(self, *paths):
        for path in paths:
            path = self.bin / path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("#!/bin/sh\n")

    def record(self, *lines):
        (self.bin / ".installed.lock").write_text(
            "# a comment\n" + "".join("\t".join(line) + "\n" for line in lines))

    def bash(self, *args):
        result = subprocess.run(
            [shutil.which("bash"), *args], capture_output=True, text=True, timeout=30,
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", "BIN": str(self.bin)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def uninstall(self):
        return self.bash(str(ROOT / "scripts/uninstall.sh"))

    def left(self):
        return sorted(p.name for p in self.bin.iterdir())

    def test_own_files_survive(self):
        self.put("notify", "jq", "java", "jdk-17.0.2/bin/java", "go-projects/x", "mine")
        before = self.left()
        result = self.uninstall()
        self.assertEqual(self.left(), before)
        self.assertTrue((self.bin / "jdk-17.0.2/bin/java").is_file())
        self.assertIn("doesn't list them: jq notify java jdk-17.0.2\n", result.stderr)

    def test_recorded_tools_go(self):
        # Several commands from one install, and each way of naming a tree.
        self.put("bat", "yazi", "ya", "age", "age-keygen", "age-inspect", "uv", "uvx",
                 "trip", "notify", "notify-hook.sh", "ollama", "screen-5.0.3/bin/screen",
                 "go-1.27.5/bin/go", "jdk-21.0.12.1+1/bin/java", "rig-0.12.0/rig", "rig")
        for link, target in (("screen", "screen-5.0.3/bin/screen"),
                             ("go", "go-1.27.5/bin/go"), ("gofmt", "gone"),
                             ("java", "jdk-21.0.12.1+1/bin/java"), ("javac", "gone"),
                             ("jar", "gone"), ("jshell", "gone")):
            (self.bin / link).symlink_to(self.bin / target)
        self.record(*((name, "gh", "v1.0") for name in
                      ("bat", "yazi", "age", "uv", "trippy", "ollama")),
                    ("notify", "git", "b" * 40), ("screen", "gnu", "5.0.3"),
                    ("go", "go", "go1.27.5"), ("rig", "gh", "v0.12.0"),
                    ("openjdk", "adoptium", "jdk-21.0.12.1+1"))
        result = self.uninstall()
        self.assertEqual(self.left(), [])
        self.assertNotIn("doesn't list them", result.stderr)

    def test_java_8_tree_goes(self):
        # Temurin's one release name without a dash after "jdk".
        self.put("java", "jdk-8u504-b01/bin/java")
        self.record(("openjdk", "adoptium", "jdk8u504-b01"))
        self.uninstall()
        self.assertEqual(self.left(), [])

    def test_own_and_recorded_together(self):
        self.put("bat", "jq", "go-1.27.4/bin/go", "go-1.27.5/bin/go", "just/notes")
        self.record(("bat", "gh", "v1.0"), ("just", "gh", "1.0"), ("go", "go", "go1.27.5"))
        result = self.uninstall()
        self.assertEqual(self.left(), ["go-1.27.4", "jq", "just"])
        # The command it prints removes those, and no more.
        self.put("mine")
        command = [line for line in result.stderr.splitlines() if "rm -rf" in line][0]
        self.bash("-c", command)
        self.assertEqual(self.left(), ["mine"])


if __name__ == "__main__":
    unittest.main()
