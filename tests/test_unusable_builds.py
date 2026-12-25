"""Check that a new version this host can't run never replaces one that works.

The downloads are stand-ins: scripts and a bare ELF header that fail to start
the way a real build for another libc, CPU or architecture does.
"""

import hashlib
import io
import json
from pathlib import Path
import resource
import shutil
import struct
import subprocess
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CANT = 110  # lib.sh's exit status for "this host can't have it"
INSTALL = r'''
source "$1/lib.sh"
forge_asset() { echo https://example.invalid/asset.tar.gz; }
fetch() { cp "$HOME/asset.tar.gz" "$2"; }
install_binary "$2"
'''
GOOD = "#!/bin/sh\necho new\n"
OLD = "#!/bin/sh\necho old\n"
NO_LOADER = "#!/nonexistent/loader\n"  # duckdb's musl build on a glibc host
# An aarch64 executable, as far as the kernel reads before it says no.
AARCH64 = (b"\x7fELF\x02\x01\x01" + bytes(9)
           + struct.pack("<HHIQQQIHHHHHH", 2, 183, 1, 0x400000, 64, 0, 0, 64, 56, 1, 64, 0, 0)
           + bytes(64))
OLD_GLIBC = r'''#!/bin/sh
[ "$1" != --version ] || { echo "ldd (GNU libc) 2.17"; exit; }
echo "	$1: /lib64/libc.so.6: version \`GLIBC_2.38' not found (required by $1)"
'''


def allow_core_dumps():
    hard = resource.getrlimit(resource.RLIMIT_CORE)[1]
    resource.setrlimit(resource.RLIMIT_CORE, (hard, hard))


def tarball(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        for name, content in files.items():
            content = content.encode() if isinstance(content, str) else content
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(content), 0o755
            archive.addfile(member, io.BytesIO(content))
    return data.getvalue()


class UnusableBuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="unusable-build-test-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin, self.commands = self.home / "bin", self.home / "commands"
        self.bin.mkdir()
        self.commands.mkdir()
        self.record = self.bin / ".installed.lock"
        self.record.write_text("bat\tgh\tv0.1\n")

    def script(self, path, text):
        path.write_text(text)
        path.chmod(0o755)

    def bash(self, *args):
        return subprocess.run(
            [shutil.which("bash"), *args], capture_output=True, text=True, timeout=60,
            cwd=self.home, preexec_fn=allow_core_dumps,
            env={"HOME": str(self.home), "PATH": f"{self.commands}:/usr/bin:/bin", "FORCE": "1"})

    def install(self, tool, files):
        for name in files:
            self.script(self.bin / name, OLD)
        (self.home / "asset.tar.gz").write_bytes(tarball(files))
        result = self.bash("-c", INSTALL, "test", str(ROOT), tool)
        self.assertEqual(list(self.bin.glob(".new.*")), [], "left its staging directory")
        self.assertEqual(list(self.home.glob("core*")), [], "left a core dump")
        return result

    def check_refused(self, result, reason, *names):
        self.assertEqual(result.returncode, CANT, result.stdout + result.stderr)
        self.assertIn(reason, result.stderr)
        self.assertIn("nothing was changed", result.stderr)
        for name in names:
            self.assertEqual((self.bin / name).read_text(), OLD, name)
        self.assertEqual(self.record.read_text(), "bat\tgh\tv0.1\n")

    def test_builds_that_cannot_start(self):
        for build, reason in ((NO_LOADER, "cannot run here"),
                              (AARCH64, "cannot execute binary file"),
                              ("#!/bin/sh\nkill -ILL $$\n", "crashes when started (SIGILL)")):
            with self.subTest(reason=reason):
                self.check_refused(self.install("bat", {"bat": build}), reason, "bat")

    def test_build_for_a_newer_glibc(self):
        self.script(self.commands / "ldd", OLD_GLIBC)
        result = self.install("bat", {"bat": GOOD})
        self.check_refused(result, "version `GLIBC_2.38' not found", "bat")
        self.assertIn("it needs a newer libc than ours (ldd (GNU libc) 2.17)", result.stderr)

    def test_all_of_a_tools_binaries_or_none(self):
        result = self.install("yazi", {"yazi": GOOD, "ya": NO_LOADER})
        self.check_refused(result, "this build of ya cannot run here", "yazi", "ya")

    def test_how_it_answers_does_not_matter(self):
        # Only that it starts: not every tool knows --version, and one may hang.
        self.script(self.commands / "timeout", '#!/bin/sh\nshift; exec /usr/bin/timeout 0.5 "$@"\n')
        for build in ("#!/bin/sh\necho 'no such option' >&2; exit 255\n",
                      "#!/bin/sh\nexec sleep 20\n",
                      "#!/bin/sh\necho mine > \"$HOME/config\"\n"):
            with self.subTest(build=build):
                result = self.install("bat", {"bat": build})
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((self.bin / "bat").read_text(), build)
        self.assertFalse((self.home / "config").exists(), "the check wrote to $HOME")

    def test_go_keeps_the_version_that_works(self):
        archive = tarball({"go/bin/go": NO_LOADER, "go/bin/gofmt": GOOD})
        (self.home / "go.tar.gz").write_bytes(archive)
        (self.home / "go.json").write_text(json.dumps([{
            "version": "go9.9", "stable": True, "files": [{
                "os": "linux", "arch": "amd64", "kind": "archive", "filename": "go9.9.tar.gz",
                "sha256": hashlib.sha256(archive).hexdigest()}]}]))
        self.script(self.commands / "curl", r'''#!/bin/sh
out=/dev/stdout
while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift ;; esac; url=$1; shift; done
case $url in *.tar.gz) cat "$HOME/go.tar.gz" ;; *) cat "$HOME/go.json" ;; esac > "$out"
''')
        (self.bin / "go-1.0/bin").mkdir(parents=True)
        self.script(self.bin / "go-1.0/bin/go", OLD)
        (self.bin / "go").symlink_to(self.bin / "go-1.0/bin/go")
        (self.home / "versions.lock").write_text("")
        result = subprocess.run(
            [shutil.which("bash"), str(ROOT / "scripts/go.sh")], capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": f"{self.commands}:/usr/bin:/bin", "FORCE": "1",
                 "LOCKFILE": str(self.home / "versions.lock")}, timeout=60)
        self.check_refused(result, "cannot run here", "go")
        self.assertEqual(sorted(p.name for p in self.bin.iterdir()),
                         [".installed.lock", "go", "go-1.0"])


if __name__ == "__main__":
    unittest.main()
