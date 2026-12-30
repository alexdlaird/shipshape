# shipshape

[![Version](https://img.shields.io/github/v/release/alexdlaird/shipshape)](https://github.com/alexdlaird/shipshape/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/alexdlaird/shipshape/build.yml)](https://github.com/alexdlaird/shipshape/actions/workflows/build.yml)
[![GitHub License](https://img.shields.io/github/license/alexdlaird/shipshape)](https://github.com/alexdlaird/shipshape/blob/main/LICENSE)

`shipshape` is a library of small, composable GitHub Actions for shipping exactly what you tested. Version lives in
your repo, a release goes out only from the commit CI already built and tested, and release notes come straight from
your changelog, with the same process in every repo you maintain. Use the whole set or just the piece your workflow is
missing.

Alongside them are a few helpers for building iOS apps on self-hosted Macs, where several repos often share one
machine.

## Installation

Reference an action by its folder, pinned to a major version:

```yaml
- uses: alexdlaird/shipshape/read-version@v1
```

`v1` moves to each `1.x.y` release, so fixes arrive without changing callers. Pin a full version, like `@1.0.0`, to
opt out.

## Basic Usage

### Read and Bump a Version

[`read-version`](https://github.com/alexdlaird/shipshape/blob/main/read-version/action.yml) reads the version with the
same `sed` expression that writes it, so one setting describes a repo's version file however it's formatted.
[`next-version`](https://github.com/alexdlaird/shipshape/blob/main/next-version/action.yml) then works out the next one
from the last release tag.

```yaml
- name: Read current version
  id: current
  uses: alexdlaird/shipshape/read-version@v1
  with:
    version-file: pubspec.yaml
    version-pattern: 's/^version: .*/version: ${VERSION}/'

- name: Compute next version
  id: next
  uses: alexdlaird/shipshape/next-version@v1
  with:
    bump-type: next
    current: ${{ steps.current.outputs.version }}
    current-file-version: ${{ steps.current.outputs.file-version }}
```

`next` is a patch, or a minor for two-part `X.Y` versions (set `version-parts: 2`). A version already set higher, like
a minor chosen ahead of a release, is never lowered.

### Gate a Release on Its Tested Commit

```yaml
- name: Pre-validate version is unreleased
  uses: alexdlaird/shipshape/check-unreleased@v1
  with:
    version: ${{ steps.current.outputs.version }}

- name: Verify the code about to ship is the tested commit's
  uses: alexdlaird/shipshape/verify-tree@v1
  with:
    tested-sha: ${{ github.sha }}

- name: Wait for the push run to succeed
  id: ci
  uses: alexdlaird/shipshape/wait-for-ci@v1
  with:
    token: ${{ steps.app-token.outputs.token }}
    sha: ${{ github.sha }}
    branch: develop
    repo-slug: ${{ github.repository }}
```

[`wait-for-ci`](https://github.com/alexdlaird/shipshape/blob/main/wait-for-ci/action.yml) outputs the `run-id` that
tested the commit, whose artifacts are what the release ships. If no push run registers within `push-wait-seconds`
(5 minutes), it starts a fresh one on the branch (with `dispatch-inputs`, one `name=value` per line) and waits on
that instead.

A job GitHub never gave a runner doesn't fail the wait, which goes on through each retry, until `timeout-minutes`
(2 hours). If nothing, like [`retry-unacquired`](#retry-jobs-that-never-got-a-runner), retries the job within
`retry-wait-seconds` (5 minutes), `wait-for-ci` does.

### Deploy as Its Own Run

[`run-workflow`](https://github.com/alexdlaird/shipshape/blob/main/run-workflow/action.yml) starts a workflow and waits
for that exact run, so a release can hand off to a `deploy.yml` that keeps its own history, and still fail if the
deploy does.

```yaml
- name: Deploy
  uses: alexdlaird/shipshape/run-workflow@v1
  with:
    workflow: deploy.yml
    ref: develop
    token: ${{ github.token }}
    inputs: |
      version=${{ needs.prereq.outputs.version }}
```

The deploy then finds what to ship with
[`resolve-release`](https://github.com/alexdlaird/shipshape/blob/main/resolve-release/action.yml): the version (the
newest tag, when none is given) and, from the version's tag, the commit and the `Build-Run` the release recorded. A
release passes the commit and run in directly instead, since it tags only after deploying.

```yaml
- name: Find the release
  id: release
  uses: alexdlaird/shipshape/resolve-release@v1
  with:
    token: ${{ github.token }}
    version: ${{ inputs.version }}
    ref: ${{ inputs.ref }}
    build-run-id: ${{ inputs.build_run_id }}
    require-build-run: true
```

### Sentry Releases

[`sentry-release`](https://github.com/alexdlaird/shipshape/blob/main/sentry-release/action.yml) creates the Sentry
release for a version, associates its commits, and finalizes it. Run it from a full-history checkout of the released
commit, before a deploy reports itself to Sentry, which needs the release to exist.

```yaml
- uses: actions/checkout@v6
  with:
    ref: ${{ needs.prereq.outputs.squash_commit_sha }}
    fetch-depth: 0

- name: Create the Sentry release
  uses: alexdlaird/shipshape/sentry-release@v1
  with:
    version: ${{ needs.prereq.outputs.version }}
    sentry-properties: sentry.properties
    sentry-auth-token: ${{ secrets.SENTRY_AUTH_TOKEN }}
```

### Release Notes and the Changelog

[`prepare-release`](https://github.com/alexdlaird/shipshape/blob/main/prepare-release/action.yml) moves a
`CHANGELOG.md`'s `[Unreleased]` entries under the dated version and returns them as release notes, checking along the
way that a minor or major has entries and that breaking changes ship in a major. Without a changelog
(`changelog: false`), the notes are the released commits' subjects. Given the `tested-sha`, its `co-authors` output
holds a `Co-authored-by` trailer for each person who authored or co-authored the released commits.

```yaml
- name: Prepare release notes
  id: notes
  uses: alexdlaird/shipshape/prepare-release@v1
  with:
    version: ${{ steps.current.outputs.version }}
    repo-slug: ${{ github.repository }}
```

[`security-versions`](https://github.com/alexdlaird/shipshape/blob/main/security-versions/action.yml) points a
`SECURITY.md`'s supported-versions table at a new minor.

### iOS on a Self-Hosted Mac

```yaml
- name: Wait for the Mac's iOS deploy lock
  uses: alexdlaird/shipshape/ios-deploy-lock@v1
  with:
    mode: acquire

- name: Select latest stable Xcode
  uses: alexdlaird/shipshape/select-xcode@v1

- name: Install pods
  uses: alexdlaird/shipshape/pod-install@v1

# ... build and upload ...

- name: Release the Mac's iOS deploy lock
  if: always()
  uses: alexdlaird/shipshape/ios-deploy-lock@v1
  with:
    mode: release
```

The lock lets deploys from many repos take turns on one Mac, since they share its keychain and provisioning profiles.
[`pod-install`](https://github.com/alexdlaird/shipshape/blob/main/pod-install/action.yml) forces CocoaPods' CDN client
onto HTTP/1.1 and retries transient CDN errors. It caches CocoaPods' download cache, keyed on `Podfile.lock`;
`pod install` still runs in full, so the cache only saves re-downloading the pinned, checksummed pods.

### Pick a Runner When Minutes Run Out

```yaml
jobs:
  runner:
    runs-on: [self-hosted]
    permissions:
      actions: read
      checks: read
    outputs:
      runs-on: ${{ steps.pick.outputs.runs-on }}
      self-hosted: ${{ steps.pick.outputs.self-hosted }}
    steps:
      - name: Pick the runner
        id: pick
        uses: alexdlaird/shipshape/pick-runner@v1
        with:
          token: ${{ github.token }}
          self-hosted-runs-on: '["self-hosted", "macos"]'

  test:
    needs: [runner]
    runs-on: ${{ fromJSON(needs.runner.outputs.runs-on) }}

  probe:
    needs: [runner]
    if: needs.runner.outputs.self-hosted == 'true'
    runs-on: ubuntu-latest
    timeout-minutes: 1
    continue-on-error: true
    steps:
      - run: echo "GitHub-hosted runners are available"
```

GitHub refuses to start a private repo's GitHub-hosted jobs once the account's included minutes run out (or a payment
fails), and a refused job can't react.
[`pick-runner`](https://github.com/alexdlaird/shipshape/blob/main/pick-runner/action.yml) reads the history instead:
if the latest GitHub-hosted job this billing cycle was refused, the run's jobs go to self-hosted runners; if it ran, or
there was none, to GitHub-hosted ones. Minutes are per account, so `repo-slugs` can read other repos' history too, with
a `token` that can read them (the run's own token reads only its repo).

The picker's own job must run on a self-hosted runner, since a GitHub-hosted one is refused too. The first run after
minutes run out is refused before the picker can know; re-run all its jobs (not only the failed ones) so it picks again.

While the jobs go to self-hosted runners, nothing tries a GitHub-hosted one, so the `probe` job above does: refused, it
keeps the evidence current; started, the next run goes back to GitHub-hosted runners, whenever minutes return.

### Retry Jobs That Never Got a Runner

```yaml
on:
  workflow_run:
    workflows: [ Build ]
    types: [ completed ]

concurrency:
  group: retry-unacquired-${{ github.event.workflow_run.id }}

jobs:
  retry:
    if: github.event.workflow_run.conclusion == 'failure'
    runs-on: ubuntu-latest
    permissions:
      actions: write
      checks: read
    steps:
      - uses: alexdlaird/shipshape/retry-unacquired@v1
        with:
          run-id: ${{ github.event.workflow_run.id }}
          token: ${{ github.token }}
```

When GitHub is short on runners, it cancels a job that waited too long for one, and the run (and its badge) fails.
[`retry-unacquired`](https://github.com/alexdlaird/shipshape/blob/main/retry-unacquired/action.yml) re-runs those jobs
until each gets a runner. It leaves a run alone if any job failed for another reason, or once a newer run of the
workflow starts on the branch.

Leave out workflows that release or deploy: a re-run repeats the jobs that depend on the retried one, too.

## Documentation

Each action's inputs and outputs are documented in its `action.yml`. For complete workflows built from them, see
the reusable release workflows in
[`alexdlaird/.github`](https://github.com/alexdlaird/.github/tree/main/.github/workflows), and the projects that
release with them, like [`pyngrok`](https://github.com/alexdlaird/pyngrok/blob/main/.github/workflows/release.yml)
and [Helium](https://github.com/inertlabs/frontend/blob/main/.github/workflows/release.yml).

| Action | Does |
|---|---|
| [`read-version`](https://github.com/alexdlaird/shipshape/blob/main/read-version/action.yml) | Read a version (`X.Y.Z`, or `X.Y` written as `X.Y.0`) from its file |
| [`next-version`](https://github.com/alexdlaird/shipshape/blob/main/next-version/action.yml) | Compute the next version from the last release tag |
| [`check-unreleased`](https://github.com/alexdlaird/shipshape/blob/main/check-unreleased/action.yml) | Fail if a version is already tagged |
| [`verify-tree`](https://github.com/alexdlaird/shipshape/blob/main/verify-tree/action.yml) | Fail unless the code about to ship is the tested commit's |
| [`check-stranded`](https://github.com/alexdlaird/shipshape/blob/main/check-stranded/action.yml) | Fail if the base has commits the tested commit lacks, unless each is an untagged release it supersedes |
| [`run-workflow`](https://github.com/alexdlaird/shipshape/blob/main/run-workflow/action.yml) | Run a workflow and wait for that run, failing if it fails |
| [`resolve-release`](https://github.com/alexdlaird/shipshape/blob/main/resolve-release/action.yml) | Resolve a released version, and its commit and `Build-Run` from its tag |
| [`wait-for-ci`](https://github.com/alexdlaird/shipshape/blob/main/wait-for-ci/action.yml) | Wait for a commit's CI push run, re-running failed jobs once or starting one if missing |
| [`prepare-release`](https://github.com/alexdlaird/shipshape/blob/main/prepare-release/action.yml) | Prepare release notes, from `CHANGELOG.md` or commit subjects |
| [`security-versions`](https://github.com/alexdlaird/shipshape/blob/main/security-versions/action.yml) | Point `SECURITY.md` at a new minor |
| [`sentry-release`](https://github.com/alexdlaird/shipshape/blob/main/sentry-release/action.yml) | Create, associate commits with, and finalize a Sentry release |
| [`ios-deploy-lock`](https://github.com/alexdlaird/shipshape/blob/main/ios-deploy-lock/action.yml) | Take turns deploying iOS apps on a shared Mac |
| [`pod-install`](https://github.com/alexdlaird/shipshape/blob/main/pod-install/action.yml) | Run `pod install`, surviving CocoaPods' CDN |
| [`select-xcode`](https://github.com/alexdlaird/shipshape/blob/main/select-xcode/action.yml) | Select the newest stable Xcode |
| [`pick-runner`](https://github.com/alexdlaird/shipshape/blob/main/pick-runner/action.yml) | Pick GitHub-hosted or self-hosted runners by whether minutes ran out |
| [`retry-unacquired`](https://github.com/alexdlaird/shipshape/blob/main/retry-unacquired/action.yml) | Re-run a run's jobs that never got a runner until they do |

## Contributing

If you would like to get involved, be sure to review
the [Contribution Guide](https://github.com/alexdlaird/shipshape/blob/main/CONTRIBUTING.md).

Want to contribute financially? If you've found `shipshape`
useful, [sponsorship](https://github.com/sponsors/alexdlaird)
would also be greatly appreciated!
