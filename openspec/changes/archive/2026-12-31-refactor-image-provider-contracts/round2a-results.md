# 第二轮 A 组真实验收

依据[第二轮方案](round2.md)，本轮仅 A 组，最多 7 次生成提交、1 次上传、8 次免费估价，预算 ¥6。禁用增强和生成重发。验收机日期 2026-12-31。原件、脱敏流水与受保护的原始响应保存在 Git 忽略的 `.cache/validation/p6-round2a-20261231/`，Codex 任务位于独立的 `.cache/desktop-validation/`。以下金额均为人民币。

| 编号 | 型号及条件（省略 zhenzhen-image-） | 预估 | 结算 | 观测 |
|---|---|---:|---:|---|
| A1 | g-v2.5-flare low，1:1、1k、PNG、n=2 | 0.064854 | 0.068756 | 两张 1024×1024 PNG |
| A2 | g-v2.6-sunburst medium，1:1、1k、PNG、n=2 | 0.336420 | 0.496526 | 两张 1024×1024 PNG |
| A3 | nb-2-lite，16:9、1k、n=2 | 0.105002 | 0.105000 | 两张 1376×768 JPEG |
| A4 | g-v2.5-sunburst low，1:1、1k、PNG、n=2 | 0.072066 | 0.068756 | 两张 1024×1024 PNG |
| A5 | g-v2.6-flare medium，1:1、1k、PNG、n=2 | 0.430536 | 0.496526 | 两张 1024×1024 PNG |
| A6 | g-v2.6-lowprice，GIF、auto、1k、海报直链 | 0.044 | 未确认 | HTTP 400 invalid_parameter，gif requires text-only generation，无任务 ID。按用户确认预留 0.30，未重试 |
| A7 | nb-3-layer-decomposition-lowprice，2K、6 层、海报直链 | 0.50 | 0 | 本地到期后只读对账，供应商明确生成超时，无图层原件 |
| A8 | g-v2.6-flare，SVG 1536×1024，gpt-5.4-mini | 不可用 | 免费估价 | HTTP 200，estimate_available=false，未提交生成 |

核对出站流水和逐项防重记录，实际 7 次提交、1 次上传、8 次估价，无重发。5 个成功任务共 10 件原件，逐件复核摘要。已确认结算 ¥1.235564，加 A6 风险预留后占用 ¥1.535564。A6 未取得实际结算凭证。B 组未执行。

## 证据及边界

- A1、A2 使用当前 Codex Desktop 会话与开发版 0.2.0 隔离服务。原后台只报告单张，确认无在途任务并备份 SQLite 后，停止仍占用目录的旧进程。验收后台按操作记账并限制重复出站。读取 get_model_info 的 double_example，分别调用 generate_image、get_task、两次 get_image 和 export_images，再查原任务。每项一次估价和一次生成、两个下载和两份导出。索引 0、1 均返回 JPEG 预览块，原件与副本 SHA-256 一致，同组摘要不同。未独立确认用户显示器的渲染。验收后台已退出，标准隔离后台恢复 ready、未完成任务 0。正式服务及 Host 配置未修改。
- A1、A2 的 SQLite 终态均为 SUCCESS，但 last_poll_error 保留 UNKNOWN_STATUS，poll_failure_count 分别为 1、2。仅保留了最终查询回包，不能推断中间状态原文。需要补充状态取证并检查终态诊断清理。原代理策略下未复现首轮下载中断，未设置额外直连例外。
- A3–A5 通过独立供应商采样器各提交一个任务。三个查询均在 data.data.content.image_urls 返回两条不同链接，首项等于 data.result_url 与 data.data.content.image_url。逐件解码、保留原序并核对不同文件摘要。usage.amount 为任务级金额。未据此自动开放新的 MCP 组合。
- A6、A7 共用一次授权上传的自制海报，发送前核对 SHA-256，未复用首轮过期链接。A6 证明估价成功不能替代生成参数校验。现有低价 GIF 参考图规则与真实拒绝冲突，后续应同步修订发现、估价与提交入口，禁止静默丢弃参考图。
- A7 在本地 600 秒截止时进入 unknown，远端 ID 已保存，保留生成占位。仅按原 ID 查询，从提交到观察到 FAILURE 约 697 秒。重新打开隔离应用后，后台续查将任务更新为 failed、REMOTE_GENERATION_TIMEOUT，attempt_count=1，结算 0，生成占位释放。两轮均未获得低价六层结果。
- A8 仅验证免费估价不可用，不推断 SVG 生成是否可用。保留 1.3、8.4、8.15 的未覆盖项，本次不变更生产白名单。

## 8.22–8.24 开发版离线复验

以上记录保留供应商验收当时的结果。以下变更仅在本地验证，没有新的上传、估价、生成或远端查询。按[系列索引](../../../../refs/api-contracts/README.md)查看实测请求和回包。

- 8.22 · A6 的输入符合上游 Schema，实际生成拒绝。开发版统一在读取参考素材前拒绝 GIF 参考图，保留静态编辑和纯文字 GIF。test_lowprice_gif_references_blocked_before_upload 用本地文件、直链分别调用估价、单项和批量，均指出 references，传输计数为零。
- 8.23 · test_terminal_poll_clears_transient_errors 用合成未知状态连续两次触发 UNKNOWN_STATUS，再分别进入成功清单登记和失败终态。两条 SQLite 路径均清空当前错误、归零连续失败，累计轮询为三次，历史 poll_failure 事件及远端失败原因保留。迟到写入被拒绝。没有修改历史验收库或推断未保留的中间状态。
- 8.24 · test_verified_double_requests 逐项对照 A1–A5 的脱敏出站体，覆盖发现、估价与生成，检查其他型号未取得 double_example。test_double_delivery 使用替身验证索引、缺件与导出。双图只允许五组精确参数，保持一个任务、一次生成。
- 额外使用 MockTransport 在独立临时库回放 A3–A5 的本机受保护估价、提交和终态响应，下载替身仅返回留存原件。每组从 get_model_info.double_example 取得参数并替换回样本提示词，估价与提交请求体均与留存出站体一致。每组模拟估价、提交、查询各一次，均 succeeded。export_images 的六份副本按索引与原件逐一比对 SHA-256，6/6 一致。未新增真实 Host 验收或更改正式安装。

### 分层回归

UV_OFFLINE=1 下运行 pwsh -NoProfile -File scripts/ci/main.ps1。初次 5 项失败，定位为双图基线仍列两组，以及两处示例回归沿用旧 GIF 和 Lite 判定。保留四份原始 OpenAPI，更新独立预期后定向 32 项通过。重跑 main.ps1 通过 419 契约、163 集成，按既有 Windows 规则排除 1 项 POSIX 权限测试。scripts/ci/dev.ps1 通过 88 单元、77 组件。两脚本退出码均为 0，合计 747 项通过，定向复验不重复累计。工具链和手册校验通过，Authlib 兼容层仍有弃用警告。11 个改动 Python 文件通过 Ruff 0.16.5 格式与规则检查、Pyright 1.1.407 类型检查。未运行远端 CI 或发行验收。
