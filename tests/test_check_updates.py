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
        with (
            mock.patch.object(MONITOR, "BASELINE_PATH", str(baseline_path)),
            mock.patch.object(MONITOR, "CLAIMS_PATH", str(claims_path)),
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

    def test_windows_home_paths_follow_the_same_rule(self):
        (token,) = MONITOR.extract_tokens(r"`%USERPROFILE%\.gemini`")
        self.assertEqual("~/.gemini", token)
        self.assertTrue(MONITOR.is_single_segment(token))
        self.assertEqual(["C-901"], self._ids(token))


class TieredSignalFilteringTests(MonitorRunMixin, unittest.TestCase):
    """分級降噪：壓掉同工具跨頁搬移與一般家目錄雜訊，保留專案層與安裝器關鍵路徑告警。"""

    other_same_tool = "claude-code/changelog"
    other_diff_tool = "codex/skills"

    def _baseline_with(self, primary_tokens, extras):
        baseline = self._baseline()
        baseline["sources"][self.source_key]["tokens"] = primary_tokens
        for k, v in extras.items():
            baseline["sources"][k] = {"tokens": v}
        return baseline

    def test_same_tool_cross_page_addition_is_low_signal_no_issue_or_baseline_write(self):
        # 重現 Issue #65／#66 同型情境：同工具他頁早已有此路徑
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
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)
        self.assertIn("## ✅ 無異動", report)
        self.assertIn("低優先度／非告警訊號", report)
        self.assertIn("同工具跨頁搬移", report)
        self.assertIn("`.claude/commands/frontend/component.md`", report)

    def test_same_tool_cross_page_removal_is_low_signal_when_other_source_verified(self):
        baseline = self._baseline_with(
            [".claude/", ".claude/settings.json"],
            {self.other_same_tool: [".claude/"]},
        )
        report, before, after = self._run(
            baseline=baseline,
            claims_text=CLAIMS_FIXTURE,
            source_text=".claude/settings.json",
            extra_sources={self.other_same_tool: ".claude/"},
        )
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)
        self.assertIn("同工具跨頁搬移", report)

    def test_cross_tool_addition_still_alerts_and_annotates_other_tool(self):
        # 不同工具之間出現同一路徑仍是高訊號，並附 C-101 跨來源註記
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
        self.assertIn("此路徑在本次之前已存在於", report)
        self.assertIn("`codex/skills`", report)

    def test_general_home_path_change_is_low_signal_no_alert(self):
        # 一般家目錄快取／內部路徑不影響專案 .gitignore 或安裝器
        baseline = self._baseline_with(["~/.claude/sessions/"], {})
        report, before, after = self._run(
            baseline=baseline,
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text="~/.claude/sessions/ ~/.claude/paste-cache/ ~/.gemini/config/mcp_config.json",
        )
        self.assertNoUpdateSignals(report)
        self.assertEqual(before, after)
        self.assertIn("低優先度／非告警訊號", report)
        self.assertIn("一般家目錄路徑", report)
        self.assertIn("`~/.claude/paste-cache/`", report)

    def test_installer_home_skill_path_change_still_alerts(self):
        # 安裝器依賴的關鍵家目錄路徑（如 ~/.gemini/config/skills/）異動仍為高訊號
        baseline = self._baseline_with([".claude/settings.json"], {})
        report, before, after = self._run(
            baseline=baseline,
            claims_text=HOME_CLAIMS_FIXTURE,
            source_text=".claude/settings.json ~/.gemini/config/skills/",
        )
        self.assertIn("[SIGNAL: UPDATE_DETECTED]", report)
        self.assertIn("[SIGNAL: BASELINE_CHANGED]", report)
        self.assertNotEqual(before, after)
        self.assertIn("**新增**：`~/.gemini/config/skills/` → `C-110`", report)

    def test_failed_same_tool_other_source_cannot_suppress_removal_alert(self):
        # 同工具另一來源失敗時，不能被當作「目前仍存在」來壓低移除告警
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

    def test_bare_home_token_does_not_count_as_coverage(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        claims_path = Path(temp_dir.name) / "CLAIMS.md"
        claims_path.write_text(HOME_CLAIMS_FIXTURE, encoding="utf-8", newline="\n")
        baseline_path = Path(temp_dir.name) / "last_checked.json"
        baseline_path.write_text(json.dumps({
            "schema": MONITOR.SCHEMA_VERSION, "versions": {},
            "sources": {self.source_key: {"tokens": ["~/.gemini", "~/.claude/sessions/"]}},
        }), encoding="utf-8", newline="\n")
        output = StringIO()
        with (mock.patch.object(MONITOR, "CLAIMS_PATH", str(claims_path)),
              mock.patch.object(MONITOR, "BASELINE_PATH", str(baseline_path)),
              redirect_stdout(output)):
            MONITOR.report_coverage()
        blind, covered = output.getvalue().split("## ✅ 有監控涵蓋", 1)
        for claim in ("C-24", "C-110", "C-112"):
            with self.subTest(claim=claim):
                self.assertIn(f"**{claim}**", blind)
        for claim in ("C-901", "C-90"):
            with self.subTest(claim=claim):
                self.assertIn(f"**{claim}**", covered)


class CoverageConsistencyTests(unittest.TestCase):
    """C-102：涵蓋率報表與告警歸屬必須走同一套比對規則。"""

    COVERAGE_CLAIMS = """
| ID | 路徑 | 主張 | 依據 | 取證日 | 版本 | 狀態 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| C-41 | `.agents/AGENTS.md` | 實查確認不存在 | 實機 | 2026-08-04 | — | 已驗證 |
| C-13 | `.agents/skills/` | 逐層往上掃 | 官方文件 | 2026-07-29 | — | 已驗證 |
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
                "sources": {"antigravity/hooks": {"tokens": [".agents/", ".agents/skills/"]}},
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
        self.assertIn("盲區 1 條", report)
        blind = report.split("監控盲區", 1)[1].split("## ", 1)[0]
        self.assertIn("C-41", blind)
        self.assertNotIn("C-13", blind)

    def test_an_exactly_named_path_is_still_covered(self):
        report = self._coverage()
        covered = report.split("有監控涵蓋", 1)[1]
        self.assertIn("**C-13**", covered)
        self.assertIn("antigravity/hooks", covered)


if __name__ == "__main__":
    unittest.main()
