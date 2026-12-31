# 第 7 组开发版接入与验收

本轮使用 0.2.0 开发候选，未发布或升级正式安装。三端分别接入临时 stdio 服务 `zhenzhen-p5-preview`，使用独立数据库、合成原件和离线替身。两个供应商均配置测试占位值，服务发现显示默认 apiSeedanceNz，查询型号 zhenzhen-image-g-v2.6-flare。该结果不能证明远端凭据有效。未发起真实生成、上传或估价。

## 三端实际会话（6.22、7.1、7.6、7.9）

三个会话均成功调用 list_providers、get_model_info、list_tasks、wait_image_tasks，按 UUID 读取 4 个已完成任务。透明 PNG 内容为蓝圆和黄色方块，实际 796×1024，尺寸偏差不阻断。GIF 为 2 帧，每帧 200 ms，仅预览首帧。SVG 未启用栅格化，返回元数据及 PREVIEW_UNAVAILABLE，原件可导出。双图组每次仅返回一张预览。关闭预览、编码预算、可选 SVG 渲染回调与索引回退另以离线测试核对。

| Host | 会话返回与可见内容 | 本机落盘 | 实际打开 |
| --- | --- | --- | --- |
| Claude Desktop Cowork | 5 次 get_image，4 次有图片块，双图组另取索引 1。会话可识别图形及首帧限制 | 5/5 摘要相符 | 导出目录未挂载，未证明 Cowork 能直接打开副本 |
| DeepSeek Harness Desktop | 4 次 get_image，3 次有图片块，双图组取默认项 | 5/5 摘要相符 | 实际打开 single.png，侧栏可见透明底图形 |
| Codex Desktop 独立会话 | 5 次 get_image，4 次有图片块。能区分两张方块的透明度，SVG 仅元数据 | 5/5 摘要相符 | 会话返回本地链接和图片描述，未独立核实用户屏幕或打开副本 |

各端分别调用 export_image 导出单图，export_images 导出双图组，export_artifacts 导出 GIF 和 SVG。按每端原件与副本完整 SHA-256 多重集比对，均一致。供定位的摘要前缀为 1ecac3eb、65983668、d432df90、f04a08a5、f170cff5。透明 PNG 6787 字节，GIF 167 字节，SVG 78 字节。路径拒绝另在隔离工具测试中验证，无法映射的沙箱相对路径返回 HOST_PATH_UNMAPPED，目标卷空间不足停止复制。服务端复制成功与 Host 的文件访问能力分开判定。

Cowork 初次多进程接入发生占用冲突，改由隔离共享后台接入后复验。DeepSeek 首次会话模型认证失败，恢复后通过，使用早期独立样本目录。开发 Host 使用测试启动器，Windows WMI 另以隔离安装验证。三端原配置均为 stdio，Codex 和 Cowork 无该服务的显式代理覆盖，DSH 的 NO_PROXY 和 no_proxy 均含 localhost、127.0.0.1、::1，不含 [::1]。保留此兼容配置。带括号的错误输入以代理策略测试复现，未读取或记录真实代理凭据。

## 自动化与安装证据

- 使用 Python 3.12.14 隔离环境运行 `python -m pytest -p no:cacheprovider -q tests/unit tests/contract tests/test_shared_stdio_integration.py tests/test_mcp_backend.py::test_stdio_real_entrypoint_with_local_key`，512 项通过。两条依赖弃用提示。目标卷判断补充后，desktop、artifact_pipeline 和 architecture 合计 93 项通过。后续调整警告明细回传和取图费用字段投影，desktop 与 architecture 定向复验 30 项通过。Ruff 检查和格式、Pyright 通过。
- tests/contract/test_desktop.py 通过真实 stdio 验证 30 个工具、23 个型号、11 个资源（含 4 个旧 URI）、型号资源读取、Prompt 和禁用资源回退。对照契约回放、编码和漂移测试。旧库确认验证候选摘要、拒绝、批准及重复调用，正常静态图保留原始尺寸。
- 双入口同时连接，status --json 读取同一后台的两个接入客户端。模拟等待超时和取消后沿用原任务，单次提交。模拟单次确认两项、拒绝估价上传、禁止伪造授权、未知任务结案后独立确认释放占用。数据库、日志、远端、调度与组合阶段注入失败，退出后可重新取得锁。配合第 5 组停止宽限期测试和第 6 组恢复、保留与部分交付测试。
- 离线 CLI 覆盖五个只读命令、无密钥、无数据库、未来数据库版本、九类诊断、显式报告与深度摘要检查。运行状态禁止目录扫描，错误与跳过分列。日志覆盖双服务、全型号、轮转和敏感值拦截。WMI 模拟失败验证环境白名单、错误脱敏和 COM 释放。回环 IPC 验证身份、帧限制和一次性本机确认挑战。
- uv 离线锁检查、构建 sdist 和 wheel、scripts/ci/packages.py inspect、隔离安装及新旧 CLI 同时查询通过。二者均报告 0.2.0，复用一个实例和原件。根手册与 docs/imagegen-setup.md 的 check-manual.ps1 通过。新安装示例与现行正式版步骤分开，未执行正式发布验收。

