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
OTHER_ADAPTERS = "models/metered/adapters.py"
EMBED = "models/text_embedding/text_embedding.py"
RERANK = "models/rerank/rerank.py"
SPEECH = "models/speech2text/speech2text.py"
TTS = "models/tts/tts.py"
PRICE_FIELDS = {
    "llm": ("input_price_per_1m", "output_price_per_1m"),
    "text-embedding": ("embedding_price_per_1m",),
    "rerank": ("rerank_price_per_1m", "rerank_request_price_per_1m"),
    "speech2text": ("speech_price_per_minute", "speech_input_price_per_1m", "speech_output_price_per_1m"),
    "tts": ("tts_price_per_1m_chars",),
}
RUNTIME = {
    "main.py",
    "requirements.txt",
    "provider/openai_api_compatible.py",
    "models/common_openai.py",
    LLM,
    EMBED, RERANK, TTS, SPEECH,
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def schema(provider):
    return provider["model_credential_schema"]["credential_form_schemas"]


def add_usage_hooks(files):
    """Observe data discarded by upstream. Fail closed on missing or ambiguous anchors."""
    def replace(path, old, new):
        text = files[path].decode()
        require(text.count(old) == 1, f"Review usage hook in {path}: {old}")
        files[path] = text.replace(old, new).encode()

    for path in (EMBED, RERANK, SPEECH):
        replace(path, "import requests\n",
                "import requests\n\n# OpenAI-Compatible Pricing: local usage hooks added by tools/refresh.py.\n"
                "from models import metering\n")
    replace(EMBED, "return response.json()", "return metering.embedding_response(response.json(), credentials)")
    replace(EMBED, 'usage = response.model_dump().get("usage") or {}',
            'usage = metering.embedding_response(response.model_dump(), credentials).get("usage") or {}')
    for result in ("RerankResult", "MultiModalRerankResult"):
        anchor = f"            return {result}(\n                model=model,\n                docs=rerank_docs,"
        replace(RERANK, anchor, "            metering.record_rerank(credentials, result)\n" + anchor)
    replace(SPEECH, 'return response_data["text"]',
            'text = response_data["text"]\n        metering.record_speech(credentials, response_data, file)\n        return text')
    for path in (EMBED, RERANK, SPEECH):
        ast.parse(files[path], filename=path)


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
    for name in ("_handle_responses_response", "_handle_responses_stream_response"):
        require(
            methods.get(name) == ["self", "model", "credentials", "response", "prompt_messages", "tools"],
            f"Review Responses completion handling in {name}",
        )
    require(methods.get("_restore_prefilled_think_stream") == ["stream"], "Review thinking stream adapter")
    patterns = {
        node.targets[0].id for node in cls.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    require({"_FENCE_PATTERN", "_PREFILLED_THINK_END"} <= patterns, "Review thinking delimiter rules")

    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_bytes())
    sources = provider["extra"]["python"]["model_sources"]
    require(len(sources) == 5 and set(sources) == {LLM, EMBED, RERANK, SPEECH, TTS}, "Review model sources")
    require(set(provider["supported_model_types"]) == set(PRICE_FIELDS), "Review supported model types")
    add_usage_hooks(files)
    sources[:] = [ADAPTER, OTHER_ADAPTERS]
    provider.update(
        provider=manifest["name"],
        description=manifest["description"],
        label=manifest["label"],
        icon_small={"en_US": manifest["icon"]},
    )
    names = {f["variable"] for f in schema(provider)}
    require(
        not names.intersection(
            {v for fields in PRICE_FIELDS.values() for v in fields} | {"input_price", "output_price", "unit", "currency"}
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
