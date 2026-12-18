# Development

Use Python 3.12 and the [Dify Plugin CLI](https://docs.dify.ai/en/develop-plugin/getting-started/cli). The source tree is the plugin root. Use a separate build directory for artifacts.

## Test and package

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -B -c 'import dify_plugin, pytest; raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "tests"]))'
dify plugin package . -o ../openai_compatible_pricing-0.3.1.difypkg
python tools/check_package.py ../openai_compatible_pricing-0.3.1.difypkg
python -m zipfile -e ../openai_compatible_pricing-0.3.1.difypkg ../verified-0.3.1
python tools/smoke.py ../verified-0.3.1
```

On Windows, activate the environment with `.\.venv\Scripts\Activate.ps1`. Importing the SDK before pytest ensures that gevent initializes before HTTP clients. The tests use synthetic responses and require no API keys.

Only run the smoke test on a trusted build. It starts the unpacked SDK plugin and a synthetic HTTP endpoint on loopback, queries all five schemas, verifies two native usage records and checks three cost events. It exercises the real OpenAI client against completed, incomplete, failed and unterminated Responses, and checks a direct Chat answer with thinking enabled. For upstream tests, copy only the official tests into a separate folder and pass `--import-mode=importlib` to pytest. Loading the original provider directory on the import path can shadow the files under test.

The completion and thinking safeguards live in the registered subclass in `models/llm/priced_llm.py`. The upstream parser treats exhaustion as success and infers a missing opening tag from the switch alone. On refresh, check whether these assumptions still hold. Verify that tool calls remain deferred, failure paths have no final price, and explicit reasoning streams without waiting for a second chunk.

## Refresh the official runtime

Keep pricing logic in `models/pricing.py`, `models/metering.py`, `models/llm/priced_llm.py` and `models/metered/adapters.py`. The adapters use a three-part module name for SDK exception handling. The refresh script inserts small, checked usage hooks in the upstream embedding, rerank and transcription readers. It copies the remaining runtime files verbatim. It also generates the provider YAML from the official form and `tools/pricing_fields.yaml`. Generated files are tracked so installations require no build step.

1. Download the [official provider](https://marketplace.dify.ai/plugin/langgenius/openai_api_compatible) package. Verify its official signature, review the runtime and dependency changes, then update `tools/upstream.json` with the approved version and archive SHA256.
2. Run `python tools/refresh.py /path/to/official.difypkg`. Use `--cli` to specify the CLI and `--check` to compare without writing. The script checks identity, signature, digest, key entry points, SDK version and saved-field compatibility.
3. Review the diff. Check for any newly required runtime files, pricing functionality, permission changes or streaming usage behavior. Run the official upstream tests alongside the pricing suite.
4. Keep the existing author, plugin name, provider ID and price field names. Bump the plugin version, update release notes and attribution, then repeat the package checks. Never commit credentials or private deployment data.

## Release

Use a versioned GitHub release with a single installable `.difypkg` asset. Administrators using third-party verification need a trusted public key. Follow [Dify signing instructions](https://docs.dify.ai/en/develop-plugin/publishing/standards/third-party-signature-verification). Only sign a reviewed build, verify its signature and publish its SHA256. Keep private keys outside the repository. Marketplace submissions use the [official contribution process](https://github.com/langgenius/dify-plugins#publishing-to-dify-marketplace).

The manifest uses the accepted `utilities` tag for compatibility with Dify Plugin CLI 0.6.17, which rejects the newer `llm` and `model_provider` tags. Re-evaluate the tag when the deployment and CLI both support the new vocabulary.
