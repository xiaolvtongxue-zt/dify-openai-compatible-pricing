# OpenAI 兼容模型计价

为 Dify 的每个 OpenAI 兼容大语言模型设置输入和输出单价，单位为**元/百万 Token**。插件通过 Dify SDK 记录费用，适用于自部署推理服务及兼容网关。

[源码](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing) · [安装包](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/releases) · [问题反馈](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues) · [隐私政策](../PRIVACY.md)

## 安装

在 Dify 插件管理中选择从 GitHub 安装，填写 `https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing`，选择发布版本和 `.difypkg` 文件。也可以从 Releases 下载同一个安装包，选择本地文件安装。请勿上传源码 ZIP。

开启强制验签的自托管实例需要管理员先核实发布公钥指纹，并按 [Dify 官方第三方签名指南](https://docs.dify.ai/en/develop-plugin/publishing/standards/third-party-signature-verification) 配置信任。GitHub 发布不代表已经通过市场审核。

## 配置与核对

1. 在模型供应商列表选择「OpenAI 兼容模型计价」，添加 LLM。填写模型 ID、插件运行环境可达的 Base URL 及端点要求的 API Key。请使用可信 HTTPS 服务，避免在 URL 中写凭据。
2. 按服务能力选择接口、思考模式和工具调用等设置。Chat Completions 建议开启「流式中包含用量」。连接验证可能产生少量 Token。
3. 输入和输出单价均按每百万 Token 填写。例如输入 `2.5`、输出 `10`，使用 1,000 个输入 Token 和 100 个输出 Token 时，费用为 0.0035 元。
4. 两项留空时沿用原版未计价行为，免费的一项填 `0`。只填一项、负数和非法小数会被拒绝。调价时直接编辑模型配置。
5. 在应用中选用本供应商的模型，检查 LLM 节点用量。查看监测累计值时使用已发布的应用或 API。界面货币符号由 Dify 决定。

插件没有预置模型或内置价目表，也不发送额外查价请求。金额来自用量乘以配置单价，不会重复累加服务端金额。缺少完整分项时上游可能估算 Token，不能据此核实供应商真实扣款。费用字段只用于 LLM，其他模型类型沿用官方行为。

这是独立的社区供应商。原版插件可同时保留，原有连接和工作流引用不会自动迁入。首次使用请重新绑定凭据并在应用中选择对应模型。

## 网络访问

模型请求发往配置的 API Base URL。表单要求填写该地址。若调用方绕过表单且完全没有提供地址字段，原版语音转文字客户端会默认使用 `api.openai.com`。计价代码只在本地计算，不发起网络请求。

## 维护与反馈

可复现的问题可提交到 [GitHub Issues](https://github.com/xiaolvtongxue-zt/dify-openai-compatible-pricing/issues)。邮件联系请优先使用 [2240560729@qq.com](mailto:2240560729@qq.com)，备用邮箱为 [lvzexin@jobzt.cn](mailto:lvzexin@jobzt.cn)。提交前请移除密钥、私有提示词和客户数据。
