"""Refresh only the upstream runtime from a pinned official Dify Marketplace package."""

import argparse
import ast
import hashlib
import json
import subprocess
from pathlib import Path
from zipfile import ZipFile

import yaml

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = json.loads((ROOT / "tools/upstream.json").read_bytes())
PROVIDER = "provider/openai_compatible_pricing.yaml"
LLM = "models/llm/llm.py"
ADAPTER = "models/llm/priced_llm.py"
RUNTIME = {
    "main.py",
    "requirements.txt",
    "provider/openai_api_compatible.py",
    "models/common_openai.py",
    LLM,
    "models/text_embedding/text_embedding.py",
    "models/rerank/rerank.py",
    "models/tts/tts.py",
    "models/speech2text/speech2text.py",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def schema(provider):
    return provider["model_credential_schema"]["credential_form_schemas"]


def contract(provider):
    return {
        (f["variable"], tuple((s["variable"], s["value"]) for s in f.get("show_on", []))): (
            f["type"],
            f.get("required", False),
            {o["value"] for o in f.get("options", [])},
        )
        for f in schema(provider)
    }


def compose(path, cli):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    require(digest == UPSTREAM["sha256"], "Review the official package and update the upstream pin first.")
    subprocess.run([cli, "signature", "verify", str(path)], check=True)
    with ZipFile(path) as archive:
        meta = yaml.safe_load(archive.read("manifest.yaml"))
        require(
            f"{meta['author']}/{meta['name']}" == UPSTREAM["provider"]
            and meta["version"] == UPSTREAM["version"],
            "Unexpected upstream identity",
        )
        require(
            meta["plugins"]["models"] == ["provider/openai_api_compatible.yaml"], "Provider layout changed"
        )
        files = {name: archive.read(name) for name in RUNTIME}
        provider = yaml.safe_load(archive.read(meta["plugins"]["models"][0]))

    require(
        f"dify-plugin=={UPSTREAM['sdk']}" in files["requirements.txt"].decode().splitlines(),
        "Review SDK pricing before updating the SDK pin",
    )
    cls = next(
        node
        for node in ast.parse(files[LLM]).body
        if isinstance(node, ast.ClassDef) and node.name == "OpenAILargeLanguageModel"
    )
    methods = {
        node.name: [a.arg for a in node.args.args] for node in cls.body if isinstance(node, ast.FunctionDef)
    }
    for name in ("get_customizable_model_schema", "validate_credentials"):
        require(methods.get(name) == ["self", "model", "credentials"], f"Review upstream method {name}")
    require(
        methods.get("_handle_responses_stream_response")
        == ["self", "model", "credentials", "response", "prompt_messages", "tools"],
        "Review the Responses streaming adapter",
    )

    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_bytes())
    sources = provider["extra"]["python"]["model_sources"]
    require(all(s in files for s in sources) and sources.count(LLM) == 1, "Unrecognized runtime sources")
    sources[sources.index(LLM)] = ADAPTER
    provider.update(
        provider=manifest["name"],
        description=manifest["description"],
        label=manifest["label"],
        icon_small={"en_US": manifest["icon"]},
    )
    names = {f["variable"] for f in schema(provider)}
    require(
        not names.intersection(
            {"input_price_per_1m", "output_price_per_1m", "input_price", "output_price", "unit", "currency"}
        ),
        "Review upstream price fields",
    )
    schema(provider).extend(yaml.safe_load((ROOT / "tools/pricing_fields.yaml").read_bytes()))
    if (ROOT / PROVIDER).exists():
        old = contract(yaml.safe_load((ROOT / PROVIDER).read_bytes()))
        new = contract(provider)
        for key, (kind, required, choices) in old.items():
            require(
                key in new
                and kind == new[key][0]
                and (required or not new[key][1])
                and choices <= new[key][2],
                f"Incompatible saved field {key}",
            )
        require(not any(new[k][1] for k in new.keys() - old.keys()), "Review new mandatory fields")
    files[PROVIDER] = yaml.safe_dump(provider, sort_keys=False, allow_unicode=True, width=112).encode()
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("official_package", type=Path)
    parser.add_argument("--cli", default="dify")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = compose(args.official_package, args.cli)
    for name, payload in files.items():
        target = ROOT / name
        if args.check:
            require(target.read_bytes() == payload, f"Unexpected changes to {name}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
    print(f"Checked {len(files)} runtime files against {UPSTREAM['provider']} {UPSTREAM['version']}.")
