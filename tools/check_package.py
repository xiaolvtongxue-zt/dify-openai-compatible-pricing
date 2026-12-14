"""Verify a release archive against the reviewed source. Verify signatures separately with Dify CLI."""

import argparse
import re
from pathlib import Path
from zipfile import ZipFile

import yaml
from refresh import ADAPTER, OTHER_ADAPTERS, PRICE_FIELDS, PROVIDER, ROOT, RUNTIME, require, schema

EXPECTED = RUNTIME | {
    "manifest.yaml",
    "README.md",
    "readme/README_zh_Hans.md",
    "PRIVACY.md",
    "LICENSE",
    "NOTICE",
    "_assets/icon.svg",
    "models/pricing.py",
    "models/metering.py",
    ADAPTER,
    OTHER_ADAPTERS,
    PROVIDER,
    ".difyignore",
}


def check(path):
    with ZipFile(path) as archive:
        names = set(archive.namelist())
        require(len(names) == len(archive.namelist()), "Duplicate archive members")
        require(archive.testzip() is None, "Invalid ZIP entry")
        names.discard(".verification.dify.json")
        require(names == EXPECTED, f"Review the following file differences: {sorted(names ^ EXPECTED)}")
        for name in sorted(names):
            require(archive.read(name) == (ROOT / name).read_bytes(), f"File differs from source: {name}")
        meta = yaml.safe_load(archive.read("manifest.yaml"))
        contact = meta.get("contact") or ""
        require(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact), "Missing or invalid contact email")
        for guide in ("README.md", "readme/README_zh_Hans.md"):
            require(f"mailto:{contact}".encode() in archive.read(guide), f"Check contact in {guide}")
        require(meta["privacy"] == "PRIVACY.md" and meta["tags"], "Missing privacy policy or tags")
        require(meta["plugins"] == {"models": [PROVIDER]}, "Invalid entry point")
        provider = yaml.safe_load(archive.read(PROVIDER))
        require(meta["name"] == provider["provider"] == "openai_compatible_pricing", "Unexpected provider")
        extra = provider["extra"]["python"]
        require(extra["provider_source"] in names and set(extra["model_sources"]) <= names, "Missing model")
        require(extra["model_sources"] == [ADAPTER, OTHER_ADAPTERS], "Pricing adapters are missing")
        require(set(provider["supported_model_types"]) == set(PRICE_FIELDS), "Model types changed")
        expected = {key: kind for kind, keys in PRICE_FIELDS.items() for key in keys}
        prices = [f for f in schema(provider) if f["variable"] in expected]
        require(sorted(f["variable"] for f in prices) == sorted(expected), "Check price fields")
        for field in prices:
            kind = expected[field["variable"]]
            require(
                not field["required"] and field["type"] == "text-input"
                and field["show_on"] == [{"variable": "__model_type", "value": kind}],
                f"Price fields must be optional and scoped to {kind}",
            )
    print(f"Verified {len(names)} files for {meta['name']} {meta['version']}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    check(parser.parse_args().package)
