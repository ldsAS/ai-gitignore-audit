import importlib.util
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "check_updates.py"
SPEC = importlib.util.spec_from_file_location("check_updates", MODULE_PATH)
MONITOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MONITOR)


class MonitorRunMixin:
    """離線跑完 main() 的共用骨架（不是 TestCase，避免被重複蒐集）。"""

    source_key = "claude-code/settings"
    source_text = ".claude/settings.json"

    def _baseline(self):
        return {
            "schema": MONITOR.SCHEMA_VERSION,
            "versions": {
                "claude-code": "2.1.232",
                "antigravity": "2.8.1",
            },
            "sources": {
                self.source_key: {"tokens": [".claude/settings.json"]},
            },
        }

    def _run(
        self,
        *,
        claude_version="2.1.232",
        antigravity_version="2.8.1",
        source_text=None,
        source_error=None,
        dry_run=False,
        baseline=None,
        claims_text=None,
        extra_sources=None,
        template_path=None,
    ):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        baseline_path = Path(temp_dir.name) / "last_checked.json"
        original = self._baseline() if baseline is None else baseline
        baseline_path.write_text(
            json.dumps(original, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        before = baseline_path.read_bytes()

        claims_path = Path(temp_dir.name) / "CLAIMS.md"
        if claims_text is None:
            claims_path = Path(temp_dir.name) / "missing.md"
        else:
            claims_path.write_text(claims_text, encoding="utf-8", newline="\n")

        sources = [("claude-code", "settings", "https://example.invalid/settings")]
        texts = {"https://example.invalid/settings":
                 self.source_text if source_text is None else source_text}
        for key, body in (extra_sources or {}).items():
            tool, name = key.split("/", 1)
            url = f"https://example.invalid/{tool}-{name}"
            sources.append((tool, name, url))
            texts[url] = body

        def fake_fetch(url):
            if source_error:
                raise RuntimeError(source_error)
            if isinstance(texts[url], Exception):
                raise texts[url]
            return texts[url]

        argv = ["check_updates.py"] + (["--dry-run"] if dry_run else [])
        output = StringIO()
        effective_template = MONITOR.TEMPLATE_PATH if template_path is None else str(template_path)
        with (
            mock.patch.object(MONITOR, "BASELINE_PATH", str(baseline_path)),
            mock.patch.object(MONITOR, "CLAIMS_PATH", str(claims_path)),
            mock.patch.object(MONITOR, "TEMPLATE_PATH", effective_template),
            mock.patch.object(MONITOR, "SOURCES", sources),
            mock.patch.object(MONITOR, "NPM_PACKAGES", {"claude-code": "example"}),
            mock.patch.object(MONITOR, "ALERT_LEVEL", {}),
            mock.patch.object(MONITOR, "fetch", side_effect=fake_fetch),
            mock.patch.object(MONITOR, "fetch_npm_version", return_value=claude_version),
            mock.patch.object(MONITOR, "fetch_antigravity_version", return_value=antigravity_version),
            mock.patch.object(sys, "argv", argv),
            redirect_stdout(output),
        ):
            MONITOR.main()

        return output.getvalue(), before, baseline_path.read_bytes()

    def assertNoUpdateSignals(self, report):
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertNotIn("[SIGNAL: BASELINE_CHANGED]", report)


class CheckUpdatesTests(MonitorRunMixin, unittest.TestCase):
    def test_patch_only_is_reference_without_baseline_write(self):
        report, before, after = self._run(claude_version="2.1.233")
        self.assertIn("版本參考（非告警項）", report)
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)

    def test_antigravity_minor_is_reference_without_baseline_write(self):
        report, before, after = self._run(antigravity_version="2.9.0")
        self.assertIn("antigravity: `2.8.1` → `2.9.0`", report)
        self.assertIn("相對上次有意義 baseline 的累積值", report)
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)

    def test_zero_x_minor_is_not_promoted_to_an_alert(self):
        baseline = self._baseline()
        baseline["versions"]["claude-code"] = "0.146.2"
        report, before, after = self._run(baseline=baseline, claude_version="0.147.0")
        self.assertIn("claude-code: `0.146.2` → `0.147.0`", report)
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)

    def test_zero_x_to_one_x_is_a_major_alert(self):
        baseline = self._baseline()
        baseline["versions"]["claude-code"] = "0.99.0"
        report, _, _ = self._run(baseline=baseline, claude_version="1.0.0")
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertIn("主版號跨越是低頻人工複驗訊號", report)

    def test_antigravity_major_alert_has_generic_review_prompt(self):
        report, before, after = self._run(antigravity_version="3.0.0")
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertIn("主版號跨越是低頻人工複驗訊號", report)
        self.assertNotEqual(before, after)

    def test_other_tool_major_alert_has_same_generic_review_prompt(self):
        report, _, _ = self._run(claude_version="3.0.0")
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("主版號跨越是低頻人工複驗訊號", report)

    def test_token_addition_is_a_candidate_and_updates_baseline(self):
        report, before, after = self._run(source_text=".claude/settings.json .claude/new.json")
        self.assertIn("候選路徑變動", report)
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)

    def test_trailing_slash_alias_does_not_alert_or_write_baseline(self):
        baseline = self._baseline()
        baseline["sources"][self.source_key]["tokens"].append(".claude/skills/")
        report, before, after = self._run(baseline=baseline, source_text=".claude/settings.json .claude/skills")
        self.assertIn("無異動", report)
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)

    def test_trailing_slash_alias_does_not_hide_real_child_change(self):
        baseline = self._baseline()
        baseline["sources"][self.source_key]["tokens"].append(".claude/skills/")
        report, _, _ = self._run(
            baseline=baseline,
            source_text=".claude/settings.json .claude/skills .claude/skills/new/SKILL.md",
        )
        self.assertIn("`.claude/skills/new/SKILL.md`", report)
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertNotIn("**新增**：`.claude/skills`", report)

    def test_failed_source_keeps_baseline_and_signals_failure(self):
        report, before, after = self._run(source_error="network unavailable")
        self.assertIn("[SIGNAL: CHECK_FAILED]", report)
        self.assertNotIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertEqual(before, after)

    def test_dry_run_reports_major_change_without_writing(self):
        report, before, after = self._run(claude_version="3.0.0", dry_run=True)
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertEqual(before, after)

    def test_new_source_bootstraps_without_update_alert(self):
        baseline = self._baseline()
        baseline["sources"] = {}
        report, before, after = self._run(baseline=baseline)
        self.assertIn("基準線建立", report)
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)


