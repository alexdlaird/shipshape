# SPDX-License-Identifier: MIT

import json
import os
import tempfile

from tests.testcase import ActionTestCase

SHA = "abc123"

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys

state = os.environ["FAKE_STATE"]
args = sys.argv[1:]
with open(os.path.join(state, "calls"), "a") as f:
    f.write(" ".join(args) + "\\n")


def load(name):
    with open(os.path.join(state, name)) as f:
        return json.load(f)


if args[:2] == ["run", "rerun"]:
    run = load("run.json")
    run.update(run_attempt=run["run_attempt"] + 1, status="completed", conclusion="success")
    with open(os.path.join(state, "run.json"), "w") as f:
        json.dump(run, f)
    sys.exit(0)

if "-X" in args and "POST" in args:
    with open(os.path.join(state, "dispatch_body.json"), "w") as f:
        f.write(sys.stdin.read())
    with open(os.path.join(state, "run.json"), "w") as f:
        json.dump(load("dispatched.json"), f)
    sys.stdout.write(json.dumps({"workflow_run_id": load("dispatched.json")["id"]}))
    sys.exit(0)

path = args[1]
if "/git/refs/heads/" in path:
    body = load("head.json")
elif "/runs?" in path:
    with open(os.path.join(state, "lookups"), "a") as f:
        f.write(".")
    with open(os.path.join(state, "lookups")) as f:
        lookups = len(f.read())
    late = int(os.environ.get("PUSH_RUN_AFTER_LOOKUPS", "0"))
    body = load("runs.json") if lookups > late else {"workflow_runs": []}
elif "/jobs?" in path:
    jobs = load("jobs.json")
    body = {"total_count": len(jobs), "jobs": jobs}
else:
    reads = load("reads.json")
    if reads:
        with open(os.path.join(state, "run.json"), "w") as f:
            json.dump(reads[0], f)
        with open(os.path.join(state, "reads.json"), "w") as f:
            json.dump(reads[1:], f)
    body = load("run.json")
    if body.get("unavailable"):
        sys.stderr.write("HTTP 502: Bad Gateway\\n")
        sys.exit(1)

