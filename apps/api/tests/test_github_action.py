import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "examples" / "github-action" / "check.py"


@pytest.mark.parametrize("final_status", ("passed", "failed", "error"))
def test_github_action_polls_and_sets_exit_status(tmp_path, final_status):
    requests = []
    summary = f"## Heckle CI check: {final_status}\n\nTest result."
    secret = "hk_live_" + "x" * 32

    class CheckServer(BaseHTTPRequestHandler):
        def reply(self, body):
            encoded = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(
                (self.path, self.headers["Authorization"], self.headers["Idempotency-Key"], body)
            )
            self.reply({"id": "ci_test", "status": "queued"})

        def do_GET(self):
            requests.append((self.path, self.headers["Authorization"]))
            if final_status == "passed" and len(requests) == 2:
                self.reply({"status": "running"})
            else:
                self.reply({"status": final_status, "summary_markdown": summary})

    with ThreadingHTTPServer(("127.0.0.1", 0), CheckServer) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        output = tmp_path / "summary.md"
        try:
            result = subprocess.run(
                [sys.executable, str(SCRIPT)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                env=os.environ
                | {
                    "HECKLE_API_URL": f"http://127.0.0.1:{server.server_port}",
                    "HECKLE_API_KEY": secret,
                    "HECKLE_AGENT_ID": "agt_test",
                    "HECKLE_TIMEOUT_MINUTES": "1",
                    "HECKLE_PR_NUMBER": "123",
                    "GITHUB_SHA": "abc",
                    "GITHUB_REF": "refs/pull/123/merge",
                    "GITHUB_REPOSITORY": "example/project",
                    "GITHUB_STEP_SUMMARY": str(output),
                },
            )
        finally:
            server.shutdown()
            thread.join()
    assert result.returncode == (0 if final_status == "passed" else 1), result.stderr
    assert output.read_text(encoding="utf-8").strip() == summary
    assert secret not in result.stdout + result.stderr
    path, bearer, idempotency_key, body = requests[0]
    assert (path, bearer) == ("/ci/checks", f"Bearer {secret}")
    assert idempotency_key and body == {
        "agent_id": "agt_test",
        "commit_sha": "abc",
        "ref": "refs/pull/123/merge",
        "repo": "example/project",
        "pr_number": 123,
    }
    assert requests[1:] == [("/ci/checks/ci_test", f"Bearer {secret}")] * (
        2 if final_status == "passed" else 1
    )
