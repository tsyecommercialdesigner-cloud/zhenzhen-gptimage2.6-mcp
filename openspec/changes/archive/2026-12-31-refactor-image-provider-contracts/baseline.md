# P0 实施基线

## 1.1 范围与追溯

工作基线 ef5f05b，现有 v0.1.9 → 目标 v0.2.0。[正式设计](design.md)的 343 行决策引用与 200 个任务编号集合相等。[提案](proposal.md)列出的 12 个能力与增量目录逐一匹配。旧草案不作为执行输入。

| ADR | 验收职责 | 规范路径（specs/ 下） |
|---|---|---|
| 01、02 | 双服务路由、工具、模板及可发现性 | image-generation、mcp-tool-contracts、prompt-assistance |
| 02、03 | 素材、估价、提交、取件与费用边界 | reference-upload、generation-costs、task-queue、task-recovery |
| 04 | 迁移、身份、授权、证据 | shared-local-backend、task-recovery、image-results |
| 05 | 交付、空间和清理 | image-results、artifact-export、artifact-retention |
| 06、07 | 共享实例、协议兼容、安全、诊断及验收 | shared-local-backend、mcp-tool-contracts、runtime-diagnostics 及各能力的测试任务 |

核对主规范与旧变更。strict-credential-fallback 的凭据块已在主规范中，双密钥均只在缺失时回退。fix-desktop-mcp-compatibility 的文本兼容增量仍单独保留，新契约同时检查文本、结构化输出与预览。prompt-templates 继续保留版本、大小写、命名替换和展开限制。主规范未改。模板 revision=null，无法证明上游模板差异，保留本地工程定制。旧 T8 参考资料以 2.5 为例，六个 2.6 ID 须另对照原实现及已验收契约。

## 1.10 版本影响与退出条件

| 标识 | 目标变更和兼容判断 |
|---|---|
| service_version | 0.1.9 → 0.2.0，P5 同步包、CLI、握手与手册 |
| ipc_protocol_version | 核对消息和握手，无法协商时拒绝连接，禁止双写后台 |
| database_schema_version | v4 → v5，保留 v1–v4 SQL，备份验证后迁移 |
| capabilities_version | 两个 Provider、23 型号与资源暴露，旧 URI 保留 |
| tool_contract_version | 22 → 30 工具，保留旧参数与返回字段，新增控制参数可省略 |
| provider_contract_version | 分别锁定新服务四份契约和 T8 旧映射，原任务按旧版本查询 |
| model_registry_version | 6 → 23，按服务与完整 ID 验证，禁跨服务猜测 |
| snapshot_version | 原快照只读，新快照含路由、素材顺序、模板与费用 |
| digest_version | 保留旧算法与原值，新摘要排除等待及临时签名，既有键先查旧记录 |
| log_schema_version | 新事件 schema_version=1，单独管理轮转，不替代业务证据 |

除已定版本外先按兼容差异决定是否递增。以静态适配器替代硬编码，复用共享后台。排除动态插件、跨服务重投和视频。旧 CLI、模块与兼容解析在有等效路径、迁移说明、三 Host 升级及历史恢复证据、公开通知和维护者批准前保留。风险与退出任务见 3.35、7.21、7.29、8.18。

## 1.11 依赖和构建

Windows、uv 0.14.0、Python 3.12.14，使用独立空 UV_PROJECT_ENVIRONMENT。先核实 Hatchling 1.33.0 后固定构建版本。源码直接引用 mcp.types 与 Pydantic，现已声明直接依赖。dev 明确声明 PyYAML 6.0.3 与 jsonschema 4.26.0（版本由 uv.lock 固定）。锁格式 revision 3 → 5，新增根依赖关系，未新增或升级传递包。FastMCP 2.14.7、MCP 1.30.0、Pydantic 2.14.3、HTTPX 0.28.1、Pillow 12.3.0、python-dotenv 1.2.4、Windows 条件 pywin32 312 不变。

