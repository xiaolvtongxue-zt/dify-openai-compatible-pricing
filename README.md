# OpenAI-Compatible Pricing for Dify

Set separate **RMB prices per million input and output tokens** for each OpenAI-compatible LLM in Dify. The provider uses Dify's native usage accounting. It works with self-hosted inference servers and compatible gateways that report token usage.

[Simplified Chinese](readme/README_zh_Hans.md) · [Releases](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases) · [Source](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing) · [Support](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) · [Privacy](PRIVACY.md)

## Install

1. In Dify, open **Plugins → Install Plugin → GitHub**. Enter `https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing` and choose the release and its `.difypkg` asset.
2. For local installation, download the same `.difypkg` from Releases and choose **Local File**. A GitHub source ZIP is not an installable Dify package.
3. If your deployment requires trusted signatures, ask the administrator to verify the release key and follow [Dify's third-party signature instructions](https://docs.dify.ai/en/develop-plugin/publishing/standards/third-party-signature-verification). A GitHub release does not confer Marketplace approval. The release key fingerprint is listed in the release notes.

## Configure a model

1. In **Settings → Model Provider**, select **OpenAI-Compatible Pricing** and add an **LLM**.
2. Enter your model ID, an API base URL such as `https://inference.example.com/v1` and the API key required by your endpoint. The Dify plugin runtime must be able to reach this address. Use a trusted HTTPS endpoint. Keep credentials out of URLs.
3. Select the API mode, token limits and capabilities supported by the endpoint. For Chat Completions, keep **Include Usage in Stream** enabled if supported.
4. Set both optional price fields. Enter the rates as quoted per million tokens without changing the unit. Save and validate the model. Validation can send a short test request.
5. Choose this provider and model in your app. Run a test and inspect the LLM node's usage. For application totals, use a published chat or API call.

| Field | Example | Meaning |
| --- | ---: | --- |
| Input price (RMB per million tokens) | 2.5 | Cost per 1,000,000 prompt tokens |
| Output price (RMB per million tokens) | 10 | Cost per 1,000,000 completion tokens |

A request with 1,000 input and 100 output tokens at these rates costs **0.0035 RMB**. The SDK rounds each component before summing. With SDK 0.10.2 the precision is seven decimal places.

- Leave **both** fields blank to keep the upstream unpriced behavior. Enter `0` for a free input or output direction. The validator rejects partial pairs, negative rates and non-decimal text.
- Rates belong to the saved model configuration. Change them in Dify without rebuilding. The plugin has no bundled prices, model catalog, routing rules or currency conversion.
- Reported token counts drive cost. Provider-supplied monetary totals are never added again. For Responses streams the plugin uses complete counts from the terminal event when present. Missing counts may cause the original provider to estimate usage.
- These amounts are estimates for usage reports only. Updated rates apply to new requests. Dify controls currency labels and rounding in its UI.
- Price fields apply only to LLMs. The upstream embedding, rerank, speech-to-text and text-to-speech interfaces remain available.

## Network access

The model configuration determines the destination host at runtime. The setup form requires an API base URL. The upstream speech-to-text client defaults to `api.openai.com` when the URL key is absent. The pricing code runs locally and makes no network requests.

## Compatibility and maintenance

This independent community provider extends [OpenAI-API-compatible](https://github.com/langgenius/dify-official-plugins/tree/main/models/openai_api_compatible) 0.0.89 using a small LLM subclass. The original provider can remain installed. Its saved credentials and workflow bindings are separate. To migrate, create a new model here, bind the API key in Dify, then select the new provider in the app.

The runtime uses Python 3.12 and Dify Plugin SDK 0.10.2. See [maintenance and test instructions](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/blob/main/CONTRIBUTING.md), [release history](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases) and [Apache 2.0 license](LICENSE).

## Support

Open a [GitHub issue](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) for reproducible bugs. For direct support, contact [2240560729@qq.com](mailto:2240560729@qq.com) first. The backup address is [lvzexin@jobzt.cn](mailto:lvzexin@jobzt.cn). Remove credentials, private prompts and customer data from reports.
