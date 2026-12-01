# Development guide

This page grows with the project. The full guide (setup, make targets, conventions, how to add a
loading rule) is completed with plan step P0.12.

## Git workflow

- One plan step = one branch `feat/<step-id>-<slug>` (or `fix/…`, `docs/…`, `chore/…`) = one pull
  request. Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/) in
  English.
- The repository owner is the only author. Commit hooks and the CI `authorship` job reject any
  other identity, co-author trailers and AI attribution (see `CLAUDE.md`, section 6.0).
- Pull requests are merged with **squash** only; the branch is deleted after the merge.

## Branch protection of `main`

`main` cannot be changed except through a pull request whose checks are green. The rules apply to
administrators too, so nobody can bypass them by accident.

| Rule | Setting |
| --- | --- |
| Pull request required before merging | yes (0 approvals: single-owner project) |
| Required status checks | `python`, `web`, `docker`, `authorship` (jobs of `ci.yml`) |
| Branch must be up to date with `main` before merging | yes |
| Conversations must be resolved | yes |
| Linear history | yes (squash merges only; merge commits and rebase merges disabled) |
| Force pushes | forbidden |
| Deletion of `main` | forbidden |
| Applies to administrators | yes |

A direct `git push origin HEAD:main` is rejected with
`GH006: Protected branch update failed`.

### Inspect or re-apply the rules

```sh
# Show the current protection
gh api repos/danezi/truck-loading-optimizer/branches/main/protection

# Re-apply it (body as in the table above)
gh api -X PUT repos/danezi/truck-loading-optimizer/branches/main/protection --input protection.json
```

`protection.json`:

```json
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["python", "web", "docker", "authorship"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": { "required_approving_review_count": 0 },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
```

Without the GitHub CLI: *Settings → Branches → Add branch protection rule* for `main`, with the
same options. When a CI job is renamed or added, update the required checks in the same pull
request.
