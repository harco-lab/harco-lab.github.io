import re
import unittest
from pathlib import Path


class WorkflowGuardrailTest(unittest.TestCase):
    def test_gitlab_sync_requires_explicit_enable_variable(self):
        workflow = Path(".github/workflows/sync_gitlab.yml").read_text(encoding="utf-8")

        self.assertIn("if: ${{ vars.ENABLE_GITLAB_SYNC == 'true' }}", workflow)
        self.assertIn("ENABLE_GITLAB_SYNC", workflow)

    def test_publication_update_runs_weekly_and_opens_a_pull_request(self):
        workflow = Path(".github/workflows/update-publications.yml").read_text(encoding="utf-8")

        self.assertIn("workflow_dispatch:", workflow)
        self.assertRegex(workflow, r'cron: "\d+ \d+ \* \* \d"')
        self.assertNotIn("push:", workflow)
        # Fetched papers can belong to someone else, so they are reviewed in a PR.
        self.assertIn("peter-evans/create-pull-request@", workflow)
        self.assertIn("pull-requests: write", workflow)
        self.assertNotIn("git-auto-commit-action", workflow)

    def test_notion_sync_runs_daily_and_opens_a_pull_request(self):
        workflow = Path(".github/workflows/sync-notion.yml").read_text(encoding="utf-8")

        self.assertIn("workflow_dispatch:", workflow)
        self.assertRegex(workflow, r'cron: "\d+ \d+ \* \* \*"')
        self.assertNotIn("push:", workflow)
        self.assertIn("peter-evans/create-pull-request@", workflow)
        self.assertNotIn("git-auto-commit-action", workflow)
        # The repository is public: only the encrypted mapping may be committed.
        paths = workflow.split("add-paths: |")[1].split("commit-message:")[0].split()
        self.assertIn("scripts/notion_sync/mapping.enc", paths)
        self.assertNotIn("scripts/notion_sync", paths)
        self.assertNotIn("scripts/notion_sync/mapping.json", paths)

    def test_gitlab_sync_does_not_persist_github_credentials(self):
        workflow = Path(".github/workflows/sync_gitlab.yml").read_text(encoding="utf-8")

        self.assertIn("persist-credentials: false", workflow)

    def test_network_workflows_have_job_timeouts(self):
        for path in (
            ".github/workflows/sync_gitlab.yml",
            ".github/workflows/sync-notion.yml",
            ".github/workflows/update-publications.yml",
            ".github/workflows/update-youtube.yml",
        ):
            with self.subTest(path=path):
                workflow = Path(path).read_text(encoding="utf-8")
                self.assertIn("timeout-minutes:", workflow)

    def test_workflows_use_node24_action_versions(self):
        minimum_majors = {
            "actions/checkout": 7,
            "actions/setup-python": 7,
            "stefanzweifel/git-auto-commit-action": 7,
            "peter-evans/create-pull-request": 8,
        }
        for path in sorted(Path(".github/workflows").glob("*.yml")):
            workflow = path.read_text(encoding="utf-8")
            for action, major in re.findall(
                r"uses:\s*([\w.-]+/[\w.-]+)@(?:v|[0-9a-f]{40}\s+#\s*v)(\d+)", workflow
            ):
                with self.subTest(path=path.name, action=action):
                    self.assertIn(action, minimum_majors)
                    self.assertGreaterEqual(int(major), minimum_majors[action])

    def test_third_party_actions_are_pinned_to_a_commit(self):
        # A moved tag must not run new code with this repository's write token.
        for path in sorted(Path(".github/workflows").glob("*.yml")):
            workflow = path.read_text(encoding="utf-8")
            for action, ref in re.findall(r"uses:\s*([\w.-]+/[\w.-]+)@(\S+)", workflow):
                if action.startswith("actions/"):
                    continue
                with self.subTest(path=path.name, action=action):
                    self.assertRegex(ref, r"^[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
