"""Offline checks for the runner admission boundary and cleanup."""
import unittest
from unittest.mock import Mock

from dispatcher import REPO, RUNS, WORKFLOW, poll


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        self.repo = {"full_name": REPO, "private": True}
        self.run = dict(repository=self.repo, head_repository=self.repo, head_branch="feature/x",
                        head_sha="a" * 40, path=WORKFLOW, status="queued", event="pull_request",
                        id=7, run_attempt=2)
        self.pr = {"head": {"repo": self.repo, "sha": "a" * 40}, "base": {"ref": "main"}}
        self.job = {"status": "queued", "labels": ["nhom20-ci-7-2"]}
        self.launch = Mock()
        self.runners = []
        self.content = "Y2k="
        self.requests = []

    def api(self, path, body=None, method=None):
        self.requests.append((path, body, method))
        if path.startswith(RUNS + "?"):
            return {"workflow_runs": [self.run]}
        if path.startswith("pulls?"):
            return [self.pr]
        if path.startswith("contents/"):
            return {"content": self.content}
        if path == "actions/runs/7/attempts/2/jobs":
            return {"jobs": [self.job]}
        if path == "actions/runners":
            return {"runners": self.runners}
        if path == "actions/runners/generate-jitconfig":
            self.assertEqual(body["labels"], ["nhom20-ci-7-2"])
            return {"runner": {"id": 42}, "encoded_jit_config": "single-use"}
        if method == "DELETE" and path == "actions/runners/42":
            return {}
        self.fail(path)

    def test_internal_pr(self):
        self.assertTrue(poll(self.api, b"ci", self.launch))
        self.launch.assert_called_once_with(7, 2, "single-use")

    def test_manual_dispatch(self):
        self.run.update(event="workflow_dispatch", head_branch="main")
        self.assertTrue(poll(self.api, b"ci", self.launch))

    def test_reject_untrusted_runs(self):
        for change in (dict(head_repository=None), dict(head_repository={"full_name": "fork/x"}),
                       dict(event="push"), dict(status="completed"), dict(path="other.yml"),
                       dict(event="workflow_dispatch"), dict(head_sha="b" * 40)):
            with self.subTest(change=change):
                original = self.run
                self.run = {**original, **change}
                self.assertFalse(poll(self.api, b"ci", self.launch))
                self.run = original
        self.assertFalse(poll(self.api, b"changed", self.launch))
        self.assertFalse(any(body for _, body, _ in self.requests))

    def test_stale_job_or_duplicate(self):
        self.job["labels"] = ["nhom20-ci-7-1"]
        self.assertFalse(poll(self.api, b"ci", self.launch))
        self.job["labels"] = ["nhom20-ci-7-2"]
        self.runners.append({"name": "nhom20-ci-7-2"})
        self.assertFalse(poll(self.api, b"ci", self.launch))
        self.launch.assert_not_called()

    def test_cleanup_only_own_registration(self):
        def failure(*args):
            for rid in (41, 42):
                self.runners.append(dict(id=rid, name="nhom20-ci-7-2", busy=False, status="offline"))
            raise OSError("offline")
        self.launch.side_effect = failure
        with self.assertRaises(OSError):
            poll(self.api, b"ci", self.launch)
        self.assertEqual(self.requests[-1], ("actions/runners/42", None, "DELETE"))


if __name__ == "__main__":
    unittest.main()
