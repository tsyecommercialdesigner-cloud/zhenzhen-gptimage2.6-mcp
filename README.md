# zhenzhen-imagegen-mcp

本地 stdio MCP Server，为支持 MCP 的 Agent 提供电商图像生成、任务查询、本地保存和提示词模板。v0.2.0 开发版默认使用 apiSeedanceNz（`ZHENZHEN_IMAGE_API_KEY`），保留 aiT8starOrg 的六个型号及旧密钥，服务之间不会自动改投。调用生成接口可能收费。GIF 原件保留动画，SVG 原件保留矢量内容；各格式的已验证范围见[手册](MANUAL.md)。

Windows x64 使用[单文件安装与维护手册](MANUAL.md)，新目录为 `D:\MCP\zhenzhen-imagegen-mcp`。v0.2.0 尚未发布，正式发行前继续使用 [v0.1.9 安装说明](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/blob/v0.1.9/MANUAL.md)。已有安装保留原路径、配置与 Host 别名。

维护者可查阅[源码兼容流程](docs/imagegen-setup.md)和[离线维护设计](installer/README.md)。

完整说明：[MANUAL.md](MANUAL.md)；正式版：[v0.1.9](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tag/v0.1.9)；发行入口：[GitHub Releases](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases)。

共享本地后台允许多个 stdio 接入进程使用同一数据目录；三个 Desktop 的实际验收范围见[共享后台验收记录](docs/shared-backend-validation.md)。

v0.1.9 对应提交 `1949c231e364ce0d5e90a519ae39583bf3b1da5c`。尺寸提醒及结案原件找回已通过开发工作树的三 Host 隔离验收，正式安装及升级会话尚待复验。
