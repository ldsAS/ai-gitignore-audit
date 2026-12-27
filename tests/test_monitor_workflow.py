"""Evaluate the real workflow guards offline; never invoke gh, git or the network."""

import ast
import importlib.util
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("policy", ROOT / "scripts/monitor_ci_policy.py")
POLICY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POLICY)
WORKFLOW = yaml.load(
    (ROOT / ".github/workflows/check-updates.yml").read_text(encoding="utf-8"),
    Loader=yaml.BaseLoader,
)
JOBS = WORKFLOW["jobs"]
# 只有準備環境用的步驟會在多個 job 重名；測試不以名稱引用它們。
STEPS = {step["name"]: step for job in JOBS.values() for step in job["steps"]}


def allows(step_name, values):
    return evaluate(STEPS[step_name]["if"], values)


def evaluate(expression, values):
    """Small fail-closed evaluator for the boolean grammar used by these guards."""
    expression = expression.replace("always()", "True")
    expression = re.sub(r"(?:steps|needs)\.[a-z_]+\.(?:outputs\.[a-z_]+|outcome|result)",
                        lambda match: repr(values.get(match[0], "")), expression)
    expression = expression.replace("&&", " and ").replace("||", " or ")
    tree = ast.parse(expression.strip(), mode="eval")
    allowed = (ast.Expression, ast.BoolOp, ast.Compare, ast.Constant,
               ast.And, ast.Or, ast.Eq, ast.NotEq)
    if any(not isinstance(node, allowed) for node in ast.walk(tree)):
        raise AssertionError(f"Unsupported workflow expression: {expression}")
    return eval(compile(tree, "<workflow guard>", "eval"), {"__builtins__": {}})


