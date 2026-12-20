"""Package the smoke-tested static build using Vercel Build Output API v3."""
import json
from pathlib import Path
from shutil import copytree


frontend = Path(__file__).resolve().parents[1] / "frontend"
output = frontend / ".vercel" / "output"
config = json.loads((frontend / "vercel.json").read_text(encoding="utf-8"))
routes = []
for rule in config["headers"]:
    routes.append({
        "src": rule["source"],
        "headers": {h["key"]: h["value"] for h in rule["headers"]},
        "continue": True,
    })

# Fail on stale output instead of merging files from an earlier build.
copytree(frontend / "dist-static", output / "static")
(output / "config.json").write_text(
    json.dumps({"version": 3, "routes": routes}, indent=2), encoding="utf-8"
)
