# Infrastructure

Terraform for the Google Cloud deployment of the data product (part 6). Everything is in `europe-west2`. It creates:

- one raw Cloud Storage bucket, with uniform access and public access prevented;
- BigQuery datasets `civic_services_intermediate`, `civic_services_odp` and `civic_services_audit` ([ADR 0004](../docs/adr/0004-name-the-schemas-after-the-ports.md));
- an Artifact Registry Docker repository `civic-data`;
- the runtime service account `civic-data-runtime`, with no key, and these grants: create and view objects in the raw bucket (it cannot overwrite or delete a page), Data Editor on the three datasets, and BigQuery Job User on the project;
- the APIs these need: Cloud Storage, BigQuery, Artifact Registry, Cloud Run, Cloud Scheduler, IAM and Cloud Resource Manager (which project-level IAM changes go through);
- the daily job (part 7): the Cloud Run Job `civic-data-daily`, which runs the image tagged `image_tag` as the runtime account with one task and no retry, a configurable per source page retry count (`daily_retries`, default 0), a Cloud Scheduler trigger (`schedule`, UTC, an unmeasured placeholder), and the account `civic-data-scheduler`, which may only run that job. The first apply after adding this is manual, because the deployer needs its new roles (Cloud Run Admin, Cloud Scheduler Admin, Service Account User) before CI can create the job. The image for `image_tag` must already be in Artifact Registry.

## Layout

The root wires the modules, and `iam` is the only one that knows about the storage and warehouse modules.

| Path | Owns |
|---|---|
| `versions.tf`, `variables.tf` | Providers, the remote state backend, and the inputs |
| `apis.tf` | The enabled Google Cloud APIs |
| `main.tf` | The module calls |
| `modules/storage` | The raw bucket |
| `modules/warehouse` | The three BigQuery datasets |
| `modules/registry` | The Artifact Registry repository |
| `modules/job` | The Cloud Run Job, its Cloud Scheduler trigger, and the trigger's service account |
| `modules/iam` | The service account and its bucket, dataset and project grants |
| `outputs.tf` | The bucket, image repository and service account for the CLI and part 7 |

Nothing here is committed that identifies your project: the project ID is a variable, `terraform.tfvars` and state are ignored by Git, and the state bucket name is passed at init time.

## Remote state

Terraform keeps its state in a Cloud Storage bucket, so it is not on a laptop and is locked during a change. The bucket must exist before the first `init`, so it is created once by hand, with versioning so an earlier state can be restored:

```sh
export PROJECT_ID=your-project-id
gcloud storage buckets create gs://$PROJECT_ID-tfstate \
  --project=$PROJECT_ID --location=europe-west2 \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://$PROJECT_ID-tfstate --versioning
```

Your own account needs access to that bucket (for example Storage Admin on it).

## Plan and apply

Sign in with Application Default Credentials, then:

```sh
gcloud auth application-default login
gcloud auth application-default set-quota-project $PROJECT_ID
cp terraform.tfvars.example terraform.tfvars   # set project_id
terraform init -backend-config="bucket=$PROJECT_ID-tfstate"
terraform plan -out=plan.tfplan
terraform apply plan.tfplan
```

Read the plan before applying it. `make infra-check` (from the repository root) runs `terraform fmt -check` and `terraform validate` without a backend or credentials.

To use the product, point the CLI at the outputs: `CIVIC_GCP_PROJECT` is your project and `CIVIC_RAW_BUCKET` is the `raw_bucket` output. Set `daily_retries` in `terraform.tfvars` to configure `CIVIC_RETRIES` on the daily job (0 through 10); this does not change the Cloud Run task retry policy.

## Deploying from GitHub Actions

After the first apply, GitHub Actions plans and applies this configuration ([ADR 0006](../docs/adr/0006-deploy-and-release-from-github-actions.md)). The first apply stays manual, because it creates the identities the workflows use. Set `github_repository` and `state_bucket` in `terraform.tfvars` first.

1. Apply from your machine, then set these in the repository's Settings, Secrets and variables, Actions, Variables. None of them is a secret.

   | Variable | Value |
   |---|---|
   | `GCP_PROJECT_ID` | Your project ID |
   | `TF_STATE_BUCKET` | The state bucket name |
   | `GCP_WORKLOAD_IDENTITY_PROVIDER` | Output `github_workload_identity_provider` |
   | `GCP_PLANNER_SERVICE_ACCOUNT` | Output `github_planner_service_account` |
   | `GCP_DEPLOYER_SERVICE_ACCOUNT` | Output `github_deployer_service_account` |
   | `GCP_PUBLISHER_SERVICE_ACCOUNT` | Output `github_publisher_service_account` |
   | `GH_OIDC_SUBJECT_PREFIX` | Only if your repository uses immutable subjects; see below |

   The deployer and publisher accounts match the exact `sub` claim of the GitHub token. Newer repositories use immutable subjects, such as `repo:owner@123/repository@456:ref:refs/heads/master`, and then those accounts are refused with `iam.serviceAccounts.getAccessToken` denied. Check with the command below. If it prints a prefix, set it as `github_subject_prefix` in `terraform.tfvars`, apply, and set it as the `GH_OIDC_SUBJECT_PREFIX` variable. Leave both unset otherwise.

   ```sh
   gh api repos/OWNER/REPOSITORY/actions/oidc/customization/sub --jq '.use_immutable_subject, .sub_claim_prefix'
   ```

2. Create an environment named `production` in Settings, Environments, and add required reviewers. This is what lets a person approve each apply, and the deployer account can be used only from it.
3. A pull request that changes `infra/` gets a plan comment. After it merges, approve the `production` deployment to apply the same plan.

Releases of the CLI image use the publisher account; see [Releasing](../docs/development.md#releasing).

## Destroying

Buckets and datasets refuse to be destroyed while they hold data (`force_destroy` and `delete_contents_on_destroy` are off). Empty them on purpose first if you want to tear everything down.
