"""Project-local Hermes profile, generated from absolute paths for stdio."""

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parents[1]
home = root / ".hermes"
home.mkdir(exist_ok=True, mode=0o700)
os.environ["HERMES_HOME"] = str(home)
os.environ["HERMES_SKIP_UPDATE_CHECK"] = "1"
model = os.getenv("TRANSITWATCH_MODEL", "qwen3:0.6b")
server_env = {
    k: v
    for k, v in os.environ.items()
    if k in ("TRANSITWATCH_TIMEOUT", "TRANSITWATCH_MIN_BASELINE")
}
server_env["TRANSITWATCH_DB"] = str(
    Path(os.getenv("TRANSITWATCH_DB", root / "data/transitwatch.db")).resolve()
)
config = {
    "model": {
        "provider": "custom",
        "default": model,
        "base_url": "http://127.0.0.1:11434/v1",
        "ollama_num_ctx": 4096,
        "context_length": 65536,
        "max_tokens": 512,
    },
    "mcp_servers": {
        "transitwatch": {
            "command": str(root / ".venv/bin/transitwatch"),
            "args": ["server"],
            "env": server_env,
            "timeout": 180,
        }
    },
    "memory": {"memory_enabled": False, "user_profile_enabled": False},
    "agent": {"max_turns": 5, "reasoning_effort": "none"},
}
(home / "config.yaml").write_text(json.dumps(config, indent=2))
(home / "SOUL.md").write_text((root / "hermes/instructions.md").read_text())
binary = str(root / ".agent/bin/python")

args = ["chat", "--cli", "-t", "transitwatch"]
if sys.argv[1:] == ["test"]:
    args = ["mcp", "test", "transitwatch"]
elif sys.argv[1:]:
    args.extend(["-Q", "-q", " ".join(sys.argv[1:])])
os.chdir(home)
if sys.argv[1:] in (["probe"], ["ops"]):
    os.execv(
        str(root / ".agent/bin/python"),
        [str(root / ".agent/bin/python"), str(root / "hermes/probe.py"), sys.argv[1]],
    )
if args[0] == "mcp":
    os.execv(binary, [binary, "-m", "hermes_cli.main", *args])
try:
    result = subprocess.run(
        [binary, str(root / "hermes/chat.py"), *sys.argv[1:]],
        check=False,
        timeout=240 if "-q" in args else None,
    )
    raise SystemExit(result.returncode)
finally:
    # Local Ollama should not keep this model in memory after the CLI exits.
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps({"model": model, "keep_alive": 0}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10):
            pass
    except OSError:
        print("Ollama did not confirm model unload", file=sys.stderr)
