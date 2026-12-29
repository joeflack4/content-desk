#!/usr/bin/env bash
# Sets up Google Cloud and GitHub for the web version, once. Running it again changes only what's missing.
#   tools/setup-web.sh <google project> <owner/repo> <deployer account> <builder account> <sign-in provider> [region]
# The deployer, the builder and GitHub's keyless sign-in are shared with the owner's other apps. New: one account that the app runs as,
# so that no other app can read its secrets. It deletes nothing, and handles no secret: it makes empty ones.
set -euo pipefail
P=${1:?Google project}; REPO=${2:?owner/repo}; DEPLOY_AS=${3:?deployer}; BUILD_AS=${4:?builder}; PROVIDER=${5:?provider}; REGION=${6:-us-central1}
NAME=content-desk; RUN_AS=$NAME-runtime@$P.iam.gserviceaccount.com
g() { gcloud "$@" --project "$P" --quiet; }
has() { g "$@" >/dev/null 2>&1; }
NUMBER=$(gcloud projects describe "$P" --format='value(projectNumber)')

has iam service-accounts describe "$RUN_AS" || { g iam service-accounts create $NAME-runtime --display-name "Content Desk web app" >/dev/null; echo "made $NAME-runtime"; sleep 10; }
g iam service-accounts add-iam-policy-binding "$RUN_AS" --member "serviceAccount:$DEPLOY_AS" --role roles/iam.serviceAccountUser >/dev/null

for s in database-url secret-key resend-key github-app google-client; do
  has secrets describe $NAME-$s || { g secrets create $NAME-$s --replication-policy=automatic >/dev/null; echo "made the empty secret $NAME-$s"; }
  g secrets add-iam-policy-binding $NAME-$s --member "serviceAccount:$RUN_AS" --role roles/secretmanager.secretAccessor >/dev/null
done

v() { gh variable set "$1" --repo "$REPO" --body "$2"; }
v GCP_PROJECT "$P"; v GCP_REGION "$REGION"; v GCP_RUN_AS "$RUN_AS"; v GCP_DEPLOY_AS "$DEPLOY_AS"; v GCP_BUILD_AS "$BUILD_AS"; v GCP_PROVIDER "$PROVIDER"
v APP_URL "https://$NAME-$NUMBER.$REGION.run.app"
echo "Done. The first deploy makes the service: https://$NAME-$NUMBER.$REGION.run.app"
