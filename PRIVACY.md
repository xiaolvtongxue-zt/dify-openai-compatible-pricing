# Privacy policy

Effective 14 December 2026. This policy covers the **OpenAI-Compatible Pricing** community model provider maintained by xiaolvtongxue-zt.

## Data flow

Dify supplies the model configuration, endpoint URL, credentials, prompts, conversation context, optional tool definitions, tool results and attachments needed for the selected model. These may contain personal data. Depending on the model type, processing may include audio, images, videos, documents, text for embeddings or reranking, or speech synthesis input.

The provider forwards the request to the inference service configured by the workspace administrator. Authentication uses the supplied API key or configured headers. Validation may send a test request. Optional features may include user identifiers, app identifiers or custom headers. The endpoint may retrieve media from URLs or use additional services such as web search when those features are enabled. Review your selected service's privacy terms, retention and processing region before enabling it. For the OpenAI service see [OpenAI's privacy policy](https://openai.com/policies/privacy-policy/). Other compatible endpoints have their own policies.

## Rates and usage

The provider estimates costs locally using the configured rates. No external price service is called. LLM and embedding results carry native usage. When rates are enabled, reranking and speech calls can emit INFO logs with model type, billing basis, quantities, currency and estimated cost. Missing counts can produce a status event, including for embedding batches. These events omit request content, model IDs, account identifiers, credentials and URLs. Duration pricing can read WAV metadata from the supplied audio stream. Dify and its operators control storage of settings, conversations, logs and usage records.

## Storage, logs and control

The maintainers operate no backend for this plugin. It has no independent database, analytics service or telemetry endpoint. It does not sell or transmit user data to the maintainers. Dify, the configured provider and their operators control their own logs and retention. Upstream diagnostics may include endpoint URLs, error responses or media URL excerpts. Avoid secrets in URLs and limit access to operational logs.

Use trusted endpoints, follow your organization's data handling requirements and limit optional metadata. To change or remove settings or stored data, contact your Dify workspace administrator and your inference provider. Uninstalling this plugin does not erase their records.

## Contact

Use the [project repository](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) for non-sensitive questions. Do not post credentials, private prompts or personal data in public issues.
