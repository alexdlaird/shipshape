# SPDX-License-Identifier: MIT

import json
import os
import shutil
import tempfile

from tests.testcase import ActionTestCase

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys

state = os.environ["FAKE_STATE"]
args = sys.argv[1:]


def count(name):
    path = os.path.join(state, name)
    total = int(open(path).read()) if os.path.exists(path) else 0
    with open(path, "w") as f:
        f.write(str(total + 1))
    return total


with open(os.path.join(state, "calls"), "a") as f:
    f.write(" ".join(args) + "\\n")
if count("total") in json.loads(os.environ["FAILED_CALLS"]):
    sys.stderr.write("HTTP 502: Bad Gateway\\n")
    sys.exit(1)

with open(os.path.join(state, "github.json")) as f:
    github = json.load(f)
reruns_path = os.path.join(state, "reruns")
reruns = int(open(reruns_path).read()) if os.path.exists(reruns_path) else 0

if args[:2] == ["run", "rerun"]:
    count("reruns")
    sys.exit(0)

path = args[1]
if "/annotations" in path:
    job_id = path.split("/check-runs/")[1].split("/")[0]
    print(json.dumps([{"message": message} for message in github["annotations"].get(job_id, [])]))
elif "/jobs" in path:
    attempt = int(path.split("/attempts/")[1].split("/")[0])
    page = int(path.split("&page=")[1])
    jobs = github["attempts"][attempt - 1]["jobs"]
    print(json.dumps({"total_count": len(jobs), "jobs": jobs[(page - 1) * 100:page * 100]}))
elif "/workflows/" in path:
    print(json.dumps({"workflow_runs": github["runs"]}))
else:
    stale = reruns and count(f"reads-{reruns}") < int(os.environ["STALE_READS"])
    attempt = reruns if stale else reruns + 1
    print(json.dumps({"id": 42, "workflow_id": 7, "head_branch": "feature/a&b", "head_repository": {"id": 1},
                      "status": "completed", "run_attempt": attempt,
                      "conclusion": github["attempts"][attempt - 1]["conclusion"]}))
