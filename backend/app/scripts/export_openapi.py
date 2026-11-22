"""Writes the OpenAPI contract to docs/openapi.json (consumed by `npm run gen:api` in mobile/).

Usage (from backend/): uv run python -m app.scripts.export_openapi
"""

import json
from pathlib import Path

from app.main import create_app

OUT = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def main() -> None:
    spec = create_app().openapi()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
