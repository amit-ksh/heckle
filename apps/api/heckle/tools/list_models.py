"""Print the Bedrock text models and inference profiles available in AWS_REGION."""

import boto3  # type: ignore[import-untyped]

from heckle.core.config import Settings


def list_models(settings: Settings) -> None:
    client = boto3.client("bedrock", region_name=settings.aws_region)
    for model in client.list_foundation_models(byOutputModality="TEXT")["modelSummaries"]:
        print(model["modelId"])
    paginator = client.get_paginator("list_inference_profiles")
    for page in paginator.paginate():
        for profile in page["inferenceProfileSummaries"]:
            print(profile["inferenceProfileId"])


if __name__ == "__main__":
    list_models(Settings())
