# Changelog

All notable changes to this project will be documented in this file.

This project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased](https://github.com/alexdlaird/shipshape/compare/1.5.0...HEAD)

## [1.5.0](https://github.com/alexdlaird/shipshape/compare/1.4.9...1.5.0) - 2026-12-30

### Added

- `retry-unacquired`, to re-run a run that failed only because GitHub never gave one of its jobs a runner, until every
  job gets one.

### Changed

- `wait-for-ci` waits up to 2 hours by default, and waits through the retries of a job GitHub never gave a runner,
  re-running it if nothing else does within `retry-wait-seconds`.
- `wait-for-ci` keeps waiting when GitHub fails to answer a check on the run.

## [1.4.9](https://github.com/alexdlaird/shipshape/compare/1.4.8...1.4.9) - 2026-12-17

### Added

- `check-stranded`, to fail a release over commits on the base the tested commit lacks, unless each is an untagged
  release of its version and code, which it supersedes.

## [1.4.8](https://github.com/alexdlaird/shipshape/compare/1.4.7...1.4.8) - 2026-12-12

### Added

- `pod-install` caches CocoaPods' download cache, keyed on `Podfile.lock`.

## [1.4.7](https://github.com/alexdlaird/shipshape/compare/1.4.6...1.4.7) - 2026-12-07

### Fixed

- Stability and bug fixes.

## [1.4.6](https://github.com/alexdlaird/shipshape/compare/1.4.5...1.4.6) - 2026-12-04

### Added

- `prepare-release`'s `co-authors` output, a `Co-authored-by` trailer for each person who authored or co-authored the
  released commits, so a squash release credits them.

### Fixed

- `prepare-release`'s commit-subject notes leave out merge commits.

## [1.4.5](https://github.com/alexdlaird/shipshape/compare/1.4.4...1.4.5) - 2026-11-19

### Added

- `pick-runner`, to pick GitHub-hosted or self-hosted runners by whether the account's minutes ran out.

## [1.4.4](https://github.com/alexdlaird/shipshape/compare/1.4.3...1.4.4) - 2026-11-07

### Changed

- `select-xcode` selects Xcode for the current job only, and no longer needs `sudo`.

## [1.4.3](https://github.com/alexdlaird/shipshape/compare/1.4.2...1.4.3) - 2026-11-07

### Fixed

- Stability and bug fixes.

## [1.4.2](https://github.com/alexdlaird/shipshape/compare/1.4.1...1.4.2) - 2026-11-07

### Fixed

- Stability and bug fixes.

## [1.4.1](https://github.com/alexdlaird/shipshape/compare/1.4.0...1.4.1) - 2026-11-06

### Fixed

- Stability and bug fixes.

## [1.4.0](https://github.com/alexdlaird/shipshape/compare/1.3.0...1.4.0) - 2026-11-05

### Added

- `resolve-release`, to find a released version's commit and `Build-Run`.

## [1.3.0](https://github.com/alexdlaird/shipshape/compare/1.2.1...1.3.0) - 2026-11-05

### Added

- `sentry-release`, to create and finalize a version's Sentry release.

## [1.2.1](https://github.com/alexdlaird/shipshape/compare/1.2.0...1.2.1) - 2026-11-04

### Added

- `push-wait-seconds` on `wait-for-ci`, how long to wait for a push run before starting one.

## [1.2.0](https://github.com/alexdlaird/shipshape/compare/1.1.1...1.2.0) - 2026-11-04

### Added

- `dispatch-inputs` on `wait-for-ci`, to start a run when the commit has none.

## [1.1.1](https://github.com/alexdlaird/shipshape/compare/1.1.0...1.1.1) - 2026-11-03

### Fixed

- Stability and bug fixes.

## [1.1.0](https://github.com/alexdlaird/shipshape/compare/1.0.1...1.1.0) - 2026-10-31

### Added

- `run-workflow`, to run a workflow and wait for it.

## [1.0.1](https://github.com/alexdlaird/shipshape/compare/1.0.0...1.0.1) - 2026-10-31

### Fixed

- Stability and bug fixes.

## [1.0.0](https://github.com/alexdlaird/shipshape/releases/tag/1.0.0) - 2026-10-31

- First release of `shipshape`.