sys.stdout.write(json.dumps(body))
"""


UNACQUIRED_JOB = {"id": 2, "name": "Build", "conclusion": "cancelled", "runner_name": ""}
FAILED_JOB = {"id": 3, "name": "Test", "conclusion": "failure", "runner_name": "GitHub Actions 3"}
PASSED_JOB = {"id": 4, "name": "Lint", "conclusion": "success", "runner_name": "GitHub Actions 4"}


def attempt(run_attempt, status="completed", conclusion=None):
    return {"id": 7, "status": status, "conclusion": conclusion, "run_attempt": run_attempt}


class TestWaitForCi(ActionTestCase):
    def given_github(self, branch_head, run, dispatched=None, reads=(), jobs=(FAILED_JOB,)):
        self.fake_state = tempfile.mkdtemp()
        with open(os.path.join(self.fake_state, "reads.json"), "w") as f:
            json.dump(reads, f)
        with open(os.path.join(self.fake_state, "jobs.json"), "w") as f:
            json.dump(jobs, f)
        with open(os.path.join(self.fake_state, "dispatched.json"), "w") as f:
            json.dump(dispatched or {}, f)
        with open(os.path.join(self.fake_state, "head.json"), "w") as f:
            json.dump({"object": {"sha": branch_head}}, f)
        with open(os.path.join(self.fake_state, "runs.json"), "w") as f:
            json.dump({"workflow_runs": [run] if run else []}, f)
        with open(os.path.join(self.fake_state, "run.json"), "w") as f:
            json.dump(run or {}, f)
        self.given_fake_command("gh", FAKE_GH)
        self.given_fake_command("sleep", "#!/usr/bin/env bash\nexit 0\n")

    def dispatch_body(self):
        with open(os.path.join(self.fake_state, "dispatch_body.json")) as f:
            return json.load(f)

    def calls(self):
        with open(os.path.join(self.fake_state, "calls")) as f:
            return f.read()

    def wait_for_ci(self, branch="develop", dispatch_inputs="", push_wait_seconds="0", push_run_after_lookups=0,
                    retry_wait_seconds="60"):
        return self.run_action("wait-for-ci", GH_TOKEN="token", SHA=SHA, BRANCH=branch, REPO_SLUG="owner/repo",
                               WORKFLOW="build.yml", TIMEOUT_MINUTES="1", POLL_SECONDS="0",
                               SETTLE_SECONDS="0", PUSH_WAIT_SECONDS=push_wait_seconds,
                               RETRY_WAIT_SECONDS=retry_wait_seconds,
                               DISPATCH_INPUTS=dispatch_inputs, PUSH_RUN_AFTER_LOOKUPS=str(push_run_after_lookups),
                               FAKE_STATE=self.fake_state)

    def test_returns_the_successful_push_run(self):
        # GIVEN
        self.given_github(SHA, {"id": 7, "status": "completed", "conclusion": "success", "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_succeeds(result)
        self.assertEqual("7", self.outputs()["run_id"])
        self.assertIn("event=push&branch=develop", self.calls(), "only push runs on the branch count")

    def test_waits_on_another_branch(self):
        # GIVEN
        self.given_github(SHA, {"id": 7, "status": "completed", "conclusion": "success", "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci(branch="main")

        # THEN
        self.assert_succeeds(result)
        self.assertIn("refs/heads/main", self.calls())
        self.assertIn("event=push&branch=main", self.calls())

    def test_reruns_failed_jobs_then_waits(self):
        # GIVEN
        self.given_github(SHA, {"id": 7, "status": "completed", "conclusion": "failure", "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_succeeds(result)
        self.assertIn("run rerun 7 --failed --repo owner/repo", self.calls())
        self.assertEqual("7", self.outputs()["run_id"], "same run, next attempt")

    def test_fails_when_the_rerun_fails_again(self):
        # GIVEN
        self.given_github(SHA, {"id": 7, "status": "completed", "conclusion": "failure", "run_attempt": 1})
        self.given_fake_command("gh", FAKE_GH.replace('conclusion="success"', 'conclusion="failure"'))

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)

    def test_waits_through_retries_of_a_job_without_a_runner(self):
        # GIVEN
        self.given_github(SHA, attempt(1, "queued"), jobs=[PASSED_JOB, UNACQUIRED_JOB], reads=[
            attempt(1, "queued"), attempt(1, conclusion="failure"), attempt(1, conclusion="failure"),
            attempt(2, "queued"), attempt(2, conclusion="failure"), attempt(3, "in_progress"),
            attempt(3, conclusion="success")])

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_succeeds(result)
        self.assertNotIn("run rerun", self.calls(), "something else retries it")
        self.assertIn("attempt 2 never got a runner", result.stdout)
        self.assertEqual("7", self.outputs()["run_id"])

    def test_reruns_a_job_without_a_runner_when_nothing_else_does(self):
        # GIVEN
        self.given_github(SHA, attempt(1, "queued"), jobs=[UNACQUIRED_JOB],
                          reads=[attempt(1, conclusion="failure"), attempt(1, conclusion="failure")])

        # WHEN
        result = self.wait_for_ci(retry_wait_seconds="0")

        # THEN
        self.assert_succeeds(result)
        self.assertEqual(1, self.calls().count("run rerun 7 --failed --repo owner/repo"))

    def test_fails_when_a_retried_job_fails(self):
        # GIVEN
        self.given_github(SHA, attempt(1, "queued"), jobs=[UNACQUIRED_JOB, FAILED_JOB],
                          reads=[attempt(2, conclusion="failure")])

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)
        self.assertIn('concluded "failure"', result.stdout)
        self.assertNotIn("run rerun", self.calls())

    def test_fails_when_the_run_is_cancelled(self):
        # GIVEN
        self.given_github(SHA, attempt(1, "queued"), jobs=[UNACQUIRED_JOB],
                          reads=[attempt(1, conclusion="cancelled")])

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)
        self.assertIn('concluded "cancelled"', result.stdout)

    def test_keeps_waiting_when_something_else_reruns_the_failed_run_first(self):
        # GIVEN
        self.given_github(SHA, attempt(1, conclusion="failure"), jobs=[UNACQUIRED_JOB],
                          reads=[attempt(2, "queued"), attempt(2, conclusion="success")])
        accepted_rerun = 'if args[:2] == ["run", "rerun"]:\n'
        self.assertIn(accepted_rerun, FAKE_GH)
        self.given_fake_command("gh", FAKE_GH.replace(accepted_rerun, accepted_rerun + "    sys.exit(1)\n"))

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_succeeds(result)

    def test_fails_when_the_rerun_is_rejected(self):
        # GIVEN
        self.given_github(SHA, attempt(1, conclusion="failure"))
        accepted_rerun = 'if args[:2] == ["run", "rerun"]:\n'
        self.assertIn(accepted_rerun, FAKE_GH)
        self.given_fake_command("gh", FAKE_GH.replace(accepted_rerun, accepted_rerun + "    sys.exit(1)\n"))

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)
        self.assertIn("::error::gh run rerun 7", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_survives_a_github_error_while_waiting(self):
        # GIVEN
        self.given_github(SHA, attempt(1, "queued"),
                          reads=[{"unavailable": True}, attempt(1, conclusion="success")])

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_succeeds(result)
        self.assertIn("::warning::", result.stdout)

    def test_fails_when_the_branch_moved(self):
        # GIVEN
        self.given_github("def456", {"id": 7, "status": "completed", "conclusion": "success", "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)

    def test_reports_github_errors(self):
        # GIVEN
        self.given_github(SHA, {"id": 7, "status": "completed", "conclusion": "success", "run_attempt": 1})
        failing_runs_lookup = ('elif "/runs?" in path:\n'
                               '    sys.stderr.write("HTTP 404: Not Found\\n")\n'
                               '    sys.exit(1)\n')
        self.assertIn('elif "/runs?" in path:\n', FAKE_GH)
        self.given_fake_command("gh", FAKE_GH.replace('elif "/runs?" in path:\n', failing_runs_lookup))

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)
        self.assertIn("::error::gh api repos/owner/repo/actions/workflows/build.yml/runs", result.stdout)
        self.assertIn("HTTP 404: Not Found", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_waits_for_a_late_push_run_instead_of_starting_one(self):
        # GIVEN
        self.given_github(SHA, {"id": 7, "status": "completed", "conclusion": "success", "run_attempt": 1},
                          dispatched={"id": 9, "head_sha": SHA, "status": "completed", "conclusion": "success",
                                      "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci(push_wait_seconds="60", push_run_after_lookups=20)

        # THEN
        self.assert_succeeds(result)
        self.assertEqual("7", self.outputs()["run_id"], "the push run that registered late")
        self.assertNotIn("-X POST", self.calls(), "no fresh run while the push run may still register")

    def test_starts_a_fresh_run_without_a_push_run(self):
        # GIVEN
        self.given_github(SHA, None, dispatched={"id": 9, "head_sha": SHA, "status": "completed",
                                                 "conclusion": "success", "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci(dispatch_inputs="run_integration_tests=true")

        # THEN
        self.assert_succeeds(result)
        self.assertEqual("9", self.outputs()["run_id"])
        self.assertIn("api -X POST repos/owner/repo/actions/workflows/build.yml/dispatches", self.calls())
        self.assertEqual({"ref": "develop", "inputs": {"run_integration_tests": "true"}, "return_run_details": True},
                         self.dispatch_body())

    def test_fails_when_the_fresh_run_fails(self):
        # GIVEN
        self.given_github(SHA, None, dispatched={"id": 9, "head_sha": SHA, "status": "completed",
                                                 "conclusion": "failure", "run_attempt": 1})
        self.given_fake_command("gh", FAKE_GH.replace('conclusion="success"', 'conclusion="failure"'))

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)

    def test_fails_when_the_fresh_run_builds_another_commit(self):
        # GIVEN
        self.given_github(SHA, None, dispatched={"id": 9, "head_sha": "def456", "status": "queued",
                                                 "run_attempt": 1})

        # WHEN
        result = self.wait_for_ci()

        # THEN
        self.assert_fails(result)
        self.assertIn("HEAD moved during release", result.stdout)
