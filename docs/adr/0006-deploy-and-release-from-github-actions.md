# 0006. Deploy and release from GitHub Actions

Status: accepted (part 6)

## Context

Infrastructure and the CLI image change for different reasons and at different speeds. Infrastructure changes should be reviewed as a plan and applied by CI, not from a laptop. The image should change only when a version is released, so a tag always names one build.

## Decision

- **Terraform** runs in `.github/workflows/terraform.yml` when `infra/` changes. A pull request gets a plan, posted as a comment. A merge to `master` plans again and applies that saved plan after a reviewer approves the `production` environment. No change means no approval request.
- **Releases** run in `.github/workflows/release.yml` when `pyproject.toml` changes on `master`. If `v<version>` is not yet a tag, the workflow runs `make check`, takes the entry for the version from `CHANGELOG.md` (failing if it is empty), pushes the image tagged with the version, and creates the GitHub release. Source changes that leave the version alone publish nothing.
- **The version** lives only in `pyproject.toml`; `civic-data version` reads it from the installed package. A test fails if the version has no changelog entry.
- **Image tags are immutable** in Artifact Registry, and the workflow skips the push when the tag exists, so a rerun after a failed release step is safe.
- **No keys.** Workflows use Workload Identity Federation: the pool only accepts tokens from this repository. Three service accounts split the work:
  - `github-planner` reads the project and the state. Any workflow in the repository can use it, including pull requests from branches of this repository. It cannot take the state lock, so plans run with `-lock=false`.
  - `github-deployer` can change the infrastructure. Only jobs in the `production` environment can use it.
  - `github-publisher` can write to the one image repository. Only jobs on `master` can use it.

- **Subjects** are matched exactly, so the start of the `sub` claim is an input (`github_subject_prefix`, the `GH_OIDC_SUBJECT_PREFIX` variable). Repositories with immutable subjects have a different prefix from `repo:owner/name`, and the planner is unaffected because it matches on the `repository` attribute.

## Consequences

- The first apply is manual, from a laptop, because it creates the identities that CI uses. After that, CI applies.
- The deployer can manage IAM, so it can grant itself more. The approval on the `production` environment is the control, so it needs required reviewers, and only trusted people may approve.
- Pull requests from forks get no plan, because they get no credentials.
- A plan is applied exactly as reviewed. If the state changed in between, the apply fails and a new plan is needed.
- The release image is built after `make check` on the merge commit. It is not rebuilt for each commit, and there is no `latest` tag.
