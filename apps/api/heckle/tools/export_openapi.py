"""Export the current FastAPI OpenAPI contract."""

import json
from pathlib import Path

from heckle.api.main import create_app
from heckle.core.config import REPO_ROOT, Settings


def export_openapi(path: Path = REPO_ROOT / "contracts" / "openapi.json") -> None:
    schema = create_app(Settings.model_construct()).openapi()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    export_openapi()
