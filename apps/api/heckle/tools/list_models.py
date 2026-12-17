"""Print the text models the configured provider offers."""

import boto3  # type: ignore[import-untyped]
import httpx

from heckle.core.config import Settings


def list_bedrock_models(settings: Settings) -> None:
    client = boto3.client("bedrock", region_name=settings.aws_region)
    for model in client.list_foundation_models(byOutputModality="TEXT")["modelSummaries"]:
        print(model["modelId"])
    paginator = client.get_paginator("list_inference_profiles")
    for page in paginator.paginate():
        for profile in page["inferenceProfileSummaries"]:
            print(profile["inferenceProfileId"])


def list_models(settings: Settings) -> None:
    if settings.llm_provider == "fake":
        print("The fake provider has no models.")
    elif settings.llm_provider == "bedrock":
        list_bedrock_models(settings)
    else:
        response = httpx.get(
            settings.llm_base_url.rstrip("/") + "/models",
            headers={"Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}"},
            timeout=settings.llm_timeout_seconds,
        )
        response.raise_for_status()
        for model in sorted(response.json()["data"], key=lambda item: str(item["id"])):
            print(model["id"])


if __name__ == "__main__":
    list_models(Settings())
