#!/usr/bin/env bash
# Sets up Google Cloud and GitHub for the web version, once. Running it again changes only what's missing.
#   tools/setup-web.sh <google project> <owner/repo> [region]
# Everything it makes is new and named content-desk-something. It deletes nothing, and handles no secret: it makes empty ones.
set -euo pipefail
P=${1:?Google project}; REPO=${2:?owner/repo}; REGION=${3:-us-central1}
NAME=content-desk; POOL=github; PROVIDER=$NAME-github
RUN_AS=$NAME-runtime@$P.iam.gserviceaccount.com; DEPLOY_AS=$NAME-deployer@$P.iam.gserviceaccount.com
g() { gcloud "$@" --project "$P" --quiet; }
has() { g "$@" >/dev/null 2>&1; }
NUMBER=$(gcloud projects describe "$P" --format='value(projectNumber)')
REPO_ID=$(gh api "repos/$REPO" --jq .id)

# Two identities: one that the app runs as, one that deploys it
for a in "$RUN_AS" "$DEPLOY_AS"; do
  has iam service-accounts describe "$a" || { g iam service-accounts create "${a%@*}" --display-name "${a%@*}" >/dev/null; echo "made ${a%@*}"; sleep 10; }
done
has artifacts repositories describe $NAME --location "$REGION" || { g artifacts repositories create $NAME --repository-format=docker --location "$REGION" >/dev/null; echo "made the image store"; }

# Empty secrets, which only the app's identity can read
for s in database-url secret-key resend-key github-app google-client; do
  has secrets describe $NAME-$s || { g secrets create $NAME-$s --replication-policy=automatic >/dev/null; echo "made the empty secret $NAME-$s"; }
  g secrets add-iam-policy-binding $NAME-$s --member "serviceAccount:$RUN_AS" --role roles/secretmanager.secretAccessor >/dev/null
done

# The service, with Google's "hello" page until the first deploy. Open to the internet: the app has its own sign-in
has run services describe $NAME --region "$REGION" || {
  g run deploy $NAME --image us-docker.pkg.dev/cloudrun/container/hello --service-account "$RUN_AS" --region "$REGION" --no-allow-unauthenticated --min-instances 0 --max-instances 1 --memory 512Mi >/dev/null 2>&1
  echo "made the service"; }
g run services add-iam-policy-binding $NAME --region "$REGION" --member allUsers --role roles/run.invoker >/dev/null

# The deployer may change this service and its images, and nothing else
g run services add-iam-policy-binding $NAME --region "$REGION" --member "serviceAccount:$DEPLOY_AS" --role roles/run.developer >/dev/null
g artifacts repositories add-iam-policy-binding $NAME --location "$REGION" --member "serviceAccount:$DEPLOY_AS" --role roles/artifactregistry.writer >/dev/null
g iam service-accounts add-iam-policy-binding "$RUN_AS" --member "serviceAccount:$DEPLOY_AS" --role roles/iam.serviceAccountUser >/dev/null

# GitHub signs in without a key: only this repo, by its number, only main, and only the deploy workflow, started by hand
has iam workload-identity-pools describe $POOL --location global || g iam workload-identity-pools create $POOL --location global >/dev/null
has iam workload-identity-pools providers describe $PROVIDER --workload-identity-pool $POOL --location global || {
  g iam workload-identity-pools providers create-oidc $PROVIDER --workload-identity-pool $POOL --location global --issuer-uri https://token.actions.githubusercontent.com/ \
    --attribute-mapping "google.subject=assertion.sub,attribute.content_desk_repository_id=assertion.repository_id" \
    --attribute-condition "assertion.repository_id == '$REPO_ID' && assertion.ref == 'refs/heads/main' && assertion.event_name == 'workflow_dispatch' && assertion.workflow_ref == '$REPO/.github/workflows/deploy.yml@refs/heads/main'" >/dev/null
  echo "made the sign-in for GitHub"; }
g iam service-accounts add-iam-policy-binding "$DEPLOY_AS" --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/$POOL/attribute.content_desk_repository_id/$REPO_ID" >/dev/null

v() { gh variable set "$1" --repo "$REPO" --body "$2"; }
v GCP_PROJECT "$P"; v GCP_REGION "$REGION"; v GCP_RUN_AS "$RUN_AS"; v GCP_DEPLOY_AS "$DEPLOY_AS"
v GCP_PROVIDER "projects/$NUMBER/locations/global/workloadIdentityPools/$POOL/providers/$PROVIDER"
v APP_URL "https://$NAME-$NUMBER.$REGION.run.app"
echo "Done: https://$NAME-$NUMBER.$REGION.run.app"
