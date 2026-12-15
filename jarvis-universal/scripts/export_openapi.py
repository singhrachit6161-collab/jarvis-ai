"""Write the backend's OpenAPI contract to shared/api_contracts/openapi.json (run after API changes)."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "fastapi"))
os.environ.setdefault("AUTH_MODE", "local")
os.environ.setdefault("JARVIS_JWT_SECRET", "x" * 48)

from app.main import app  # noqa: E402

out = ROOT / "shared" / "api_contracts" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"wrote {out.relative_to(ROOT)} ({len(app.openapi()['paths'])} paths)")
