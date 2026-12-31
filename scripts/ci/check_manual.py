"""Parse member examples without starting Hosts or evaluating their commands."""

import json
import re
import sys
import tomllib
from pathlib import Path

import yaml

text = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
new = text.startswith("# zhenzhen-imagegen-mcp")
name = "zhenzhen-imagegen-mcp" if new else "zhenzhen-gptimage2-6"
configs = {}
for lang, block in re.findall(
    r"^```(toml|json|yaml)\n(.*?)^```$", text, re.DOTALL | re.MULTILINE
):
    if lang == "toml":
        obj = tomllib.loads(block)
        if "mcp_servers" in obj:
            configs[lang] = obj["mcp_servers"][name]
    elif lang == "json":
        obj = json.loads(block)
        if "mcpServers" in obj:
            configs[lang] = obj["mcpServers"][name]
    else:
        config = yaml.safe_load(block)[0]["insert"][0]["config"]
        assert config["serverName"] == name and config["transport"] == "stdio"
        for key in ("NO_PROXY", "no_proxy"):
            hosts = set(config["env"][key].split(","))
            assert {"localhost", "127.0.0.1", "::1"} <= hosts and "[::1]" not in hosts
        configs[lang] = config

assert set(configs) == {"toml", "json", "yaml"}
for config in configs.values():
    args = config["args"]
    if new and config["command"].endswith("/imagegen-app/python.exe"):
        project = "D:/MCP/zhenzhen-imagegen-mcp"
        assert config["command"] == project + "/imagegen-app/python.exe"
        assert args == [
            "-I",
            "-B",
            "-m",
            "zhenzhen_imagegen.mcp_api.main",
            "--config-dir",
            project,
            "--data-dir",
            project + "/runtime-data/shared",
        ]
        continue
    assert config["command"] == "uv"
    assert args[2:5] == [
        "run",
        "--no-sync",
        "zhenzhen-imagegen" if new else "zhenzhen-gptimage",
    ]
    assert args[0] == "--directory" and args[1] == args[args.index("--config-dir") + 1]
    assert Path(args[args.index("--data-dir") + 1]).is_absolute()
assert "ZHENZHEN_GPTIMAGEGEN_API_KEY" in text
if new:
    assert "ZHENZHEN_IMAGE_API_KEY" in text
    assert len({c["command"] for c in configs.values()}) == 1
print("Manual examples OK")
