# 第三轮 C 组实测（2026-12-31）

按[补测方案](round3.md)串行执行，使用开发版独立应用和 SQLite。仅 apiSeedanceNz。授权与实际均为免费估价 2 次、免费素材上传 1 次、生成提交 1 次，增强和生成重发均为零。预估预算 ¥0.50，查询 usage.amount 结算 ¥0.50。未执行 T8 或 SVG 生成。

| 案例 | 证据 | 结果 |
|---|---|---|
| [C1](../../../../refs/api-contracts/gpt-image-2.6-series/examples/c1.json) | G 2.6 Flare，SVG 1536×1024，gpt-5.4-mini，纯文本 | HTTP 200，estimate_available=false，approximate=true。无有效报价，停止该项。不能判断生成是否可用。 |
| [C2](../../../../refs/api-contracts/nano-banana-3-series/examples/c2.json) | NB3 低价拆层，单张 B.png，2K、num_layers=3 | 固定报价 ¥0.50。提交后约 83 秒观察到 SUCCESS，原任务恢复取件后本地 succeeded。 |

## 原件与计费核对

- 同一自制 B.png（54043 字节）摘要与计划一致。一次上传返回 image、86400 秒。出站校验确认估价与生成使用同一 URL，metadata 仅含 resolution=2K 和 num_layers=3。提交前验证人民币报价和单项上限，逐项使用一次性文件防止重复请求。
- data.data.content.layers 的三个 URL 和 image_urls 逐项同序，zindex 为 0、1、2。初次下载及原代理恢复均出现 DOWNLOAD_PROXY_INTERRUPTED。另获授权后，仅在本轮恢复进程中追加 media.seedance.nz 至 NO_PROXY，保留地址固定和 TLS 验证。仅恢复原任务，未重发生成或更改系统代理。
- get_image 按索引返回三份预览块，export_images 三份导出按序逐字节与原件一致，三个摘要互异。均为 2048×2048 PNG，背景 RGB 605971 字节，两个前景 RGBA 分别 3794565、4521184 字节，Alpha 范围均为 0–255。未测试 Desktop 屏幕展示。
- 隔离库仅一项任务，attempt_count=1，generation_slot_held=0，last_poll_error 为空，poll_failure_count=0，settlement_status=settled，enhancement_enabled=0。本次三层成功不能解释前两次六层超时。1.3 缺真实 429，8.4 其余限制见[矩阵](p6.md#current-84)。

本机证据位于 Git 忽略的 .cache/validation/p6-round3c-20261231/，包括受保护回执、脱敏流水、独立数据库、三份原件和 verified.json。仅公开脱敏示例与结论。

## 8.25–8.28 代理下载兼容复验

初次生成及恢复仍以上文记录为准。后续仅授权通过原代理取回 C2 留存链接。未修改原任务、执行真实估价、上传、提交、供应商任务查询或修改系统配置。

- 修复前本机 HTTP 代理遇到未加方括号的 IPv6 CONNECT 时在隧道响应前断开，两条 IPv4 正常。固定双栈顺序的三次尝试选择索引 0、1、0。原始报文测试在 IPv6 上先失败、IPv4 通过。此证据不追溯断言所有历史断连均同因。
- 修复后通过 HTTPX 0.28.1 的局部 URL 适配，仅在 HTTPS 经代理固定 IPv6 时向 httpcore 1.0.9 提供方括号地址。未增加直接依赖。真实回环代理测试同时核对 CONNECT 行和 Host、非默认端口、隧道内 Host、SNI、证书及敏感头隔离。升级依赖时需保留该回归。
- 在开发版 Downloader 和 Pinned 上并发读取三条原签名链接。仅允许 HTTPS GET 到 media.seedance.nz，断言使用现有本机 Xray 代理，未添加 NO_PROXY，未启用任何生成客户端。索引 0 用受限解析器在全部地址校验后只保留 IPv6，索引 1、2 使用默认双栈策略选中 IPv4。各 1 次 GET，均未跳转。内存逐份核对长度、SHA-256、2048×2048 PNG 解码和颜色模式，全部匹配原有 verified.json。未复制或发布签名链接。此处验证实际下载，不代表再次在 Desktop 运行全任务。
- 离线执行 pytest -q -p no:cacheprovider，范围为 tests/contract 下 test_network_policy.py、test_artifact_pipeline.py、test_scheduling.py、test_desktop.py 和 tests/unit/test_architecture.py。195 通过，2 条 Authlib 弃用提醒。覆盖每件重试上限、并发隔离、DNS 变化及混入私网、直连顺序、阶段诊断和恢复后不重发。原件代理中断时 get_task 保留 phase=materialization，在 download_diagnostic 中返回 phase、address_family、proxy_used、download_attempts，恢复后不再展示旧诊断。
- 九个修改或新增的 Python 文件通过 Ruff 格式及规则、Pyright 1.1.407 检查。专用 pytest 目录已清除，未改 C2 既有证据。
