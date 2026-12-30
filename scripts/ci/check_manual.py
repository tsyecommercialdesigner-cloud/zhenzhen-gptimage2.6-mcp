"""Parse member examples without starting Hosts or evaluating their commands."""

import json
import re
import sys
import tomllib
from pathlib import Path

import yaml

text = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
name = "zhenzhen-gptimage2-6"
configs = {}
for lang, block in re.findall(
    r"^```(toml|json|yaml)\n(.*?)^```$", text, re.DOTALL | re.MULTILINE
):
    if lang == "toml":
        configs[lang] = tomllib.loads(block)["mcp_servers"][name]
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
    assert config["command"] == "uv"
    assert args[2:5] == ["run", "--no-sync", "zhenzhen-gptimage"]
    assert args[0] == "--directory" and args[1] == args[args.index("--config-dir") + 1]
    assert Path(args[args.index("--data-dir") + 1]).is_absolute()
assert "ZHENZHEN_GPTIMAGEGEN_API_KEY" in text
print("Manual examples OK")
