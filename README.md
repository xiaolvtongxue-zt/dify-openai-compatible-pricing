# OpenAI-Compatible Pricing for Dify

Configure **RMB prices per model** for LLMs, text embeddings, reranking, speech recognition and speech synthesis in Dify. Works with self-hosted inference servers and OpenAI-compatible gateways.

[Simplified Chinese](readme/README_zh_Hans.md) · [Releases](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases) · [Source](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing) · [Support](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) · [Privacy](PRIVACY.md)

## Install

1. Search for **OpenAI-Compatible Pricing** in [Dify Marketplace](https://marketplace.dify.ai/plugin/xiaolvtongxue-zt/openai_compatible_pricing). For the fixes below, check that the listed version is 0.3.1 or newer. For an existing installation, use **Upgrade**. The provider ID and all rate fields are unchanged.
2. For offline installation on instances requiring official signatures, download the reviewed package from the Marketplace and select **Local File** in Dify.
3. Community builds are available from [GitHub Releases](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases). GitHub installation and local uploads of those assets are subject to [third-party signature trust](https://docs.dify.ai/en/develop-plugin/publishing/standards/third-party-signature-verification). Choose the .difypkg asset. Keep verification enabled.

## Upgrading to 0.3.1

- **Responses API gateways must send `response.completed` for streaming requests.** A bare `[DONE]` or end of stream is insufficient. Failed, incomplete, cancelled and unterminated streams raise an error. Text already streamed may be visible, but the plugin withholds tool calls and emits no successful finish or final cost. Non-streaming results with errors or explicit unsuccessful statuses are rejected too. Providers may still bill for partial generations.
- **Chat Completions** preserves plain answers and JSON when thinking is enabled. The plugin restores a missing opening tag only when it sees a standalone `</think>` outside Markdown code fences. Explicit reasoning streams immediately. If the endpoint returns unmarked text, the first visible output may be delayed until the stream ends.

## Configure a model

1. In **Settings → Model Provider**, select **OpenAI-Compatible Pricing**. Add or edit a model and choose its type.
2. Enter your model ID, an API base URL such as `https://inference.example.com/v1` and the API key required by your endpoint. The Dify plugin runtime must be able to reach this address. Use a trusted HTTPS endpoint. Keep credentials out of URLs.
3. Select the API mode, token limits and capabilities supported by the endpoint. For Chat Completions, keep **Include Usage in Stream** enabled if supported.
4. Enter optional non-negative decimal prices in the displayed units. Leave all fields blank to preserve upstream behavior. Enter 0 for a free rate. Save and validate the model. Validation sends a test request that may consume billable inference units.
5. Choose this provider in your app, knowledge base or speech settings. Run a test and inspect the appropriate result below. For LLM application totals, use a published chat or API call.

## Rates and cost records

| Model type | RMB pricing basis | Where to check |
| --- | --- | --- |
| LLM | Per million input and output tokens, set both | Native LLM usage |
| Text Embedding | Per million input tokens | Native embedding usage across batches, including images with token counts |
| Rerank | Per million input tokens or per million successful requests | Plugin log |
| Speech2text | Per minute of audio or per million input and output tokens | Plugin log |
| TTS | Per million input characters, including whitespace | Plugin log after the full audio stream completes |

For an LLM at **2.5** per million input tokens and **10** per million output tokens, 1,000 input and 100 output tokens cost **0.0035 RMB**. Each direction rounds to seven decimal places before addition. A reranker at **1.2** per million tokens costs **0.0024 RMB** for 2,000 tokens. If priced per request instead, enter **500** for 0.0005 RMB per successful request regardless of document count.

- Choose one billing basis per model. Token pairs require both rates. Changing rates affects future calls. The provider has no built-in price catalog or currency conversion.
- LLM Responses streams use complete terminal counts where available. The upstream LLM may estimate missing counts. Embeddings use the sum of reported tokens and log **missing_batch_usage** for unreported batches. A local price replaces any endpoint amount.
- Recognition uses reported seconds or WAV metadata when available. Transcription token rates require both counts. TTS counts Unicode code points once across all chunks. Failed, empty or cancelled streams produce no final cost event.
- **SDK 0.10.2** returns documents, text or audio for reranking and speech without a native usage field. For these calls look for **pricing** in the plugin runtime logs. Missing usage produces **missing_usage** with no monetary amount. A host that suppresses INFO events may hide those records. Dify controls whether native usage contributes to application totals and which currency symbol it displays.

Example plugin log message for a completed rerank request

```text
pricing {"model_type":"rerank","basis":"tokens","currency":"RMB","quantity":"2000","total_price":"0.0024000"}
```

## Network access

The model configuration determines the destination host at runtime. The setup form requires an API base URL. The upstream speech-to-text client defaults to `api.openai.com` when the URL key is absent. The pricing code runs locally and makes no network requests.

## Compatibility and maintenance

This independent community provider extends [OpenAI-API-compatible](https://github.com/langgenius/dify-official-plugins/tree/dc32904b3d6b8d88b550465b2b2be2b8503e27f2/models/openai_api_compatible) 0.0.90. The original provider can remain installed. Its saved credentials and workflow bindings are separate. To migrate from that provider, create a model here, bind the API key in Dify and select the model in the app.

The runtime uses Python 3.12 and Dify Plugin SDK 0.10.2. See [maintenance and test instructions](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/blob/main/CONTRIBUTING.md), [release history](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases) and [Apache 2.0 license](LICENSE).

## Support

Open a [GitHub issue](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) for reproducible bugs. For direct support, contact [2240560729@qq.com](mailto:2240560729@qq.com) first. The backup address is [lvzexin@jobzt.cn](mailto:lvzexin@jobzt.cn). Remove credentials, private prompts and customer data from reports.
