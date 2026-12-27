"""Run both installers against throwaway homes; never touch the real user profile."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = "ai-gitignore-audit"
SOURCE = ROOT / "skills" / SKILL


def snapshot(directory):
    return {path.relative_to(directory).as_posix(): path.read_bytes()
            for path in sorted(directory.rglob("*")) if path.is_file()}


class InstallerCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="installer-test-", ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "home"
        self.skills = self.home / ".claude" / "skills"
        self.skills.mkdir(parents=True)
        self.installed = self.skills / SKILL

    def install_old_version(self):
        self.installed.mkdir()
        (self.installed / "SKILL.md").write_text("old version\n", encoding="utf-8")
        (self.installed / "removed-upstream.md").write_text("old extra\n", encoding="utf-8")
        return snapshot(self.installed)

    def assertNoLeftovers(self):
        self.assertEqual([], [p.name for p in (self.home / ".claude").iterdir() if p.name != "skills"])
        self.assertEqual([SKILL] if self.installed.exists() else [], [p.name for p in self.skills.iterdir()])


class BashInstallerTests(InstallerCase):
    def setUp(self):
        super().setUp()
        git_bash = Path("C:/Program Files/Git/bin/bash.exe")
        self.bash = str(git_bash) if os.name == "nt" and git_bash.exists() else shutil.which("bash")
        if not self.bash:
            self.skipTest("Bash required")

    def run_installer(self, *args, prelude=""):
        # 以同名函式取代 cp／mv 等指令來模擬失敗；以 source 執行才看得到這些函式。
        script = f'{prelude}\nset -- {" ".join(args)}\nsource ./install.sh\n'
        env = dict(os.environ, HOME=self.home.as_posix())
        return subprocess.run([self.bash, "-c", script], cwd=ROOT, env=env, capture_output=True,
                              encoding="utf-8", errors="replace")

    def test_fresh_install_and_upgrade_match_the_source_exactly(self):
        for old in (False, True):
            with self.subTest(upgrade=old):
                if old:
                    shutil.rmtree(self.installed)
                    self.install_old_version()
                result = self.run_installer("claude")
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertEqual(snapshot(SOURCE), snapshot(self.installed))
                self.assertNoLeftovers()

    def test_any_failure_keeps_the_old_version_and_exits_non_zero(self):
        failures = {
            "copy command fails": ("cp() { return 1; }", "複製失敗"),
            "copy is silently truncated": (
                'cp() { command cp "$@"; : > "${@: -1}/assets/gitignore.template"; }', "安裝驗證失敗"),
            "copy misses a file": ('cp() { command cp "$@"; rm "${@: -1}/SKILL.md"; }', "安裝驗證失敗"),
            "old version cannot be moved": ("mv() { return 1; }", "無法移開舊版"),
            "swap fails after old version moved": (
                'mv() { [[ "$1" == */new ]] && return 1; command mv "$@"; }', "無法替換"),
            "staging directory cannot be created": ("mktemp() { return 1; }", "建立暫存目錄"),
        }
        for label, (prelude, reason) in failures.items():
            with self.subTest(failure=label):
                if self.installed.exists():
                    shutil.rmtree(self.installed)
                before = self.install_old_version()
                result = self.run_installer("claude", prelude=prelude)
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertEqual(before, snapshot(self.installed))
                self.assertNoLeftovers()
                self.assertNotIn("全部完成", result.stdout)
                self.assertNotIn("缺少 SKILL.md", result.stdout)

    def test_interrupted_swap_restores_the_old_version(self):
        before = self.install_old_version()
        result = self.run_installer("claude", prelude='mv() { [[ "$1" == */new ]] && exit 7; command mv "$@"; }')
        self.assertEqual(7, result.returncode, result.stdout + result.stderr)
        self.assertEqual(before, snapshot(self.installed))
        self.assertNoLeftovers()

    def test_one_failing_tool_does_not_stop_the_others(self):
        (self.home / ".codex").mkdir()
        before = self.install_old_version()
        result = self.run_installer("auto", prelude=(
            'cp() { case "${@: -1}" in */.claude/*) return 1;; esac; command cp "$@"; }'))
        self.assertEqual(1, result.returncode)
        self.assertEqual(before, snapshot(self.installed))
        self.assertEqual(snapshot(SOURCE), snapshot(self.home / ".agents/skills" / SKILL))

    def test_failed_project_install_does_not_print_follow_up_steps(self):
        project = self.root / "project"
        project.mkdir()
        result = self.run_installer("--project", project.as_posix(), prelude="cp() { return 1; }")
        self.assertEqual(1, result.returncode)
        self.assertNotIn("還有兩件事要手動做", result.stdout)
        result = self.run_installer("--project", project.as_posix())
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("還有兩件事要手動做", result.stdout)
        self.assertEqual(snapshot(SOURCE), snapshot(project / ".agents/skills" / SKILL))
        self.assertEqual(["skills"], [p.name for p in (project / ".agents").iterdir()])

    def test_symlinked_skills_directory_is_followed(self):
        real = self.root / "dotfiles" / "skills"
        real.mkdir(parents=True)
        self.skills.rmdir()
        try:
            self.skills.symlink_to(real, target_is_directory=True)
        except OSError:
            self.skipTest("symlink privilege required")
        result = self.run_installer("claude")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertTrue(self.skills.is_symlink())
        self.assertEqual(snapshot(SOURCE), snapshot(real / SKILL))
        self.assertEqual(["skills"], [p.name for p in real.parent.iterdir()])

    def test_unknown_option_is_an_error_but_help_is_not(self):
        result = self.run_installer("cluade")
        self.assertEqual(2, result.returncode)
        self.assertIn("未知選項：cluade", result.stderr)
        self.assertEqual([], list(self.skills.iterdir()))
        for option in ("--help", "-h"):
            with self.subTest(option=option):
                self.assertEqual(0, self.run_installer(option).returncode)


@unittest.skipUnless(os.name == "nt", "install.ps1 targets Windows; CI covers it on windows-latest")
class PowerShellInstallerTests(InstallerCase):
    def run_installer(self, *args, prelude=""):
        def quote(value):
            return "'" + str(value).replace("'", "''") + "'"

        command = "\n".join((
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8",
            prelude,
            f"try {{ & {quote(ROOT / 'install.ps1')} {' '.join(map(quote, args))} }}"
            " catch { Write-Host $_; exit 1 }",
        ))
        env = dict(os.environ, USERPROFILE=str(self.home))
        return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                              cwd=ROOT, env=env, capture_output=True, encoding="utf-8", errors="replace")

    def test_fresh_install_and_upgrade_match_the_source_exactly(self):
        for old in (False, True):
            with self.subTest(upgrade=old):
                if old:
                    shutil.rmtree(self.installed)
                    self.install_old_version()
                result = self.run_installer("claude")
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertEqual(snapshot(SOURCE), snapshot(self.installed))
                self.assertNoLeftovers()

    def test_any_failure_keeps_the_old_version_and_exits_non_zero(self):
        def copy(before="", after=""):
            return ("function Copy-Item { param($Path, $Destination, [switch]$Recurse, [switch]$Force) "
                    + before + "Microsoft.PowerShell.Management\\Copy-Item -Path $Path -Destination $Destination "
                    "-Recurse:$Recurse -Force:$Force; " + after + " }")

        failures = {
            "copy command fails": (copy(before="throw 'copy failed'; "), "copy failed"),
            "copy is silently truncated": (copy(
                after="[IO.File]::WriteAllText((Join-Path $Destination 'assets\\gitignore.template'), '')"),
                "SHA256 與來源不一致"),
            "copy misses a file": (copy(
                after="Remove-Item -LiteralPath (Join-Path $Destination 'SKILL.md')"), "暫存複本缺少 SKILL.md"),
            # 握著新版檔案的 handle（仍可讀、可刪）：舊版已移開，但新版無法改名就位。
            "swap fails after old version moved": (copy(
                after="$global:held = [IO.File]::Open((Join-Path $Destination 'SKILL.md'), "
                      "'Open', 'Read', 'ReadWrite, Delete')"), "\\new"),
        }
        for label, (prelude, reason) in failures.items():
            with self.subTest(failure=label):
                if self.installed.exists():
                    shutil.rmtree(self.installed)
                before = self.install_old_version()
                result = self.run_installer("claude", prelude=prelude)
                self.assertEqual(1, result.returncode, result.stdout + result.stderr)
                self.assertIn(reason, result.stdout)
                self.assertEqual(before, snapshot(self.installed))
                self.assertNoLeftovers()
                self.assertNotIn("全部完成", result.stdout)

    def test_file_in_use_keeps_the_old_version(self):
        before = self.install_old_version()
        with (self.installed / "SKILL.md").open("rb"):
            result = self.run_installer("claude")
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        # 只比對尾段：暫存目錄可能以 8.3 短檔名表示，與訊息中的完整路徑不同。
        self.assertIn(str(self.installed.relative_to(self.home)), result.stdout.splitlines()[-1])
        self.assertEqual(before, snapshot(self.installed))
        self.assertNoLeftovers()

    def test_replacing_a_junctioned_skill_never_deletes_its_target(self):
        checkout = self.root / "checkout"
        checkout.mkdir()
        (checkout / "SKILL.md").write_text("developer copy\n", encoding="utf-8")
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.installed), str(checkout)],
                       check=True, capture_output=True)
        result = self.run_installer("claude")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual("developer copy\n", (checkout / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual(snapshot(SOURCE), snapshot(self.installed))
        self.assertNoLeftovers()

    def test_junctioned_skills_directory_is_followed(self):
        real = self.root / "dotfiles" / "skills"
        real.mkdir(parents=True)
        self.skills.rmdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.skills), str(real)],
                       check=True, capture_output=True)
        result = self.run_installer("claude")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(snapshot(SOURCE), snapshot(real / SKILL))
        self.assertEqual(["skills"], [p.name for p in real.parent.iterdir()])


if __name__ == "__main__":
    unittest.main()
