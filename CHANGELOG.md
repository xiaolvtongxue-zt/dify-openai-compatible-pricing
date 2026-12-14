# Changelog

## 0.2.1 — 2026-12-14

- Add the maintainer contact to the manifest and list primary and backup support addresses in both guides.
- Document runtime endpoint selection and declare the upstream speech-to-text fallback domain.
- Check the maintainer contact during packaging. Model settings, pricing and the signing key are unchanged.

## 0.2.0 — 2026-12-14

First public release.

- Add optional input and output rates in RMB per million tokens for each LLM.
- Check that prices are paired non-negative decimals. Accept free models and unpriced configurations.
- Use Dify SDK usage reporting and complete terminal token counts in Responses streams.
- Preserve the five model types and original configuration fields of OpenAI-API-compatible 0.0.89.
- Include English and Simplified Chinese instructions, privacy disclosures, tests and upstream refresh tooling.

This provider has its own identity. Existing model credentials and app bindings must be configured separately.