class MonitorWorkflowTests(unittest.TestCase):
    WRITE_STEPS = ("Notify via GitHub Issues", "Close recovered failure Issues", "Commit baseline update")

    def test_schedule_is_weekly_saturday(self):
        crons = [item["cron"] for item in WORKFLOW["on"]["schedule"]]
        self.assertEqual(["0 5 * * 6"], crons)

    def test_verify_monitor_workflow_watches_template_and_installers(self):
        verify_wf = yaml.load(
            (ROOT / ".github/workflows/verify-monitor.yml").read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        for trigger, path in itertools.product(
            ("push", "pull_request"), ("skills/ai-gitignore-audit/**", "install.sh", "install.ps1")):
            with self.subTest(trigger=trigger, path=path):
                self.assertIn(path, verify_wf["on"][trigger]["paths"])

    def test_dispatch_defaults_to_dry_run(self):
        field = WORKFLOW["on"]["workflow_dispatch"]["inputs"]["dry_run"]
        self.assertEqual("boolean", field["type"])
        self.assertEqual("true", field["default"])
        self.assertEqual("true", field["required"])

    def test_mode_cli_only_explicit_live_or_schedule_can_write(self):
        for event, value in itertools.product(
            ("schedule", "workflow_dispatch", "pull_request", ""),
            ("true", "false", "", "False", "unexpected"),
        ):
            with self.subTest(event=event, value=value), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "outputs"
                with redirect_stdout(StringIO()):
                    POLICY.main(["mode", "--event", event, "--dry-run-input", value,
                                 "--github-output", str(output)])
                expected = "false" if event == "schedule" or (
                    event == "workflow_dispatch" and value == "false") else "true"
                self.assertEqual(f"dry_run={expected}\n", output.read_text(encoding="utf-8"))

    def test_all_three_write_steps_skip_dry_run_and_unknown_mode(self):
        for mode, updates, failure, baseline, outcome in itertools.product(
            ("true", "", "unexpected"), ("true", "false"), ("true", "false"),
            ("true", "false"), ("success", "failure", "skipped"),
        ):
            values = {"needs.check.result": "success",
                      "needs.check.outputs.dry_run": mode, "steps.report.outcome": outcome,
                      "needs.check.outputs.updates": updates, "needs.check.outputs.failure": failure,
                      "needs.check.outputs.baseline": baseline}
            for name in self.WRITE_STEPS:
                with self.subTest(step=name, values=values):
                    self.assertFalse(allows(name, values))
            for job in ("summarize", "deliver"):
                with self.subTest(job=job, values=values):
                    self.assertFalse(evaluate(JOBS[job]["if"], values))

    def test_live_mode_keeps_original_write_decisions(self):
        for updates, failure, baseline, outcome in itertools.product(
            ("true", "false"), ("true", "false"), ("true", "false"),
            ("success", "failure", "skipped"),
        ):
            values = {"needs.check.outputs.dry_run": "false", "steps.report.outcome": outcome,
                      "needs.check.outputs.updates": updates, "needs.check.outputs.failure": failure,
                      "needs.check.outputs.baseline": baseline, "steps.notify.outcome": "success"}
            good = outcome == "success"
            expected = (good and "true" in (updates, failure), good and failure == "false",
                        good and baseline == "true")
            for name, decision in zip(self.WRITE_STEPS, expected):
                with self.subTest(step=name, values=values):
                    self.assertEqual(decision, allows(name, values))

    def test_dry_run_retains_report_and_failure_status(self):
        for failure in (False, True):
            report = POLICY.FAILURE_SIGNAL if failure else "no changes"
            decision = POLICY.analyze_report(report)
            values = {"steps.mode.outputs.dry_run": "true", "steps.check.outcome": "success",
                      "steps.check.outputs.should_fail": str(decision["should_fail"]).lower()}
            self.assertTrue(allows("Save report in job summary", values))
            self.assertEqual(failure, allows("Fail dry run when checks failed", values))

    def test_live_failure_is_reported_once_after_delivery(self):
        # 正式模式若在 check job 就標記失敗，deliver 不會啟動，失敗 Issue 也就開不出來。
        for should_fail in ("true", "false"):
            with self.subTest(should_fail=should_fail):
                self.assertFalse(allows("Fail dry run when checks failed", {
                    "steps.mode.outputs.dry_run": "false", "steps.check.outputs.should_fail": should_fail}))
                self.assertEqual(should_fail == "true", allows(
                    "Fail workflow when checks failed", {"needs.check.outputs.should_fail": should_fail}))
        self.assertEqual("Fail workflow when checks failed", JOBS["deliver"]["steps"][-1]["name"])

    def test_mode_output_is_wired_to_checker(self):
        self.assertEqual("mode", STEPS["Resolve run mode"]["id"])
        self.assertIn("monitor_ci_policy.py mode", STEPS["Resolve run mode"]["run"])
        step = STEPS["Run check script"]
        self.assertEqual("${{ steps.mode.outputs.dry_run }}", step["env"]["DRY_RUN"])
        self.assertIn('if [ "$DRY_RUN" != \'false\' ]; then', step["run"])
        self.assertIn("args+=(--dry-run)", step["run"])
        self.assertIn('check_updates.py "${args[@]}"', step["run"])

    def test_actual_check_shell_preserves_baseline_in_dry_run_and_reports_errors(self):
        bash = shutil.which("bash")
        git_bash = Path("C:/Program Files/Git/bin/bash.exe")
        if os.name == "nt" and git_bash.exists():
            bash = str(git_bash)
        if not bash:
            self.skipTest("Bash required to execute the workflow shell; CI runs on Ubuntu")
        shell = STEPS["Run check script"]["run"].replace(
            "python scripts/", shlex.quote(Path(sys.executable).as_posix()) + " scripts/")
        for mode, failure in itertools.product(("true", "false", "", "unexpected"), (False, True)):
            with self.subTest(mode=mode, failure=failure), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "scripts").mkdir()
                shutil.copyfile(ROOT / "scripts/monitor_ci_policy.py", root / "scripts/monitor_ci_policy.py")
                (root / "scripts/check_updates.py").write_text(
                    'import json, os, sys\nfrom pathlib import Path\n'
                    'Path("args.json").write_text(json.dumps(sys.argv[1:]))\n'
                    'if "--dry-run" not in sys.argv: Path("baseline").write_text("changed")\n'
                    'print("[SIGNAL: UPDATE_DETECTED]\\n[SIGNAL: BASELINE_CHANGED]")\n'
                    'sys.exit(3 if os.environ["FIXTURE_FAILURE"] == "true" else 0)\n',
                    encoding="utf-8", newline="\n")
                (root / "baseline").write_text("original", encoding="utf-8")
                env = dict(os.environ, DRY_RUN=mode, FIXTURE_FAILURE=str(failure).lower(),
                           GITHUB_OUTPUT=(root / "outputs").as_posix())
                result = subprocess.run([bash, "-e", "-o", "pipefail", "-c", shell],
                                        cwd=root, env=env, capture_output=True,
                                        encoding="utf-8", errors="replace")
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual([] if mode == "false" else ["--dry-run"],
                                 json.loads((root / "args.json").read_text(encoding="utf-8")))
                self.assertEqual("changed" if mode == "false" else "original",
                                 (root / "baseline").read_text(encoding="utf-8"))
                outputs = dict(line.split("=", 1) for line in
                               (root / "outputs").read_text(encoding="utf-8").splitlines())
                self.assertEqual(str(failure).lower(), outputs["should_fail"])
                self.assertIn("[SIGNAL: UPDATE_DETECTED]", (root / "report.md").read_text(encoding="utf-8"))

    def test_stderr_cannot_forge_update_or_baseline_through_actual_shell(self):
        bash = str(Path('C:/Program Files/Git/bin/bash.exe')) if os.name == 'nt' else shutil.which('bash')
        if not bash:
            self.skipTest('Bash required')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            shutil.copyfile(ROOT / 'scripts/monitor_ci_policy.py', root / 'scripts/monitor_ci_policy.py')
            (root / 'scripts/check_updates.py').write_text(
                'import sys\nprint("[SIGNAL: UPDATE_DETECTED]\\n[SIGNAL: BASELINE_CHANGED]\\n[SIGNAL: CHECK_FAILED]", file=sys.stderr)\nsys.exit(3)\n',
                encoding='utf-8')
            shell = STEPS['Run check script']['run'].replace('python scripts/', shlex.quote(Path(sys.executable).as_posix()) + ' scripts/')
            result = subprocess.run([bash, '-e', '-o', 'pipefail', '-c', shell], cwd=root,
                env=dict(os.environ, DRY_RUN='true', GITHUB_OUTPUT=(root/'outputs').as_posix()),
                capture_output=True, encoding='utf-8', errors='replace')
            self.assertEqual(0, result.returncode, result.stderr)
            outputs = dict(line.split('=', 1) for line in (root/'outputs').read_text().splitlines())
            self.assertEqual('false', outputs['updates'])
            self.assertEqual('false', outputs['baseline'])
            self.assertEqual('true', outputs['failure'])