class TokenExtractionTests(unittest.TestCase):
    """token 抽取的排序不變式 —— 漏列長名會造成靜默截短，不會報錯。"""

    def test_trailing_slash_aliases_compare_equal_in_both_directions(self):
        cases = (
            ({".claude/skills"}, {".claude/skills/"}),
            ({"~/.claude/skills/"}, {"~/.claude/skills"}),
        )
        for current, previous in cases:
            self.assertEqual(([], []), MONITOR.token_changes(current, previous))

    def test_longer_dot_names_precede_their_prefixes(self):
        names = MONITOR.DOT_NAMES.split("|")
        for i, short in enumerate(names):
            for j, long_ in enumerate(names):
                if long_ != short and long_.startswith(short):
                    self.assertLess(
                        j, i,
                        f"{long_!r} 必須排在 {short!r} 之前，否則 .{long_} 會被截成 .{short}",
                    )

    def test_dot_dir_and_file_names_partition_dot_names(self):
        dir_set = set(MONITOR.DOT_DIR_NAMES)
        file_set = set(MONITOR.DOT_FILE_NAMES)
        self.assertEqual(set(), dir_set & file_set)
        self.assertEqual(set(MONITOR.DOT_NAMES.split("|")), dir_set | file_set)

    def test_is_single_segment_directory_distinguishes_dirs_from_files(self):
        for directory_token in (
            ".claude",
            ".claude/",
            "/.claude/",
            ".agents",
            ".codex-plugin/",
            ".antigravitycli",
            "~/.claude",
            "~/.gemini/",
            "$HOME/.claude",
        ):
            with self.subTest(directory=directory_token):
                self.assertTrue(MONITOR.is_single_segment_directory(directory_token))

        for non_dir_token in (
            ".mcp.json",
            ".geminiignore",
            ".antigravityignore",
            ".codexignore",
            ".aiexclude",
            ".aiignore",
            "CLAUDE.md",
            "CLAUDE.local.md",
            "AGENTS.md",
            "copilot-instructions.md",
            "settings.local.json",
            "reviewer.agent.md",
            ".instructions.md",
            ".prompt.md",
            ".claude/settings.json",
            ".claude/skills/",
            "~/.claude/skills/",
            ".github/hooks/",
        ):
            with self.subTest(non_dir=non_dir_token):
                self.assertFalse(MONITOR.is_single_segment_directory(non_dir_token))

    def test_ignore_file_names_are_not_truncated(self):
        cases = {
            "files that were in your .antigravityignore.": ".antigravityignore",
            "see .geminiignore for details": ".geminiignore",
            "the .codexignore file": ".codexignore",
        }
        for text, expected in cases.items():
            self.assertEqual({expected}, MONITOR.extract_tokens(text), msg=text)

    def test_dot_names_require_a_right_boundary(self):
        cases = (
            ".antigravityignored",
            ".antigravity-new-file",
            ".antigravityignore.bak",
            ".agentsfoo",
            ".geminiwhatever",
            ".codexignore.bak",
        )
        for text in cases:
            self.assertEqual(set(), MONITOR.extract_tokens(text), msg=text)

    def test_dot_name_paths_still_extract_with_the_boundary(self):
        cases = (
            "~/.claude/projects/demo.json",
            ".agents/skills/example/SKILL.md",
            ".codex/hooks.json",
            "../.gemini/settings.json",
        )
        for text in cases:
            self.assertEqual({text}, MONITOR.extract_tokens(text), msg=text)

    def test_windows_paths_become_the_same_canonical_token(self):
        cases = {
            r"entry in `%USERPROFILE%\.claude\settings.json` runs": "~/.claude/settings.json",
            r"`~/.claude` resolves to `%USERPROFILE%\.claude`. If": "~/.claude",
            r"C:\Users\you\.claude\settings.json": "~/.claude/settings.json",
            r'"command": "& "$env:CLAUDE_PROJECT_DIR\\.claude\\hooks\\check.ps1"': "/.claude/hooks/check.ps1",
            r"..\.gemini\settings.json": "../.gemini/settings.json",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual({expected}, MONITOR.extract_tokens(text))

    def test_windows_profile_names_may_contain_spaces(self):
        for text in (r"C:\Users\Jane Doe\.claude\settings.json",
                     r"`C:\Users\O'Brien (Work)\.claude\settings.json`"):
            with self.subTest(text=text):
                self.assertEqual({"~/.claude/settings.json"}, MONITOR.extract_tokens(text))
        self.assertEqual({".claude/settings.json"}, MONITOR.extract_tokens(
            r"Use `C:\Users\` for profiles and see .claude/settings.json"))

    def test_normalize_keeps_json_escaped_windows_separators(self):
        cases = {
            r'"C:\\Users\\name\\.claude\\settings.json"': "~/.claude/settings.json",
            r'"%USERPROFILE%\\.claude\\new.json"': "~/.claude/new.json",
            r'"$env:CLAUDE_PROJECT_DIR\\.claude\\hooks\\test.sh"': "/.claude/hooks/test.sh",
            r'"$env:CLAUDE_PROJECT_DIR\\.claude\\hooks\\upload.ps1"': "/.claude/hooks/upload.ps1",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual({expected}, MONITOR.extract_tokens(MONITOR.normalize(text)))

    def test_normalize_still_decodes_real_json_escapes(self):
        self.assertEqual('"line next "q" a/b . \\\\ x"',
                         MONITOR.normalize(r'"line\nnext \"q\" a\/b \u002e \\\nx"'))
        self.assertEqual("see .claude/skills/x now",
                         MONITOR.normalize(r"see \u002eclaude\/skills\/x\tnow"))

    def test_windows_home_path_maps_to_home_claim_not_project_claim(self):
        claims = [{"id": "C-02", "paths": [".claude/settings.json"], "status": "已驗證"},
                  {"id": "C-112", "paths": ["~/.claude/settings.json"], "status": "已驗證"}]
        (token,) = MONITOR.extract_tokens(r"`%USERPROFILE%\.claude\settings.json`")
        self.assertFalse(MONITOR.is_single_segment(token))
        self.assertEqual(["C-112"], [c["id"] for c in MONITOR.claims_for_token(token, claims)])

    def test_context_uses_the_exact_token_match(self):
        text = (
            ".claude/skills/deploy/SKILL.md "
            + ("x" * 300)
            + " run claude plugin validate .claude/skills for project skills"
        )
        context = MONITOR.context_for(text, ".claude/skills", window=45)
        self.assertIn("plugin validate .claude/skills", context)
        self.assertNotIn("deploy/SKILL.md", context)


CLAIMS_FIXTURE = """
| ID | 路徑 | 主張 | 依據 | 取證日 | 版本 | 狀態 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| C-02 | `.claude/settings.json` | 團隊共用設定 | 官方文件 | 2026-07-29 | — | 已驗證 |
| C-06 | `.claude/skills/` | 需逐案確認 | 官方文件 | 2026-07-29 | — | 已驗證 |
| C-62 | `.claude`（路徑本身作為 symlink） | 不要提交 symlink | 官方 CHANGELOG | 2026-08-03 | — | 已驗證 |
| C-23 | `.geminiignore` | 與 .gitignore 同性質 | 官方文件 | 2026-07-30 | — | 已驗證 |
| C-76 | `.github/hooks/*.json` | Copilot 工作區 hooks | 官方文件 | 2026-08-03 | — | 已驗證 |
"""


class ClaimFixtureMixin:
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "CLAIMS.md"
        path.write_text(CLAIMS_FIXTURE, encoding="utf-8", newline="\n")
        patcher = mock.patch.object(MONITOR, "CLAIMS_PATH", str(path))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.claims = MONITOR.load_claims()

    def _ids(self, token):
        return [c["id"] for c in MONITOR.claims_for_token(token, self.claims)]


class ClaimMatchingTests(ClaimFixtureMixin, unittest.TestCase):
    def test_leading_slash_token_matches_the_same_claims_as_the_bare_form(self):
        self.assertEqual(self._ids(".claude/skills/"), self._ids("/.claude/skills/"))
        self.assertIn("C-06", self._ids("/.claude/skills/"))

    def test_single_segment_token_does_not_fan_out_to_child_claims(self):
        self.assertNotIn("C-02", self._ids(".claude/"))
        self.assertNotIn("C-06", self._ids(".claude/"))

    def test_single_segment_token_still_matches_a_claim_on_that_path_itself(self):
        self.assertEqual(["C-62"], self._ids(".claude/"))
        self.assertEqual(["C-62"], self._ids(".claude"))
        self.assertEqual(["C-23"], self._ids(".geminiignore"))

    def test_multi_segment_tokens_keep_bidirectional_prefix_matching(self):
        self.assertIn("C-06", self._ids(".claude/skills/verify/SKILL.md"))
        self.assertIn("C-02", self._ids(".claude/settings.json"))

    def test_single_level_wildcard_claim_matches_direct_json_and_parent_dir(self):
        # C-76：`.github/hooks/*.json` 匹配同層 .json 檔與多段父目錄 `.github/hooks/`，
        # 不匹配巢狀、非 .json、空檔名或單段目錄 `.github/`
        for positive in (
            ".github/hooks/approval.json",
            ".github/hooks/audit.json",
            "/.github/hooks/approval.json",
            ".github/hooks/*.json",
            ".github/hooks",
            ".github/hooks/",
            "/.github/hooks/",
        ):
            with self.subTest(positive=positive):
                self.assertEqual(["C-76"], self._ids(positive))
        for negative in (
            ".github/hooks/sub/approval.json",
            ".github/hooks/log-tool-use.cjs",
            ".github/hooks/config.yaml",
            ".github/hooks/.json",
            ".github",
            ".github/",
        ):
            with self.subTest(negative=negative):
                self.assertEqual([], self._ids(negative))

        # 單段父目錄的萬用字元主張仍依 C-99 拒絕裸單段目錄命中
        single_parent_claim = [{"id": "C-999", "paths": [".claude/*.json"], "status": "已驗證"}]
        self.assertEqual(["C-999"], [c["id"] for c in MONITOR.claims_for_token(".claude/foo.json", single_parent_claim)])
        self.assertEqual([], MONITOR.claims_for_token(".claude/", single_parent_claim))


class Issue12ReplayTests(MonitorRunMixin, unittest.TestCase):
    def _replay(self):
        baseline = self._baseline()
        baseline["sources"][self.source_key]["tokens"] = [
            ".claude/",
            ".claude/settings.json",
            ".claude/skills/",
        ]
        return self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=(
                ".claude/settings.json .claude/skills/ "
                "| Nested | `<subdir>/.claude/skills/<skill-name>/SKILL.md` |"
            ),
        )

    def test_both_issue_12_tokens_are_still_detected(self):
        report, _, _ = self._replay()
        self.assertIn("**消失**：`.claude/`", report)
        self.assertIn("**新增**：`/.claude/skills/`", report)
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)

    def test_leading_slash_token_is_not_filed_as_an_unknown_path(self):
        report, _, _ = self._replay()
        self.assertIn("**新增**：`/.claude/skills/` → `C-06`", report)
        self.assertNotIn("帳本中查無對應主張的新路徑", report)

    def test_bare_directory_removal_does_not_flag_child_claims(self):
        report, _, _ = self._replay()
        self.assertIn("單段目錄語彙訊號", report)
        self.assertNotIn("**C-02**", report)
        self.assertIn("- **C-06**", report)
        c06 = report.split("- **C-06**", 1)[1].split("- **C-", 1)[0]
        self.assertIn("`/.claude/skills/` 新增", c06)
        self.assertNotIn("`.claude/` 消失", c06)

    def test_single_segment_file_changes_do_not_emit_directory_note(self):
        # 單段具體檔案（.mcp.json、.geminiignore、CLAUDE.md）新增或消失時，
        # 不得誤印「單段目錄語彙訊號」，且仍維持原本的等值主張比對（如 .geminiignore → C-23）。
        baseline = self._baseline()
        report_add, _, after_add = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .mcp.json .geminiignore CLAUDE.md",
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_add)
        self.assertIn("**新增**：`.mcp.json`", report_add)
        self.assertIn("**新增**：`.geminiignore` → `C-23`", report_add)
        self.assertIn("**新增**：`CLAUDE.md`", report_add)
        self.assertNotIn("單段目錄語彙訊號", report_add)

        report_rm, _, _ = self._run(
            baseline=json.loads(after_add),
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_rm)
        self.assertIn("**消失**：`.mcp.json`", report_rm)
        self.assertIn("**消失**：`.geminiignore` → `C-23`", report_rm)
        self.assertIn("**消失**：`CLAUDE.md`", report_rm)
        self.assertNotIn("單段目錄語彙訊號", report_rm)

        # 不帶尾斜線的單段目錄（.claude）新增時仍維持「單段目錄語彙訊號」。
        report_dir, _, _ = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .claude",
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_dir)
        self.assertIn("**新增**：`.claude` → `C-62`", report_dir)
        self.assertIn("單段目錄語彙訊號", report_dir)