## 首轮预览验收收尾

三端已移除本次临时服务，Codex 同时移除自动生成的 8 项临时工具权限。逐份解析校验其他字段未变，正式服务保留。确认没有关联进程后，已清除本轮专用环境、配置片段、测试目录中的符号链接、预置样本和导出副本。临时会话中的本地文件链接随清理失效。仅保留上述脱敏结论。

## 7.1 与 7.24 追加验收

三端均在核对生效配置后使用独立的 `zhenzhen-p5-confirm`、本地 SQLite 和合成 PNG。只向 Agent 开放查询和固定合成素材的估价路径。后台用 HTTPX MockTransport 模拟提交、轮询、下载、上传及估价。真实 Desktop 会话模型与 MCP 绘图供应商分开，未向绘图供应商发送请求。

各会话用 list_tasks 取得两个本地慢任务的 UUID。首次 wait_image_tasks 等待 1 秒，均返回 wait_timeout=true、两个 running。替身随后解除阻塞。各端按 next_action 沿用同组 UUID 续查，超时参数改为 30 秒，均返回 wait_timeout=false、两个 succeeded。首轮工具发现、预览和导出证据沿用上表。

| Desktop | 客户端初始化声明 | 上传前确认及副作用 |
| --- | --- | --- |
| Codex | 2025-06-18，声明 form、url | 首轮业务确认两次均允许，只有一次模拟上传，第二次复用链接。独立拒绝补测返回 AUTHORIZATION_REQUIRED，未签发本机计划，未增加上传或估价 |
| Claude Cowork | 2025-11-25，未声明 elicitation | 两次估价各收到独立计划。本机交互终端第一次拒绝，第二次批准。拒绝无上传，批准后一次模拟上传及一次估价 |
| DeepSeek Harness | 2025-11-25，未声明 elicitation | 同样走本机确认。修复后第一次拒绝无上传，第二次批准后一次模拟上传及一次估价 |

Host 的工具使用权限与业务授权分别记录。上述版本来自客户端握手，不能推断其他版本或客户端支持相同能力。本机确认命令只回执确认结果，原 Host 调用已返回待确认。后续执行结果由隔离后台日志及替身计数核对。

### 故障、修复与复验

- DeepSeek 首轮本机批准后没有上传。原估价网络预算在用户作决定之前起算，60 秒早于 300 秒确认窗口耗尽。现在授权后再开始网络计时，并复核 URL 时效。测试用时钟模拟等待 70 秒。本机拒绝时立即终结对应计划，旧挑战无法再次批准。
- 切换隔离后台时，长期保持的 stdio 连接阻塞旧实例退出，部分调用在业务确认前返回 SERVICE_UNAVAILABLE。确认旧实例停止监听后仅结束残留的测试后台，修复连接释放次序后复测。保留接入进程并重启 DeepSeek 测试后台，实例、令牌和身份均变化，旧计划及挑战被拒绝，新实例正常退出。未对正式服务执行重启或迁移。
- 定向执行 `python -m pytest -q tests/contract/test_desktop.py tests/contract/test_network_policy.py tests/contract/test_scheduling.py tests/unit/test_architecture.py tests/test_shared_stdio_integration.py`，109 项通过，2 条依赖弃用提醒。包括错误身份、旧令牌、长连接退出、拒绝后重放、WMI 环境白名单与失败释放。涉及文件的 Ruff 和 Pyright 通过。三端本次使用隔离启动器，WMI 实际启动沿用首轮安装测试，未将桌面测试记作正式发行验收。
- 临时服务及其工具授权字段已从三端配置移除，解析后对照其他配置未变。确认正式条目仍存在、没有测试进程后，清除了本轮独占虚拟环境、测试代码、原件、数据库、日志与临时计划。