class JobBoundaryTests(unittest.TestCase):
    """抓外部網頁、讀外部文字的模型、可寫入 repo 的權杖，三者分屬不同 job。"""

    def test_each_job_gets_only_the_permissions_it_needs(self):
        self.assertEqual({}, WORKFLOW["permissions"])
        self.assertEqual({
            "check": {"contents": "read"},
            "summarize": {"copilot-requests": "write"},
            "deliver": {"contents": "write", "issues": "write"},
        }, {name: job["permissions"] for name, job in JOBS.items()})

    def test_model_job_has_no_checkout_and_write_job_has_no_model_or_monitor(self):
        def text(job):
            return json.dumps(JOBS[job]["steps"], ensure_ascii=False)
        self.assertNotIn("actions/checkout", text("summarize"))
        self.assertNotIn("secrets.", text("summarize"))
        for job in ("check", "deliver"):
            with self.subTest(job=job):
                self.assertNotIn("copilot", text(job).lower())
        self.assertNotIn("check_updates.py", text("deliver"))
        checkout = next(s for s in JOBS["check"]["steps"] if s["name"] == "Checkout repository")
        self.assertEqual("false", checkout["with"]["persist-credentials"])

    def test_summary_job_runs_only_for_live_notifications(self):
        for updates, failure in itertools.product(("true", "false"), repeat=2):
            with self.subTest(updates=updates, failure=failure):
                self.assertEqual("true" in (updates, failure), evaluate(JOBS["summarize"]["if"], {
                    "needs.check.outputs.dry_run": "false",
                    "needs.check.outputs.updates": updates, "needs.check.outputs.failure": failure}))

    def test_summary_problems_never_block_delivery_or_fail_the_run(self):
        self.assertEqual("true", JOBS["summarize"]["continue-on-error"])
        self.assertEqual(["check", "summarize"], JOBS["deliver"]["needs"])
        condition = JOBS["deliver"]["if"]
        self.assertTrue(condition.startswith("always() &&"))
        self.assertNotIn("summarize", condition)
        for name in ("Download AI summary", "Compose notification report"):
            self.assertEqual("true", STEPS[name]["continue-on-error"])
        for result in ("success", "failure", "cancelled", "skipped", ""):
            with self.subTest(check=result):
                self.assertEqual(result == "success", evaluate(condition, {
                    "needs.check.result": result, "needs.check.outputs.dry_run": "false"}))

    def test_artifacts_and_outputs_match_between_jobs(self):
        def named(job, action):
            return {s["with"]["name"]: s["with"]["path"].rstrip("/") for s in JOBS[job]["steps"]
                    if s.get("uses", "").startswith(f"actions/{action}-artifact@")}
        self.assertEqual({"monitor-output": "monitor-output"}, named("check", "upload"))
        self.assertEqual({"monitor-output": "monitor-output"}, named("summarize", "download"))
        self.assertEqual({"ai-summary": "ai-summary.txt"}, named("summarize", "upload"))
        self.assertEqual({"monitor-output": "monitor-output", "ai-summary": "ai-output"},
                         named("deliver", "download"))
        self.assertEqual("report", STEPS["Download report and baseline"]["id"])
        text = json.dumps([JOBS["summarize"], JOBS["deliver"]])
        self.assertEqual(set(re.findall(r"needs\.check\.outputs\.([a-z_]+)", text)),
                         set(JOBS["check"]["outputs"]))

    def test_time_budget_leaves_room_for_both_model_attempts(self):
        shell = STEPS["Summarize report with Copilot"]["run"]
        seconds = int(re.search(r"timeout --kill-after=\d+ (\d+) copilot", shell)[1])
        self.assertTrue(90 <= seconds <= 120)
        self.assertGreater(int(JOBS["summarize"]["timeout-minutes"]) * 60, 2 * seconds + 60)


