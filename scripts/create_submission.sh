#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
uv run python scripts/validate_submission.py
printf '%s\n' 'This assessment is ready for submission.' > SUBMISSION_READY
printf '%s\n' \
  'Created SUBMISSION_READY. Commit and push it with your completed work.' \
  'Your submission is final once an open Submission PR contains this file.'