本机默认离线索引缺少 fastmcp，使用 PyPI 更新锁并执行 uv sync --locked，uv lock --check 共 89 个包，uv pip check 检查 87 个已安装包通过。uv build --offline 从 sdist 构建 0.1.9 wheel 成功。仅验证旧发行身份可构建。release.ps1 已固定 Ruff 0.16.5 和 Pyright 1.1.407，覆盖 scripts/ci。新增测试代码另作定向检查，P5 由 7.17、7.29 衔接新包与 SQL。


## 1.2、1.9 契约来源

[基线清单](../../../../tests/fixtures/contracts/baseline.json)按系列单独保存 OpenAPI 3.1.0、info.version 2.0.0 的分支、型号、示例名和 UTF-8 换行归一化后的 SHA-256。四份源文件使用 [设计第 2 节](design.md) 的相对链接，完整样本留在源码契约，禁止测试自动覆盖期望。T8 分开固定参考资料、历史验收摘要与六个正式 ID、三个通道及出站名例外。Flare 4K 在 images/flux 以基础名称和指定尺寸发出，内部保留 4K ID，Chat 发送显式 ID。

执行 `uv run --locked python -m pytest tests/contract tests/test_t8_star_provider.py -q`。对照同系列历史文件时用 `uv run --locked python tests/contract/contract_diff.py old.yaml new.yaml`。比较字段路径及增删改，公共或间接影响按全系列列出。更改 T8 契约须复核清单和对应的三通道路由测试。不得把 T8 2.5 文档里的型号作为 2.6 预期。

## 1.3 上传与多图证据缺口

