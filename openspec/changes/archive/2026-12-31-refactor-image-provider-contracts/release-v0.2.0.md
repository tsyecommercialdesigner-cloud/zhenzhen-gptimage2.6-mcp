# v0.2.0 发布与现场验收

2026-12-31 完成。以下记录区分 GitHub 候选、正式附件和本机实际安装。规划文档中的旧版现状与各轮授权只适用于对应阶段。

<a id="integration"></a>
## 8.1 分支集成

[功能 PR #29](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/29) 进入 dev 后，[#30](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/30) 经过同步和慢响应测试修复进入 main。第四层首次在启动端到端测试时失败，PowerShell 将单个脚本路径按字符传参。[#33](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/33) 和 [#34](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/34) 修复并验证两条启动路径。第二次第四层通过端到端，但全量回归有 20 项失败。历史测试依赖未随新版发行的旧模块、分发版本和协议 1 控制端。通过测试夹具隔离子进程、固定 v0.1.9 控制端和版本信息，保留原有 92 条断言和发行包边界。同组用例由 18 通过、20 失败变为 38 通过。

| 最终候选 | 证据与结论 |
|---|---|
| [#36 → dev](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/36) | [第二层 52928467387](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/actions/runs/52928467387) 通过 93 项单元、77 项组件。 |
| [#37 dev → main](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/37) | 包含 #35 的证据规范与 #36 的测试修复。[第三层 52928787505](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/actions/runs/52928787505) 第 1 次尝试通过 429 项契约、167 项集成。 |
| 合并核对 | 保护要求的 quality 成功，无未解决评审讨论，普通合并。基线 `0846658b50ec2d82f23d70d9d82c33c74b8f8371`，源 `486516408bdc020a9262b6b12ef11b2f60075615`。临时合并 `cd8d07ab4c537799682319066680a3aac815724b` 与实际合并、源提交的文件树均为 `af952b6ba20d4d25f5022943d157a3bb12133a70`。 |

<a id="release"></a>
## 8.3 第四层与正式发布

[第四层 52929525241](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/actions/runs/52929525241) 按独立授权验证合并历史、第三层证据和候选版本。默认令牌权限 6 项、端到端 5 项、全量回归 871 项通过。Windows 按既有规则排除 1 项 POSIX 权限用例。L3 覆盖隔离安装、移除下载件后的损坏修复、卸载保留数据、旧库升级及离线回退。与[阶段 B 本地验证](p6.md#phase-b)分别记录。验收前后文件摘要一致。

另获授权后于 08:41:29 UTC 发布 [v0.2.0 正式版](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tag/v0.2.0)，实际合并与标签均指向 [`9a21add5e3d0becc8768d739382ddc0d86eaff8e`](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/commit/9a21add5e3d0becc8768d739382ddc0d86eaff8e)。使用第四层原件 `verified-v0.2.0-52929525241-1`，归档 SHA-256 为 `0a534a359cbcae51415775416d89dd03fb57e65fefe0b80816a1f609ebbae242`。核对正式页的源码包、Wheel、Windows x64 EXE 和 [SHA256SUMS](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/download/v0.2.0/SHA256SUMS) 共四件。EXE 免登录下载、第四层原件及保留的维护程序 SHA-256 一致，为 `b4ed59c239a7d282d403f0d797fbfde22e4a0e3480a6c7efc36eaef1353fdc53`。

### 本机升级

先用独立副本演练，原库中的绝对路径仍指向原安装，副本深检因目录边界拒绝 82 条路径。用原目录核验通过，未改写路径或放宽校验。停写并备份原程序、配置、数据库和文件后，按维护者确认的路径将 v0.1.7 过渡至 v0.1.9，再由正式 EXE 原地升级到 v0.2.0。数据库依次为 v3、v4、v5。安装回执为 `ready`，配置有效，深度检查 82 份原件、0 失败。升级前后 102 条任务的标识、状态、尝试次数及幂等键一致。82 条原件记录、模板及 501 份文件的基线比对通过。保留 1 条待恢复记录和原有环境配置。

<a id="desktop"></a>
## 8.16 Codex Desktop 正式会话

- Windows x64，Codex Desktop 26.1218.14179.0。用户级 TOML 沿用旧服务别名 `zhenzhen-gptimage2-6` 和原共享数据目录，仅切换解释器及启动参数。核对正式应用进程和共享后台。验收期间另出现 `list_providers` 工具允许记录。工具权限与上传、收费授权分开，业务确认的允许和拒绝沿用[隔离实测](desktop.md#codex-816)。
- 实际会话按自然语言调用 `list_providers`、`get_capabilities`、`get_task`、`get_image`、`export_image`。两家供应商均已配置。待恢复任务返回 `recovery_pending`、禁止重提，未执行恢复或结案。对单图任务试用索引 1 后，根据 `available_indices=[0]` 改为 0，成功取得 JPEG 预览。
- 用户展开工具仅看到文字或路径，Agent 可识别图片内容块。导出的 1024 × 1024 PNG 为 1,910,407 字节，独立解码、逐字节及 SHA-256 比对均通过。回复中以 Markdown 嵌入本地原件后，用户确认验收会话和原会话均可直接显示。

<a id="closure"></a>
## 8.17 放行、限制与清理

- P0 和 P1。前两次第四层失败期间未放行，修复后重新通过第二至第四层。核准范围内无遗留阻断项。保留[实际支持矩阵及未测边界](p6.md#current-84)，不据此开放其他组合。
- P2。越界索引仍可能返回笼统的 `ARTIFACT_UNAVAILABLE`，先查可用索引。工具内嵌显示有差异，按已验证方式导出并在回复嵌图。两项均有安全操作路径，列为后续诊断及展示改进。
- 未测范围。EXE 未签名，按组织策略核验来源，未验证普通用户浏览器的 SmartScreen 交互。正式现场未新增上传、估价或生成，未实测付费授权。Claude 和 DeepSeek 未做本版现场验收，旧入口切换前保持停用。真实上传限流 429 正文仍待自然采集。
- 本地保留受限配置及升级备份、维护程序、原件、验收导出副本和脱敏验证依据。清除隔离升级副本、临时工作树及测试配置。正式安装和用户历史不清理。按正式标签回填本地 README 和 MANUAL，手册示例校验通过，实施副本及原始数据不入库。
- 在仓库根目录运行 `scripts/check-api-evidence.ps1 -Change refactor-image-provider-contracts`，分别指定 `-Phase acceptance` 与 `-Phase archive`，两项均通过 31 个案例。按[回流登记](api-evidence.json)保留处置和证据边界，未新增跨仓发送。

## 归档复核

[PR #38](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/38) 将 210 项任务的完成记录及 13 份主规范合入 dev，合并提交为 `3dd4cf735f2e498419793dafa6a46722749bd10f`。[归档检查](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/actions/runs/52936355497) 通过 93 项单元和 77 项组件测试。另在本地核对 31 个 API 证据案例和 249 个相对链接及锚点。归档沿用 v0.2.0 的发行证据，不改变发布标签或附件。