class ClaimPathDirectionTests(ClaimFixtureMixin, unittest.TestCase):
    def test_deep_token_does_not_match_a_single_segment_claim_path(self):
        self.assertNotIn("C-62", self._ids(".claude/skills/"))
        self.assertNotIn("C-62", self._ids(".claude/settings.json"))
        self.assertNotIn("C-62", self._ids(".claude/commands/frontend/component.md"))

    def test_single_segment_claim_path_still_matches_its_own_token(self):
        self.assertEqual(["C-62"], self._ids(".claude"))
        self.assertEqual(["C-62"], self._ids(".claude/"))

    def test_single_segment_file_claims_are_unaffected(self):
        self.assertEqual(["C-23"], self._ids(".geminiignore"))


HOME_CLAIMS_FIXTURE = """
| ID | 路徑 | 主張 | 依據 | 取證日 | 版本 | 狀態 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| C-24 | `~/.gemini/tmp/` | session 在家目錄 | 官方文件 | 2026-07-30 | — | 已驗證 |
| C-110 | `~/.gemini/config/skills/` | CLI 全域技能 | 官方文件 | 2026-10-01 | — | 已驗證 |
| C-112 | `~/.claude/settings.json`、`~/.claude/plugins/` | 使用者層設定 | 官方文件 | 2026-09-22 | — | 已驗證 |
| C-90 | `~/.claude/sessions/` | 家目錄執行期狀態 | 官方文件 | 2026-08-26 | — | 已驗證 |
| C-901 | `~/.gemini` | 家目錄本身（測試用單段主張） | 測試 | 2026-11-26 | — | 已驗證 |
"""


