#!/usr/bin/env bash
# Deploy Heckle to AWS ap-southeast-2: the CDK stack (API, workers, data), then point the
# Amplify web app at the API and redeploy it.
#
# Usage (from the repo root):
#   FAST_MODEL=<bedrock id> SMART_MODEL=<bedrock id> infra/aws/scripts/deploy.sh [--web-only|--api-only]
# Optional: BEDROCK_AUTH=iam|apiKey (default iam), TELEPHONY_MODE=simulated|twilio (default simulated), BILLING_DEFAULT_PLAN=free|pro|team,
#           AWS_PROFILE (default actionbox), AMPLIFY_ENV (default production).
set -euo pipefail

export AWS_PROFILE="${AWS_PROFILE:-actionbox}"
export AWS_REGION=ap-southeast-2
export CI=true PYTHONUTF8=1
APP=getheckled
ENV_NAME="${AMPLIFY_ENV:-production}"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
MODE="${1:-all}"

: "${FAST_MODEL:?Set FAST_MODEL to the Bedrock model id for live turns}"
: "${SMART_MODEL:?Set SMART_MODEL to the Bedrock model id for judging and generation}"

# Both come from the environment itself, so they work before its first successful web deploy.
AUTH_ISSUER="$(aws amplifygen3 backend info --app "$APP" -e "$ENV_NAME" --query BackendUrl --output text)"
WEB_ORIGIN="$(aws amplifygen3 app get --app "$APP" --query "Environments[?name=='$ENV_NAME'].url | [0]" --output text)"
if [[ -z "$AUTH_ISSUER" || "$AUTH_ISSUER" == "None" || -z "$WEB_ORIGIN" || "$WEB_ORIGIN" == "None" || "$WEB_ORIGIN" == "-" ]]; then
  echo "Deploy the Amplify app to $ENV_NAME first (aws amplifygen3 deploy --filter apps/web -e $ENV_NAME)." >&2
  exit 1
fi
echo "Auth issuer: $AUTH_ISSUER"
echo "Web origin:  $WEB_ORIGIN"

if [[ "$MODE" != "--web-only" ]]; then
  (cd "$ROOT/infra/aws" && pnpm exec cdk deploy Heckle --require-approval never --outputs-file cdk-outputs.json \
    -c authIssuer="$AUTH_ISSUER" -c webOrigin="$WEB_ORIGIN" \
    -c fastModel="$FAST_MODEL" -c smartModel="$SMART_MODEL" \
    -c telephonyMode="${TELEPHONY_MODE:-simulated}" -c billingDefaultPlan="${BILLING_DEFAULT_PLAN:-free}" -c bedrockAuth="${BEDROCK_AUTH:-iam}")
fi

API_URL="$(aws cloudformation describe-stacks --stack-name Heckle \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue | [0]" --output text)"
echo "API: $API_URL"

if [[ "$MODE" != "--api-only" ]]; then
  aws amplifygen3 var set NEXT_PUBLIC_API_URL "$API_URL" --app "$APP" -e "$ENV_NAME" >/dev/null
  aws amplifygen3 var set NEXT_PUBLIC_USE_MOCKS false --app "$APP" -e "$ENV_NAME" >/dev/null
  (cd "$ROOT" && aws amplifygen3 deploy --filter apps/web -e "$ENV_NAME" --app "$APP" --yes)
fi

echo "Smoke check: (cd apps/api && uv run python -m heckle.tools.smoke --base-url $API_URL --origin $WEB_ORIGIN)"
