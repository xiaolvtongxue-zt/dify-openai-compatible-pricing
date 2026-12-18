# OpenAI 兼容模型计价

在 Dify 中为每个兼容 OpenAI 接口的模型设置人民币单价。0.3.0 起支持 LLM、Text Embedding、Rerank、Speech2text 和 TTS。

[源码](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing) · [安装包](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases) · [问题反馈](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) · [隐私政策](../PRIVACY.md)

## 安装

在 [Dify 官方市场](https://marketplace.dify.ai/plugin/xiaolvtongxue-zt/openai_compatible_pricing)查找「OpenAI 兼容模型计价」。如需下列修复，请确认版本达到 0.3.1 后安装或升级。原有供应商标识及各类单价字段保持不变。

需要官方签名的实例可下载市场提供的安装包，选择「本地文件」安装。GitHub Releases 中的 .difypkg 使用社区签名，适用于已经[信任第三方公钥](https://docs.dify.ai/en/develop-plugin/publishing/standards/third-party-signature-verification)的环境。请保留签名校验。

## 升级至 0.3.1

本版采用 OpenAI-API-compatible 0.0.90 的依赖及超时配置，保留 Dify SDK 0.10.2。

- **Responses API** 的流式网关需要发送 `response.completed`。只有 `[DONE]` 或直接断开会报错。失败、未完成、取消或缺少结束事件时，已经输出的部分文本可能仍然可见，插件不会交付工具调用、正常结束标记或最终费用。非流式响应如果明确失败或未完成也会报错。服务商仍可能对部分生成收费，请以实际账单为准。
- **Chat Completions** 在开启思考后仍可直接输出普通答案或 JSON。只有在代码块外发现独占一行的 `</think>` 时才补起始标签。明确的推理内容即时输出。没有明确标记时，插件可能需要等到流结束才能判断，首字显示会延迟。

## 配置与核对

1. 在模型供应商列表选择「OpenAI 兼容模型计价」，添加或编辑模型，选择模型类型。填写模型 ID、插件运行环境可达的 Base URL 及端点要求的 API Key。请使用可信 HTTPS 服务，避免在 URL 中写凭据。
2. 按服务能力选择接口、思考模式和工具调用等设置。Chat Completions 建议开启「流式中包含用量」。连接验证可能产生少量 Token。
3. 填写对应单价。所有单价留空时沿用原版行为，免费填 **0**。每个模型只选一种计价方式。按输入和输出分别计价时需填齐两项。调价只影响新请求。
4. 保存验证后，在应用、知识库或语音设置里选择对应模型。检查 LLM 监测累计值时使用已发布的应用或 API。

| 模型类型 | 单价单位 | 费用记录 |
| --- | --- | --- |
| LLM | 输入和输出分别按元/百万 Token | Dify 原生 LLM 用量 |
| Text Embedding | 元/百万输入 Token | Dify 原生向量用量，合并各批次及多模态用量 |
| Rerank | 元/百万输入 Token 或元/百万次请求 | 插件日志 |
| Speech2text | 元/分钟或输入和输出分别按元/百万 Token | 插件日志 |
| TTS | 元/百万输入字符，含空格 | 音频流完整结束后计一次，写入插件日志 |

例如 LLM 输入单价 **2.5**、输出单价 **10**，使用 1,000 个输入 Token 和 100 个输出 Token 时费用为 **0.0035 元**。重排输入单价 **1.2**，用量 2,000 Token 时为 **0.0024 元**。重排按次计价时，每次 0.0005 元填 **500**，文档数量不影响次数。

Dify SDK 0.10.2 的重排、语音识别和语音合成结果没有原生费用字段。这三类费用可在插件运行日志搜索 **pricing**。日志需要显示 INFO 级别。应用监测页统计范围及货币符号由 Dify 决定。

```text
pricing {"model_type":"rerank","basis":"tokens","currency":"RMB","quantity":"2000","total_price":"0.0024000"}
```

语音识别优先使用接口返回的秒数，也可读取 WAV 时长。按 Token 计费需要完整的输入和输出用量。重排和语音识别缺少用量时记录 **missing_usage**，不生成金额。向量只计入已上报的批次，缺失批次记录 **missing_batch_usage**。LLM 缺少用量时原版可能估算 Token。语音合成按 Unicode 码点数计量，失败、中断或空音频流不生成费用记录。

价格在本地计算，不与服务端金额叠加。费用供估算，实际扣款请核对服务商账单。

这是独立的社区供应商。原版插件可同时保留，原有连接和工作流引用不会自动迁入。首次使用请重新绑定凭据并在应用中选择对应模型。

## 网络访问

模型请求发往配置的 API Base URL。表单要求填写该地址。若调用方绕过表单且完全没有提供地址字段，原版语音转文字客户端会默认使用 `api.openai.com`。计价代码只在本地计算，不发起网络请求。

## 维护与反馈

可复现的问题可提交到 [GitHub Issues](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues)。邮件联系请优先使用 [2240560729@qq.com](mailto:2240560729@qq.com)，备用邮箱为 [lvzexin@jobzt.cn](mailto:lvzexin@jobzt.cn)。提交前请移除密钥、私有提示词和客户数据。
