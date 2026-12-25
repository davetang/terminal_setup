"""Check what an upgrade of Go, the JDK or Screen does with the versions before it.

The version just replaced stays, since something may still be running from it,
and older ones go. Only those the install record lists: ~/bin may hold a
go-1.0/ or jdk-17/ of your own.
"""

import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RECORD = 'source "$1/lib.sh"; for v in "${@:4}"; do mkdir -p "$BIN/$(version_dir "$2" "$v")"; ' \
         'record_tree "$2" "$3" "$v"; done'


class OldVersionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="old-versions-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin with spaces"
        self.commands = self.home / "commands"
        for directory in (self.bin, self.commands):
            directory.mkdir()

    def bash(self, *args, **env):
        result = subprocess.run(
            [shutil.which("bash"), *map(str, args)], capture_output=True, text=True, timeout=60,
            env={"HOME": str(self.home), "BIN": str(self.bin),
                 "PATH": f"{self.commands}:/usr/bin:/bin", **env})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def install(self, tool, channel, *versions):
        """What installing these one after another leaves, without the downloads."""
        return self.bash("-c", RECORD, "test", ROOT, tool, channel, *versions)

    def left(self):
        return sorted(p.name for p in self.bin.iterdir() if p.is_dir())

    def recorded(self):
        return [line.split("\t") for line in
                (self.bin / ".installed.lock").read_text().splitlines()
                if not line.startswith("#")]

    def test_the_version_before_stays_and_older_ones_go(self):
        self.install("go", "go", "go1.1", "go1.2")
        self.assertEqual(self.left(), ["go-1.1", "go-1.2"])
        out = self.install("go", "go", "go1.3")
        self.assertEqual(self.left(), ["go-1.2", "go-1.3"])
        self.assertIn("removed", out)
        self.assertEqual(self.recorded(), [["go", "go", "go1.3"], ["go", "old", "go1.2"]])

    def test_reinstalling_or_going_back_removes_nothing(self):
        self.install("screen", "gnu", "5.0.2", "5.0.3", "5.0.3")
        self.assertEqual(self.left(), ["screen-5.0.2", "screen-5.0.3"])
        self.install("screen", "gnu", "5.0.2")
        self.assertEqual(self.left(), ["screen-5.0.2", "screen-5.0.3"])
        self.assertEqual(self.recorded(), [["screen", "gnu", "5.0.2"], ["screen", "old", "5.0.3"]])

    def test_a_jdk_only_replaces_its_own_feature_release(self):
        self.install("openjdk", "adoptium", "jdk-21.0.1+12", "jdk-17.0.9+9", "jdk8u504-b01",
                     "jdk-21.0.2+13")
        self.assertEqual(self.left(), ["jdk-17.0.9+9", "jdk-21.0.1+12", "jdk-21.0.2+13",
                                       "jdk-8u504-b01"])
        self.install("openjdk", "adoptium", "jdk-21.0.3+9")
        self.assertEqual(self.left(), ["jdk-17.0.9+9", "jdk-21.0.2+13", "jdk-21.0.3+9",
                                       "jdk-8u504-b01"])

    def test_other_tools_records_are_left_alone(self):
        (self.bin / ".installed.lock").write_text("bat\tgh\tv1\ngopher\told\tx\n")
        self.install("go", "go", "go1.1", "go1.2", "go1.3")
        self.assertEqual(self.recorded()[:2], [["bat", "gh", "v1"], ["gopher", "old", "x"]])

    def test_what_is_not_in_the_record_is_listed_and_stays(self):
        (self.bin / "go-0.9/bin").mkdir(parents=True)
        (self.bin / "go-projects").mkdir()
        out = self.install("go", "go", "go1.1", "go1.2", "go1.3")
        self.assertEqual(self.left(), ["go-0.9", "go-1.2", "go-1.3", "go-projects"])
        self.assertIn("rm -rf " + str(self.bin / "go-0.9").replace(" ", "\\ ") + "\n", out)
        self.assertNotIn("go-projects", out)

    def test_a_version_in_use_stays(self):
        self.install("go", "go", "go1.1")
        program = self.bin / "go-1.1/sleep"
        shutil.copy2(shutil.which("sleep"), program)
        process = subprocess.Popen([str(program), "60"])
        try:
            out = self.install("go", "go", "go1.2", "go1.3")
            self.assertEqual(self.left(), ["go-1.1", "go-1.2", "go-1.3"])
            self.assertIn("something is running from it", out)
        finally:
            process.kill()
            process.wait()
        self.install("go", "go", "go1.4")  # still on record, so its turn comes now
        self.assertEqual(self.left(), ["go-1.3", "go-1.4"])

    def test_uninstall_removes_both(self):
        self.install("go", "go", "go1.1", "go1.2")
        self.install("openjdk", "adoptium", "jdk-17.0.9+9", "jdk8u504-b01")
        (self.bin / "jdk-11").mkdir()
        self.bash(ROOT / "scripts/uninstall.sh")
        self.assertEqual(self.left(), ["jdk-11"])

    def test_go_upgrades(self):
        # The same through the installer itself.
        releases = []
        for version in ("go1.1", "go1.2", "go1.3"):
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode="w:gz") as archive:
                for name in ("go", "gofmt"):
                    content = f"#!/bin/sh\necho 'go version {version}'\n".encode()
                    member = tarfile.TarInfo(f"go/bin/{name}")
                    member.size, member.mode = len(content), 0o755
                    archive.addfile(member, io.BytesIO(content))
            (self.home / f"{version}.tar.gz").write_bytes(data.getvalue())
            releases.append({"version": version, "stable": True, "files": [{
                "os": "linux", "arch": "amd64", "kind": "archive",
                "filename": f"{version}.tar.gz",
                "sha256": hashlib.sha256(data.getvalue()).hexdigest()}]})
        (self.home / "go.json").write_text(json.dumps(releases))
        curl = self.commands / "curl"
        curl.write_text(r'''#!/bin/sh
out=/dev/stdout
while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift ;; esac; url=$1; shift; done
case $url in *.tar.gz) cat "$HOME/${url##*/}" ;; *) cat "$HOME/go.json" ;; esac > "$out"
''')
        curl.chmod(0o755)
        lock = self.home / "versions.lock"
        for version in ("go1.1", "go1.2", "go1.3"):
            lock.write_text(f"go\tgo\t{version}\n")
            self.bash(ROOT / "scripts/go.sh", FORCE="1", LOCKFILE=str(lock))
        self.assertEqual(self.left(), ["go-1.2", "go-1.3"])
        self.assertEqual(self.bash("-c", '"$BIN/go"; "$BIN/gofmt"'), "go version go1.3\n" * 2)


if __name__ == "__main__":
    unittest.main()
