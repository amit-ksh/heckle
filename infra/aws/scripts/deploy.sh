#!/usr/bin/env bash
# Deploy Heckle to AWS ap-southeast-2: the CDK stack (API, workers, data), then point the
# Amplify web app at the API and redeploy it.
#
# Usage (from the repo root):
#   FAST_MODEL=<model id> SMART_MODEL=<model id> infra/aws/scripts/deploy.sh [--web-only|--api-only]
# Optional: LLM_PROVIDER=bedrock|openai (default bedrock). openai is any OpenAI-compatible API: also set
#           LLM_BASE_URL, and put the key in the heckle/llm-api-key secret.
#           LLM_FAST_OPTIONS / LLM_SMART_OPTIONS (JSON), TELEPHONY_MODE=simulated|twilio (default simulated), BILLING_DEFAULT_PLAN=free|pro|team,
#           AWS_PROFILE (default actionbox), AMPLIFY_ENV (default production).
set -euo pipefail

export AWS_PROFILE="${AWS_PROFILE:-actionbox}"
export AWS_REGION=ap-southeast-2
export CI=true PYTHONUTF8=1
APP=getheckled
ENV_NAME="${AMPLIFY_ENV:-production}"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
MODE="${1:-all}"

: "${FAST_MODEL:?Set FAST_MODEL to the model id for live turns}"
: "${SMART_MODEL:?Set SMART_MODEL to the model id for judging and generation}"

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
    -c telephonyMode="${TELEPHONY_MODE:-simulated}" -c billingDefaultPlan="${BILLING_DEFAULT_PLAN:-free}" \
    -c llmProvider="${LLM_PROVIDER:-bedrock}" -c llmBaseUrl="${LLM_BASE_URL:-}" \
    -c llmFastOptions="${LLM_FAST_OPTIONS:-}" -c llmSmartOptions="${LLM_SMART_OPTIONS:-}")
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
