# SPDX-License-Identifier: MIT
__muppets__ = "no strings attached"

import json
import os
import subprocess
import sys
from typing import Any, Dict, List, NoReturn, Optional


class GitHubUnavailable(Exception):
    """
    A ``gh`` command failed in a way that may pass, so a caller that polls can try again.
    """


def fail(message: str) -> NoReturn:
    """
    Report the given message as a GitHub Actions error, then exit with a failure.

    :param message: The error to report.
    """
    print(f"::error::{message}")
    sys.exit(1)


def write_outputs(**outputs: str) -> None:
    """
    Append the given outputs to ``GITHUB_OUTPUT``, one ``name=value`` per line.

    :param outputs: The outputs to write, by name.
    """
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        for name, value in outputs.items():
            f.write(f"{name}={value}\n")


def gh(*args: str, stdin: str = "") -> str:
    """
    Run a ``gh`` command and return its output, failing with ``gh``'s error if the command fails.

    :param args: The arguments to pass to ``gh``.
    :param stdin: The input to pass to the command.
    :return: The command's output.
    """
    result = subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True)
    if result.returncode != 0:
        fail(f"gh {' '.join(args)} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout


def gh_unless_not_found(*args: str) -> Optional[str]:
    """
    Run a ``gh`` command and return its output, or ``None`` when GitHub answers 404 Not Found; fail on any other error.

    :param args: The arguments to pass to ``gh``.
    :return: The command's output, or ``None`` when GitHub found nothing.
    """
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        error = (result.stderr or result.stdout).strip()
        if "HTTP 404" in error:
            return None
        fail(f"gh {' '.join(args)} failed: {error}")
    return result.stdout


def try_gh(*args: str) -> str:
    """
    Run a ``gh`` command and return its output.

    :param args: The arguments to pass to ``gh``.
    :return: The command's output.
    :raises GitHubUnavailable: When the command fails.
    """
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise GitHubUnavailable(f"gh {' '.join(args)} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout


def try_gh_api(path: str) -> Any:
    """
    Read a GitHub API path.

    :param path: The path to read.
    :return: The parsed response.
    :raises GitHubUnavailable: When the read fails, or its response isn't JSON.
    """
    try:
        return json.loads(try_gh("api", path))
    except ValueError as error:
        raise GitHubUnavailable(f"gh api {path} returned invalid JSON: {error}") from error


def unsuccessful_jobs(repo_slug: str, run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    List the jobs that kept a run's latest attempt from succeeding.

    :param repo_slug: The run's repo, as ``owner/repo``.
    :param run: The run, as the API returns it.
    :return: The jobs, as the API returns them.
    :raises GitHubUnavailable: When the jobs can't be read.
    """
    jobs: List[Dict[str, Any]] = []
    page = 1
    while True:
        response = try_gh_api(f"repos/{repo_slug}/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs"
                              f"?per_page=100&page={page}")
        jobs += response["jobs"]
        if not response["jobs"] or len(jobs) >= response["total_count"]:
            return [job for job in jobs if job["conclusion"] not in ("success", "skipped", "neutral")]
        page += 1


def parse_inputs(text: str) -> Dict[str, str]:
    """
    Parse a workflow's inputs, one ``name=value`` per line.

    :param text: The inputs, one per line.
    :return: The inputs, by name.
    """
    inputs = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        if "=" not in line:
            fail(f"Input \"{line}\" isn't name=value")
        name, value = line.split("=", 1)
        inputs[name.strip()] = value.strip()
    return inputs