<a id="codex-816"></a>
## 8.16 Codex Desktop 隔离验收（2026-12-31）

Windows 上使用 Codex Desktop 26.1218.14179.0 新会话。项目 .codex/config.toml 临时增加 zhenzhen-p6-816，由项目虚拟环境运行隔离启动器。开发版 zhenzhen-imagegen-mcp 0.2.0 通过 FastMCP stdio 和带令牌的本机 IPC 连接独立共享后台，使用独立 SQLite v5、测试凭据、受限工具和导出目录。供应商请求与下载均由 MockTransport 接管。保留原服务，旧验证进程仍报告 NB2 Lite 仅单图，本次仅以新会话实际返回为据。

| 核验项 | 会话与独立复核结果 |
|---|---|
| 连接与发现 | 运行状态可读，list_providers 返回 17 + 6 个型号。get_capabilities 和 get_model_info 给出 NB2 Lite 双图参数 n=2、16:9、1k，省略质量与格式。低价 G 2.6 GIF 仅支持纯文字 1k，不开放帧控制。 |
| 自然语言传参与纠错 | 按验收指令先给 GIF 估价传入占位参考 URL，收到 INVALID_ARGUMENT 指向 references，未进入上传或估价。再按指令保留“蓝球跳动”，去掉参考图，使用 auto、1k，得到一次模拟报价 ¥0.04。这里只证明按提示纠错，未测试自主删改用户输入。 |
| 授权 | 沿用上文 7.24 的 Codex 业务确认允许、复用和拒绝记录。本轮只使用工具权限，不新增业务授权或结案操作。会话阶段模拟生成和上传均为零，未访问真实供应商。 |
| 查询与恢复 | list_tasks、get_task 定位 A3 和 B2 回放记录。B2 预置下载中断 DOWNLOAD_PROXY_INTERRUPTED，初始 recovery_pending。recover_task 和 wait_image_tasks（30 秒）复用原任务取件。两任务均 succeeded，尝试各 1 次，远端模拟状态 completed，轮询错误为空、连续失败次数为 0。空闲容量 20，生成槽占用 0/6，无待恢复或未知任务。 |
| 预览与导出 | get_image 按 A3 索引 0、1 和 B2 索引 0 返回三个图片块。Agent 区分出茶壶下的折布、木桌及蓝杯右侧把手。export_images 和 export_image 返回 file_verified、content_identical 为真，host_access_verified 为空。逐份重开并按顺序对比真实原件，两个 1376×768 JPEG 和一个 2048×2048 PNG 的 SHA-256 全部一致。未获用户屏幕显示确认。 |

### MIME 提示与 6.6 修复复验

双图回放出现 MIME_MISMATCH。模拟下载未提供 Content-Type，下载器记录空值，原件处理将其归为 other，检查器按声明类型不符发出警告。三份相同字节用 other 均复现，改传正确的 image/jpeg 或 image/png 后均无警告。后续应区分缺失与明确冲突并补回归。当时导出不受影响，无证据表明真实供应商声明错误。

后续已在下载入口修复。缺失、空值、仅含参数均记录为 null，带参数和大小写差异的 PNG 正确识别。JPEG 或其他明确类型与 PNG 冲突仍告警。六组同时断言实测 PNG、完整交付及尺寸提醒保留。修复前四组失败、两组通过。修复后离线执行 pytest -q -p no:cacheprovider tests/contract/test_artifact_pipeline.py tests/contract/test_network_policy.py，97 项通过，修改的两个 Python 文件通过 Ruff 检查及格式复核。未重跑 Desktop 或请求真实供应商，历史 other 不作追溯修改。

### 收尾与范围

移除临时服务及自动产生的 12 个工具权限条目，项目配置 SHA-256 恢复原值，用户级配置无测试别名。接入进程和隔离后台退出后删除专用启动器、数据库、日志和导出副本，保留[原始验收证据索引](p6.md#current-84)。会话中的临时导出路径已失效。8.16 隔离部分通过，发行后的[正式会话复验](release-v0.2.0.md#desktop)已完成，工具图片块与用户界面展示分列。