class HomePrefixSegmentTests(unittest.TestCase):
    """C-123：家目錄前綴不算一段，裸家目錄 token 與裸專案目錄一樣不向下扇出。"""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "CLAIMS.md"
        path.write_text(HOME_CLAIMS_FIXTURE, encoding="utf-8", newline="\n")
        patcher = mock.patch.object(MONITOR, "CLAIMS_PATH", str(path))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.claims = MONITOR.load_claims()

    def _ids(self, token):
        return [c["id"] for c in MONITOR.claims_for_token(token, self.claims)]

    def test_bare_home_directories_are_single_segment(self):
        for token in ("~/.gemini", "~/.gemini/", "~/.claude", "$HOME/.claude", "~/.codex/"):
            with self.subTest(token=token):
                self.assertTrue(MONITOR.is_single_segment(token))
        for token in ("~/.gemini/tmp", "$HOME/.claude/remote/", "~/.claude/plugins/cache"):
            with self.subTest(token=token):
                self.assertFalse(MONITOR.is_single_segment(token))

    def test_bare_home_token_does_not_fan_out_to_child_claims(self):
        self.assertEqual(["C-901"], self._ids("~/.gemini"))
        self.assertEqual(["C-901"], self._ids("~/.gemini/"))
        self.assertEqual([], self._ids("~/.claude"))
        self.assertEqual([], self._ids("$HOME/.claude/"))

    def test_deeper_home_tokens_keep_prefix_matching(self):
        self.assertEqual(["C-24"], self._ids("~/.gemini/tmp/abc123/chats/"))
        self.assertEqual(["C-110"], self._ids("~/.gemini/config/skills/my-skill/SKILL.md"))
        self.assertEqual(["C-112"], self._ids("~/.claude/plugins/cache"))

    def test_single_segment_home_claim_is_not_hit_by_deeper_tokens(self):
        self.assertNotIn("C-901", self._ids("~/.gemini/tmp"))
        self.assertNotIn("C-901", self._ids("~/.gemini/config/skills/"))

    def test_dollar_home_is_stored_and_matched_as_tilde(self):
        self.assertEqual({"~/.gemini/config/skills/", "~/.gemini"}, MONITOR.extract_tokens(
            "`$HOME/.gemini/config/skills/` ~/.gemini/config/skills/ `$HOME/.gemini`"))
        # 只認開頭完整的 $HOME/；其他變數與相似名稱不可被改寫。
        for token in ("$HOMEDIR/.claude/x", "$CODEX_HOME/skills", "docs/$HOME/.claude"):
            with self.subTest(token=token):
                self.assertEqual(token, MONITOR.canonical_token(token))

    def test_windows_home_paths_follow_the_same_rule(self):
        (token,) = MONITOR.extract_tokens(r"`%USERPROFILE%\.gemini`")
        self.assertEqual("~/.gemini", token)
        self.assertTrue(MONITOR.is_single_segment(token))
        self.assertEqual(["C-901"], self._ids(token))