"""

UNACQUIRED = "The job was not acquired by Runner of type hosted even after multiple attempts"


def job(job_id, conclusion, runner_name=""):
    return {"id": job_id, "name": f"Build {job_id}", "conclusion": conclusion, "runner_name": runner_name}


def attempt(conclusion, *jobs):
    return {"conclusion": conclusion, "jobs": jobs}


SHORT_A_RUNNER = attempt("failure", job(1, "success", "GitHub Actions 1"), job(2, "cancelled"), job(3, "skipped"))
PASSED = attempt("success", job(1, "success", "GitHub Actions 1"), job(2, "success", "GitHub Actions 2"))


class TestRetryUnacquired(ActionTestCase):
    def setUp(self):
        super().setUp()
        self.fake_state = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.fake_state, ignore_errors=True)
        super().tearDown()

    def given_github(self, *attempts, annotations=None, runs=()):
        with open(os.path.join(self.fake_state, "github.json"), "w") as f:
            json.dump({"attempts": attempts, "annotations": annotations or {"2": [UNACQUIRED]}, "runs": runs}, f)
        self.given_fake_command("gh", FAKE_GH)

    def calls(self):
        with open(os.path.join(self.fake_state, "calls")) as f:
            return f.read().splitlines()

    def assert_reruns(self, expected):
        self.assertEqual(["run rerun 42 --failed --repo owner/repo"] * expected,
                         [call for call in self.calls() if call.startswith("run rerun")])

    def retry_unacquired(self, failed_calls=(), stale_reads=0, max_attempts=50, timeout_minutes=1):
        return self.run_action("retry-unacquired", GH_TOKEN="token", RUN_ID="42", REPO_SLUG="owner/repo",
                               UNACQUIRED_MESSAGE="not acquired by Runner", MAX_ATTEMPTS=str(max_attempts),
                               TIMEOUT_MINUTES=str(timeout_minutes), POLL_SECONDS="0", FAKE_STATE=self.fake_state,
                               FAILED_CALLS=json.dumps(list(failed_calls)), STALE_READS=str(stale_reads))

    def test_reruns_until_every_job_gets_a_runner(self):
        # GIVEN
        self.given_github(*[SHORT_A_RUNNER] * 8, PASSED)

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(8)
        self.assertEqual('attempt 9 concluded "success"', self.outputs()["reason"])

    def test_leaves_a_failed_job_alone(self):
        # GIVEN
        self.given_github(attempt("failure", job(2, "cancelled"), job(4, "failure", "GitHub Actions 4")))

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(0)
        self.assertIn('"Build 4" concluded "failure"', self.outputs()["reason"])

    def test_stops_when_a_rerun_job_fails(self):
        # GIVEN
        self.given_github(SHORT_A_RUNNER, attempt("failure", job(2, "failure", "GitHub Actions 2")))

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(1)

    def test_leaves_a_job_cancelled_for_another_reason_alone(self):
        # GIVEN
        self.given_github(SHORT_A_RUNNER, annotations={"2": ["The operation was canceled."]})

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(0)

    def test_leaves_a_cancelled_run_alone(self):
        # GIVEN
        self.given_github(attempt("cancelled", job(2, "cancelled")))

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(0)

    def test_leaves_a_superseded_run_alone(self):
        # GIVEN
        self.given_github(SHORT_A_RUNNER, runs=[{"id": 43, "head_repository": {"id": 1}}])

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(0)
        self.assertIn("run 43 is newer", self.outputs()["reason"])
        self.assertTrue(any("branch=feature%2Fa%26b&" in call for call in self.calls()))

    def test_is_not_superseded_by_a_fork_or_an_older_run(self):
        # GIVEN
        self.given_github(SHORT_A_RUNNER, PASSED, runs=[{"id": 43, "head_repository": {"id": 2}},
                                                        {"id": 44, "head_repository": None},
                                                        {"id": 42, "head_repository": {"id": 1}},
                                                        {"id": 41, "head_repository": {"id": 1}}])

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(1)

    def test_survives_github_errors_on_every_call(self):
        for failed_call in range(6):
            with self.subTest(failed_call=failed_call):
                # GIVEN
                shutil.rmtree(self.fake_state)
                os.mkdir(self.fake_state)
                self.given_github(SHORT_A_RUNNER, PASSED)

                # WHEN
                result = self.retry_unacquired(failed_calls=[failed_call])

                # THEN
                self.assert_succeeds(result)
                self.assertIn("::warning::", result.stdout)
                self.assertIn('concluded "success"', result.stdout)

    def test_waits_for_the_rerun_to_register(self):
        # GIVEN
        self.given_github(SHORT_A_RUNNER, PASSED)

        # WHEN
        result = self.retry_unacquired(stale_reads=3)

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(1)

    def test_reads_every_page_of_jobs(self):
        # GIVEN
        passed = [job(job_id, "success", "GitHub Actions 1") for job_id in range(100, 200)]
        self.given_github(attempt("failure", *passed, job(2, "cancelled"), job(4, "failure", "GitHub Actions 4")))

        # WHEN
        result = self.retry_unacquired()

        # THEN
        self.assert_succeeds(result)
        self.assert_reruns(0)
        self.assertIn('"Build 4"', self.outputs()["reason"])

    def test_gives_up_after_max_attempts(self):
        # GIVEN
        self.given_github(*[SHORT_A_RUNNER] * 5)

        # WHEN
        result = self.retry_unacquired(max_attempts=3)

        # THEN
        self.assert_fails(result)
        self.assert_reruns(2)

    def test_gives_up_after_the_timeout(self):
        # GIVEN
        self.given_github(SHORT_A_RUNNER)

        # WHEN
        result = self.retry_unacquired(timeout_minutes=0)

        # THEN
        self.assert_fails(result)
        self.assertIn("still had no runner", result.stdout)


if __name__ == "__main__":
    import unittest

    unittest.main()
