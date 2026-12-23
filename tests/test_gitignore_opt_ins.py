"""Exercise optional allowlists while retaining prompt and private-file boundaries."""
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("template_verifier", ROOT / "scripts/verify_gitignore_template.py")
VERIFIER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFIER)


class OptInBoundaryTests(unittest.TestCase):
    def check_cases(self, template, cases):
        self.assertEqual([], VERIFIER.check_template(template_text=template, cases=cases))

    def test_config_default_allow_keeps_private_content_excluded(self):
        # C-124：.gemini/config.json 預設放行；獨立 Gemini CLI 規則（settings.json）移出預設範本。
        template = VERIFIER.load_template()
        self.assertIsNotNone(template)
        self.assertNotIn("# !.gemini/config.json", template)
        self.check_cases(template, [
            (".gemini/config.json", False),
            (".gemini/settings.json", True),
            (".gemini/tmp/x.json", True),
            (".gemini/cache/a", True),
            (".gemini/config.json.bak", True),
        ])

    def test_enabled_agents_allowlists_keep_prompts_excluded(self):
        template = VERIFIER.load_template()
        self.assertIsNotNone(template)
        template = template.replace("# !.agents/skills/<project-skill>/", "!.agents/skills/foo/")
        template = template.replace("# !.agents/agents/", "!.agents/agents/")
        template = template.replace(".agents/plugins/*\n", ".agents/plugins/*\n!.agents/plugins/**\n")
        cases = [(path, False) for path in (
            ".agents/skills.json", ".agents/rules.json", "apps/web/.agents/skills.json",
            ".agents/agents.json", ".agents/plugins.json",
            ".agents/rules/guide.md", ".agents/skills/foo/SKILL.md",
            ".agents/plugins/guide.md", ".agents/agents/x/agent.json",
        )] + [(path, True) for path in (
            ".agents/skills.json.bak", ".agents/agents.json.bak", ".agents/plugins.json.bak",
            ".agents/rules/ORIGINAL_REQUEST.md", ".agents/skills/foo/ORIGINAL_REQUEST.md",
            ".agents/plugins/ORIGINAL_REQUEST.md", ".agents/agents/x/ORIGINAL_REQUEST.md",
        )]
        self.check_cases(template, cases)

    def test_manual_gemini_cli_settings_allowlist_works_after_config_rule(self):
        # 獨立 Gemini CLI 已改以純文字註解說明（不再留 `# !.gemini/settings.json` opt-in 行）
        template = VERIFIER.load_template()
        self.assertIsNotNone(template)
        self.assertNotIn("# !.gemini/settings.json", template)
        enabled = template.replace(
            "!.gemini/config.json\n",
            "!.gemini/config.json\n!.gemini/settings.json\n",
            1,
        )
        self.assertNotEqual(enabled, template)
        self.check_cases(enabled, [
            (".gemini/settings.json", False),
            (".gemini/config.json", False),
            (".gemini/cache/x", True),
        ])


class RepoGitignoreTests(unittest.TestCase):
    """本 repo 根目錄的 .gitignore 必須套用自己的範本。"""

    REPO = (ROOT / ".gitignore").read_text(encoding="utf-8")

    def problems(self, repo_text):
        return VERIFIER.check_repo_gitignore(repo_text=repo_text)

    def test_repo_gitignore_matches_template(self):
        self.assertEqual([], VERIFIER.check_repo_gitignore())

    def test_reintroducing_a_blanket_claude_rule_is_caught(self):
        text = self.REPO.replace(".claude/*\n", ".claude/\n", 1)
        self.assertNotEqual(text, self.REPO)
        problems = self.problems(text)
        self.assertTrue(any(".claude 規則與 gitignore.template 不同步" in p for p in problems), problems)
        self.assertTrue(any(p.startswith(".claude/settings.json：預期放行") for p in problems), problems)

    def test_dropping_an_allowlist_is_caught(self):
        text = self.REPO.replace("!.codex/config.toml\n", "", 1)
        self.assertNotEqual(text, self.REPO)
        problems = self.problems(text)
        self.assertTrue(any("缺少 ['!.codex/config.toml']" in p for p in problems), problems)

    def test_reordering_within_a_group_is_caught(self):
        text = self.REPO.replace("!.claude/skills/\n.claude/skills/*\n",
                                 ".claude/skills/*\n!.claude/skills/\n", 1)
        self.assertNotEqual(text, self.REPO)
        self.assertTrue(any("順序不同" in p for p in self.problems(text)))

    def test_missing_secret_rules_leave_allowlisted_dirs_unprotected(self):
        text = self.REPO.replace("\n.env\n", "\n", 1)
        self.assertNotEqual(text, self.REPO)
        problems = self.problems(text)
        self.assertTrue(any("缺少範本的機密規則 .env" in p for p in problems), problems)
        self.assertTrue(any(p.startswith(".claude/hooks/.env：預期擋下") for p in problems), problems)

    def test_repo_keeps_its_own_skill_copy_out_of_agents_skills(self):
        self.assertIn((".agents/skills/ai-gitignore-audit/SKILL.md", True), VERIFIER.REPO_CASES)


if __name__ == "__main__":
    unittest.main()
