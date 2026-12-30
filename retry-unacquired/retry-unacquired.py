# SPDX-License-Identifier: MIT

import os
import time
from typing import Any, Dict, Optional
from urllib.parse import quote

from shipshape import GitHubUnavailable, fail, try_gh, try_gh_api, unsuccessful_jobs, write_outputs


def newer_run(repo_slug: str, run: Dict[str, Any]) -> Optional[int]:
    """
    The newest run of the same workflow and branch, if it started after ``run``. A fork's branch can share the name, so
    the runs must also come from the same repo.
    """
    path = f"repos/{repo_slug}/actions/workflows/{run['workflow_id']}/runs"
    runs = try_gh_api(f"{path}?branch={quote(run['head_branch'] or '', safe='')}&per_page=50")["workflow_runs"]
    head_repo = (run.get("head_repository") or {}).get("id")
    newest = max((other["id"] for other in runs if (other.get("head_repository") or {}).get("id") == head_repo),
                 default=run["id"])
    return newest if newest > run["id"] else None


def was_unacquired(repo_slug: str, job: Dict[str, Any], unacquired_message: str) -> bool:
    if job["conclusion"] not in ("cancelled", "failure") or job.get("runner_name"):
        return False
    annotations = try_gh_api(f"repos/{repo_slug}/check-runs/{job['id']}/annotations")
    return any(unacquired_message in annotation["message"] for annotation in annotations)


def reason_to_stop(repo_slug: str, run: Dict[str, Any], unacquired_message: str) -> Optional[str]:
    """
    Why a completed run shouldn't be re-run, or ``None`` when a missing runner is all that failed it.
    """
    if run["conclusion"] != "failure":
        return f"attempt {run['run_attempt']} concluded \"{run['conclusion']}\""

    newer = newer_run(repo_slug, run)
    if newer:
        return f"run {newer} is newer"

    jobs = unsuccessful_jobs(repo_slug, run)
    if not jobs:
        return f"attempt {run['run_attempt']} has no unsuccessful jobs"
    for job in jobs:
        if not was_unacquired(repo_slug, job, unacquired_message):
            return f"\"{job['name']}\" concluded \"{job['conclusion']}\", and not for want of a runner"
    return None


def main() -> None:
    repo_slug = os.environ["REPO_SLUG"]
    run_id = os.environ["RUN_ID"]
    unacquired_message = os.environ["UNACQUIRED_MESSAGE"]
    max_attempts = int(os.environ["MAX_ATTEMPTS"])
    poll_seconds = int(os.environ["POLL_SECONDS"])
    timeout_minutes = int(os.environ["TIMEOUT_MINUTES"])
    deadline = time.time() + timeout_minutes * 60
    rerun_attempt = 0

    while time.time() < deadline:
        try:
            run = try_gh_api(f"repos/{repo_slug}/actions/runs/{run_id}")
            # Until the re-run registers, the run still shows the attempt before it
            if run["status"] == "completed" and run["run_attempt"] > rerun_attempt:
                reason = reason_to_stop(repo_slug, run, unacquired_message)
                if reason:
                    print(f"Done with run {run_id}: {reason}")
                    write_outputs(reason=reason)
                    return
                if run["run_attempt"] >= max_attempts:
                    fail(f"Run {run_id} never got a runner in {run['run_attempt']} attempts")
                print(f"Attempt {run['run_attempt']} of run {run_id} never got a runner; re-running", flush=True)
                try_gh("run", "rerun", run_id, "--failed", "--repo", repo_slug)
                rerun_attempt = run["run_attempt"]
        except GitHubUnavailable as error:
            print(f"::warning::{error}; trying again", flush=True)
        time.sleep(poll_seconds)

    fail(f"Run {run_id} still had no runner after {timeout_minutes} minutes")


if __name__ == "__main__":
    main()