[上传文档](https://www.zzai.app/docs/upload.html)描述单文件 50 MB、有效期 86400 秒和限流 429。[本地样本](../../../../tests/fixtures/contracts/upload.json)只模拟公开字段，429 正文未知，不假定错误结构。[查询文档](https://www.zzai.app/docs/get-image.html)给出主图 result_url 和拆层 image_urls，未证明普通多图完整清单。禁止从拆层外推。G 2.5 与 G 2.6 官方及 NB2 Lite 的 n>1 仍禁用，n=1 和独立任务批量不受影响。待取得按型号与格式脱敏的响应或另获授权通过 8.15 取证，再核对顺序、缺件、数量和逐件摘要，正式入口开放前须复验。未上传、未真实生成。

## 1.4–1.6 迁移、导入及复用

旧包 zhenzhen_gptimage 的八个子包实际导入见[逐文件清单](../../../../tests/fixtures/legacy_imports.json)。保留原 CLI zhenzhen-gptimage 和旧 mcp_api.main、mcp_api.backend_control 模块入口，最终单向转发到 zhenzhen_imagegen，禁止并行实现。当前 pyproject 一个发行包，启动器调用 shared_backend。P5 再核实新包、共享后台唯一性和历史配置。

| 目标包 | 来源与替代关系 | 阶段及退出证据 |
|---|---|---|
| domain | R3 generation/contracts、models 中的任务、警告和状态 | P1 类型和状态测试，去除领域对实现的依赖 |
| generation | R3 admission/snapshot 提纯校验和版本化摘要，R4 退役全局型号推导 | P1 test_generation、test_contracts 兼容旧快照 |
| prompts | R2 templates、guidance | P1 test_prompt_templates，模板不再依赖旧生成模型 |
| repository | R1 SQL v1–v4、worker，R3 tasks | P2A test_database、test_repository_tasks，v5 仅在迁移校验后启用 |
| providers | R2 t8_star/client，R4 退役通用六型号白名单 | P2B test_t8_star_provider、test_provider_baseline、test_async_provider |
| application | R3 generation/service、admission、artifacts/recovery、mcp_api/backend | P3 test_recovery_service、test_shared_queue_integration，收回旧编排交叉引用 |
| scheduler | R3 engine，R4 退役以执行协议决定等待 | P3 test_scheduler_engine、test_shared_async_capacity，以注入端口替换具体 Provider |
| artifacts | R1 SHA-256，R2 路径、格式、清理，R3 output 与 recovery 中的文件流程 | P4 test_artifact_export、test_new_image_formats、test_recovery_crash，移出对供应商解析器及调度的依赖 |
| mcp_api | R3 server、backend 及旧参数转换 | P5 test_mcp_surface、test_contracts，只剩协议适配 |
| runtime | R2 local_ipc、shared_launch、shared_process、锁及生命周期 | P5 test_local_ipc、test_backend_ownership、test_shared_launch |
| bootstrap | R2 config/network/observability，R3 lifecycle 的实例装配 | P5 test_config、test_bootstrap_io，具体实现集中 composition 装配 |
| maintenance | R3 backend_control 与预检 | P5 test_discovery、test_shared_lifecycle，P6 实际升级及断网恢复 |

P0 由清单、契约基线和导入测试固定既有行为。P6 按 8.1–8.18 验收。六型号、4096 长边和四件旧断言保留原适用范围，不限制 NB3 8K 或六层。R1 保留算法，R2 扩展，R3 按职责拆分，R4 仅在替代验证通过后退出。

用例入口按 ADR-06 第三组，application 中 GenerationService、EstimationService、TaskQueryService、TaskWaitService、RecoveryService、ExportService、RetentionService、TemplateService、CapabilityService、RuntimeStatusService 编排。domain 只向内依赖标准库，application 消费领域和业务端口，协议、维护入口调用用例。旧逐文件引用仅作为拆分前的例外，每次迁移后同步收窄清单，禁止将其复制到新包。P5 移除已消除的旧引用。AST 测试覆盖绝对和相对导入、函数内引用、组合根、SDK、SQL、具体适配器、反向引用及包环。动态导入及真实运行由后续集成验证，不把新包尚未建立视为架构落地。

## 1.7 性能复测协议

以下是测量方案，无本次性能达标结论。使用 [ADR-07 第一组](design.md#adr-07-performance) 的正常及满载 P95、启动、内存、解码和 S/M/L 查询目标。硬限制优先按生效配置核对，未完成 20、生成 6、上传 3、查询 6（对账 2）、下载 3、解码 1、生成尝试 3、总期限 600 秒、等待 120 秒、预览 1 张且至多 1 MiB。未知不重发和持久化后返回必须成立。未校准性能目标不作硬门禁。

参考 Windows 11 x64、4 核以上、16 GiB、本机 SSD、Python 3.12.14、SQLite WAL、stdio 共享后台和本地 HTTP 替身。8 GiB 或 32 GiB 以上单列。每轮记录版本、环境和合成样本摘要、历史规模、客户端数及证据类型。L1 单任务，L2 六并发，L3 单批 20，L4 三客户端 8+6+6 保持满载并测第 21 项与旧键，L5 混合 Provider，L6 生成与取件、导出、查询并行。各场景区分进程内模拟、独立 stdio 及真实 Desktop。

高频每场先预热 10 次，另采至少 100 次有效调用，用 perf_counter 记录 T0–T7，分列预检、原子提交、返回、调度、排队、发送及上游响应，T3 和 T4 可并行。P50/P95 用升序第 ceil(p×N) 位，报告最大值、总请求、超时及失败数和占比，不删慢样本。首次启动不预热，冷启动和大图先逐次记录 5–10 次及中位、最大，样本不足不报稳定 P95。分别取接入进程、后台、同步采样总峰值及相对空闲增量，分开报告工作集、私有提交与 Python 分配。上游延迟、下载带宽、限流和授权等待单列。压力、长稳和真实会话留给 8.6–8.10。

## 1.8 测试盘点

按 tests/ 相对路径省略 .py。列出当前脚本首次显式选择的层级，release/regression 为仅由第四层全量发现的存量测试。阶段标记迁移主责，不代表本次已运行。第四层另有 scripts/ci/package_e2e.py、安装样本及 tests/run_windows_ci.py 启动器。test_retention_live_tasks 使用本地调度，非供应商 live 测试。

| 迁移 | 当前检查 | 用例文件 |
|---|---|---|
| P0 | dev/unit | `test_ci_policy`, `unit/test_architecture`, `unit/test_offline_collection` |
| P0 | main/contract | `contract/test_contract_diff`, `contract/test_provider_baseline` |
| P1 | dev/unit | `test_generation`, `test_prompt_templates` |
| P1 | main/contract | `test_contracts` |
| P2A | dev/component | `test_database`, `test_repository_tasks` |
| P2A | release/regression | `test_repository_worker`, `test_retention_migration` |
| P2B | dev/component | `test_t8_star_provider` |
| P2B | main/contract | `test_async_provider` |
| P3 | dev/component | `test_recovery_service`, `test_scheduler_engine` |
| P3 | main/integration | `test_async_recovery_integration`, `test_shared_queue_integration` |
| P3 | release/regression | `test_recovery_crash`, `test_shared_async_capacity` |
| P4 | dev/component | `test_artifacts_storage` |
| P4 | dev/unit | `test_retention_preview` |
| P4 | main/contract | `test_new_image_formats` |
| P4 | release/regression | `test_artifact_export`, `test_artifact_output`, `test_export_paths`, `test_retention_auxiliary`, `test_retention_execute`, `test_retention_files`, `test_retention_live_tasks`, `test_retention_policy` |
| P5 | dev/unit | `test_config` |
| P5 | main/contract | `test_mcp_surface` |
| P5 | main/integration | `test_discovery`, `test_private_runtime`, `test_shared_stdio_integration` |
| P5 | release/regression | `test_backend_ownership`, `test_bootstrap_io`, `test_local_ipc`, `test_mcp_backend`, `test_shared_launch`, `test_shared_lifecycle`, `test_shared_process_crash`, `test_startup_coordinator`, `test_startup_lock` |
| P6 | release/e2e | `test_local_end_to_end`, `test_shared_install_upgrade` |
| P6 | release/regression | `test_local_stress`, `test_shared_legacy_compatibility` |

新测试按 unit、component、contract、integration、e2e 分层。tests/live/ 不进入默认收集或 PR，需另行授权。CI 两个 Provider 均注入测试占位值。test_offline_collection 在临时根放置导入即失败的模拟收费模块，验证默认和显式 tests 目录收集均不加载，并核对 PR 选择路径。此检查覆盖收集与配置，不是系统级网络审计。

## P0 离线复核结果

第 1 组完成 10/11，1.3 保留未勾选。普通多图的响应证据待补，其他能力可继续。以下检查退出码均为 0。

- 在独立虚拟环境执行 `uv lock --check`、`uv sync --locked --offline`、`uv pip check`，完成 v0.1.9 的 sdist 与 wheel 离线构建。离线复验使用已准备的依赖缓存。
- `python -m pytest -q tests/unit tests/contract tests/test_t8_star_provider.py tests/test_ci_policy.py tests/test_generation.py tests/test_contracts.py tests/test_config.py tests/test_async_provider.py` 通过 144 项，含删除型号字段和整个请求分支的差异回归。执行时两套密钥均为测试占位值，临时目录独立且关闭 pytest 缓存。
- Ruff 0.16.5 格式和规则检查、Pyright 1.1.407 检查范围为 tests/unit 与 tests/contract，零错误和警告。PowerShell 解析 dev.ps1、main.ps1、project.ps1 通过。
- `openspec validate refactor-image-provider-contracts --type change --strict` 通过，`openspec validate --all --strict --no-interactive` 通过 20 项。`git diff --check` 通过。
- 已移除专用虚拟环境、构建产物和 pytest 临时目录，保留脱敏样本。未执行供应商调用、真实 Host、性能实测、PR 或发布验收。

## 两轮后续状态

上文为实施时点基线。上传与双图证据见[首轮](round1.md)及[第二轮 A 组](round2a-results.md)。当前仅开放 A1–A5 五组精确双图，低价 GIF 依 A6 限文生图。上传 429 正文仍缺真实样本。

## 1.3 上传与普通多图证据复核（2026-12-31）

下表对应 [公开实测索引](../../../../refs/api-contracts/README.md)。本次只读核对受保护的成功响应、请求体或供应商回显，不记录签名 URL、任务标识或密钥。

| 上传案例 | 素材 | 字节 | 使用位置 |
|---|---|---:|---|
| [R1-05](../../../../refs/api-contracts/gpt-image-2.5-series/examples/r1-05.json) | 自制 A | 8379 | 05 编辑、07 第一张 |
| [R1-06](../../../../refs/api-contracts/nano-banana-3-series/examples/r1-06.json) | 自制 B | 54043 | 06 编辑、07 第二张、13/14 拆层 |
| [A6](../../../../refs/api-contracts/gpt-image-2.6-series/examples/a6.json) | 自制 B | 54043 | A6 估价后生成拒绝，A7 拆层 |
| [B3](../../../../refs/api-contracts/nano-banana-2-series/examples/b3.json) | 自制 B | 54043 | 单参考编辑，重新上传一次 |

四次 POST /v1/files/upload 均返回 HTTPS url、file_type=image、size、expires_in=86400 和 file_name。四份对应请求的 images[0] 与本次上传返回值相同。file_name 仅为观测字段，不作为本地路径或必填字段。有效期是接口返回值，未验证完整 24 小时可用性。素材可上传不保证生成参数合法，见 A6。

R1-10、R1-11、A1–A5 的七份实际成功响应覆盖五个型号。每份 data.data.content.image_urls 都有两条不同链接，首项同时等于 data.result_url 与 data.data.content.image_url。按数组顺序登记 0、1，费用只计一次。索引缺失、重复、多余项与拆层混入使用替身验证，不从 n=2 放宽到更多张数。开发版开放范围及导出复验见[第二轮 A 组](round2a-results.md)。

[上传夹具](../../../../tests/fixtures/contracts/upload.json)中的 429 仅为文档状态码和合成场景，body=null 表示未采集。替身验证见 [test_provider_transport.py](../../../../tests/contract/test_provider_transport.py)。不为取证消耗上传配额或主动触发限流。1.3 仅保留真实 429 响应缺口，后续自然命中时记录状态、脱敏正文结构和 Retry-After 是否存在，再按原接口回放。不得将限流正文假设为固定结构。

离线复核 15 项通过。覆盖 test_upload_documented_shape_only、test_upload_rejection、test_double_manifest 和 test_verified_double_requests，合成 429 未调用供应商。

### 1.3 第三轮前的只读复核

对 .cache/validation 下 p6-round1、p6-round2a 和 p6-round2b 三个 20261231 目录分别核对 ledger.jsonl 或 operations.jsonl。上传响应计数 2、1、1，均为 HTTP 200。四个脱敏样本的类型、长度、有效期及 images[0] 与上述记录一致。七组双图响应和留存文件已[逐组复核](round3.md#review)。

现有 apiSeedanceNz 客户端根据 429 映射 RATE_LIMITED，不依赖正文结构。网络层读取数字秒数形式的 Retry-After，不推断日期形式。test_upload_rejection 的 rate 用例证明上传被拒且只发一次模拟请求，不能证明真实错误正文。下一步优先取得供应商脱敏原始样本或在正常授权上传自然命中时采集。仅有状态码时继续保留缺口，不用生成错误或合成响应替代。

### 第三轮 C 组补证

[C2](round3c-results.md) 复用自制 B 的本地字节，新上传一次，HTTP 200，image、54043 字节、86400 秒。估价和提交均使用该次返回的同一条直链。累计五次上传成功，仍无真实限流回包。

### 1.3 收尾 · 第四轮

[D1](round4d-results.md) 的一次真实上传返回 HTTP 200，素材为原 B.png，54043 字节、image、86400 秒。估价与提交复用同一链接。累计六次真实成功上传，七份真实双图响应。真实 429 正文仍未采集，待自然命中后脱敏补证，不再作为完成条件。

在离线替身上运行 test_upload_and_expiry、test_upload_rejection、test_upload_documented_shape_only、test_double_manifest、test_verified_double_requests，17 项通过。429 空正文与非 JSON 正文均按 Retry-After 至少等待五秒（模拟时钟），三次上传尝试耗尽后生成提交为零。真实 D1 的上传上限独立为一次。见[修订口径](design.md#d1-scope)。
