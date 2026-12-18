# Changelog

## 0.3.1 — 2026-12-18

- Adopt OpenAI-API-compatible 0.0.90, including the OpenAI client timeout change and updated dependencies. Retain Dify Plugin SDK 0.10.2, the provider ID and all saved pricing fields.
- **Compatibility change for Responses gateways.** A stream must send `response.completed`. Failed, incomplete, cancelled and unterminated streams now report an error with no final usage or tool calls. Non-streaming responses with an error or an explicit unsuccessful status are also rejected.
- Preserve direct answers, JSON and fenced examples when thinking is enabled. Restore an omitted opening tag only for a standalone closing line outside code fences. Explicit reasoning streams immediately. Ambiguous untagged output can wait until the stream ends.
- Add regression tests through the registered provider and an SDK loopback test for completion, billing, tool calls and plain chat output.

## 0.3.0 — 2026-12-14

- Add optional rates for all four additional model types and retain existing LLM settings.
- Use native embedding usage for ordinary and multimodal batches. Count reported tokens once and replace endpoint amounts when a local rate is set.
- Meter reranking by tokens or successful requests, transcription by audio minutes or input and output tokens, and synthesis by input characters. These three SDK results lack usage fields. Costs go to plugin logs.
- Report missing usage, reject conflicting rates and skip failed or interrupted speech streams. Keep the existing provider ID, permissions and runtime dependencies.
- Add repeatable upstream usage hooks, per-type form checks and a loopback smoke test.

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