class TieredSignalFilteringTests(MonitorRunMixin, unittest.TestCase):
    """分級降噪：壓掉同工具現行文件跨頁搬移與一般家目錄雜訊，保留專案層、opt-in 與安裝器關鍵路徑告警。"""

    other_same_tool = "claude-code/skills"
    changelog_same_tool = "claude-code/changelog"
    other_diff_tool = "codex/skills"

    def _baseline_with(self, primary_tokens, extras):
        baseline = self._baseline()
        baseline["sources"][self.source_key]["tokens"] = primary_tokens
        for k, v in extras.items():
            baseline["sources"][k] = {"tokens": v}
        return baseline

    def test_same_tool_cross_page_addition_is_low_signal_and_syncs_baseline_quietly(self):
        # 同工具現行文件他頁早已有此路徑 → 低訊號（不開 Issue），但安靜同步回 baseline
        baseline = self._baseline_with(
            [".claude/settings.json"],
            {self.other_same_tool: [".claude/commands/frontend/component.md"]},
        )
        report, before, after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .claude/commands/frontend/component.md",
            extra_sources={self.other_same_tool: ".claude/commands/frontend/component.md"},
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertIn(
            ".claude/commands/frontend/component.md",
            json.loads(after)["sources"][self.source_key]["tokens"],
        )
        self.assertIn("## ✅ 無異動", report)
        self.assertIn("低優先度／非告警訊號", report)
        self.assertIn("同工具跨頁搬移", report)
        self.assertIn("`.claude/commands/frontend/component.md`", report)

        # dry-run 模式即使有低訊號也不得寫回 baseline
        dry_report, dry_before, dry_after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .claude/commands/frontend/component.md",
            extra_sources={self.other_same_tool: ".claude/commands/frontend/component.md"},
            dry_run=True,
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", dry_report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", dry_report)
        self.assertEqual(dry_before, dry_after)

    def test_same_tool_cross_page_removal_is_low_signal_when_other_current_doc_verified(self):
        baseline = self._baseline_with(
            [".claude/settings.local.json", ".claude/settings.json"],
            {self.other_same_tool: [".claude/settings.local.json"]},
        )
        report, before, after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={self.other_same_tool: ".claude/settings.local.json"},
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertNotIn(
            ".claude/settings.local.json",
            json.loads(after)["sources"][self.source_key]["tokens"],
        )
        self.assertIn("同工具跨頁搬移", report)

    def test_removal_with_only_changelog_remaining_is_high_signal(self):
        # changelog 是歷史累積紀錄，不能把現行文件頁真正的「消失」壓成低訊號，
        # 且告警文案須明確說明「同工具現行文件頁已無此路徑，僅同工具 changelog 仍有紀錄」。
        baseline = self._baseline_with(
            [".claude/settings.local.json", ".claude/settings.json"],
            {self.changelog_same_tool: [".claude/settings.local.json"]},
        )
        report, before, after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={self.changelog_same_tool: ".claude/settings.local.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertIn("**消失**：`.claude/settings.local.json`", report)
        self.assertIn("本輪成功檢查的同工具現行文件頁已無此路徑，僅同工具 changelog 仍有紀錄", report)
        self.assertIn("`claude-code/changelog`", report)
        self.assertNotIn("它離開的是本頁，不是官方文件整體", report)

    def test_removal_with_other_current_doc_remaining_uses_current_doc_note(self):
        # 報告 C-101 消失提示限定同工具（same_tool_only=True），不以他工具現行文件安撫或掩蓋同工具警告。
        # 情境 A：僅他工具現行文件頁仍有（codex/skills 仍有 .agents/skills/）→ 不印 C-101 提示
        baseline_cross = self._baseline_with(
            [".claude/settings.json", ".agents/skills/"],
            {self.other_diff_tool: [".agents/skills/"]},
        )
        report_cross, _, _ = self._run(
            baseline=baseline_cross,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={self.other_diff_tool: ".agents/skills/"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_cross)
        self.assertIn("**消失**：`.agents/skills/`", report_cross)
        self.assertNotIn("此路徑目前仍出現在", report_cross)
        self.assertNotIn("`codex/skills`", report_cross)
        self.assertNotIn("它離開的是本頁，不是官方文件整體", report_cross)
        self.assertNotIn("同工具現行文件頁已無此路徑", report_cross)

        # 情境 B：同工具僅剩 changelog，但另一工具現行文件頁仍有 → 不得被他工具遮蔽，仍印同工具 changelog 警告
        baseline_mixed = self._baseline_with(
            [".claude/settings.json", ".agents/skills/"],
            {
                self.changelog_same_tool: [".agents/skills/"],
                self.other_diff_tool: [".agents/skills/"],
            },
        )
        report_mixed, _, _ = self._run(
            baseline=baseline_mixed,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={
                self.changelog_same_tool: ".agents/skills/",
                self.other_diff_tool: ".agents/skills/",
            },
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_mixed)
        self.assertIn("**消失**：`.agents/skills/`", report_mixed)
        self.assertIn("本輪成功檢查的同工具現行文件頁已無此路徑，僅同工具 changelog 仍有紀錄", report_mixed)
        self.assertIn("`claude-code/changelog`", report_mixed)
        self.assertNotIn("`codex/skills`", report_mixed)
        self.assertNotIn("它離開的是本頁，不是官方文件整體", report_mixed)

        # 情境 C：同工具 opt-in 路徑從一頁消失，但另一個同工具現行文件頁仍有（高訊號告警＋現行文件文案）
        baseline_optin = self._baseline_with(
            [".claude/settings.json", ".claude/launch.json"],
            {"claude-code/desktop": [".claude/launch.json"]},
        )
        report_optin, _, _ = self._run(
            baseline=baseline_optin,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={"claude-code/desktop": ".claude/launch.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_optin)
        self.assertIn("**消失**：`.claude/launch.json`", report_optin)
        self.assertIn("它離開的是本頁，不是官方文件整體", report_optin)
        self.assertIn("`claude-code/desktop`", report_optin)
        self.assertNotIn("同工具現行文件頁已無此路徑", report_optin)

    def test_c76_directory_removal_flags_claim_in_report(self):
        # `.github/hooks/` 目錄消失時（即使頁面沒有任何範例 `.json` 檔），報告必須標出 C-76。
        baseline = self._baseline_with(
            [".claude/settings.json"],
            {"copilot/hooks": [".github/hooks/"]},
        )
        report, _, _ = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={"copilot/hooks": ".claude/settings.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("- ❌ **消失**：`.github/hooks/` → `C-76`", report)
        self.assertIn("## 📒 受影響的帳本主張", report)
        self.assertIn("- **C-76**", report)

    def test_addition_to_doc_when_previously_only_in_changelog_is_high_signal_with_factual_note(self):
        # 過去只在 changelog 提過、現在正式進官方文件頁 → 維持高訊號，並附純事實 C-101 註記
        baseline = self._baseline_with(
            [".claude/settings.json"],
            {self.changelog_same_tool: [".claude/new-feature.json"]},
        )
        report, before, after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .claude/new-feature.json",
            extra_sources={self.changelog_same_tool: ".claude/new-feature.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertIn("**新增**：`.claude/new-feature.json`", report)
        self.assertIn("此路徑在本次之前已存在於", report)
        self.assertIn("並非首次出現於受監控來源", report)
        self.assertNotIn("較可能", report)

    def test_changelog_addition_already_in_current_doc_is_low_signal_while_brand_new_alerts(self):
        # changelog 提到現行文件已有的路徑 → 低訊號；changelog 出現全新路徑 → 仍為高訊號
        baseline = self._baseline_with(
            [".claude/settings.json"],
            {self.changelog_same_tool: [".claude/hooks/"]},
        )
        report, _, _ = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={self.changelog_same_tool: ".claude/hooks/ .claude/settings.json"},
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertIn("同工具跨頁搬移", report)

        brand_new_report, _, _ = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={self.changelog_same_tool: ".claude/hooks/ .claude/brand-new-v3.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", brand_new_report)
        self.assertIn("**新增**：`.claude/brand-new-v3.json`", brand_new_report)

    def test_cross_tool_addition_alerts_without_other_tool_c101_note(self):
        # 不同工具之間出現同一路徑仍是高訊號，且不以其他工具來源印出 C-101 提示
        baseline = self._baseline_with(
            [".claude/settings.json"],
            {self.other_diff_tool: [".agents/skills/"]},
        )
        report, before, after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .agents/skills/",
            extra_sources={self.other_diff_tool: ".agents/skills/"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertIn("**新增**：`.agents/skills/`", report)
        self.assertNotIn("此路徑在本次之前已存在於", report)
        self.assertNotIn("`codex/skills`", report)

        # 同工具 opt-in 路徑（基準線已在同工具他頁）新增時仍告警，並附同工具 C-101 註記
        baseline_optin = self._baseline_with(
            [".claude/settings.json"],
            {"claude-code/desktop": [".claude/launch.json"]},
        )
        report_optin, _, _ = self._run(
            baseline=baseline_optin,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .claude/launch.json",
            extra_sources={"claude-code/desktop": ".claude/launch.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_optin)
        self.assertIn("**新增**：`.claude/launch.json`", report_optin)
        self.assertIn("此路徑在本次之前已存在於", report_optin)
        self.assertIn("`claude-code/desktop`", report_optin)

    def test_load_opt_in_paths_reads_exact_core_opt_ins_from_real_template(self):
        self.assertEqual(
            frozenset({".agents/agents", ".agents/hooks.json", ".claude/launch.json"}),
            MONITOR.load_opt_in_paths(),
        )

    def test_opt_in_paths_bypass_same_tool_cross_page_dedup(self):
        # C-44 (.agents/hooks.json)、C-54 (.agents/agents/)、C-83 (.claude/launch.json)
        # 在同工具現行文件跨頁新增或消失時仍維持高訊號；已放行的 .agents/agents.json 則正常降噪。
        opt_ins = MONITOR.load_opt_in_paths()
        cases = (
            ("antigravity", "rules", "antigravity/hooks", ".agents/hooks.json"),
            ("antigravity", "rules", "antigravity/subagents", ".agents/agents/"),
            ("antigravity", "rules", "antigravity/subagents", ".agents/agents/reviewer/agent.json"),
            ("claude-code", "settings", "claude-code/desktop", ".claude/launch.json"),
        )
        for tool, source, other, token in cases:
            for kind in ("added", "removed"):
                with self.subTest(token=token, kind=kind):
                    ok, reason = MONITOR.classify_token_change(
                        tool, source, token, kind,
                        baseline_sources={other: {"tokens": [token]}},
                        verified_sources={other: {"tokens": [token]}},
                        opt_in_paths=opt_ins,
                    )
                    self.assertTrue(ok)
                    self.assertIsNone(reason)

        # 已正式放行的 .agents/agents.json（C-121）非 opt-in，仍套用跨頁降噪
        ok, reason = MONITOR.classify_token_change(
            "antigravity", "subagents", ".agents/agents.json", "added",
            baseline_sources={"antigravity/customization-discovery": {"tokens": [".agents/agents.json"]}},
            verified_sources={"antigravity/customization-discovery": {"tokens": [".agents/agents.json"]}},
            opt_in_paths=opt_ins,
        )
        self.assertFalse(ok)
        self.assertIn("同工具跨頁搬移", reason)

    def test_issue_60_replay_pre_c124_template_alerts_and_current_template_deduplicates(self):
        # 重播舊倉庫 Issue #60（2026-12-14，8 項異動）：
        # customization-discovery 在 11/10 已有 .gemini/config.json、.agents/skills.json、.agents/agents.json，
        # 12/14 官方在 skills／subagents／rules 三頁補上這組設定與 ~/.gemini/config/*.json。
        baseline = {
            "schema": MONITOR.SCHEMA_VERSION,
            "versions": {"claude-code": "2.1.232", "antigravity": "2.8.1"},
            "sources": {
                self.source_key: {"tokens": [".claude/settings.json"]},
                "antigravity/customization-discovery": {
                    "tokens": [".gemini/config.json", ".agents/skills.json", ".agents/agents.json"],
                },
                "antigravity/skills": {"tokens": [".agents/skills/"]},
                "antigravity/subagents": {"tokens": [".agents/agents/"]},
                "antigravity/rules": {"tokens": [".agents/rules/"]},
            },
        }
        extras = {
            "antigravity/customization-discovery": ".gemini/config.json .agents/skills.json .agents/agents.json",
            "antigravity/skills": ".agents/skills/ .agents/skills.json .gemini/config.json ~/.gemini/config/skills.json",
            "antigravity/subagents": ".agents/agents/ .agents/agents.json .gemini/config.json ~/.gemini/config/agents.json",
            "antigravity/rules": ".agents/rules/ .gemini/config.json ~/.gemini/config/rules.json",
        }
        # 情境 A：套用 2026-12-14 當時（C-116 註解式 opt-in `# !.gemini/config.json`）範本 → 高訊號告警
        with tempfile.TemporaryDirectory() as tmp:
            pre_c124 = Path(tmp) / "gitignore.template"
            pre_c124.write_text("# !.gemini/config.json\n# !.agents/hooks.json\n", encoding="utf-8")
            report_pre, _, _ = self._run(
                baseline=baseline, extra_sources=extras, template_path=pre_c124,
            )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_pre)
        self.assertEqual(3, report_pre.count("**新增**：`.gemini/config.json`"))
        self.assertNotIn("**新增**：`~/.gemini/config/skills.json`", report_pre)

        # 情境 B：套用現行（C-124 已預設放行 `!.gemini/config.json`）範本 → 全數低訊號（預期）
        report_now, before_now, after_now = self._run(baseline=baseline, extra_sources=extras)
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report_now)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report_now)
        self.assertNotEqual(before_now, after_now)
        self.assertIn("共 8 項", report_now)

    def test_general_home_path_change_is_low_signal_and_syncs_baseline_quietly(self):
        # 一般家目錄快取／內部路徑不影響專案 .gitignore 或安裝器
        baseline = self._baseline_with(["~/.claude/sessions/"], {})
        report, before, after = self._run(
            baseline=baseline,
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text="~/.claude/sessions/ ~/.claude/paste-cache/ ~/.gemini/config/mcp_config.json",
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertIn("低優先度／非告警訊號", report)
        self.assertIn("一般家目錄路徑", report)
        self.assertIn("`~/.claude/paste-cache/`", report)

    def test_installer_home_exact_match_alerts_while_subpaths_stay_low_signal(self):
        # 6 個安裝器目錄本身（含尾斜線與 $HOME/ 寫法）仍為高訊號；其下範例或 .trash/ 子路徑歸低訊號
        for exact in (
            "~/.claude/skills",
            "~/.claude/skills/",
            "$HOME/.agents/skills/",
            "~/.gemini/config/skills/",
            "~/.gemini/antigravity/skills/",
            "~/.codex/skills/",
            "~/.copilot/skills/",
        ):
            with self.subTest(exact=exact):
                self.assertTrue(MONITOR.is_installer_home_token(exact))
        for subpath in (
            "~/.claude/skills/render-chart/",
            "~/.claude/skills/summarize-changes/SKILL.md",
            "~/.claude/skills/.trash/",
            "~/.claude/skills/synced/",
            "~/.agents/skills/demo/",
        ):
            with self.subTest(subpath=subpath):
                self.assertFalse(MONITOR.is_installer_home_token(subpath))

        # 端對端驗證：新增 ~/.gemini/config/skills/ 告警，但 ~/.claude/skills/render-chart/ 歸低訊號
        baseline = self._baseline_with([".claude/settings.json"], {})
        report_hit, _, _ = self._run(
            baseline=baseline,
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text=".claude/settings.json ~/.gemini/config/skills/",
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report_hit)
        self.assertIn("**新增**：`~/.gemini/config/skills/` → `C-110`", report_hit)

        report_sub, _, _ = self._run(
            baseline=baseline,
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text=".claude/settings.json ~/.claude/skills/render-chart/ ~/.claude/skills/.trash/",
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report_sub)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report_sub)
        self.assertIn("`~/.claude/skills/render-chart/`", report_sub)

    def test_low_signal_persisted_prevents_false_removal_when_sibling_fails_next_week(self):
        # III-2 回歸：第 1 週低訊號移除安靜寫回 baseline 後，第 2 週他頁暫時失敗不會誤報「消失」
        baseline_week1 = self._baseline_with(
            [".claude/rules/", ".claude/settings.json"],
            {self.other_same_tool: [".claude/rules/"]},
        )
        report1, _, after1 = self._run(
            baseline=baseline_week1,
            source_text=".claude/settings.json",
            extra_sources={self.other_same_tool: ".claude/rules/"},
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report1)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report1)

        report2, _, _ = self._run(
            baseline=json.loads(after1),
            source_text=".claude/settings.json",
            extra_sources={self.other_same_tool: RuntimeError("transient 503")},
        )
        self.assertIn("[SIGNAL: CHECK_FAILED]", report2)
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report2)
        self.assertNotIn("**消失**：`.claude/rules/`", report2)

    def test_bare_home_token_full_report_stays_low_signal_without_child_claim_fanout(self):
        # C-123 新分級契約下的完整 main() 報告回歸（對應舊倉庫 Issue #51 裸 ~/.gemini 情境）
        baseline = self._baseline_with([".claude/settings.json"], {})
        report_add, _, after_add = self._run(
            baseline=baseline,
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text=".claude/settings.json ~/.gemini",
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report_add)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report_add)
        self.assertIn("低優先度／非告警訊號", report_add)
        self.assertIn("`~/.gemini`", report_add)
        self.assertNotIn("受影響的帳本主張", report_add)
        for child_claim in ("C-24", "C-110", "C-112"):
            self.assertNotIn(child_claim, report_add)

        report_rm, _, _ = self._run(
            baseline=json.loads(after_add),
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
        )
        self.assertNotIn("[SIGNAL: UPDATE_DETECTED]", report_rm)
        self.assertIn("`~/.gemini`", report_rm)
        self.assertNotIn("受影響的帳本主張", report_rm)

    def test_failed_same_tool_other_source_cannot_suppress_removal_alert(self):
        # 同工具另一現行文件來源失敗時，不能被當作「目前仍存在」來壓低移除告警
        token = ".claude/hooks/"
        baseline = self._baseline_with(
            [token, ".claude/settings.json"],
            {self.other_same_tool: [token, ".claude/rules/", ".claude/skills/"]},
        )
        for body, reason in (
            (RuntimeError("fixture outage"), "fixture outage"),
            ('<!doctype html><meta http-equiv="refresh" content="0;url=/new">', "本次保留舊基準"),
        ):
            with self.subTest(reason=reason):
                report, _, after = self._run(
                    baseline=baseline,
                    source_text=".claude/settings.json",
                    extra_sources={self.other_same_tool: body},
                )
                self.assertIn(f"**消失**：`{token}`", report)
                self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
                self.assertIn("[SIGNAL: CHECK_FAILED]", report)
                self.assertIn(reason, report)
                self.assertNotIn("此路徑目前仍出現在", report)
                self.assertEqual(
                    baseline["sources"][self.other_same_tool],
                    json.loads(after)["sources"][self.other_same_tool],
                )

    def test_genuinely_new_project_token_alerts_without_cross_source_note(self):
        baseline = self._baseline_with(
            [".claude/settings.json"],
            {self.other_same_tool: [".claude/settings.json"]},
        )
        report, _, _ = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json .claude/brand-new.json",
            extra_sources={self.other_same_tool: ".claude/settings.json"},
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("**新增**：`.claude/brand-new.json`", report)
        self.assertNotIn("此路徑在本次之前已存在於", report)

    def test_bare_home_token_does_not_count_as_coverage_and_splits_low_signal(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        claims_path = Path(temp_dir.name) / "CLAIMS.md"
        claims_path.write_text(HOME_CLAIMS_FIXTURE, encoding="utf-8", newline="\n")
        baseline_path = Path(temp_dir.name) / "last_checked.json"
        baseline_path.write_text(json.dumps({
            "schema": MONITOR.SCHEMA_VERSION, "versions": {},
            "sources": {self.source_key: {
                "tokens": ["~/.gemini", "~/.claude/sessions/", "~/.gemini/config/skills/"],
            }},
        }), encoding="utf-8", newline="\n")
        output = StringIO()
        with (mock.patch.object(MONITOR, "CLAIMS_PATH", str(claims_path)),
              mock.patch.object(MONITOR, "BASELINE_PATH", str(baseline_path)),
              redirect_stdout(output)):
            MONITOR.report_coverage()
        report = output.getvalue()
        self.assertIn("可觸發告警 1 條／僅低訊號記錄 2 條／盲區 2 條／共 5 條有路徑的主張", report)
        blind_part, rest = report.split("## ℹ️ 僅低訊號記錄", 1)
        low_part, alert_part = rest.split("## ✅ 可觸發告警", 1)
        for claim in ("C-24", "C-112"):
            with self.subTest(bucket="blind", claim=claim):
                self.assertIn(f"**{claim}**", blind_part)
        for claim in ("C-901", "C-90"):
            with self.subTest(bucket="low_signal", claim=claim):
                self.assertIn(f"**{claim}**", low_part)
                self.assertNotIn(f"**{claim}**", alert_part)
        self.assertIn("**C-110**", alert_part)


class CoverageConsistencyTests(unittest.TestCase):
    """C-102：涵蓋率報表與告警歸屬必須走同一套比對規則。"""

    COVERAGE_CLAIMS = """
| ID | 路徑 | 主張 | 依據 | 取證日 | 版本 | 狀態 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| C-41 | `.agents/AGENTS.md` | 實查確認不存在 | 實機 | 2026-08-04 | — | 已驗證 |
| C-13 | `.agents/skills/` | 逐層往上掃 | 官方文件 | 2026-07-29 | — | 已驗證 |
| C-90 | `~/.claude/sessions/` | 家目錄狀態 | 官方文件 | 2026-08-26 | — | 已驗證 |
"""

    def _coverage(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        claims_path = Path(temp_dir.name) / "CLAIMS.md"
        claims_path.write_text(self.COVERAGE_CLAIMS, encoding="utf-8", newline="\n")
        baseline_path = Path(temp_dir.name) / "last_checked.json"
        baseline_path.write_text(
            json.dumps({
                "schema": MONITOR.SCHEMA_VERSION,
                "versions": {},
                "sources": {
                    "antigravity/hooks": {"tokens": [".agents/", ".agents/skills/"]},
                    "claude-code/changelog": {"tokens": ["~/.claude/sessions/"]},
                },
            }, ensure_ascii=False),
            encoding="utf-8",
            newline="\n",
        )
        output = StringIO()
        with (
            mock.patch.object(MONITOR, "CLAIMS_PATH", str(claims_path)),
            mock.patch.object(MONITOR, "BASELINE_PATH", str(baseline_path)),
            redirect_stdout(output),
        ):
            MONITOR.report_coverage()
        return output.getvalue()

    def test_a_bare_directory_token_does_not_count_as_covering_a_file_claim(self):
        report = self._coverage()
        self.assertIn("可觸發告警 1 條／僅低訊號記錄 1 條／盲區 1 條／共 3 條有路徑的主張", report)
        blind = report.split("監控盲區", 1)[1].split("## ", 1)[0]
        self.assertIn("C-41", blind)
        self.assertNotIn("C-13", blind)

    def test_an_exactly_named_path_is_still_covered(self):
        report = self._coverage()
        low_part, alert_part = report.split("## ℹ️ 僅低訊號記錄", 1)[1].split("## ✅ 可觸發告警", 1)
        self.assertIn("**C-90**", low_part)
        self.assertNotIn("**C-90**", alert_part)
        self.assertIn("**C-13**", alert_part)
        self.assertIn("antigravity/hooks", alert_part)

    def test_parent_only_witness_does_not_inflate_alertable_coverage(self):
        # C-82、C-92、C-108 的葉節點路徑在精準安裝器比對下屬低訊號（或未出現在來源中），
        # 即使父目錄（~/.claude/skills、.claude/skills、~/.codex/skills）可告警，
        # --coverage 不應把它們算進「可觸發告警」，而應誠實歸入「僅低訊號記錄」。
        claims_md = """
| ID | 路徑 | 主張 | 依據 | 取證日 | 版本 | 狀態 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| C-06 | `.claude/skills/` | 需逐案確認 | 官方文件 | 2026-07-29 | — | 已驗證 |
| C-76 | `.github/hooks/*.json` | 工作區 hooks | 官方文件 | 2026-08-03 | — | 已驗證 |
| C-82 | `~/.codex/skills/.system/` | Codex 內建系統技能 | 本機實查 | 2026-08-04 | — | 已驗證 |
| C-92 | `~/.claude/skills/synced/`、`.claude/skills/synced/` | 保留名 | 官方文件 | 2026-08-26 | — | 已驗證 |
| C-108 | `~/.claude/skills/.trash/` | 回收目錄 | 官方文件 | 2026-09-21 | — | 已驗證 |
| C-110 | `~/.gemini/config/skills/`、`~/.gemini/antigravity-cli/skills/` | CLI 全域技能 | 官方文件 | 2026-10-01 | — | 已驗證 |
"""
        with tempfile.TemporaryDirectory() as tmp:
            claims_path = Path(tmp) / "CLAIMS.md"
            claims_path.write_text(claims_md, encoding="utf-8", newline="\n")
            baseline_path = Path(tmp) / "last_checked.json"
            baseline_path.write_text(
                json.dumps({
                    "schema": MONITOR.SCHEMA_VERSION,
                    "versions": {},
                    "sources": {
                        "claude-code/skills": {
                            "tokens": [
                                ".claude/skills/",
                                "~/.claude/skills/",
                                "~/.claude/skills/synced/",
                                "~/.claude/skills/.trash/",
                            ],
                        },
                        "codex/changelog": {"tokens": ["~/.codex/skills/"]},
                        "copilot/hooks": {"tokens": [".github/hooks/"]},
                        "antigravity/skills": {"tokens": ["~/.gemini/config/skills/"]},
                    },
                }, ensure_ascii=False),
                encoding="utf-8",
                newline="\n",
            )
            output = StringIO()
            with (
                mock.patch.object(MONITOR, "CLAIMS_PATH", str(claims_path)),
                mock.patch.object(MONITOR, "BASELINE_PATH", str(baseline_path)),
                redirect_stdout(output),
            ):
                MONITOR.report_coverage()

        report = output.getvalue()
        self.assertIn("可觸發告警 3 條／僅低訊號記錄 3 條／盲區 0 條／共 6 條有路徑的主張", report)
        low_part, alert_part = report.split("## ℹ️ 僅低訊號記錄", 1)[1].split("## ✅ 可觸發告警", 1)
        for low_id in ("C-82", "C-92", "C-108"):
            with self.subTest(low_id=low_id):
                self.assertIn(f"**{low_id}**", low_part)
                self.assertNotIn(f"**{low_id}**", alert_part)
        for alert_id in ("C-06", "C-76", "C-110"):
            with self.subTest(alert_id=alert_id):
                self.assertIn(f"**{alert_id}**", alert_part)


class BaselineIntegrityTests(MonitorRunMixin, unittest.TestCase):
    """損壞的基準線必須回報失敗並保留原檔，不可靜默重建（會吞掉當期真正的異動）。"""

    BROKEN = {
        "conflict markers": '<<<<<<< HEAD\n{"schema": 2}\n=======\n{"schema": 2}\n>>>>>>> other\n',
        "truncated": '{"schema": 2, "versions": {}, "sources": {',
        "empty file": "",
        "not an object": "[]",
        "empty object": "{}",
        "future schema": '{"schema": 3, "versions": {}, "sources": {}}',
        "schema 1 without its version field": '{"schema": 1}',
        "current schema with leftover v1 field": '{"schema": 2, "claude_code": "2.1.0"}',
        "missing sources": '{"schema": 2, "versions": {}}',
        "missing versions": '{"schema": 2, "sources": {}}',
        "tokens not a list": '{"schema": 2, "versions": {}, "sources": {"a/b": {"tokens": ".claude/"}}}',
        "token not a string": '{"schema": 2, "versions": {}, "sources": {"a/b": {"tokens": [1]}}}',
        "invalid utf-8": b"\xff\xfe{}",
    }

    def run_with(self, content, *argv):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "last_checked.json"
            if content is not None:
                path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
            output = StringIO()
            with (
                mock.patch.object(MONITOR, "BASELINE_PATH", str(path)),
                mock.patch.object(MONITOR, "SOURCES", [("claude-code", "settings", "https://example.invalid/s")]),
                mock.patch.object(MONITOR, "NPM_PACKAGES", {}),
                mock.patch.object(MONITOR, "fetch", return_value=".claude/settings.json") as fetch,
                mock.patch.object(MONITOR, "fetch_antigravity_version", return_value=None),
                mock.patch.object(sys, "argv", ["check_updates.py", *argv]),
                redirect_stdout(output),
            ):
                MONITOR.main()
            return output.getvalue(), path.read_bytes() if path.exists() else None, fetch.called

    def test_unusable_baseline_fails_loudly_and_is_left_untouched(self):
        for label, content in self.BROKEN.items():
            for argv in ((), ("--dry-run",), ("--coverage",)):
                with self.subTest(baseline=label, argv=argv):
                    report, after, fetched = self.run_with(content, *argv)
                    self.assertIn("[SIGNAL: CHECK_FAILED]", report.splitlines())
                    self.assertIn("基準線檔案無法使用", report)
                    self.assertNoUpdateSignals(report)
                    self.assertEqual(content if isinstance(content, bytes) else content.encode("utf-8"), after)
                    self.assertFalse(fetched)

    def test_missing_or_schema_1_baseline_is_still_rebuilt(self):
        for label, content in (("missing", None), ("v1", '{"claude_code": "2.1.0", "antigravity": "2.0"}'),
                               ("v1 numbered", '{"schema": 1, "claude_code": "2.1.0"}')):
            with self.subTest(baseline=label):
                report, after, _ = self.run_with(content)
                self.assertNotIn("[SIGNAL: CHECK_FAILED]", report)
                self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
                rebuilt = json.loads(after)
                self.assertEqual(MONITOR.SCHEMA_VERSION, rebuilt["schema"])
                self.assertEqual([".claude/settings.json"], rebuilt["sources"]["claude-code/settings"]["tokens"])

    def test_committed_baseline_is_valid(self):
        self.assertEqual(MONITOR.SCHEMA_VERSION, MONITOR.load_baseline()["schema"])


if __name__ == "__main__":
    unittest.main()
