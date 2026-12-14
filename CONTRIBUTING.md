# Development

Use Python 3.12 and the [Dify Plugin CLI](https://docs.dify.ai/en/develop-plugin/getting-started/cli). The source tree is the plugin root. Use a separate build directory for artifacts.

## Test and package

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -B -c 'import dify_plugin, pytest; raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "tests"]))'
dify plugin package . -o ../openai_compatible_pricing-0.2.0.difypkg
python tools/check_package.py ../openai_compatible_pricing-0.2.0.difypkg
```

On Windows, activate the environment with `.\.venv\Scripts\Activate.ps1`. Importing the SDK before pytest ensures that gevent initializes before HTTP clients. The tests use synthetic responses and require no API keys.

Test the packaged provider against a trusted endpoint before publishing. Check an ordinary and a streaming request, a free model and a model with no rates. Inspect token counts and per-direction amounts on the final usage record. Some providers omit streaming usage and require a local estimate.

## Refresh the official runtime

The original runtime modules are tracked verbatim. Keep local changes in `models/pricing.py`, `models/llm/priced_llm.py` and `tools/pricing_fields.yaml`. The generated provider YAML is also tracked so release packages require no generation step.

1. Download the [official provider](https://marketplace.dify.ai/plugin/langgenius/openai_api_compatible) package. Verify its official signature, review the runtime and dependency changes, then update `tools/upstream.json` with the approved version and archive SHA256.
2. Run `python tools/refresh.py /path/to/official.difypkg`. Use `--cli` to specify the CLI and `--check` to compare without writing. The script checks identity, signature, digest, key entry points, SDK version and saved-field compatibility.
3. Review the diff. Check for any newly required runtime files, pricing functionality, permission changes or streaming usage behavior. Run the official upstream tests alongside the pricing suite.
4. Keep the existing author, plugin name, provider ID and price field names. Bump the plugin version, update release notes and attribution, then repeat the package checks. Never commit credentials or private deployment data.

## Release

Use a versioned GitHub release with a single installable `.difypkg` asset. Administrators using third-party verification need a trusted public key. Follow [Dify signing instructions](https://docs.dify.ai/en/develop-plugin/publishing/standards/third-party-signature-verification). Only sign a reviewed build, verify its signature and publish its SHA256. Keep private keys outside the repository. Marketplace submissions use the [official contribution process](https://github.com/langgenius/dify-plugins#publishing-to-dify-marketplace).

The manifest uses the accepted `utilities` tag for compatibility with Dify Plugin CLI 0.6.17, which rejects the newer `llm` and `model_provider` tags. Re-evaluate the tag when the deployment and CLI both support the new vocabulary.
