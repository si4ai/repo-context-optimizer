#!/bin/sh
# apply.sh TASK REPO_DIR
# REPO_DIR is a fresh clone of the task's pinned repository, checked out at the pinned sha.
# Creates the task branches from setup/TASK/BRANCH/*.patch with fixed committer data, so the
# branch tips match the shas listed in tasks.md. Leaves HEAD detached at the pinned sha.
set -eu
task=$1; repo=$2
here=$(cd "$(dirname "$0")" && pwd)
export GIT_COMMITTER_NAME=kit GIT_COMMITTER_EMAIL=kit@example.invalid
export GIT_COMMITTER_DATE=2026-12-10T12:00:00Z
pin=$(git -C "$repo" rev-parse HEAD)
for dir in "$here/$task"/*/; do
  branch=$(basename "$dir")
  git -C "$repo" checkout -q -B "$branch" "$pin"
  git -C "$repo" am -q --committer-date-is-author-date "$dir"*.patch
  echo "$task $branch $(git -C "$repo" rev-parse HEAD)"
done
git -C "$repo" checkout -q --detach "$pin"
