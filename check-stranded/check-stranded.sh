#!/usr/bin/env bash
# A release that stopped after pushing BASE (cancelled, or its cleanup failed) leaves BASE with commits TESTED_SHA's
# history lacks. Each may be superseded only when it is AUTHOR_EMAIL's untagged "Release VERSION" (so its release never
# finished) of code a commit since the last shared release has (CHANGELOG.md aside in changelog mode); anything else
# needs a person.
set -eo pipefail

if git merge-base --is-ancestor "$BASE" "$TESTED_SHA"; then
  echo "superseding=false" >> "$GITHUB_OUTPUT"
  exit 0
fi

EXCLUDE=()
if [ "$CHANGELOG" = "true" ]; then
  EXCLUDE=(':(exclude)CHANGELOG.md')
fi
RELEASED=$(git merge-base "$BASE" "$TESTED_SHA")

in_tested_history() {
  local candidate
  for candidate in $(git rev-list "${RELEASED}..${TESTED_SHA}"); do
    if git diff --quiet "$candidate" "$1" -- . "${EXCLUDE[@]}"; then
      return 0
    fi
  done
  return 1
}

for COMMIT in $(git rev-list "${TESTED_SHA}..${BASE}"); do
  SUMMARY=$(git log -1 --format='%h %s' "$COMMIT")
  ADVICE="Merge ${BASE} into ${BRANCH} first (keep ${BRANCH}'s code and ${BASE}'s changelog), then re-run."
  if [ "$(git log -1 --format=%ae "$COMMIT")" != "$AUTHOR_EMAIL" ] \
      || [ "$(git log -1 --format=%s "$COMMIT")" != "Release ${VERSION}" ]; then
    REASON="it isn't the bot's Release ${VERSION}"
  elif [ -n "$(git tag --points-at "$COMMIT")" ]; then
    REASON="it is tagged, so it shipped"
  elif ! in_tested_history "$COMMIT"; then
    REASON="its code isn't in ${BRANCH}"
    ADVICE="Merge ${BASE} into ${BRANCH} first, keeping ${BRANCH}'s code and CHANGELOG, then re-run."
  else
    echo "Superseding ${SUMMARY}: an untagged release of code ${BRANCH} has"
    continue
  fi
  echo "::error::${BASE} has a commit ${BRANCH} doesn't (${SUMMARY}), and ${REASON}. ${ADVICE}"
  exit 1
done
echo "superseding=true" >> "$GITHUB_OUTPUT"
