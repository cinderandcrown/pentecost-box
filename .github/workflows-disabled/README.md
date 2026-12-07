# Disabled workflows

GitHub only runs files in `.github/workflows/`. Files here are drafts and **do not run**.
To enable `release.yml`: a maintainer approves, then `git mv .github/workflows-disabled/release.yml .github/workflows/release.yml`.
Signing secrets are GitHub Actions secrets only (never committed). Nothing is published without his yes.
