#!/usr/bin/env bash
# post-deploy.sh — idempotent wiring CloudFormation can't express cleanly.
#
# Run after every `sam deploy` to (re-)attach the S3 → Router event
# notification on the input bucket. The SAM template uses a standalone
# AWS::Lambda::Permission resource for the Lambda-side permission (avoiding
# the same-stack circular-dependency error that `Events: S3` triggers), but
# the bucket-side notification configuration still has to be set out-of-band
# via `aws s3api put-bucket-notification-configuration`.
#
# Idempotent: re-running overwrites the notification with the same value.
#
# Usage:
#   ./deploy/scripts/post-deploy.sh [stack_name]
#     stack_name defaults to "fishflow-dev".
#     AWS_REGION env var or default us-west-2.
set -euo pipefail

STACK_NAME="${1:-fishflow-dev}"
REGION="${AWS_REGION:-us-west-2}"

INPUT_BUCKET=$(aws cloudformation describe-stacks \
  --stack-name "$STACK_NAME" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='InputBucketName'].OutputValue" \
  --output text)

if [[ -z "$INPUT_BUCKET" || "$INPUT_BUCKET" == "None" ]]; then
  echo "ERROR: stack $STACK_NAME has no InputBucketName output (region $REGION)" >&2
  exit 1
fi

ROUTER_PHYSICAL=$(aws cloudformation describe-stack-resource \
  --stack-name "$STACK_NAME" --logical-resource-id RouterFunction --region "$REGION" \
  --query 'StackResourceDetail.PhysicalResourceId' --output text)

ROUTER_ARN=$(aws lambda get-function \
  --function-name "$ROUTER_PHYSICAL" --region "$REGION" \
  --query 'Configuration.FunctionArn' --output text)

if [[ -z "$ROUTER_ARN" ]]; then
  echo "ERROR: could not resolve Router function ARN (logical RouterFunction in stack $STACK_NAME)" >&2
  exit 1
fi

aws s3api put-bucket-notification-configuration \
  --bucket "$INPUT_BUCKET" --region "$REGION" \
  --notification-configuration "{
    \"LambdaFunctionConfigurations\": [{
      \"Id\": \"router-trigger-on-stl-upload\",
      \"LambdaFunctionArn\": \"$ROUTER_ARN\",
      \"Events\": [\"s3:ObjectCreated:*\"],
      \"Filter\": {\"Key\": {\"FilterRules\": [
        {\"Name\": \"prefix\", \"Value\": \"inputs/\"},
        {\"Name\": \"suffix\", \"Value\": \"sketch.stl\"}
      ]}}
    }]
  }"

echo "✓ S3 → Router notification (re-)attached on $INPUT_BUCKET"
echo "  RouterArn: $ROUTER_ARN"
