# SPDX-License-Identifier: MIT

import json
import os
import time
from typing import Any, Dict, Optional

from shipshape import GitHubUnavailable, fail, gh, parse_inputs, try_gh, try_gh_api, unsuccessful_jobs, write_outputs

# A wait for a re-run to start takes this many settle intervals at most
SETTLE_ATTEMPTS = 12


def gh_api(path: str) -> Dict[str, Any]:
    return json.loads(gh("api", path))


def latest_push_run(repo_slug: str, workflow: str, sha: str, branch: str) -> Optional[Dict[str, Any]]:
    # Only the push run builds the release candidates (a dispatch or PR run for the same SHA may not)
    runs = gh_api(f"repos/{repo_slug}/actions/workflows/{workflow}/runs?head_sha={sha}&event=push&branch={branch}")
    return max(runs["workflow_runs"], key=lambda run: run["id"], default=None)


def dispatch_run(repo_slug: str, workflow: str, sha: str, branch: str, inputs: Dict[str, str]) -> Dict[str, Any]:
    """
    Start a fresh run of ``workflow`` on ``branch`` and return it, failing if it isn't building ``sha``.
    """
    body = {"ref": branch, "inputs": inputs, "return_run_details": True}
    started = json.loads(gh("api", "-X", "POST", f"repos/{repo_slug}/actions/workflows/{workflow}/dispatches",
                            "--input", "-", stdin=json.dumps(body)) or "{}")
    run_id = started.get("workflow_run_id")
    if not run_id:
        fail(f"GitHub started {workflow} but returned no run to follow")

    run = gh_api(f"repos/{repo_slug}/actions/runs/{run_id}")
    if run["head_sha"] != sha:
        fail(f"{branch} HEAD moved during release (was {sha}, run {run_id} built {run['head_sha']}). Re-run.")
    return run


def only_lacked_runners(repo_slug: str, run: Dict[str, Any]) -> bool:
    """
    Whether a completed run failed only because GitHub never gave some of its jobs a runner. It cancels those jobs, but
    concludes the run a failure, where a run someone cancels concludes cancelled.
    """
    if run["conclusion"] != "failure":
        return False
    jobs = unsuccessful_jobs(repo_slug, run)
    return bool(jobs) and all(job["conclusion"] == "cancelled" and not job.get("runner_name") for job in jobs)


def rerun_failed_jobs(repo_slug: str, run: Dict[str, Any], settle_seconds: int) -> None:
    """
    Re-run a completed run's failed jobs, and wait for the new attempt to register. Something else re-running them
    first is as good.
    """
    path = f"repos/{repo_slug}/actions/runs/{run['id']}"
    try:
        try_gh("run", "rerun", str(run["id"]), "--failed", "--repo", repo_slug)
    except GitHubUnavailable:
        if try_gh_api(path)["run_attempt"] == run["run_attempt"]:
            raise
        return
    for _ in range(SETTLE_ATTEMPTS):
        time.sleep(settle_seconds)
        if try_gh_api(path)["run_attempt"] > run["run_attempt"]:
            return


def main() -> None:
    repo_slug = os.environ["REPO_SLUG"]
    workflow = os.environ["WORKFLOW"]
    sha = os.environ["SHA"]
    branch = os.environ.get("BRANCH", "develop")
    timeout_minutes = int(os.environ["TIMEOUT_MINUTES"])
    poll_seconds = int(os.environ.get("POLL_SECONDS", "30"))
    settle_seconds = int(os.environ.get("SETTLE_SECONDS", "5"))
    push_wait_seconds = int(os.environ.get("PUSH_WAIT_SECONDS", "300"))
    retry_wait_seconds = int(os.environ.get("RETRY_WAIT_SECONDS", "300"))
    dispatch_inputs = parse_inputs(os.environ.get("DISPATCH_INPUTS", ""))
    deadline = time.time() + timeout_minutes * 60

    current = gh_api(f"repos/{repo_slug}/git/refs/heads/{branch}")["object"]["sha"]
    if current != sha:
        fail(f"{branch} HEAD moved during release (was {sha}, now {current}). Re-run.")

    latest = latest_push_run(repo_slug, workflow, sha, branch)
    push_deadline = time.time() + push_wait_seconds
    while not latest and time.time() < push_deadline:
        time.sleep(settle_seconds)
        latest = latest_push_run(repo_slug, workflow, sha, branch)

    if not latest:
        latest = dispatch_run(repo_slug, workflow, sha, branch, dispatch_inputs)
        print(f"No {workflow} push run for {sha}; started run {latest['id']} on {branch}")

    run_id = latest["id"]
    write_outputs(run_id=str(run_id))

    if latest["status"] == "completed" and latest.get("conclusion") != "success":
        print(f"{workflow} run {run_id} concluded \"{latest.get('conclusion')}\"; re-running its failed jobs")
        try:
            rerun_failed_jobs(repo_slug, latest, settle_seconds)
        except GitHubUnavailable as error:
            fail(str(error))
    else:
        print(f"Tracking {workflow} run {run_id} (status={latest['status']})")

    unacquired_attempt = 0
    retry_deadline = 0.0
    while time.time() < deadline:
        try:
            run = try_gh_api(f"repos/{repo_slug}/actions/runs/{run_id}")
            status = run["status"]
            if status == "completed":
                if run.get("conclusion") == "success":
                    print(f"{workflow} run {run_id} succeeded on {branch} HEAD")
                    return
                if not only_lacked_runners(repo_slug, run):
                    fail(f"{workflow} run {run_id} concluded \"{run.get('conclusion') or ''}\"")
                status = f"waiting for a retry, since attempt {run['run_attempt']} never got a runner"
                if run["run_attempt"] != unacquired_attempt:
                    unacquired_attempt = run["run_attempt"]
                    retry_deadline = time.time() + retry_wait_seconds
                elif time.time() >= retry_deadline:
                    print(f"Nothing retried {workflow} run {run_id}; re-running its failed jobs")
                    rerun_failed_jobs(repo_slug, run, settle_seconds)
                    continue
            print(f"{workflow} run {run_id} status={status} ({int(deadline - time.time())}s remaining)", flush=True)
        except GitHubUnavailable as error:
            print(f"::warning::{error}; trying again", flush=True)
        time.sleep(poll_seconds)

    fail(f"Timed out waiting for {workflow} run {run_id} after {timeout_minutes} minutes")


if __name__ == "__main__":
    main()
