# zhenzhen-imagegen-mcp

本地 stdio MCP Server，为支持 MCP 的 Agent 提供电商图像生成、任务查询、本地保存和提示词模板。v0.2.1 默认使用 apiSeedanceNz（`ZHENZHEN_IMAGE_API_KEY`），保留 aiT8starOrg 的六个型号及旧密钥，服务之间不会自动改投。调用生成接口可能收费。GIF 原件保留动画，SVG 原件保留矢量内容；各格式的已验证范围见[手册](MANUAL.md)。

Windows x64 使用[单文件安装与维护手册](MANUAL.md)，新目录为 `D:\MCP\zhenzhen-imagegen-mcp`。[v0.2.1 发行页](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tag/v0.2.1) 公开并标为正式版后即可下载。未正式发布时请查看[现有正式版本](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/latest)。v0.2.0 EXE 安装暂不支持原地升级，请保留原目录和数据。

维护者可查阅[源码兼容流程](docs/imagegen-setup.md)和[离线维护设计](installer/README.md)。

共享本地后台允许多个 stdio 接入进程使用同一数据目录。历史环境与验证范围见[共享后台验收记录](docs/shared-backend-validation.md)。
