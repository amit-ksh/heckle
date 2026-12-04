"""Submit a CI check, wait for its result and write the GitHub job summary."""

import hashlib
import json
import os
import sys
import time
import uuid
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    try:
        base = os.environ["HECKLE_API_URL"].rstrip("/")
        parsed = urlsplit(base)
        if (
            parsed.scheme not in ("https", "http")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Set HECKLE_API_URL to the Heckle API's HTTP or HTTPS base URL")
        deadline = time.monotonic() + 60 * float(os.environ.get("HECKLE_TIMEOUT_MINUTES", "10"))
        if not deadline > time.monotonic() or deadline == float("inf"):
            raise ValueError("Set timeout-minutes to a positive finite number")
        agent = os.environ["HECKLE_AGENT_ID"]
        headers = {"Authorization": "Bearer " + os.environ["HECKLE_API_KEY"]}
        opener = build_opener(NoRedirects())

        def request(path, body=None):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timed out waiting for the Heckle CI check")
            req = Request(base + path, headers=headers)
            if body is not None:
                req.data = json.dumps(body).encode()
                req.add_header("Content-Type", "application/json")
                run_id = os.environ.get("GITHUB_RUN_ID")
                job = ":".join(
                    os.environ.get(name, "")
                    for name in ("GITHUB_REPOSITORY", "GITHUB_RUN_ATTEMPT", "GITHUB_JOB")
                )
                identity = f"{run_id}:{job}:{agent}" if run_id else uuid.uuid4().hex
                req.add_header("Idempotency-Key", hashlib.sha256(identity.encode()).hexdigest())
            with opener.open(req, timeout=min(10, remaining)) as response:
                return json.load(response)

        body = {"agent_id": agent}
        for field, variable in (
            ("commit_sha", "GITHUB_SHA"),
            ("ref", "GITHUB_REF"),
            ("repo", "GITHUB_REPOSITORY"),
        ):
            if value := os.environ.get(variable):
                body[field] = value
        if number := os.environ.get("HECKLE_PR_NUMBER"):
            body["pr_number"] = int(number)
        created = request("/ci/checks", body)
        path = "/ci/checks/" + quote(created["id"], safe="")
        while True:
            result = request(path)
            status = result["status"]
            if status in ("passed", "failed", "error"):
                summary = result["summary_markdown"]
                break
            if status not in ("queued", "running"):
                raise ValueError("The Heckle API returned an unknown check status")
            time.sleep(min(2, max(0, deadline - time.monotonic())))
    except (KeyError, ValueError, OSError, URLError) as exc:
        status = "error"
        summary = f"## Heckle CI check: error\n\n{exc}\n"
    if summary_path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary_path, "a", encoding="utf-8") as output:
            output.write(summary.rstrip() + "\n")
    print(f"Heckle CI check: {status}")
    return 0 if status == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
