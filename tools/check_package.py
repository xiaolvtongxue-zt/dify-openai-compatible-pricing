"""Verify a release archive against the reviewed source. Verify signatures separately with Dify CLI."""

import argparse
import re
from pathlib import Path
from zipfile import ZipFile

import yaml
from refresh import PROVIDER, ROOT, RUNTIME, require, schema

EXPECTED = RUNTIME | {
    "manifest.yaml",
    "README.md",
    "readme/README_zh_Hans.md",
    "PRIVACY.md",
    "LICENSE",
    "NOTICE",
    "_assets/icon.svg",
    "models/pricing.py",
    "models/llm/priced_llm.py",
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
        prices = schema(provider)[-2:]
        require(
            [f["variable"] for f in prices] == ["input_price_per_1m", "output_price_per_1m"],
            "Unexpected pricing fields",
        )
        for field in prices:
            require(
                not field["required"] and field["show_on"] == [{"variable": "__model_type", "value": "llm"}],
                "Prices must be optional and visible only on LLMs",
            )
    print(f"Verified {len(names)} files for {meta['name']} {meta['version']}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    check(parser.parse_args().package)