class SummaryShellTests(unittest.TestCase):
    """Execute the real summary and compose shells with a fake Copilot on PATH."""

    def setUp(self):
        git_bash = Path("C:/Program Files/Git/bin/bash.exe")
        self.bash = str(git_bash) if os.name == "nt" and git_bash.exists() else shutil.which("bash")
        if not self.bash:
            self.skipTest("Bash required")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "monitor-output").mkdir()
        (self.root / "scripts").mkdir()
        shutil.copyfile(ROOT / "scripts/monitor_ci_policy.py", self.root / "scripts/monitor_ci_policy.py")
        self.rules = "規則式報告 @.env ＋ `.claude/new.json`\n[SIGNAL: UPDATE_DETECTED]\n"
        (self.root / "monitor-output/report-rules.md").write_text(self.rules, encoding="utf-8", newline="\n")

    def execute(self, step, prelude=""):
        shell = STEPS[step]["run"].replace(
            "python scripts/", shlex.quote(Path(sys.executable).as_posix()) + " scripts/")
        return subprocess.run([self.bash, "-e", "-o", "pipefail", "-c", prelude + shell], cwd=self.root,
                              capture_output=True, encoding="utf-8", errors="replace")

    def summarize(self, body):
        fake = self.root / "bin/copilot"
        fake.parent.mkdir(exist_ok=True)
        # 每次呼叫把參數逐行寫入一個檔案，方便檢查實際傳給 CLI 的內容。
        fake.write_text('#!/usr/bin/env bash\nn=$(ls call-* 2>/dev/null | wc -l)\n'
                        'printf "%s\\n" "$@" > "call-$((n+1))"\n' + body + "\n",
                        encoding="utf-8", newline="\n")
        fake.chmod(0o755)
        result = self.execute("Summarize report with Copilot", 'export PATH="$PWD/bin:$PATH"\n')
        calls = [path.read_text(encoding="utf-8").splitlines() for path in sorted(self.root.glob("call-*"))]
        return result, calls

    def test_tools_are_disabled_and_output_is_silent_on_every_attempt(self):
        result, calls = self.summarize("exit 1")
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(2, len(calls))
        for args in calls:
            for flag in ("--silent", "--no-ask-user", "--disable-builtin-mcps", "--no-custom-instructions",
                         "--available-tools=list_agents", "--deny-tool=shell, write, read, url, memory"):
                self.assertIn(flag, args)
            self.assertFalse([a for a in args if a.startswith(("--yolo", "--allow"))])
        self.assertEqual("auto", calls[0][calls[0].index("--model") + 1])
        self.assertNotIn("--model", calls[1])
        self.assertFalse((self.root / "ai-summary.txt").exists())

    def test_first_success_stops_and_keeps_statistics_out_of_the_summary(self):
        result, calls = self.summarize('echo "摘要文字"; echo "Total usage est: 1" >&2')
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(1, len(calls))
        self.assertEqual("摘要文字\n", (self.root / "ai-summary.txt").read_text(encoding="utf-8"))
        prompt = "\n".join(calls[0])
        self.assertIn("`.claude/new.json`", prompt)
        self.assertNotIn("@.env", prompt)

    def test_empty_or_failed_first_model_falls_back_to_cli_default(self):
        for first in ("exit 0", "echo partial; exit 1"):
            with self.subTest(first=first):
                for old in self.root.glob("call-*"):
                    old.unlink()
                result, calls = self.summarize(f'if [ "$n" -eq 0 ]; then {first}; fi; echo second')
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(2, len(calls))
                self.assertEqual("second\n", (self.root / "ai-summary.txt").read_text(encoding="utf-8"))

    def test_compose_step_always_leaves_a_deliverable_report(self):
        summary = self.root / "ai-output/ai-summary.txt"
        for state in ("present", "missing", "policy crashes"):
            with self.subTest(state=state):
                if state == "present":
                    summary.parent.mkdir()
                    summary.write_text("AI 摘要", encoding="utf-8")
                elif state == "missing":
                    shutil.rmtree(summary.parent)
                else:
                    (self.root / "scripts/monitor_ci_policy.py").write_text("raise SystemExit(1)", encoding="utf-8")
                result = self.execute("Compose notification report")
                self.assertEqual(state != "policy crashes", result.returncode == 0, result.stderr)
                report = (self.root / "report.md").read_text(encoding="utf-8")
                self.assertTrue(report.endswith(self.rules))
                self.assertEqual(state == "present", "> AI 摘要" in report)
                self.assertEqual(state == "missing", "AI 摘要產生失敗" in report)
                self.assertEqual(self.rules, (self.root / "report-rules.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
