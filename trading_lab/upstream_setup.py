"""Fetch pinned source archives and apply explicit compatibility patches."""
import difflib
import io
import json
import zipfile
from pathlib import Path

import requests

from .common import ROOT, digest, read, write


def setup():
    manifest = read(ROOT / "upstream_sources.json")
    for name, spec in manifest.items():
        dest = ROOT / "vendor" / spec["directory"]
        marker = dest / ".trading_lab_pin.json"
        # Download the locked commit, not a mutable branch or tag.
        if not marker.exists():
            response = requests.get(f"https://codeload.github.com/{spec['repository']}/zip/{spec['commit']}", timeout=120)
            response.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                for member in archive.infolist():
                    parts = Path(member.filename).parts[1:]
                    if not parts or member.is_dir():
                        continue
                    target = dest.joinpath(*parts)
                    if not target.resolve().is_relative_to(dest.resolve()):
                        raise ValueError("Unsafe source archive")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(member))
            write(marker, spec)
        elif read(marker) != spec:
            raise ValueError("Vendored source pin mismatch")
        patch_marker = dest / ".trading_lab_patches.json"
        if patch_marker.exists():
            for relative, expected in read(patch_marker).items():
                if digest((dest / relative).read_bytes().hex()) != expected:
                    raise ValueError(f"Modified upstream source failed integrity check: {name}/{relative}")
            print(name, spec["commit"], "ready", flush=True)
            continue
        patches = {}
        if name == "FinMem":
            patches = {
                "puppy/agent.py": [("from transformers import AutoTokenizer", "# Tokenizer imported lazily: no tokenizer download when truncation is disabled."),
                                   ("self.tokenizer = AutoTokenizer.from_pretrained(", "from transformers import AutoTokenizer\n        self.tokenizer = AutoTokenizer.from_pretrained(")],
                "puppy/reflection.py": [("import guardrails as gd", "from trading_lab import upstream_validation as gd"),
                    ("from guardrails.validators import ValidChoices", "# Choice constraints are JSON Schema enums, checked by our single-call validator."),
                    ('validators=[ValidChoices(id_list, on_fail="reask")]', 'json_schema_extra={"enum": id_list}'),
                    ('validators=[ValidChoices(id_list)]', 'json_schema_extra={"enum": id_list}'),
                    ('validators=[ValidChoices(choices=["buy", "sell", "hold"])]', 'json_schema_extra={"enum": ["buy", "sell", "hold"]}')]
            }
        elif name == "TradingAgents":
            patches = {
                "tradingagents/agents/utils/agent_utils.py": [("import tradingagents.dataflows.interface as interface", "from trading_lab.upstream_frozen import interface")],
                "tradingagents/graph/__init__.py": [("from .trading_graph import TradingAgentsGraph", "# GraphSetup is used with controlled transport and frozen data adapters.")]
            }
        else:
            patches["finagent/prompt/custom.py"] = [('image_path = tag.attrs["src"]', 'image_path = tag.attrs.get("src")')]
            patches["finagent/memory/basic_memory.py"] = [
                ('import time', 'import time\nimport hashlib'),
                ('name = time.strftime("%Y-%m-%d-%H:%M:%S", time.localtime())',
                 'name = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()')]
            for relative in ["finagent/asset/base.py", "finagent/utils/file_utils.py"]:
                p = dest / relative
                content = p.read_text(encoding="utf-8")
                import re
                converted = re.sub(r'open\(([^\n]*?), "([rw])"\)', r'open(\1, "\2", encoding="utf-8")', content)
                patches[relative] = [(content, converted)]
        for relative, replacements in patches.items():
            target = dest / relative
            patch_file = ROOT / "upstream_patches" / name / (relative.replace("/", "__") + ".patch")
            original = target.read_text(encoding="utf-8")
            modified = original
            for old, new in replacements:
                if old not in modified:
                    raise ValueError(f"Patch precondition failed: {name}/{relative}")
                modified = modified.replace(old, new)
            patch_file.parent.mkdir(parents=True, exist_ok=True)
            patch_file.write_text("".join(difflib.unified_diff(original.splitlines(True), modified.splitlines(True),
                fromfile="a/" + relative, tofile="b/" + relative)), encoding="utf-8")
            target.write_text(modified, encoding="utf-8")
        write(patch_marker, {relative: digest((dest / relative).read_bytes().hex()) for relative in patches})
        print(name, spec["commit"], "ready", flush=True)
    return manifest


if __name__ == "__main__":
    setup()
