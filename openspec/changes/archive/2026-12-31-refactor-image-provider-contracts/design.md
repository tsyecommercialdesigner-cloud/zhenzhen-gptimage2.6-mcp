# Design

ADR-01 已确认，统一命名与 ADR-02 六组共 50 项决定已确认，ADR-03 五组共 51 项已确认，ADR-04 五组共 54 项已确认，ADR-05 五组共 56 项已确认，ADR-06 四组共 48 项已确认，ADR-07 六组共 72 项已确认，七项 ADR 累计 343 项决定。现状代码路径相对 `src/zhenzhen_gptimage/`。下文“现状”指 dev `ef5f05b`，仅描述设计时的实施前状态。最终结果见[发布验收记录](release-v0.2.0.md)。

## Context

见 [proposal](proposal.md)。本次以 v0.1.9 和仓库中四份 OpenAPI 为基线。方案适用于 Windows 单用户、多 stdio 接入进程共享一个数据目录。旧入口、未决费用和原件身份必须跨升级保留。

## Goals / Non-Goals

**Goals**　让两个 Provider 共用任务、授权、容量、取件和诊断规则，隔离模型契约差异。优先用可复核的本地证据保障重启恢复。

**Non-Goals**　不替换现有 SDK 大版本，不运行第三方插件，不做跨服务容灾重投。本次规划不实施数据库或配置变更。

## Decisions

七项 ADR 的约束、权衡及验收任务见下文。只改 API 地址会遗漏路由和历史身份，复制两套后台会割裂全局幂等与限额。采用共享后台、独立适配、单一任务身份和版本化证据。

## 1. 现状与改动边界

现有链路为 Desktop → FastMCP stdio 接入 → 本机 IPC → 共享后台 → 接收、事务入队、调度 → `aiT8starOrg`（旧标识 `t8-star`） → 响应保存、下载、校验 → SQLite 与本地原件。进程拓扑可以保留。新契约主要改变任务生命周期与数据含义。

| 模块及证据 | 当前职责与约束 | 拟调整 |
|---|---|---|
| `bootstrap/config.py:10–52`、network、observability | 单一凭据、网络策略、限额与脱敏 | 按供应商装配凭据及策略，控制上传授权、下载域名、签名参数和日志 |
| `mcp_api/main.py`、shared_launch、shared_process、startup_coordinator、discovery、local_ipc | stdio 前端共享同一数据目录后台，IPC 版本 1、帧上限 4 MiB，身份包含版本及配置 | 继续单写者与受限环境传递；新能力与配置参与兼容检查，不在 IPC 搬运全量原件或秘密 |
| `mcp_api/server.py:44–81,260–281`、contract_guidance、validation_errors | 能力、示例及错误中有旧通道和验证结论。4 个 Resource、1 个 Prompt | 从模型目录投影简明能力，详情按需取。保留现有 URI，清除过期示例 |
| `mcp_api/backend.py:40,275`、`generation/contracts.py:27,52,142` | 工具分派、状态、预览和确认；22 个输入契约，TaskView 限六型号，多个 index 上限 3 | 统一请求与结果类型；把供应商相关状态翻译移出分派层。导出、找回与历史列表也接受新结果 |
| `generation/models.py:15–123`、admission:55、snapshot:12–70、service | family 必填、长边拼后缀、静态图要求尺寸、仅基础 Flare GIF 指定通道可异步。最多 4 张本地 PNG。模板、入队、去重和等待共用旧请求 | 先识别契约版本，按 model 和格式选择分支。解析模板、校验本地输入，事务接收后才允许上传。保留原摘要算法读取旧记录 |
| `prompts/guidance.py`、templates | 电商提示、恢复指引、模板持久化 | 保留本地优化和模板；与供应商额外收费的增强分开；拆层允许无 prompt |
| `mcp_api/lifecycle.py:45–60`、`providers/t8_star/client.py:58,124,234–313` | 直接构造 T8StarClient，复数 images、Chat、Base64、同步流及专用异步查询 | 保留 aiT8starOrg 完整绘图适配。新增 Seedance 上传、预估、提交、查询与错误翻译，统一返回领域对象 |
| `scheduler/engine.py:10,107–160,218–265` | 直接引用旧 build_request、ProviderError；异步分支不传参考图字节。限流区内轮询，重启按 remote_id 续查 | 调度层只驱动持久状态，不解释供应商 JSON。区分生成名额与 HTTP 连接，等待轮询不占连接 |
| `repository/tasks.py:25`、schema_v1–v4、database、worker | remote_tasks 写死 `t8-star`。v2 tasks 的 CHECK 绑定通道、family、型号拼接、4096 和 600 秒；v1 参考和原件索引仅 0–3 | 迁移任务及索引约束，保留历史事件、全局幂等与单事务容量。不能只加扩展表 |
| `artifacts/output.py:17,146`、recovery:33,152,239、storage、formats | 直接导入旧响应解析器，按旧通道推导期望尺寸，远端终态影响结案 | 改读版本化结果清单；格式、数量、尺寸、层顺序分别验证。下载与解码独立限流 |
| `artifacts/export*.py`、retention*、backend_control | 指定目录导出、计划确认、默认关闭自动清理、已结案导出 | 保护图层组和恢复依赖，沿用用户确认及本机命令回退，清理只针对服务管理的内容 |

### MCP Server 更名（名称已确认）

产品名与 FastMCP 服务名统一为 `zhenzhen-imagegen-mcp`，替换 `mcp_api/server.py` 当前的 `zhenzhen-gptimage-2.6`。名称覆盖所有 Provider 和型号。以 MCP 初始化握手中的 `serverInfo.name` 核验，Host 显示的本地别名可独立设置。

新安装的 Host 条目采用 `zhenzhen-imagegen-mcp`，默认目录为 `D:\MCP\zhenzhen-imagegen-mcp`。已有安装沿用原别名、路径、数据目录和凭据，避免工具前缀变化或误建空库。更名不改变工具名、资源 URI、幂等键或 Provider 标识。

| 对象 | 重构前名称 | 已确认目标 |
|---|---|---|
| GitHub 仓库 | `zhenzhen-gptimage2.6-mcp` | `zhenzhen-imagegen-mcp` |
| 发行包 | `zhenzhen-gptimage2-6-mcp` | `zhenzhen-imagegen-mcp` |
| Python 模块 | `zhenzhen_gptimage` | `zhenzhen_imagegen` |
| CLI | `zhenzhen-gptimage` | `zhenzhen-imagegen` |

保留旧 CLI 和原有模块启动方式，转入同一实现。同步迁移包元数据、SQL 资源、版本查找、锁文件、工作流、发布与升级入口。验证旧安装原地升级及回退，避免新旧后台并存。远端仓库已按授权更名，远端地址、Rulesets、CI 与历史发布链接核验见 [8.0 记录](p6.md#repo-80)。下文旧名称用于现状定位或兼容测试。

## 2. apiSeedanceNz 新契约清单

[2.5](../../../../refs/api-contracts/gpt-image-2.5-series/openapi.yaml) · [2.6](../../../../refs/api-contracts/gpt-image-2.6-series/openapi.yaml) · [NB2](../../../../refs/api-contracts/nano-banana-2-series/openapi.yaml) · [NB3](../../../../refs/api-contracts/nano-banana-3-series/openapi.yaml)

四份 OpenAPI 3.1.0 各自解析，不能按同名 components 直接互相覆盖。已用 JSON Schema Draft 2020-12 校验 ImageTask 请求体示例 5+6+10+6，均匹配本文件 ImageRequest。仅验证结构，未验证网络、计费、尺寸算术或交付。分支数 2+5+7+4；型号数 3+3+7+4。

| 完整 model | 请求分支 | 参考上限 | 输出与主要差异 |
|---|---|---:|---|
| zhenzhen-image-g-v2.5-flare | OfficialImage | 16 | PNG/JPEG/WebP，n 1–4，顶层 resolution |
| zhenzhen-image-g-v2.5-sunburst | OfficialImage | 16 | 同字段，独立型号，不按尺寸切换 |
| zhenzhen-image-g-v2.5-lowprice | LowPriceImage | 15 | 单张，5000 字符，比例、nsfw_check，无质量与格式选项 |
| zhenzhen-image-g-v2.6-flare | OfficialStatic/Gif/Svg | 16/0/0 | 静态图、动画、矢量，提示词 32000 字符 |
| zhenzhen-image-g-v2.6-sunburst | OfficialStatic/Gif/Svg | 16/0/0 | 同上，SVG 在契约内，旧渠道实测不继承 |
| zhenzhen-image-g-v2.6-lowprice | LowPriceStatic/Gif | 16/0 | 单张 PNG 或纯文字 GIF，metadata.resolution |
| zhenzhen-image-nb-2.1 | Standard21 | 14 | 标准比例，1k/2k/4k，单张 |
| zhenzhen-image-nb-2.1-lowprice | Low21 | 14 | 扩展比例，1k/2k/4k，5000 字符，单张 |
| zhenzhen-image-nb-pro-lowprice | LowPro | 14 | 标准比例，1k/2k/4k，5000 字符，单张 |
| zhenzhen-image-nb-2 | Banana2 | 14 | 扩展比例，额外支持 0.5k，单张 |
| zhenzhen-image-nb-2-lite | Lite | 14 | 标准比例，固定 1k，n 1–4 |
| zhenzhen-image-nb-flash | Flash | 14 | 标准比例，固定 1k，1000 字符，单张 |
| zhenzhen-image-nb-pro | Pro | 14 | 标准比例，1k/2k/4k，单张 |
| zhenzhen-image-nb-3 | StandardImage | 14 | 单张，10000 字符，1K/2K/4K/8K，默认 1:1 |
| zhenzhen-image-nb-3-layer-decomposition | StandardLayers | 恰好 1 | 3–6 层 PNG，默认 4 层、2K |
| zhenzhen-image-nb-3-lowprice | LowPriceImage | 14 | 单张，5000 字符，支持 auto 与 8K，有图默认跟随首图 |
| zhenzhen-image-nb-3-layer-decomposition-lowprice | LowPriceLayers | 恰好 1 | 同分层结构，按成功任务固定计价，上游质量重试由上游负责 |

### 特殊约束

- G 2.5 官方精确尺寸遵守 16 步长、单边 ≤3840、面积 655360–8294400、比例 ≤3。2.6 区分 Schema 的强制条件与指南建议，不能将建议一概变成拒绝。静态压缩仅 JPEG/WebP，JPEG 禁透明。2.6 静态编辑的 mask_url 与 markup_url 二选一，需首张参考图并对齐，另支持 complexity。
- 2.6 官方 GIF 仅文生图，默认每帧 512×512、9 帧、200ms，2–16 帧，时长至少 20ms 且步长 10。按 4×2、3×3、4×3、4×4 及转置校验完整拼图，含空格。比例适用性待核实。SVG 仅文生图，`svg.model` 固定 `gpt-5.4-mini`，可选 `svg.reasoning.effort`。它是嵌套绘制参数，不能列为第 18 个顶层模型。两种格式通用 n 为 1–4，建议 1。
- 2.6 低价版拒绝顶层 resolution，9:21、1:2、2:1 仅 1k。GIF 固定 1k，仅限文字，禁止帧参数。A6 估价通过但生成拒绝参考图，故覆盖原 Schema，在上传、估价和提交之前报 references 错误，不丢弃输入。
- NB2 使用 size 单一比例入口，映射 metadata.resolution 小写；metadata.ratio、metadata.size 属别名，不重复发。标准 11 种比例含 auto，扩展多 1:4、4:1、1:8、8:1；未声明的格式控制不透传。
- NB3 普通图用顶层 aspect_ratio、resolution 大写、background；省略 n、size、seed、negative_prompt、output_format。标准不传 auto。拆层仅一张图，prompt 可选且至多 10000 字符，metadata.resolution 为 1K/2K/4K。num_layers 与 layers 描述在 MCP 端互斥，属消歧策略；描述从背景开始。按返回顺序保存 zindex，不假设从 0 起。

<a id="adr-01"></a>
## 3. ADR-01　多 Provider 配置与模型路由（已确认）

保留两套绘图能力。单一替换会中断旧调用，独立部署两个 MCP 又会割裂同目录队列和幂等记录。因此采用一个共享后台、静态注册表与独立客户端。以下决定取代此前仅保留旧任务查询的提议。

| 决定 | 已确认的行为 | 验收任务 |
|---|---|---|
| ADR-01.1 双 Provider | 两者都接收新绘图任务，独立维护能力和证据 | 1.2、4.4 |
| ADR-01.2 默认服务 | 首选 `apiSeedanceNz`，允许配置覆盖 | 4.1 |
| ADR-01.3 配置 | .env、进程、Windows 用户级环境变量按字段依次读取 | 4.1 |
| ADR-01.4 自动启用 | 按各自有效凭据判定配置状态，无额外 enabled 开关 | 4.1 |
| ADR-01.5 路由 | 显式 Provider 优先，其次唯一完整型号，最后默认服务 | 2.3 |
| ADR-01.6 默认型号 | 两个 Provider 可分别配置，未指定时不猜测收费型号 | 2.3 |
| ADR-01.7 旧调用 | 保留旧字段、标识、尺寸档位、通道和执行语义 | 3.2、4.4 |
| ADR-01.8 混合批次 | 每项独立解析，全批原子接收，按输入顺序返回 | 5.1 |
| ADR-01.9 共享限额 | 同目录所有 Host 和 Provider 共享 6 个本地生成名额、20 未完成，每批最多 20 项。远端并发的人工释放例外见 ADR-03 第四组 | 5.1 |
| ADR-01.10 故障隔离 | 禁止自动跨 Provider、型号或通道重试；恢复按冻结路由 | 3.2、5.2 |
| ADR-01.11 能力发现 | 新增 `list_providers`，展示默认值、配置状态、模型数及估价支持 | 2.2、7.1 |
| ADR-01.12 架构 | 静态 Registry、Router 与 Python Protocol，能力差异由各适配器实现 | 2.1、4.4 |

### Provider 命名

Provider 标识统一使用完整域名的 camelCase 形式。取小写主机名，按点分段，首段保持小写，后续各段首字母大写，保留数字、子域名和顶级域名。协议、端口、路径、价格档位和迁移状态不参与命名。

| Provider 标识 | 固定服务地址 | 拟议模块 | 拟议职责 |
|---|---|---|---|
| `apiSeedanceNz` | `https://api.seedance.nz` | `providers/apiSeedanceNz` | 新任务的上传、估价、提交与查询 |
| `aiT8starOrg` | `https://ai.t8star.org` | `providers/aiT8starOrg` | 六型号绘图、同步与受限异步、响应解析及历史恢复 |

注册表、能力发现、新快照、持久化和日志中的 `provider` 值统一使用上述标识。按显式注册表查找固定地址，不从用户输入拼接 URL。旧值 `t8-star` 在旧请求解析和历史读取边界映射为 `aiT8starOrg`，保留原快照和幂等摘要。真实域名、上游 model ID、环境变量名和现状审查中的源码路径保持原样。

### 独立配置与默认值

| 配置字段 | 约定 |
|---|---|
| `ZHENZHEN_DEFAULT_PROVIDER` | 可选，取上表中的 Provider 标识 |
| `ZHENZHEN_IMAGE_API_KEY` | `apiSeedanceNz` 全站共用，所有模型、上传、估价、提交和查询用同一服务凭据 |
| `ZHENZHEN_GPTIMAGEGEN_API_KEY` | `aiT8starOrg` 沿用现有凭据，账户分组由供应商决定 |
| `ZHENZHEN_SEEDANCE_DEFAULT_MODEL` | 可选，仅允许已注册到 `apiSeedanceNz` 的完整型号 |
| `ZHENZHEN_T8STAR_DEFAULT_MODEL` | 可选，仅允许已注册到 `aiT8starOrg` 的完整型号 |

仅当上级来源缺失才查下一来源。空白、重复、格式错误或不可读须显式报错，不以另一来源或另一服务的密钥替代。可定位到单个 Provider 的错误只阻断相关远程操作。未配置凭据时仍支持本地查询、模板、导出、清理和能力发现。`configured` 只说明本地凭据状态，不代表认证成功、余额充足或所有模型已获授权。

未显式设置默认 Provider 时，两者可用选 `apiSeedanceNz`，仅一方配置则选该方，均未配置时没有可用远程默认值。显式默认缺凭据时，依赖该默认值的调用返回配置错误，不改投。显式选择另一已配置服务的请求仍可独立执行。环境变量不用填写在 Agent 请求中。

### 路由顺序

1. 先按本地幂等键查已有任务。省略路由字段的重放沿用原快照，比对相同业务输入；显式更换已绑定的 Provider 或型号返回 `IDEMPOTENCY_CONFLICT`，不创建新任务。
2. 无完整 model 的旧版 family、explicit_model 等组合沿用 `aiT8starOrg` 解析器，旧别名 `t8-star` 可继续使用。显式指定其他服务又使用旧专有字段应报冲突。旧版按尺寸推导型号优先于新默认型号。
3. 对新请求，显式 provider 限定查找范围，型号不属于该服务即拒绝。未指定 provider 时，按完整 model 在全部注册项中查找；唯一归属直接定位，即使其凭据缺失也不改投。未来若同名，默认服务能唯一消歧才选用，否则要求指定 provider。未知型号直接拒绝。
4. 省略 model 时先确定服务，再读取该服务的可选默认型号。无默认型号则要求选择；不支持目标能力则返回原因和合法候选。modelFamily 仅作分类，不是可计费 ID。
5. 入队前验证全批各项的凭据、请求字段、幂等、容量及资源预算。一次事务冻结 provider、resolved_model、适用通道、凭据身份与契约版本。提交、查询和恢复均依此执行。修改默认值只影响后续新任务。每次安全重试保持同服务、同型号、同快照，总尝试最多 3 次。

### 模型目录与职责

注册表共 23 个型号。`apiSeedanceNz` 的 17 个完整 ID 见第 2 节。`aiT8starOrg` 的六个 ID 如下，原有 images、flux、chat 通道分别保留已有组合限制。

| 系列 | 基础 | 2K | 4K |
|---|---|---|---|
| Flare | `gpt-image-2.6-flare` | `gpt-image-2.6-flare-2k` | `gpt-image-2.6-flare-4k` |
| Sunburst | `gpt-image-2.6-sunburst` | `gpt-image-2.6-sunburst-2k` | `gpt-image-2.6-sunburst-4k` |

保留 images/flux 的长边档位路由和 chat 尺寸不可控提示。原生异步沿用已实现的 images 基础 Flare GIF 组合，SVG 沿用基础 Flare 限制。禁止把另一服务的能力或定价套用到同名系列。

采用静态、可测试的模型目录，按完整 ID 定位系列，按格式或任务类型定位分支。每项包含输入限制、默认值、费用提示、结果类型及验证状态。用 OpenAPI 做离线契约测试，运行时不读未跟踪 YAML。避免为 17 个模型复制客户端或把含 oneOf 的完整 OpenAPI 直接塞入 Host。保留严格字段检查，未经声明的参数即使上游 Schema 未关闭 additionalProperties 也提示错误。四份源文件目前未跟踪，实施前确定可入库范围、清理示例和固定版本；公共 CI 必须能离线取得测试依据。

`providers/registry.py` 维护能力和模型索引，`router.py` 负责路由，`contracts.py` 以 Python Protocol 定义公共操作，`errors.py` 统一错误语义。`generation` 持有业务请求、规范化规则和快照；`providers/apiSeedanceNz` 负责 HTTP、四组编码及响应解析；`scheduler` 消费提交回执、远端进度、结果清单、失败类别；`artifacts` 只处理原件。`providers/aiT8starOrg` 独立处理原通道请求、响应和恢复。两个 HTTP 客户端隔离鉴权、错误分类与轮询，共享调度、存储、模板和原件管理。无须引入插件框架或拆分服务。

## 4. ADR-02　Agent 接口

<a id="adr-02-tools"></a>
### 第一组　工具划分与能力发现（六项已确认）

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 统一入口 | 两个 Provider 共享单张、批量、估价、查询及原有恢复、模板、清理、历史和导出工具。按模型路由，无专属生成工具 | 2.2、7.1 |
| 2 分层发现 | `list_providers` 查看配置，`get_capabilities` 查看 23 个型号、任务类型与格式，`get_model_info` 返回必填、可选、默认、互斥、条件、尺寸、价格说明、示例及证据等级。允许直接调用任一层或直接生成 | 2.2、7.1 |
| 3 命名 | MCP 参数用 snake_case，Provider 值用 camelCase，保留上游 model ID | 2.4 |
| 4 签名 | `generate_image(request)`、`generate_batch(requests)`、`estimate_image_cost(request)`、`get_model_info(model, provider?)`。型号详情按 ADR-01 消歧 | 2.4 |
| 5 Schema | Host 使用简洁字段和逐字段 description，不展开全部 OpenAPI oneOf。Schema、示例、错误提示和服务端条件校验共用定义 | 2.4、7.1 |
| 6 可修正错误 | 参数错误给出 code、field、message、安全的 received、allowed、next_action、retryable。敏感值省略或脱敏。区分提交前拒绝与提交未知，后者只引导对账，不提示重发 | 2.4、5.2 |

批量参数错误示例，索引从 0 开始。`retryable=false` 表示不可原样自动重试。

```json
{"ok":false,"error":{"code":"INVALID_ARGUMENT","field":"requests[2].frame_count","message":"GIF 帧数超出允许范围","received":20,"allowed":{"minimum":2,"maximum":16},"next_action":"将第 3 项的 frame_count 改为 2–16 后再提交","retryable":false}}
```

<a id="adr-02-output"></a>
### 第二组　尺寸、分辨率、质量与输出格式（八项已确认）

统一 Agent 入口，按 Provider、完整型号及请求分支校验。避免 Agent 猜测上游字段层级，也避免将一个系列的约束套给其他系列。第 2 节列出各分支的差异。型号详情、估价和生成共用以下规则。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 尺寸入口 | `size` 接受型号支持的 `auto`、比例或 `1536x1024` 一类像素串。NB3 绘图转为 `aspect_ratio`，拆层不接收尺寸。`aiT8starOrg` 新调用按原通道能力转换，兼容旧 width、height 与比例输入，chat 不承诺定制尺寸 | 2.5、4.4 |
| 2 省略语义 | 未指定 `size` 时不补 `auto` 或方形。保留编辑时原生比例行为。显式 `auto` 只在分支允许时传递，例如 NB3 标准绘图拒绝、低价绘图允许 | 2.5、4.3 |
| 3 分辨率 | `resolution` 对外用小写，兼容大小写输入。按型号从 `0.5k`、`1k`、`2k`、`4k`、`8k` 中选择，不开放任意 metadata。固定档位拒绝其他值 | 2.5、4.3 |
| 4 冲突 | 支持时比例或 auto 可搭配档位。仅明确规定精确尺寸优先的分支（G 2.5 官方、G 2.6 官方静态图）在两值均合法时省略出站档位，返回 `RESOLUTION_IGNORED` 及对应字段。禁止静默改尺寸或切换型号 | 2.5、4.3 |
| 5 分级校验 | 强制条件不符时提交前拒绝，指南建议偏差仅提醒。有效静态原件实际尺寸偏差返回 `SIZE_MISMATCH` 和请求值、实测值，仍成功可导出，不裁剪、缩放或重绘。GIF 保留既有确认规则 | 2.5、6.1 |
| 6 质量独立 | `quality` 在支持时可用 auto、low、medium、high、xhigh、max。质量、分辨率、`complexity` 和 `output_compression` 互不推导，不自动加档 | 2.6、4.3 |
| 7 原件格式 | `output_format` 按分支允许 png、jpeg、webp、gif、svg。无格式控制时省略，显式不支持的选择提前拒绝。依据实际文件识别格式，保留原字节，不自动转码 | 2.6、6.1 |
| 8 背景与压缩 | 按型号校验 `background`。JPEG 禁透明。仅支持压缩的 JPEG/WebP 接受 0–100，PNG、GIF、SVG 不接受压缩。冲突时给出字段路径和可行修正 | 2.6、4.3 |

`apiSeedanceNz` 的档位映射仅适用于声明该参数的分支。G 2.5 与 G 2.6 官方静态图用顶层小写 `resolution`，G 2.6 低价和 NB2 用小写 `metadata.resolution`，NB3 绘图用顶层大写 `resolution`，NB3 拆层用大写 `metadata.resolution`。固定档位、仅特定比例可用的档位及 GIF 规则按第 2 节处理。G 2.6 官方 GIF 的比例适用性仍待核实。

<a id="adr-02-references"></a>
### 第三组　参考素材、编辑与拆层（八项已确认）

`apiSeedanceNz` 生成接口只接收素材直链。将上传内置于共享后台，避免 Agent 手工转存、重复上传和误用临时链接。`aiT8starOrg` 仍按既有编码及能力限制处理，不将其素材转交另一服务。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 输入来源 | `references[]` 每项仅选 `local_path` 绝对路径、`task_id` 加 `image_index` 的可用历史原件、`url` 公网 HTTP(S) 文件直链之一。拒绝 Base64、登录页和分享页。直链经本地结构校验后原样交给供应商，不主动抓取，也不声称已验证可达性 | 2.7、4.5 |
| 2 数量 | 按第 2 节的 Provider、型号与格式分支执行。G 2.5 官方上限 16、低价 15，G 2.6 静态上限 16，全部 GIF/SVG 禁参考图。NB2、NB3 绘图上限 14，拆层恰好一张。超限不截断 | 2.7 |
| 3 顺序 | 按输入索引重组 `images`，重复素材保持所有位置。可选 `role` 为本地自由文本，不透传，不自动改写 prompt | 2.7、4.5 |
| 4 上传 | 由 `UploadManager` 自动上传本地及历史素材，使用加密缓存、同键并发合并和独立限流。不提供 `upload_file` 工具。用户直链跳过上传 | 3.3、4.5、5.3 |
| 5 局部编辑 | 仅 G 2.6 官方静态图接受 `mask` 或 `markup`，二选一，复用素材解析。需第一张参考图，图层为同尺寸 PNG，禁止自动缩放裁剪。映射为 `mask_url` 或 `markup_url`。不猜测 Alpha 或黑白语义。无法本地核实对齐时提示提供可校验原件 | 2.7、4.5 |
| 6 拆层 | 两种 NB3 拆层型号复用 `generate_image`。prompt 可省略，最多 10000 字符。`num_layers` 或 `layers` 映射到 metadata，MCP 要求互斥以消除歧义。3–6 层含背景，描述首项为背景，均省略默认 4 层。档位 1k/2k/4k，默认 2k。固定 PNG，不接收 size、n 或格式控制 | 2.7、4.3 |
| 7 结果 | 一个拆层任务保留 `artifact_type=layer_group`、`layer_count` 及逐项 `image_index`、`z_index`、`is_background`。保留上游层序与实际 zindex。新增 `export_images(task_id, destination_dir, filename_prefix?)`，普通多图和图层组按本地索引导出，如 `poster_00.png`。保留 `export_image`。不转换 PSD/TIFF | 6.3、7.1 |
| 8 授权 | 用户明确指定素材用于本次生成或编辑时，授权覆盖该任务必要上传。Agent 另选文件、估价所需上传或改投未授权服务前另行确认。复用缓存仍核验用途。本地校验和发现不上传。执行端依据可验证授权，缺失时请求确认，不能只信 Agent 布尔值 | 4.5、7.1 |

#### 上传接口与缓存

按[供应商上传说明](https://www.zzai.app/docs/upload.txt)，`POST /v1/files/upload` 使用 `ZHENZHEN_IMAGE_API_KEY` 的 Bearer 认证，multipart/form-data 单个二进制字段 `file`。上传免费。本期仅 JPG/JPEG/PNG/WebP，单文件 ≤50 MB，模型限制更严时取较小值。校验响应 `url`、`file_type=image`、`size`、`expires_in`（通常 86400 秒）。必须保留完整签名，日志、示例和工具结果不泄露签名或密钥。

同一共享后台上传并发上限 3，独立于 6 个生成名额。按令牌跨 Host 共享每分钟 30 次、每日 10000 次的预算，遇 429 按限流处理。按 Provider、凭据身份和内容 SHA-256 合并上传。SQLite 持久化加密链接及过期时间，密钥与缓存分离，到期清理。按响应有效期计算，实际生成提交前再查，剩余不足 30 分钟时对已授权本地原件重新上传。自有直链须在任务期间可用，已知失效或有效期不足时要求更新，不代为下载续签。

上传与生成分开计数。上传失败不提交依赖该素材的绘图任务，生成提交后禁止因链接过期而重新生成。错误区分 `REFERENCE_FILE_NOT_FOUND`、`REFERENCE_FILE_TOO_LARGE`、`REFERENCE_FORMAT_UNSUPPORTED`、`REFERENCE_URL_INVALID`、`REFERENCE_URL_EXPIRED`、`UPLOAD_FAILED`、`UPLOAD_RATE_LIMITED` 和 `UPLOAD_QUOTA_EXCEEDED`。无明确日额度证据时，不能仅凭 429 判断日额度耗尽。

<a id="adr-02-wait"></a>
### 第四组　同步等待、后台执行与任务查询（九项已确认）

等待属于一次工具调用，生成属于持久任务。将两者分开可避免长调用断开后重复计费。以下能力通过普通 MCP 工具实现，不要求 Host 支持 MCP Tasks 扩展。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 协议与等待 | Agent 用 `wait` 选择是否等待，适配器根据型号和通道确定内部 `provider_execution_mode`。`apiSeedanceNz` 始终异步，`aiT8starOrg` 同步请求也可在本地后台执行。旧 `execution_mode` 保持原语义 | 2.8、4.4 |
| 2 默认返回 | 新契约单张和批量均默认 `wait=false`，本地事务提交后返回 task_id 或 batch_id 及逐项 ID，表示已入队。`wait=true` 等待同一任务。旧调用保持原默认行为 | 2.8、5.4 |
| 3 等待工具 | `wait_image_tasks` 接收 1–20 个本地 `task_ids` 或一个 `batch_id`，恰选一种。`return_when` 默认 all，可选 any。监听共享后台状态，不另起供应商轮询 | 2.8、5.4 |
| 4 时间边界 | 新调用单次等待默认 60 秒，`timeout_seconds` 为 1–120 的整数。等待超时返回当前状态、`ok=true`、`wait_completed=false`、`wait_timeout=true` 和续查指引，不改变尝试数、状态或自入队起的 600 秒期限 | 5.4、5.5 |
| 5 统一状态 | 保留原始 `provider_status` 和历史映射。远端成功后进入 materializing，原件全部下载、校验且持久化后才可 succeeded | 3.4、5.5 |
| 6 查询 | `get_task` 按本地 task_id 或 idempotency_key 查单项。`list_tasks` 支持 batch_id，新增 provider 筛选。均读本地状态，不新增 get_batch。远端查询由共享后台统一执行 | 2.8、5.5 |
| 7 下一步 | 提交、查询、等待返回 `allowed_actions` 和适用的 `next_action.tool`、`next_action.arguments`。按实际权限与状态生成，不虚构参数。提交未知明确 `retryable=false`、`resubmit_allowed=false`。旧响应及参数错误保留兼容提示 | 2.8、7.1 |
| 8 并发与轮询 | 同目录跨 Host 和 Provider 共享上限。上传 3、生成 6、远端查询 6、原件下载 3，各自限流。每批至多 20，累计未完成至多 20。等待远端时释放 HTTP 连接并保留生成名额 | 5.1、5.5 |
| 9 中断恢复 | 停止回复、停止等待或全部 Host 退出后，后台继续执行已接收任务至完成或期限届满。后台崩溃或系统重启后在下次启动时从 SQLite 恢复。结案不代表取消或退款，不提供无契约依据的远端取消 | 5.2、5.6 |

`generate_image` 和 `generate_batch` 保留 request 与 requests 包装。批次只做一次等待决策，按输入顺序保留各项结果。等待参数不进入供应商请求或新任务幂等摘要。旧调用按 ADR-01 分流，`apiSeedanceNz` 不接受旧专有 family/channel/explicit_model。

**状态及等待结束条件。** queued、uploading、submitting、running、retry_wait、materializing 仍在处理。succeeded、failed、expired、unknown、recovery_pending、closed 结束本轮单项等待，后续按状态取件、纠错、对账或恢复。any 在至少一项满足条件时返回，all 在全部满足时返回。等待结束不代表全部生成成功。原件缺失仅补件，有远端 ID 按原 ID 续查，无响应证据提示人工对账，禁止自动重发。

**查询节奏。** `apiSeedanceNz` 正常每 5 秒查一次，连续查询失败按 5、10、20、30 秒退避，封顶 30 秒，成功后恢复正常间隔。查询重试与收费提交分开计数。`aiT8starOrg` 沿用已支持通道的协议。显式关闭后台仍适用 30 秒宽限期，详见第 5 节。

等待超时响应示例（节选）

```json
{"ok":true,"data":{"wait_completed":false,"wait_timeout":true,"task_id":"example-task-id","status":"running","allowed_actions":["get_task","wait_image_tasks"],"next_action":{"tool":"wait_image_tasks","arguments":{"task_ids":["example-task-id"],"timeout_seconds":60}}}}
```

<a id="adr-02-cost"></a>
### 第五组　费用预估、消费提示与授权（九项已确认）

按需估价可让普通单张请求避免额外的网络依赖，同时在批量或有预算时提前揭示费用风险。供应商只支持按提交请求检查预估上限，无法原子锁定整批实扣。任何报价都不等同于生成授权。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 单项估价 | `estimate_image_cost(request)` 复用生成参数和模型校验。保留 estimate_available、amount、currency、approximate、range、confidence、basis 等可用证据。金额内部用 Decimal，持久化与对外使用十进制字符串 | 2.9、4.6 |
| 2 按需触发 | 询价、先报价后生成、批量、单任务 n>1 或有预算时估价。普通单张无预算免估价，查历史、恢复、下载和导出不估价。纯询价不得提交，先报价后生成须先返回报价等待用户决定 | 4.6、5.7 |
| 3 批量估价 | `estimate_batch_cost(requests)` 最多 20 项，逐项保留 input_index 和估价状态，返回 task_count、estimated_count、unavailable_count、estimate_complete、totals、items。幂等复用项单列，不计新增费用。分币种汇总，不换汇，不跨服务代估 | 2.9、5.7 |
| 4 预估预算 | 每项 `max_cost` 和批次 `max_total_cost` 采用 amount、currency 对象。单项核对币种后映射为 X-Max-Cost。批次在本地检查新增费用总额。超限、币种不一致、必要报价缺失时整批停止。要求硬性实扣上限时暂停并说明限制 | 4.6、5.7 |
| 5 缺报价 | estimate_status 取 available、unavailable、unsupported、failed、not_requested。`aiT8starOrg` 当前不支持估价，不硬编码价格。无预算、无先报价要求且已有生成授权时可带警告继续。未覆盖项目不能当作零或完整报价 | 2.9、5.7 |
| 6 提示词增强 | 默认使用 Agent 优化，供应商 enhance_prompt 默认关闭。开启需非空 prompt 和额外费用授权，enhance_style 依赖开启。Token 和可能的多模态用量独立计费，绘图报价及预算不含增强费，生成失败不退已发生的增强费 | 4.6、7.3 |
| 7 授权范围 | 一次可验证授权覆盖指定数量、型号、素材、必要上传及免费估价、安全重试和取件。增加数量、提高档位或预算、改投未授权服务、启用增强或拟重提未知任务须另行确认。不得擅自降档、删预算或换模型绕过限制 | 5.7、7.3 |
| 8 结算记录 | `CostInfo` 随任务持久化，`get_task` 和 `list_tasks` 返回。分开记录 estimated_amount、actual_amount、currency、estimate_status、settlement_status、max_cost、enhancement_enabled、enhancement_amount、estimated_at 和 settled_at。保留批次预算及退款证据，暂不做财务报表 | 3.5、4.6 |
| 9 错误与证据 | 区分估价、预算、授权、余额、增强和提交状态。返回 retryable、generation_submitted、billing_status、resubmit_allowed。送达不明时 generation_submitted 为 null，计费不明为 unknown，禁止自动重发 | 2.9、5.7 |

**执行顺序。** 纯估价不入队、不预扣、不自动生成。按第三组验证素材外传授权，估价需要上传且未获覆盖时先确认，不得省略素材。生成请求本地原子接收后，先完成全批必要的授权核对、素材处理和估价，所有预算检查通过后才允许首个生成 POST。已存在的任务不受新批次阻断影响。上游后续逐项拒绝时逐项报告，不能承诺撤销已受理项。报价与实际请求的计费输入须一致。限制每账户每分钟最多 120 次估价。

**确认与结算。** 优先使用 Host 交互确认，无法验证授权时停下并给出可操作的确认路径。禁止只信 approved=true。既有恢复、结案和清理授权独立保留。缺少结算证据的金额、时间为 null，不按报价、余额差值或失败状态推断实扣和退款。区分生成费与增强费，未提交生成不代表未发生增强费用。

**错误分类。** `ESTIMATE_UNAVAILABLE`、`ESTIMATE_UNSUPPORTED`、`ESTIMATE_FAILED`、`ESTIMATE_RATE_LIMITED` 区分估价结果。`BUDGET_EXCEEDED`、`BUDGET_CURRENCY_MISMATCH`、`BUDGET_GUARANTEE_UNSUPPORTED` 区分预算阻断。其余为 `COST_CONFIRMATION_REQUIRED`、`ENHANCEMENT_FAILED`、`INSUFFICIENT_BALANCE`、`SUBMISSION_UNKNOWN`。仅明确的余额证据允许标记余额不足，不能凭 503 推断用户账户余额。补充授权不自动解除原任务幂等和对账要求。

<a id="adr-02-contracts"></a>
### 第六组　完整工具签名、返回模型与错误契约（十项已确认）

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 工具清单 | 保留 22 个工具，新增 list_providers、get_model_info、estimate_image_cost、estimate_batch_cost、wait_image_tasks、export_images、export_artifacts、get_runtime_status，共 30 个。跨任务导出与只读状态按 ADR-05 第四、五组增补。accept_static_size 仅供历史兼容 | 7.4 |
| 2 参数层级 | 业务输入放 request 或 requests。wait、timeout_seconds、max_total_cost 位于工具顶层，后者仅适用于批量生成。保留旧调用的默认行为 | 2.10、7.4 |
| 3 统一输入 | ImageGenerationRequest 共用字段，按型号及格式校验。ImageEstimateRequest 复用计费相关输入。旧字段标注兼容用途 | 2.10 |
| 4 幂等身份 | 每个生成意图由 Agent 创建 1–128 字符的 idempotency_key，批次各新任务独立。重放复用原键，异参冲突，新意图用新键。估价可省略 | 2.10、3.2 |
| 5 示例 | 每个工具的 description 至少包含一份最小合法调用。get_model_info 提供按型号的复杂示例 | 7.4 |
| 6 返回模型 | 保留 ok、data、error、warnings。ok 表示工具操作是否成功，任务状态独立判断，只有 succeeded 表示完整交付 | 2.11 |
| 7 增量兼容 | 保留 error.next_action 字符串及 warnings 字符串数组，增加 error.suggested_action 和顶层 warning_details。任务级 data.next_action 使用 ActionHint | 2.11、7.4 |
| 8 描述 | 工具描述用简洁英文，覆盖用途、使用时机、必填项、条件约束、副作用、示例、下一步。字段说明写明适用单位和取值。成员错误提示及操作建议用中文 | 7.4 |
| 9 资源与提示 | 新增 imagegen URI 并映射旧 URI。升级电商提示词优化 Prompt。核心生成、估价、查询、恢复与导出可仅用 Tools 完成 | 7.1、7.5 |
| 10 自动验证 | 交叉核对发现结果、Schema、参数示例、运行时、纠错提示和下一步。CI 使用隔离 HTTP 替身，真实收费调用另获授权 | 7.1、7.4、7.5 |

#### 公开签名

下表是 MCP JSON 命名参数简写，`?` 表示可省略，等号表示新契约默认值。省略由 FastMCP 注入的 Context，不能由 Agent 传入。新增控制字段保留旧调用省略时的兼容分流。

| 分组 | 工具签名 |
|---|---|
| 发现 | `list_providers()` |
| 发现 | `get_capabilities(provider?)` |
| 发现 | `get_model_info(model, provider?)` |
| 估价 | `estimate_image_cost(request)` |
| 估价 | `estimate_batch_cost(requests)` |
| 生成 | `generate_image(request, wait=false, timeout_seconds=60)` |
| 生成 | `generate_batch(requests, wait=false, timeout_seconds=60, max_total_cost?)` |
| 查询 | `wait_image_tasks(task_ids?, batch_id?, timeout_seconds=60, return_when="all")` |
| 查询 | `get_task(task_id?, idempotency_key?, include_events=false, event_limit=20)` |
| 查询 | `list_tasks(status?, batch_id?, provider?, model?, created_from?, created_to?, limit=20, cursor?)` |
| 原件 | `get_image(task_id, image_index=0, include_preview=true)` |
| 原件 | `export_image(task_id, destination, image_index=0)` |
| 原件 | `export_images(task_id, destination_dir, filename_prefix?)` |
| 原件 | `export_artifacts(items, destination_dir)` |
| 恢复 | `recover_task(task_id)` |
| 恢复 | `accept_gif_size(task_id, sha256, width, height)` |
| 恢复 | `accept_static_size(task_id, candidate_digest)` |
| 结案 | `close_task(task_id, expected_status, reason, release_unresolved_slot=false)` |
| 结案 | `inspect_closed_artifact(task_id, image_index=0)` |
| 结案 | `export_closed_artifact(task_id, sha256, destination, image_index=0)` |
| 模板 | `save_prompt_template(code, content, variables, expected_version?)` |
| 模板 | `get_prompt_template(code)` |
| 模板 | `list_prompt_templates(query?, limit=20, cursor?)` |
| 模板 | `render_prompt_template(code, variables)` |
| 维护 | `get_runtime_status()` |
| 维护 | `preview_cleanup(before?, keep_latest?)` |
| 维护 | `authorize_cleanup(plan_id)` |
| 维护 | `execute_cleanup(plan_id)` |
| 维护 | `get_retention_policy()` |
| 维护 | `set_retention_policy(enabled)` |

#### 输入与返回

- 路由和身份字段为 provider、model、idempotency_key。提示词使用 prompt 或 template_code 与 template_variables，拆层例外见第三组。增强字段为 enhance_prompt、enhance_style。参考输入为 references、mask、markup。
- 输出控制包括 size、resolution、quality、output_format、output_compression、background、n、complexity。特殊字段包括 frame_count、frame_duration_ms、svg、num_layers、layers、moderation、nsfw_check（布尔）。max_cost 和批次上限采用 Money 对象。字段约束以第二至五组为准。
- 兼容字段为 family、channel、explicit_model、width、height、execution_mode、size_policy、svg_model、svg_reasoning_effort。按 ADR-01 解析，拒绝冲突组合。
- 返回类型按职责划分为 ProviderInfo、ModelSummary、ModelInfo、CostEstimate、BatchCostEstimate、CostInfo、TaskView、BatchView、WaitResult、ImageArtifact、ArtifactGroup、ExportResult、ActionHint、ErrorDetail、WarningDetail。成功入队、正常等待超时、成功查到 failed 任务均可 ok=true。非法输入或本次提交被预算拒绝为 ok=false。
- ActionHint 包含 tool 和 arguments。ErrorDetail 保留 code、message、retryable、next_action，按需附 field、received、allowed、suggested_action 和第五组安全字段。WarningDetail 使用 code 和相关上下文，支持 SIZE_MISMATCH、RESOLUTION_IGNORED、SIZE_RECOMMENDATION、ESTIMATE_UNAVAILABLE、ESTIMATE_PARTIAL、ENHANCEMENT_COST_EXCLUDED、REFERENCE_URL_EXPIRING、LEGACY_ARGUMENTS。两种警告表示由同一事实生成。

#### 发现资源

七个固定资源为 `imagegen://capabilities`、`imagegen://providers`、`imagegen://models`、`imagegen://prompt-guide`、`imagegen://recovery-guide`、`imagegen://tool-examples`、`imagegen://cost-guide`。型号模板为 `imagegen://models/{provider}/{model}`。旧 `gptimage://capabilities`、`gptimage://prompt-guide`、`gptimage://recovery-guide` 映射到同名新资源，`gptimage://tool-guide` 映射到 `imagegen://tool-examples`。`optimize_ecommerce_prompt` 保留原入口，按多型号和不同交付场景提供建议。


- 模型选择示例仅为拟议 MCP 参数，不会执行。

```json
{"request":{"model":"zhenzhen-image-g-v2.6-sunburst","prompt":"蓝色陶瓷杯矢量图","output_format":"svg","svg":{"model":"gpt-5.4-mini"},"idempotency_key":"cup-svg-01"}}
```

```json
{"request":{"model":"zhenzhen-image-nb-3-layer-decomposition","references":[{"local_path":"D:/assets/cup.png"}],"num_layers":4,"resolution":"2k","idempotency_key":"cup-layers-01"}}
```

## 5. ADR-03　供应商适配、远端生命周期与异常恢复

<a id="adr-03-adapters"></a>
### 第一组　Provider Adapter 架构与接口职责（九项已确认）

单一后台复用调度、幂等与存储。按能力组合接口，使不支持估价或上传的服务无需实现空方法，新增同类服务不必在调度器增加供应商分支。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 独立目录 | `providers/apiSeedanceNz/` 和 `providers/aiT8starOrg/` 各自维护 adapter、client、catalog 和 responses。前者另有 upload、pricing 和 encoders，后者沿用原请求构造与通道规则 | 4.7 |
| 2 依赖边界 | 启动装配层显式注入具体实现。mcp_api 业务分派、generation、scheduler、repository、artifacts 和 prompts 只依赖公共契约，不读供应商 JSON | 2.12、4.7 |
| 3 能力接口 | 分离 GenerationProvider、QueryableProvider、UploadProvider、PricingProvider。按型号、通道及格式检查实际能力，不用空方法模拟支持 | 2.12、4.7 |
| 4 类型化目录 | Python 静态声明 23 个型号，OpenAPI 作为离线契约测试依据。运行时无需 YAML、远端目录或 SQLite 型号配置 | 2.1、2.12 |
| 5 纯编码器 | `apiSeedanceNz` 按系列划分四个纯编码器，覆盖 17 个型号、18 个请求分支，共用本服务客户端。禁用 I/O、重试、状态写入和擅改提示词或型号 | 4.3、4.8 |
| 6 提交回执 | SubmissionReceipt 区分 accepted、completed、rejected、unknown。调度器按证据判定下一步，禁止将未知当作拒绝 | 4.9、5.2 |
| 7 查询快照 | RemoteTaskSnapshot 映射远端状态并保留原值。单次查询失败独立记录，不覆盖已确认进度或触发重提 | 4.9、5.5 |
| 8 结果清单 | ResultManifest 将不同来源及分组转换为统一描述。artifacts 下载、解码、验证和保存。缺件不可报成功，内部敏感来源不返回 Agent | 4.9、6.1、6.3 |
| 9 轻量扩展 | 单进程共享后台、静态注册与显式依赖注入。无动态插件、任意 Base URL、第三方注入框架、独立微服务或外部队列。复用现有实现，按职责组织文件 | 2.12、4.7 |

#### 公共模块与能力

目标根为 `src/zhenzhen_imagegen/providers/`。`contracts.py` 定义接口及统一类型，`registry.py` 汇集能力与型号，`router.py` 按 ADR-01 选路，`errors.py` 定义公共错误，`http.py` 复用 HTTP 创建与网络策略，`__init__.py` 提供稳定入口。除已确认的 Provider 目录名外，Python 模块使用 snake_case。文件划分为逻辑边界，允许复用现有模块。

| Python Protocol | 异步方法及返回值 | apiSeedanceNz | aiT8starOrg |
|---|---|---|---|
| GenerationProvider | `submit(request: PreparedGenerationRequest, context: SubmissionContext) -> SubmissionReceipt` | 支持 | 支持 |
| QueryableProvider | `query(remote_task_id: str, context: QueryContext) -> RemoteTaskSnapshot` | 支持 | 仅支持查询的异步组合 |
| UploadProvider | `upload(asset: VerifiedAsset, context: UploadContext) -> UploadedAsset` | 支持 | 不提供 |
| PricingProvider | `estimate(request: PreparedGenerationRequest, context: EstimateContext) -> CostEstimate` | 支持 | 不提供 |

型号声明包括 provider、model_id、display_name、model_family、supported_operations、execution_modes、input_constraints、output_constraints、pricing_capabilities、encoder 和 verification_status。新增服务时注册目录、实现所需接口、适配配置及凭据并补齐测试与文档。只有引入新业务能力才扩展公共模型。

四个编码器 `gpt_image_25.py`、`gpt_image_26.py`、`nano_banana_2.py`、`nano_banana_3.py` 分别覆盖 2、5、7、4 个分支。仅将已准备好的输入转成目标字段。素材上传、估价、网络请求与状态变更位于编码器之外。

#### 回执、快照与交付

- SubmissionReceipt 携带 outcome、provider、remote_task_id、provider_status、result 及适用的错误和安全重试证据。accepted 须有可信远端 ID，进入查询。completed 须有结果，进入原件处理。rejected 须有明确拒绝证据，再判断失败或安全重试。unknown 进入对账，不自动重新生成。
- RemoteTaskSnapshot 携带 provider、remote_task_id、status、provider_status、result、usage、error。统一状态为 pending、running、completed、failed、unknown。未知上游状态与查询传输失败分开处理，保留原始证据。远端 completed 不直接映射本地 succeeded。
- ResultManifest 包含 artifact_type、expected_count、artifacts、complete。支持 single_image、image_group、animated_gif、vector_svg、layer_group。逐项记录 image_index、source_type、受保护的来源及适用的 z_index、is_background。保留 URL 或内联数据仅供内部处理，不向普通响应和日志泄露签名 URL 或 Base64 原件。artifacts 负责格式、尺寸、动画、矢量安全、层序、SHA-256 及原件持久化，清单完整性与实际落盘分别核验。

<a id="adr-03-http"></a>
### 第二组　HTTP 客户端、连接池、超时与网络策略（十项已确认）

共享后台统一装配网络策略，隔离连接池与凭据，避免按任务或轮询重复建连。下列数值是已接受的初始配置，后续以隔离压测和经授权的实测校准，不作为性能实测结论。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 客户端生命周期 | 每个已配置 Provider 各用一个长生命周期 `httpx.AsyncClient`，复用其上传、估价、生成和查询连接。下载独享无供应商凭据客户端。按需装配，关闭或启动失败时释放已创建的资源并执行 `aclose()` | 4.10、5.8 |
| 2 连接池 | 采用下表的独立连接池。业务信号量继续按 ADR-02 第四组执行，增加连接数不扩大任务容量或生成并发 | 4.10、5.8 |
| 3 超时 | 按操作分别限制连接、读取、写入和等待连接池的时间。正常执行的所有阶段、重试、排队和落盘共用入队起 600 秒绝对期限，取先到者。提交读超时按受理证据处理 | 4.10、5.8 |
| 4 DSH 兼容 | 在构建客户端前规范化 NO_PROXY，合并大小写条目、去重，将独立的 `[::1]` 规范为 `::1`，保留其他绕过项。避免底层重读原始代理配置。不修改系统、用户或 Host 配置。保留手册兼容配置及离线测试，无需启动 DSH | 4.11、7.6 |
| 5 标准代理 | 复用 HTTP_PROXY、HTTPS_PROXY、ALL_PROXY、NO_PROXY 及系统支持的小写形式。匹配绕过规则或无适用代理才直连，指定代理失败不得静默绕过。不新增项目专属代理变量 | 4.11 |
| 6 凭据隔离 | 按请求校验固定 HTTPS Origin 的协议、完整主机名和有效端口，再注入对应 Bearer。下载及自有公网直链不携带供应商凭据。WMI 受限环境白名单覆盖 ADR-01 五个配置字段及必要代理、CA 配置 | 4.11、4.12、7.6 |
| 7 TLS 与跳转 | 保持证书和主机名验证，兼容受信任 CA、SSL_CERT_FILE 和 SSL_CERT_DIR。禁止关闭校验。全部 API 禁止自动重定向。原件下载最多手动跟随三次，逐跳校验地址、协议、内部地址限制、HTTPS 降级、认证头和敏感 Cookie | 4.12 |
| 8 请求头 | API 使用 `User-Agent: zhenzhen-imagegen-mcp/<version>`，读取安装包版本，Accept 为 application/json。按请求使用 JSON 或由 httpx 生成 multipart boundary。仅适用的 Seedance 提交携带 Idempotency-Key 和可选 X-Max-Cost。客户端标识不含用户、路径、设备、会话或密钥 | 4.12 |
| 9 分层错误 | 保留 phase、网络 cause、业务 code 和受理及计费证据。上层决定重试，HTTP 层不自动重放收费请求。提交读超时且无证据时返回 SUBMISSION_UNKNOWN，查询读超时只续查原 ID | 4.13、5.8 |
| 10 网络诊断 | 沿用本地结构化日志，不新增外部观测服务。记录 Provider、操作、方法、路径模板、HTTP 状态、耗时、尝试数、代理使用情况（未知可空）、异常类别及本地任务关联标识 | 4.13 |

#### 连接池初值

| 客户端 | max_connections | max_keepalive_connections | keepalive_expiry（秒） | pool_timeout（秒） |
|---|---:|---:|---:|---:|
| apiSeedanceNz | 20 | 10 | 30 | 10 |
| aiT8starOrg | 12 | 6 | 30 | 10 |
| 原件下载 | 6 | 3 | 15 | 10 |

#### 各阶段超时初值（秒）

| 操作 | Connect | Read | Write | Pool |
|---|---:|---:|---:|---:|
| 上传参考图 | 15 | 60 | 120 | 10 |
| 费用估价 | 10 | 30 | 15 | 10 |
| 异步生成提交 | 15 | 120 | 60 | 10 |
| 远端查询 | 10 | 30 | 10 | 10 |
| 同步生成 | 15 | 任务剩余时间 | 120 | 10 |
| 原件下载 | 15 | 120 | 15 | 10 |

Read 和 Write 分别限制等待下一段响应数据和发送请求数据的时间。还须用任务绝对截止时间约束整个操作，防止慢速分块、重试或跳转累积超时。Agent 等待期限与网络期限独立。

#### 故障与脱敏

网络原因码包括 `PROXY_CONFIG_INVALID`、`PROXY_CONNECTION_FAILED`、`DNS_RESOLUTION_FAILED`、`TLS_VERIFICATION_FAILED`、`CONNECT_TIMEOUT`、`POOL_TIMEOUT`、`WRITE_TIMEOUT`、`READ_TIMEOUT`、`CONNECTION_INTERRUPTED`、`REDIRECT_REJECTED`、`RESPONSE_TOO_LARGE` 和 `INVALID_PROVIDER_RESPONSE`。只根据证据归因。禁止在日志和异常中暴露 API Key、Authorization、代理认证地址、完整签名 URL、Base64、原图、完整提示词或原始响应体。

<a id="adr-03-lifecycle"></a>
### 第三组　远端任务提交、轮询与状态机（十项已确认）

本地任务是跨 Host 查询和恢复的依据。远端执行、原件交付及本地结案分别记录，避免等待超时导致重复计费，也避免在下载阶段占用生成名额。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 生命周期 | 先校验、查重、原子持久化，再执行生成流程的外部操作。收费请求前记录提交意图。收到 ID 和成功结果先留证，原件完整校验和登记后才成功 | 5.1、5.2 |
| 2 标识 | 分离 task_id、batch_id、idempotency_key、upstream_idempotency_key、remote_task_id 与每次独立的 attempt_id。远端身份按 provider、credential_identity、remote_task_id 联合唯一 | 3.6 |
| 3 ID 保全 | 先保存 X-Task-Id，再读取正文并比对 task_id、id。正文超时可凭唯一可信头 ID 查询。多处冲突留证并暂停自动处理，200 无 ID 且无可信结果进入 unknown | 4.14、5.2 |
| 4 状态映射 | 按系列映射 data.status，分开保留原值、标准化状态及本地状态。未知值不抹除最后可信进度 | 4.14 |
| 5 迁移 | 所有状态写入经仓储校验允许的迁移、证据、权限及 revision。冲突时重读，不覆盖较新结果，不将恢复转为生成 | 3.6、5.9 |
| 6 轮询 | 共享后台对同一远端任务仅一个执行者。首次默认 5 秒，可在 3–5 秒错峰。正常 5 秒，失败按 5/10/20/30 秒封顶退避，成功复位。429 遵守有效 Retry-After，不越过期限。查询不计生成尝试 | 5.5、5.9 |
| 7 异常 | 未知状态、非 JSON、502/503 保留证据并限时复查。401/403 暂停自动查询并提示。404 短期复查，持续缺失转待对账。成功缺件仅恢复取件，拒绝旧状态覆盖成功 | 4.14、5.9 |
| 8 超时对账 | 正常期限不延长。仅对有可信远端 ID 且结果未决的任务自动低频查询和取件。间隔 60 秒，最多 30 分钟，最多 2 个并发且包含在全局 6 个查询名额内。期满保留手动恢复入口 | 5.10 |
| 9 名额 | 未完成容量、远端生成占用和下载并发独立管理。远端成功即释放生成名额，仍可能在执行的 unknown 保守占用。人工结案独立于远端占用 | 5.11 |
| 10 重启 | 先加载存量、重建占用与轮询计划，再开放调度和新任务接收。不重置尝试次数、原期限或对账期限，不重复提交 | 3.6、5.11 |

#### 允许的本地迁移与占用

| 当前状态 | 可迁移目标 | 占未完成容量 | 占生成名额 |
|---|---|---|---|
| queued | uploading、submitting、failed、expired | 是 | 否 |
| uploading | queued、submitting、failed、expired | 是 | 否 |
| submitting | running、materializing、retry_wait、failed、unknown | 是 | 是 |
| running | materializing、failed、unknown | 是 | 是 |
| retry_wait | submitting、expired、failed | 是 | 明确未送达时否 |
| materializing | succeeded、recovery_pending | 是 | 远端成功后否 |
| unknown | running、materializing、failed、closed | 是 | 可能执行时是 |
| recovery_pending | materializing、succeeded、closed | 是 | 远端成功后否 |
| succeeded、failed、expired | 无 | 否 | 否 |
| closed | 无 | 否 | 未决远端占用独立保留 |

只有确证未送达才可由 submitting 转 retry_wait。禁止 unknown、running、materializing 和已结束任务回到提交路径。恢复时仅以可信证据推进状态，结案原件找回保持 closed。历史数据保留原状态及映射。远端仍未决时，不以对账到期、进程重启或本地结案推断远端已停止。无终态证据时，仅按第四组的独立授权流程释放本地名额。

#### 远端映射、截止时间与恢复

`apiSeedanceNz` 四系列均将 NOT_START、SUBMITTED 映射为 pending，IN_PROGRESS 映射为 running，三者本地均为 running。SUCCESS 映射为 completed，转 materializing，缺件则转 recovery_pending。FAILURE 映射为 failed。仅 GPT Image 2.5、2.6 和 NB2 另接受 completed、failed。NB3 未声明这两个小写值。查询错误和未知原值单独记录。终态停止常规轮询。

600 秒自入队计算。未提交则 expired，已发送但无可信终态则 unknown。以正常截止点为基准持久化独立对账截止时间，重启不补发错过的查询，不重新计算窗口。仅用原服务、原凭据身份和原 ID 续查。无可信 ID、ID 冲突或认证暂停时不得盲查。对账中恢复 running 也不得重新获得 600 秒。对账期满仍未决时保留 unknown。对账期间确认成功可在恢复期限内下载，已成功但取件未完整则保留 recovery_pending。自动对账不上传、不估价、不提交生成。用户主动恢复和后台对账共用同一远端查询执行者。

至少持久化 task_id、provider、credential_identity、remote_task_id、provider_status、normalized_status、submitted_at、last_polled_at、next_poll_at、poll_failure_count、deadline_at、reconciliation_deadline_at、revision 及提交和占用证据。重启时优先恢复已有成功结果的取件，再按可信 ID 续查未决任务。确证未发送且仍符合条件时恢复排队或安全重试。其余送达不明的提交留在 unknown。

#### 接口映射及执行顺序



下表和增强费用说明仅适用于 `apiSeedanceNz`。`aiT8starOrg` 保留 `/v1/images/generations`、`/v1/chat/completions` 和既有异步查询 `/v1/images/tasks/{id}`，不套用另一服务的上传、估价或请求头。

| 阶段 | 新路径与行为 | 失败边界 |
|---|---|---|
| 参考图 | POST /v1/files/upload，multipart 字段 `file`，JPG/JPEG/PNG/WebP 逐张上传。按 ADR-02 第三组复用或刷新签名 URL，已有公网直链跳过上传 | 校验文件类型、哈希、权限、预算与用户外传意图。局部失败不提交生成，不把本机路径发给供应商 |
| 估价 | POST /v1/image/generations/estimate，复用生成体。契约注明免费、不建任务、账户每分钟最多 120 次 | 按账户节流。estimate_available=false 不得显示为零。展示 amount、currency、approximate、range、confidence、basis（如有） |
| 提交 | POST /v1/image/generations，Bearer、明确 User-Agent、稳定的 Idempotency-Key；可选 max_cost 映射 X-Max-Cost | 上限只约束预估，同币种，超出或无法估价按契约拒绝。不得承诺最终扣款上限 |
| 持久化 | 先保存 X-Task-Id，再核对正文 task_id 或 id，仅使用无冲突的可信 ID 查询。记录本地 ID、远端 ID、供应商、凭据身份及提交证据 | 多处 ID 冲突、无法落库或无 ID 且送达不明时保留证据，停止重复生成 |
| 轮询 | GET /v1/image/generations/{task_id}，同密钥正常每 5 秒查询（契约建议 3–5 秒）。远端 ID 作为不透明单路径段编码。以 data.status 为准 | NOT_START、SUBMITTED、IN_PROGRESS 非终态；SUCCESS、FAILURE 为终态。前三系列另接收 completed/failed。未知值、查询超时仅查原 ID |
| 结果 | 读取 data.result_url 或 data.data.content.image_url。失败看 data.fail_reason，实扣看 data.usage.amount/currency。优先下载，NB2 两个低价型号按 2 小时，其他约 24 小时 | HTTP 200、已受理、远端成功、本地完整落盘分开。链接过期先查原任务，绝不自动重画 |

<a id="adr-03-retry"></a>
### 第四组　幂等、重试、故障恢复与重复计费防护（十项已确认）

四份新契约均声明已有任务时可按 Idempotency-Key 返回原任务，但未明确保留期限、并发冲突和异参行为。远端去重不能单独证明一次提交可以重发。保留本地 SQLite 约束和证据链，不引入额外的工作流引擎。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 双层幂等 | 同一数据目录下所有 Provider 和 Host 共用 SQLite 唯一约束。`apiSeedanceNz` 叠加 Idempotency-Key。`aiT8starOrg` 仅使用本地保障，不发送无依据的请求头 | 3.7、4.15 |
| 2 远端键 | 对支持远端幂等的任务，首次提交前生成并持久化独立 UUID，安全重试、重启及切换 Host 后复用。不同意图使用新键，不透传 Agent 业务名称，不用内容摘要替代意图 | 3.7、4.15 |
| 3 版本化快照 | 保存冻结路由、生成参数、模板版本与渲染内容、费用条件、素材身份及顺序。排除等待和尝试字段、运行时刻、临时上传签名及密钥。保留旧摘要算法与原值 | 3.2、3.7 |
| 4 全状态复用 | 同键同业务输入始终返回原任务，包括失败、过期、未知、待恢复、已清理、已结案。异参返回 IDEMPOTENCY_CONFLICT 和脱敏 conflicting_fields，禁止自行换键或重新绘图 | 3.7、5.12 |
| 5 生成重试 | 仅明确未送达且故障暂时、期限和授权均允许时自动重试，含首次最多 3 次。固定服务、型号、通道、快照和上游键 | 4.15、5.12 |
| 6 分类计数 | 生成、上传、估价、查询、下载及本地事务分别计数。生成重试按 1–2 秒、2–4 秒随机退避。遵守适用的较长 Retry-After，不越过当前阶段期限 | 5.12 |
| 7 检查点恢复 | 由任务、尝试、上传、远端与原件记录共同证明已完成步骤。从可验证位置恢复，不从头运行。提交意图已写入但送达不明时进入 unknown | 5.13 |
| 8 素材一致性 | 入队记录本地素材 SHA-256，实际使用前核验读取内容，默认不长期保存全部源图副本。仅原摘要匹配时允许重新上传。变化时中止该项提交并定位 REFERENCE_FILE_CHANGED | 5.13 |
| 9 未决占用 | close_task 新增可选 release_unresolved_slot，默认 false。仅经用户独立确认风险才能释放，已结案仍占用时可补充授权。保留结案、幂等、原件和释放证据 | 5.14、7.7 |
| 10 仅恢复原件 | 先核验已有文件，补登记有依据的原件，只下载缺失或损坏项。失效链接先按原 ID 查询。无法取回时明确报告，重新绘制须另获授权并创建新意图 | 5.13、6.4 |

#### 快照与重试证据

对自有公网直链记录受保护的链接身份，不主动抓取，不假设内容永久不变。上传服务临时签名与自有链接身份分开处理。重放先查原键，配置变化不得给原任务换路由。等待参数、attempt_id、attempt_count、submitted_at 和 next_poll_at 不改变业务摘要。素材变化不影响已受理任务的原 ID 查询。

连接池超时、建连超时、临时 DNS、TCP 或代理故障须能证明请求未送达才可自动重试。读取或写入超时、断连、TLS 问题、响应不可解析、未知状态及 400/401/403/429/5xx 都不能单凭异常或状态码触发生成重放。明确拒绝和送达未知分别保留证据。供应商幂等键不放宽重试条件。

素材上传和免费估价对允许恢复的临时故障各最多 3 次总尝试，遵守各自频率和授权。查询沿用第三组轮询及对账期限。下载每个原件每轮最多 3 次，本地事务按仓储规则恢复。重启不清零同轮次数。

#### 故障检查点

| 最近证据 | 恢复动作 |
|---|---|
| TASK_CREATED、INPUT_VERIFIED | 恢复排队，重新核实素材和期限 |
| ASSETS_UPLOADED、COST_CHECKED | 复用有效上传，补齐缺项，复核报价适用性和授权 |
| SUBMISSION_PREPARED | 仅有意图无法证明未发出。确证未送达时按安全条件处理，否则留在 unknown 对账 |
| REMOTE_ACCEPTED | 使用原凭据身份及可信远端 ID 续查 |
| REMOTE_COMPLETED | 读取已保存的结果清单，不重新生成 |
| ARTIFACTS_DOWNLOADED | 核验摘要和来源，补登记或补取缺件，保留待确认原件 |
| ARTIFACTS_REGISTERED | 返回原结果，不覆盖、不重绘 |

#### 结案与释放授权

`release_unresolved_slot=true` 仅申请风险确认。可在本次结案时申请，或对 `expected_status=closed` 且仍占用的任务补充申请，后者不改变 closed 终态。可信远端 ID 优先对账，无 ID 时可提前处理。明确告知释放不会取消远端任务，仍可能收费，远端实际并发可能暂时超过 6，操作本身不会重新提交。仅布尔值、普通结案授权、超时或重启均不足以释放。确认后复核任务、revision 和剩余占用，原子记录释放时间、原因和授权证据，重复调用或迟到终态不得二次释放。调度器仍最多分配 6 个本地名额。

<a id="adr-03-results"></a>
### 第五组　响应解析、原件下载与异常分类（十二项已确认）

只按有依据的响应路径交付。区分供应商执行成功、可用原件数量、实际交付质量及预览可用性。完整交付才是 succeeded，部分原件可用也应让 Agent 看见。

| 决定 | 契约 | 验收任务 |
|---|---|---|
| 1 定向解析 | 各 Provider 的 responses.py 按型号与通道解析。Seedance 使用前述字段，T8 保留 Generations/Flux 的 data[].url、data[].b64_json、Chat 与异步解析。未知结构留证，不递归扫描 URL | 4.16 |
| 2 单图主备 | 优先 data.result_url，缺失时用 data.data.content.image_url。相同内容只登记一次，地址不同保留诊断并优先主结果，不凭签名差异增加数量。不安全地址拒绝下载，远端成功却无有效链接则 recovery_pending | 4.16 |
| 3 普通多图 | Seedance 的 GPT Image 2.5、2.6 官方及 NB2 Lite 的 n>1 逐型号取得真实完整列表证据后开放。未验证时提交前拦截并说明，不借用拆层结构、不自动拆单，不影响 generate_batch | 1.3、4.16、8.4 |
| 4 图层组 | NB3 优先读取 content.image_urls，按 layers[].url 和 zindex 核对。保留服务端顺序与原 zindex，本地 image_index 连续，背景别名不重复登记。核对数量、画布、PNG 及前景透明通道。缺层时允许查看和导出已验证部分 | 6.3、6.5 |
| 5 主动取件 | 持久化清单后立即排队，后台下载并发上限 3。按最早失效时间优先，同优先级按入队时间，避免单组长期独占。NB2 两款低价版按 2 小时，其他 Seedance 型号约 24 小时。Host 退出不停止取件 | 5.15 |
| 6 格式识别 | 实际字节和完整解码决定格式、MIME 及扩展名。普通静态格式偏差可警告交付。动画、矢量、明确要求的透明度或 PNG 图层能力缺失时保留候选待恢复或人工处理，不宣告成功。HTML 等错误页不登记 | 6.6 |
| 7 GIF | 保存完整动画原件、画布、帧数、各帧时长、总时长、循环次数、动画标记及摘要。尺寸偏差沿用确认流程，仍为动画的帧数或时长偏差仅警告。单帧报动画缺失，截断仅补件。静态预览注明原件含动画 | 6.6 |
| 8 SVG | 校验 XML、根元素、viewBox、画布及解析资源。检查脚本、事件属性、外部引用、外部实体、危险声明、嵌入 HTML 和主动内容。不安全候选隔离，禁止直接交付或内联，不擅改内容。安全原件可独立于 PNG 预览交付 | 6.6 |
| 9 质量提示 | 精确静态尺寸偏差始终提示并保留原件。明确目标比例的相对误差超过 1% 时警告。auto 不比较，分辨率档位不推断固定像素。预览失败不影响合格原件 | 6.6 |
| 10 原子落盘 | 预留空间，同文件系统流式写受管临时文件，计算 SHA-256，校验并保全证据，再原子发布和 SQLite 登记。崩溃后复核文件补登记，不覆盖正确原件 | 5.13、6.7 |
| 11 异常分类 | 保留 ARTIFACT_UNAVAILABLE，补充 cause、phase、中文指引和适用的 suggested_action。取件失败不重画，仅有原 ID 且能力允许时建议刷新链接 | 6.7、7.8 |
| 12 验收证据 | 区分契约声明、离线集成、真实供应商和 Host 展示。真实原件、脱敏账本留在 Git 忽略的 .cache/。可公开的脱敏 fixtures 经审查后入库，验收结论文档化。真实调用另获授权 | 8.4 |

#### 结果完整性与质量

NB3 文档只明确拆层相对路径，完整嵌套仍须验证。图层组返回 expected_count、available_count 和 complete。缺件时为 recovery_pending，逐项保留已验证文件与层序，只有证据可靠才标明缺失索引。恢复后保持既有原件身份。普通多图缺失同样不能以主图代替整组。链接有效期仅用于下载调度，不延长正常任务期限。

识别 PNG、JPEG、WebP、GIF、SVG，分别使用 .png、.jpg、.webp、.gif、.svg。实际静态格式不同且仍满足关键要求时按真实格式保存，不自动转码。目标比例 r 的相对误差为 `abs((width / height) / r - 1)`。精确尺寸提示包含请求值、实测值和实际减请求的宽高差。下载时将 Content-Type 的媒体类型去除参数和首尾空白后转为小写。缺失或空值在 received_file 中记为 null，不参与类型冲突判断。明确声明的非白名单类型仍脱敏为 other。历史 other 无法区分来源，不回写。质量警告包括 SIZE_MISMATCH、ASPECT_RATIO_MISMATCH、FORMAT_MISMATCH、FRAME_COUNT_MISMATCH、FRAME_DURATION_MISMATCH、MIME_MISMATCH 和 PREVIEW_UNAVAILABLE，沿用 ADR-02 的双表示。完整码表与兼容映射见 [ADR-05 第三组](design.md#adr-05-formats)。

取件阶段 phase 为 materialization。按证据区分 RESULT_URL_MISSING、RESULT_URL_EXPIRED、ARTIFACT_DOWNLOAD_FAILED、ARTIFACT_INCOMPLETE、IMAGE_DECODE_FAILED、ARTIFACT_FORMAT_UNSUPPORTED、ARTIFACT_COUNT_MISMATCH、ARTIFACT_DIGEST_CONFLICT、ANIMATION_MISSING、VECTOR_MISSING、LAYER_INCOMPLETE、SVG_UNSAFE、STORAGE_INSUFFICIENT、ARTIFACT_PERSIST_FAILED。工具仅建议当前可执行的恢复动作，查询不到原件时告知限制。

#### 跨阶段约束

**费用与授权。** `enhance_prompt` 默认关闭。仅显式启用且有非空提示词时发送，`enhance_style` 需配合启用。风格目录 GET /api/visual-styles 只有引用，暂不承诺在线枚举。增强按 Token 单独结算，含参考图可能另计多模态用量；预估不含增强费，生成失败不退已发生的增强费。将 400、401/403、503 模型/通道问题和 502/504 增强错误分类提示，不凭 HTTP 状态盲重试。保持仅在明确未送达等可安全条件下同一模型、同一请求键最多 3 次总尝试。查询、取件重试独立计数。

**apiSeedanceNz 任务顺序。** 本地校验与幂等查重 → 原子接收并预留磁盘 → 按授权解析素材、按需上传 → 全批按需估价、预算与授权校验 → 复核素材时效 → 持久化提交意图 → 单次远端提交 → 落库 ID → 查询 → 保存结果清单 → 校验并登记原件。已受理任务按远端终态释放生成名额，待轮询阶段保留名额、释放 HTTP 连接。重启先从 SQLite 重建占用，未决提交也保守计入，禁止以重启绕开上限。600 秒包含排队、上传和存储。未发出则 expired，已发出但终态未知则 unknown，可按原 ID 恢复；已成功但下载不完整则 recovery_pending。缺少 ID 不得换键测试。明确区分历史结案与取消远端任务，后者无契约。停止接收和等待在途宽限 30 秒，其后仅持久化和释放资源。

**批处理。** 一批可混合两个 Provider 和不同型号，全部共享 ADR-01 的并发及容量。校验失败或剩余容量不足时整批不发外部请求；相同键和相同摘要复用，变更内容冲突。受理后允许部分失败，按输入顺序返回任务 ID、计费状态和后续动作。禁止自动将 n 拆成多次计费；分层按一个任务管理。只对明确到齐的结果返回成功。

## 6. ADR-04　SQLite 数据模型、数据库迁移与历史兼容

<a id="adr-04-storage"></a>
### 第一组　数据库总体架构与版本升级（十项已确认）

现有 v1–v4 脚本累计定义 21 张表。仅加扩展表无法解除旧 CHECK，整库重建会扩大迁移风险。保留共享库及稳定结构，针对冲突逐表迁移。本组确定总体方向，核心表见第二组，扩展表见第三组，DDL 规则见第四组，升级与回滚见第五组。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 版本 | 新增 `schema_v5.sql`，禁止改写已发行 v1–v4 SQL。空库从 v1 逐级建立，旧库从当前版本顺序升至 v5。保留 user_version、schema_migrations、checksum、备份和完整性及外键检查 | 3.1、3.8 |
| 2 共享范围 | 每个数据目录只用一个业务库。各 Host 和 Provider 共享幂等空间、批次、模板、容量、历史及保留策略 | 3.2、3.9、5.1 |
| 3 局部重建 | 重建 tasks、attempts、reference_assets、image_artifacts、remote_tasks，逐一核对依赖外键、索引、触发器和查询。其余优先复用，保留 task_format_options 的历史选项，扩展 pending_image_artifacts | 3.1、3.8 |
| 4 扩展表 | 新增下列七张表，合计 28 张表（含 schema_migrations）。Provider 与型号仍静态注册，凭据来自配置。调度沿用状态及时间索引，不新增重复的排队、重试和轮询表 | 3.3、3.5、3.8 |
| 5 结构与快照 | 筛选、排序、调度、唯一性、外键和状态迁移依据独立建列。模型专有参数、快照、元数据、估价依据、结果清单和脱敏诊断按版本使用 JSON，检查 json_valid 及结构，不整包保存供应商响应 | 3.7、3.9 |
| 6 事务 | 沿用 STRICT 表、WAL、synchronous=FULL、foreign_keys=ON、busy_timeout=5000 ms 及共享 DatabaseWorker 单线程串行写入。只在短事务内更新业务事实 | 3.9 |
| 7 类型 | 采用下述统一类型与空值约定，保留既有合法身份和字段语义，金额精确计算 | 3.5、3.9 |
| 8 路径 | 文件系统保存原件、临时文件及必要的受保护响应证据。SQLite 保存索引、路径、摘要和元数据。新受管原件相对数据目录登记，对外解析为绝对路径。历史绝对路径兼容读取，身份核实后才转换。外部导出独立记录，排除自动清理 | 3.10、6.7 |
| 9 敏感缓存 | Windows 优先用当前用户范围 DPAPI 保护必要的上传及下载签名链接。通过独立接口支持其他平台。无安全存储时禁用敏感链接持久化，可用内存或原任务查询，禁止明文回退 | 3.3、3.11 |
| 10 历史保留 | 保留任务、批次、幂等键、旧摘要与原快照、远端 ID、原件及摘要、模板、授权、清理策略与事件。旧 cancelled 可查，closed 保持结案，已清理不得重画，未知费用不补零。旧 t8-star 兼容映射，不改变历史事实 | 3.2、3.4、3.8 |

#### 扩展表分工

| 表 | 关联及用途 |
|---|---|
| task_costs | 任务的预估、预算与独立结算依据 |
| batch_budgets | 批次预算、币种与整体估价依据 |
| upload_cache | 按 Provider、凭据身份和摘要隔离的上传记录、受保护链接及期限 |
| task_uploads | 关联任务、素材位置与对应上传记录 |
| result_manifests | 任务的结果清单、预期数量与完整性 |
| authorization_plans | 任务或批次作用域、动作、版本、费用和素材范围、时效、批准与消费事实 |
| slot_release_records | 关联任务和结案记录，保留未决名额释放授权、原因与时间 |

#### 事务、类型及文件边界

入队查重与容量检查、名额分配、提交尝试、远端 ID 登记、状态迁移、原件登记、风险授权消费和释放证据分别在对应操作的短事务内保持一致。批次原子接收。HTTP、轮询等待、下载、解码和用户交互在事务外完成，回写时复核版本及授权适用性。

本地 UUID、原始远端 ID、Provider 标识、完整型号、币种和金额均用 TEXT。金额采用规范化十进制字符串和 Python Decimal。UTC Unix 毫秒、字节数和 0/1 布尔值用 INTEGER，时间对外使用 UTC ISO 8601。SHA-256 用 64 位小写十六进制 TEXT，JSON 用受校验的 TEXT，必要密文用 BLOB。NULL 依字段表示未知、未发生或不适用，不用空串代替。金额零须有证据。

密钥与 Host 登录凭据不进入业务库。凭据身份使用不可直接还原密钥的稳定标识。DPAPI 不隔离同一用户权限下的进程。跨用户或跨设备迁移可能无法解密，须保留原任务与原件并提示缓存不可用；无有效凭据或原 ID 时不凭空恢复。原件正文不存入 SQLite。

<a id="adr-04-core"></a>
### 第二组　核心任务、批次、提交尝试与远端任务（十项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 核心任务 | 重建 tasks，分离快照版本和摘要算法版本。结构化保存身份、路由、输出目标、状态、占用和最新有效错误。实际交付尺寸由 image_artifacts 记录 | 3.12 |
| 2 批次 | batches 仅保留 batch_id、created_at。统计及状态按查询时的关联任务计算，预算归 batch_budgets | 3.13 |
| 3 关联 | batch_items 保留每个输入位置和 reused。tasks.batch_id 仅表示首次创建批次。复用不改归属、不重复占位或计入新增费用 | 3.13 |
| 4 提交尝试 | 保留 attempts 联合主键，扩展独立尝试 ID、受理证据、错误和退避。只有生成提交才创建记录 | 3.14 |
| 5 远端任务 | 重建 remote_tasks。每个本地任务有零或一条远端关联，持久化受理、状态、轮询和对账。无远端 ID 的同步任务不造记录 | 3.14 |
| 6 生成占用 | tasks 显式记录占用，统计不依赖业务状态或远端关联。独立授权释放时同步写 slot_release_records | 3.15、5.14 |
| 7 关键事件 | task_events 记录重要业务变化及脱敏上下文。普通成功轮询只更新 remote_tasks 统计，不逐次新增事件 | 3.15 |
| 8 索引 | 保留历史、状态、型号、调度及关联索引，增加 Provider 历史、占用和到期轮询索引。用实际查询及 EXPLAIN QUERY PLAN 验证 | 3.16 |
| 9 原子操作 | 仓储按业务动作执行短事务。以 revision 和期望状态校验，冲突后重读，禁止无条件覆盖 | 3.15 |
| 10 型号兼容 | family 统一迁为 model_family，原始值保留在旧快照，兼容层还原旧契约。取消旧型号拼接和尺寸推导对新任务的数据库约束，注册表校验新调用，历史读取不要求型号仍可生成 | 3.12 |

#### tasks 字段分组

遵循第一组的类型规则。ID、枚举、摘要、路径引用及 JSON 使用 TEXT，版本号、时间戳、计数、像素值、占用标记和 revision 使用 INTEGER。下表是逻辑字段，约束按第四组落实，完整 SQL 在实施时验证。

| 分组 | 字段与约束 |
|---|---|
| 身份 | task_id 主键，batch_id 可空外键，idempotency_key 全局唯一且必填，upstream_idempotency_key 可空且唯一，snapshot_version、digest_version 独立必填 |
| 路由 | provider、resolved_model、operation、provider_execution_mode、contract_version 必填，credential_identity 按适用性填写，model_family、channel 可空。operation 取 text_to_image、image_to_image、animated_gif、vector_svg、layer_decomposition。执行协议取 sync 或 async。T8 兼容 images、flux、chat，Seedance 允许通道为空 |
| 输出 | requested_size、width、height、resolution、output_format、expected_count 可空。仅精确尺寸填写宽高，比例和档位不推算像素 |
| 快照 | input_digest、resolved_digest、snapshot_json 必填，分别表示原业务输入、冻结请求摘要和版本化内容。差异参数保留在 JSON |
| 调度 | status、created_at、updated_at、deadline_at、completed_at、attempt_count、next_attempt_at、revision。完成与重试时间按状态可空。状态表见 ADR-03 第三组，cancelled 仅供旧记录读取 |
| 占用 | generation_slot_held 为 0 或 1，默认 0。slot_acquired_at、slot_released_at 和 slot_release_reason 可空。提交前占用，确证未送达进入安全退避时释放，远端终态释放。可能执行的 unknown 或普通结案仍保留占用，独立授权例外见 ADR-03 第四组 |
| 错误 | error_category、error_cause、error_phase、error_message、response_ref 均可空。只保留最近有效错误和受保护证据的引用 |

#### 批次、尝试、远端与事件

- `batches(batch_id, created_at)` 保留原主键。`batch_items(batch_id, input_index, task_id, reused)` 以前两列为联合主键，关联批次和任务。索引 0–19，reused 为 0/1。按输入位置返回，可重复关联同一 task_id。统计保留位置，新增费用和占用按新任务去重。
- 批次状态按关联任务计算。含 unknown 或 recovery_pending 时优先 attention_required，并展示其他进度。全部未开始为 pending，执行中为 running，全部成功为 succeeded，部分成功其余失败或结案为 partial_success，全部结案为 closed，全部失败或过期且无成果为 failed。混合终态边界在 DDL 与查询验收时核对。
- `attempts` 保留 (task_id, attempt_no) 主键及 1–3 限制。新增记录有唯一 attempt_id，旧记录保留原身份。started_at、finished_at 表示提交阶段。submission_certainty 兼容 prepared、not_sent、unknown、response_received、rejected，增加 accepted。记录 http_status、error_category、error_cause、error_message、response_ref、header_remote_id、body_remote_id、retry_after_ms。头与正文证据分别保存，冲突不得绑定远端任务。
- `remote_tasks` 以 task_id 为主外键，联合唯一 (provider, credential_identity, remote_id)。remote_id 对应逻辑 remote_task_id，accepted_attempt_id 关联本任务受理尝试。记录 remote_status、normalized_status、submitted_at、accepted_at、updated_at、terminal_at、last_polled_at、next_poll_at、poll_count、poll_failure_count、last_poll_error、reconciliation_started_at、reconciliation_deadline_at、reconciliation_count、polling_paused_reason、last_response_ref、failure_reason 和独立 revision。旧凭据身份缺失时不猜测当前凭据。
- `task_events` 保留 event_id、task_id、from_status、to_status、reason_code、created_at，新增 event_type、attempt_id、task_revision、details_json。记录创建与复用、上传和估价完成、提交准备与受理或未知、安全重试、远端状态变化、首次重要查询故障与恢复、对账起止、取件及登记、终态、结案和授权释放。

#### 索引与仓储事务

保留 tasks_history、tasks_status_history、tasks_model_history、tasks_ready、batch_items_task、task_events_task 及 attempts 联合主键。新增 tasks_provider_history(provider, created_at DESC, task_id DESC)、tasks_held_slots(task_id) WHERE generation_slot_held=1、remote_tasks_poll_due(next_poll_at, task_id) WHERE next_poll_at IS NOT NULL，以及 attempt_id 唯一索引。

| 动作 | 同一事务内的事实 |
|---|---|
| accept_batch | 查重、容量、批次、任务、输入位置及复用标记 |
| begin_submission | 名额申请、尝试计数、attempt 与提交意图 |
| record_remote_acceptance | 可信远端身份、受理尝试、任务状态 |
| record_remote_terminal | 终态、结果证据与名额释放 |
| schedule_retry | 未送达证据、释放名额与重试时间 |
| mark_submission_unknown | 未决证据、转 unknown 并保留占用 |
| publish_artifacts | 已核实的原件、元数据和交付状态 |
| close_task | 状态与结案授权核验、结案记录 |
| release_unresolved_slot | 独立授权复核、释放占用、授权证据 |

关键变化同步写事件。按主键、期望状态与 revision 条件更新并递增版本，零行更新时回滚重读。网络和用户确认留在事务外。归属原批次的任务被复用时不重写历史字段。

<a id="adr-04-extensions"></a>
### 第三组　素材、上传、费用、结果与授权（十一项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 素材来源 | 重建 reference_assets，一条记录标识一个输入位置。参考图有序，蒙版与标注层互斥且不占参考图名额 | 3.17 |
| 2 上传缓存 | upload_cache 按 Provider、凭据身份和内容摘要隔离。允许刷新后保留旧收据 | 3.18 |
| 3 上传关联 | task_uploads 记录估价和生成实际使用的上传版本。公网直链不造上传记录 | 3.18 |
| 4 任务费用 | task_costs 每任务至多一行，分开保存预估、预算、实际结算、退款及增强费用。独立询价不建任务 | 3.19 |
| 5 批次预算 | batch_budgets 每批至多一行。保存预算判断依据，按查询时的任务结算汇总实际费用 | 3.19 |
| 6 结果清单 | result_manifests 每任务至多一行。保留供应商结果证据，独立保护下载来源 | 3.20 |
| 7 正式原件 | 重建 image_artifacts，按任务与结果索引定位，保留实际尺寸、格式和摘要 | 3.20 |
| 8 格式元数据 | 复用 image_format_metadata，以相同联合键关联正式原件，按版本保存格式信息和逐件警告 | 3.20 |
| 9 待登记候选 | 扩展 pending_image_artifacts，仅记录真实存在的候选文件，保留校验结论和证据等级 | 3.21 |
| 10 名额释放 | slot_release_records 每任务至多一条，关联任务和结案记录，独立核验授权和占用 | 3.22 |
| 11 历史保护 | 核心关联限制删除（RESTRICT）。缓存失效、文件清理与业务历史分开处理 | 3.18、3.22 |

#### 素材与上传

- `reference_assets` 使用 UUID 主键 asset_id 和任务外键 task_id。asset_kind 取 reference、mask、markup。仅 reference 填 input_index（0–15），role 可选，表达语义用途。created_at 记录登记时间。
- source_kind 三选一。local_file 记录 local_path，task_artifact 通过 (source_task_id, source_image_index) 引用 image_artifacts，public_url 保存 source_url_digest 和受保护的 source_url_encrypted。各来源字段互斥。本地与历史原件须有 sha256、mime_type、bytes、width、height。公网直链允许未知，不主动抓取或补造元数据。
- `upload_cache` 以 upload_id 为主键，保存 provider、credential_identity、asset_sha256、file_type、mime_type、bytes、url_encrypted、uploaded_at、expires_at、reusable_until、last_used_at、invalidated_at、invalid_reason。按响应 expires_in 计算期限，通常为 24 小时，提前 30 分钟停止复用。建立 upload_cache_lookup(provider, credential_identity, asset_sha256, reusable_until DESC)，前三列不作永久唯一键。共享后台合并并发上传，写入时在事务内复核。
- `task_uploads` 以 task_upload_id 为主键，关联 task_id、asset_id、upload_id，记录 purpose（estimate 或 generation）、reused、linked_at、superseded_at。刷新时保留被替代的关联。过期清除链接密文，保留摘要、时间、失效原因和使用历史。

#### 费用与预算

- `task_costs` 以 task_id 为主外键。估价保存 estimate_status、estimated_amount、currency、approximate、estimate_basis_json、estimate_range_json、estimate_confidence、estimated_at。预算保存 max_cost、budget_currency、budget_status、budget_checked_at。
- 结算保存 actual_amount、settlement_status、settled_at、refund_amount、usage_json。状态取 unknown、pending、settled、not_charged、partially_refunded、refunded。增强项独立保存 enhancement_enabled、enhancement_amount、enhancement_currency、enhancement_usage_json。金额沿用十进制文本，缺证据不推断零费用或退款。
- `batch_budgets` 以 batch_id 为主外键，保存 max_total_cost、budget_currency、estimated_totals_json、estimated_count、unavailable_count、reused_count、estimate_complete、budget_status、checked_at。估价分币种保存。实际汇总区分全部关联任务与本批新增计费任务，各自按 task_id 去重、按币种列示并报告未结算数。

#### 清单、文件与候选

- `result_manifests` 以 task_id 为主外键，保存 manifest_version、artifact_type、expected_count、reported_count、manifest_json、manifest_digest、sources_encrypted、expires_at、received_at、updated_at、revision。脱敏清单逐项保存 image_index、source_ref 以及适用的 z_index、is_background。有效期取已知来源中最早值。结合正式记录、候选、清理记录和文件核验判断交付进度与可用性，候选不计为正式交付。
- `image_artifacts` 主键为 (task_id, image_index)，普通图最多四张，拆层最多六张（索引 0–5）。保存 artifact_type、唯一 local_path、path_kind（managed_relative 或 legacy_absolute）、sha256、mime_type、bytes、width、height、revised_prompt、created_at。首次交付缺件进入 recovery_pending。交付后清理、丢失或内容改变保留 succeeded，通过 artifact_cleanup_status、事件及文件校验反映现状，不重复存可用标志。
- `image_format_metadata` 使用原件联合主外键。版本化 metadata_json 按需保存 GIF 动画、帧数、时序与循环，SVG viewBox 与安全检查，PNG 拆层的 z_index、is_background、透明通道及已知名称。逐件警告随原件记录，网络与费用信息另存。
- `pending_image_artifacts` 保留 (task_id, image_index) 主键、local_path、sha256、mime_type、bytes、width、height、revised_prompt、metadata_json，补齐 candidate_kind、validation_status、reason_code、evidence_level、created_at、updated_at。候选类别取 size_confirmation、format_mismatch、animation_missing、vector_missing、legacy_unverified、quarantined。普通静态图仅尺寸偏差时直接交付并警告，不进入确认。仅有 URL 或缺文件时不造候选，确认不能绕过 SVG 安全校验。

#### 授权续办（3.35 回审）

v4 的尺寸接受和结案记录没有通用授权范围，恢复计划只在进程内。将授权塞入任务快照会改变冻结事实且无法独立消费多项授权。按已确认修订新增 authorization_plans，以一张表及两个作用域索引换取独立核销。task_id 和 batch_id 恰选一项，均限制删除。plan_id 唯一，动作、服务、型号、任务版本、输入摘要、顺序素材摘要、数量、预算、凭据身份、截止时间分别保留。混合批次按作用域分别建计划，分项校验后同一事务消费。批准、拒绝、消费时间可空，时间以 UTC 毫秒记录。无可信历史身份不补绑。确认端不发生成请求，执行端在 BEGIN IMMEDIATE 中复核并条件更新，消费和对应意图一起提交或回滚。禁止写入密钥、会话对象和确认原文。样本与验证见 [SQLite 交接](sqlite.md)。

#### 释放与保留

`slot_release_records` 使用 UUID 主键 release_id 和唯一 task_id，记录 previous_status、remote_id_present、authorization_method、authorization_ref、risk_disclosure_version、reason、task_revision、released_at。可在结案时或结案后独立授权。复核任务版本、授权范围与仍持有的名额，同一事务更新任务、写释放记录及事件。不得重复释放，不保存完整对话、令牌或密钥。清理文件不级联删除历史记录。

<a id="adr-04-ddl"></a>
### 第四组　SQLite DDL、约束、索引与事务边界（十一项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 表结构 | 保留 v1–v4 SQL。重建 tasks、attempts、reference_assets、image_artifacts、remote_tasks。扩展 task_events、pending_image_artifacts。保留其余十四张表，新增第三组七张表 | 3.1、3.8 |
| 2 类型 | 新增和重建表使用 STRICT。按第一组类型及空值约定校验摘要、布尔、JSON、正像素和正字节数。未重建表保留兼容性 | 3.9、3.23 |
| 3 校验分工 | SQLite 强制键、唯一性、类型和稳定范围。Python 注册表负责供应商、型号、参数组合及尺寸，业务层校验预算和状态迁移。幂等与并发由业务事务及数据库约束共同保障 | 3.12、3.23 |
| 4 素材位置 | 参考位显式非空并按任务唯一。蒙版和标注共用一个互斥位置 | 3.17、3.23 |
| 5 上传归属 | 素材联合外键限定任务归属，每种用途仅一条未被替代的关联，保留历次上传 | 3.18、3.23 |
| 6 远端身份 | 已知凭据按 Provider、凭据身份、远端 ID 联合唯一。新异步绑定要求可信身份，旧身份不明不得借当前账户自动恢复 | 3.14、3.23 |
| 7 查询索引 | 第二组索引加上传与身份索引，复用等效键，不为 JSON 内部字段预建索引。用真实查询核对计划 | 3.16、3.23 |
| 8 短事务 | 关键写入使用 BEGIN IMMEDIATE，共享后台串行写。HTTP、下载、解码、文件移动和用户确认均在写事务外 | 3.15、3.24 |
| 9 版本控制 | tasks、remote_tasks、result_manifests 分别维护 revision，条件更新失败回滚重读，禁止因写冲突重新生成 | 3.24 |
| 10 文件登记 | 分阶段登记文件，启动对账。缺件、摘要冲突及已完成任务分别处理，不覆盖冲突文件、不重新生成 | 3.25、6.7 |
| 11 显式写入 | 不新增业务触发器。状态、费用、名额、事件与缓存切换由仓储方法显式维护 | 3.8、3.24 |

#### 约束与索引落点

v1 attempts 的 submission_certainty 不接受 accepted，必须重建才能扩展。保留旧联合主键及尝试次数限制。下列片段表达约束意图，完整 schema_v5.sql 和逐版本迁移仍待实施。

```sql
-- reference_assets 表内，task_id 与 asset_kind 均为 NOT NULL
UNIQUE (task_id, asset_id),
CHECK (
    (asset_kind = 'reference' AND input_index IS NOT NULL AND input_index BETWEEN 0 AND 15)
    OR (asset_kind IN ('mask', 'markup') AND input_index IS NULL)
)
```

```sql
-- task_uploads 表内，两列均为 NOT NULL
FOREIGN KEY (task_id, asset_id)
    REFERENCES reference_assets(task_id, asset_id) ON DELETE RESTRICT
```

```sql
CREATE UNIQUE INDEX reference_assets_position ON reference_assets(task_id, input_index)
    WHERE asset_kind = 'reference';
CREATE UNIQUE INDEX reference_assets_edit_layer ON reference_assets(task_id)
    WHERE asset_kind IN ('mask', 'markup');
CREATE UNIQUE INDEX task_uploads_active ON task_uploads(task_id, asset_id, purpose)
    WHERE superseded_at IS NULL;
CREATE UNIQUE INDEX remote_tasks_identity ON remote_tasks(provider, credential_identity, remote_id)
    WHERE credential_identity IS NOT NULL;
```

关联远端时核对任务的 provider 和受理尝试归属。通过唯一父键及复合外键约束 (task_id, provider) 与 (task_id, accepted_attempt_id) 分别引用 tasks 和 attempts 的对应字段。部分唯一索引不判断历史身份是否可信，新增绑定由仓储校验。未替代的上传记录仍需检查过期和失效条件。

#### 写入与恢复顺序

第二组事务表另补两项。刷新上传时在同一事务标记旧关联被替代、写入新关联。预算判断同时写入估价依据和判断结论。跨表更新逐一校验涉及的版本，任务另核对期望状态。任一条件更新影响零行时整笔回滚，重读后返回已有结果或重新判断动作是否适用。

下载到同卷临时文件，校验内容和摘要，持久登记可恢复的路径及摘要证据，再同卷原子移动到正式路径。正常暂存不触发人工确认，异常候选仍遵守第三组分类。最后在同一事务登记正式原件、格式元数据及交付状态。

启动时按登记证据核对临时及正式路径。下载中断仅从已有结果来源取件。移动后未登记的文件须核对归属和摘要再补登记。提交后响应丢失直接返回已有结果。摘要冲突隔离报告，交付后丢失保留原成功状态并报告不可用。所有恢复路径均禁止重发生成请求。

<a id="adr-04-migration"></a>
### 第五组　迁移、升级、回滚与历史兼容（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 触发方式 | 首次启动持数据目录独占锁，预检通过后自动迁移。另提供维护者只读预检入口，风险未消除时暂停 | 3.26 |
| 2 分级预检 | 区分阻断、警告和单项能力限制。原件缺失记录基线，缺 Provider 凭据仍可本地查询及导出 | 3.26 |
| 3 在途分类 | 逐状态核对旧任务及受理证据。迁移不提交生成请求，未知不重发 | 3.27 |
| 4 历史路由 | 仅对可信旧记录将 t8-star 映射为 aiT8starOrg，默认路由只影响新请求，凭据身份未知不猜测 | 3.2、3.27 |
| 5 摘要兼容 | 旧摘要版本 1，新多 Provider 摘要版本 2。先查键，按原算法核对，不批量重算 | 3.2、3.27 |
| 6 备份分工 | 数据库迁移自动创建并验证 SQLite 一致性备份，完整应用、配置和原件由升级维护流程保护 | 3.28 |
| 7 原子迁移 | 每个版本独立事务，失败回滚当前步骤。完成 v5 核验前不启动调度、清理或业务接入 | 3.1、3.29 |
| 8 双重核验 | 同时验证数据库结构完整性和业务事实，区分原有缺件与升级损失 | 3.8、3.29 |
| 9 原路径兼容 | 旧安装默认原地升级，保留数据目录和外部导出，新安装使用新目录，禁止因改名另建业务库 | 3.10、7.0 |
| 10 受控恢复 | 根据迁移提交和新增数据分阶段恢复。无通用 v5 降级脚本，不允许旧版直接使用 v5 | 3.30 |
| 11 多 Host | 接入前核验服务身份、版本、IPC 协议、数据库和能力版本。不兼容拒绝接入，不强停其他 Host | 3.31、7.0 |
| 12 验收矩阵 | 独立升级与回滚矩阵纳入第三层契约及集成测试，使用隔离样本和模拟供应商 | 3.32 |

#### 启动顺序与阻断条件

复用 InstanceLock 和 DatabaseWorker。获取锁后辨认版本、预检、核对在途、创建并验证备份、逐版本迁移、复核业务事实、恢复任务，再启动调度和清理并开放服务。独立预检不得触发建库、迁移、恢复或提交。锁冲突、未知版本、非空无版本库、历史脚本摘要不符、完整性或外键异常、空间或权限不足、备份不可验证均停止升级，给出原因和下一步。缺密钥仅限制相关远程能力，沿用 ADR-01。

IPC 握手核对 service_name、service_version、ipc_protocol_version、database_schema_version、capabilities_version。按协议兼容性判定，不将示例版本号写死。冲突时提示停止旧服务并重启相关 Host，禁止并行启动第二个写后台。核对 Windows WMI 启动时受限传递的双 Provider 配置，诊断不泄露密钥。

#### 旧任务和身份

| 旧状态 | 升级处理 |
|---|---|
| queued、retry_wait | 由旧版排空，未排空暂停切换，升级程序不代为提交 |
| submitting | 核查提交意图和受理证据，无法确认先暂停切换。可信受理仅按原身份查询 |
| materializing、recovery_pending | 保留来源、候选和恢复条件，仅继续取件或本地恢复 |
| unknown | 原样保留风险和占用依据，缺乏证据不重发 |
| succeeded、failed、expired、cancelled、closed | 保留原状态、历史、结案与授权证据，不重开任务 |

旧 family 映射到 model_family，保留原型号、channel、远端 ID、幂等键、原快照和摘要。仅在原供应商与凭据身份可核实时查询原远端 ID。已有幂等键在解析新默认值前核对，匹配返回原任务，不同或无法确认返回 IDEMPOTENCY_CONFLICT。历史绝对路径核对归属和摘要后才可转换，不移动外部导出。

**幂等与证据。** 旧键优先按原输入摘要查重，原判定不变；新版本记录已解析的 provider、适用通道、规范化请求、模板版本、渲染结果、模型、选项、费用条件、输入顺序和内容摘要。调用等待方式、易过期签名 URL 与 API 密钥不进入新业务摘要。单独保留稳定的上游键、上传收据、raw/normalized 状态、下载进度及费用证据。远端 ID 按供应商与凭据身份隔离。数据库、日志和 MCP 返回中不明文暴露密钥或签名查询参数。若需缓存签名链接，限受保护的短期恢复区，超期清理。收到响应先保全证据再更新可见状态。

#### 备份、提交与恢复

持锁停写后使用 SQLite backup API 创建不覆盖旧件的 `backups/<时间戳>-v4-to-v5/state.sqlite3`（目录名按实际版本生成）。同目录 manifest.json 记录源及目标版本、时间、文件字节数、SHA-256、各表行数、完整性及外键结果和原件清单摘要，不含密钥、签名链接或原始响应。正常迁移不移动或改写历史原件，不重复复制整套图片。完整升级另核实应用、锁定环境、配置、数据库及所需原件可恢复。

每步 BEGIN IMMEDIATE 后建表、转换复制、重建索引、核对数据和外键、登记迁移与 user_version，再提交。必要的外键开关在事务外调整，所有退出路径恢复并检查。提交后复查完整性及外键。业务比对覆盖任务 ID、数量、状态、创建时间、幂等键、批次位置与复用、尝试及证据、远端归属、路径和摘要及尺寸、模板代号与版本及内容、未知费用、授权、占用、清理记录和策略。原有缺件单列，禁止自动开启清理。

未提交时回滚当前事务。已提交且无新增业务数据时，核验备份后恢复匹配的旧程序、环境、配置、数据库和原件。已新增任务、计费、原件或无法排除新增写入时，先停写并保护新版现场，核对远端费用和幂等记录，由维护者选择恢复方案，禁止自动覆盖。恢复后重新核验再开放服务。

**配置。** 按 ADR-01 的独立凭据规则执行。Host 对话模型凭据独立，下载链路隔离鉴权并验证重定向和地址边界。

## 7. ADR-05　原件、资源和缺口

<a id="adr-05-resources"></a>
### 第一组　图像资源预算与大尺寸图片支持（十项已确认）

现有长边 4096、解码 16777216 像素、单件 32 MiB、总量 64 MiB 和提示词 32 KiB 无法覆盖新契约。按负载分别设限，避免普通任务一并放宽。以下新增预算是压测初值，不能据此宣称已通过真实验收。模型契约和已确认的并发限制仍生效。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 策略选择 | 内部 ResourcePolicy 由注册表按 Provider、型号、操作和分辨率选择，Agent 不传策略或覆盖预算 | 6.8 |
| 2 像素边界 | 长边及总像素同时校验，按实际尺寸检查，分辨率档位不推算固定像素 | 6.2、6.8 |
| 3 原件字节 | 同时限制单件与任务累计字节，按实际读取计数，不依赖 Content-Length | 6.8、6.9 |
| 4 内存 | 独立解码执行器逐件校验释放，不阻塞事件循环，不同时持有整组像素。首轮测单次大图额外内存峰值目标 1 GiB，暂不增设多进程服务 | 6.2、6.9 |
| 5 流式下载 | URL 按 256 KiB 初始块大小写同卷临时文件并计算 SHA-256。T8 Base64 等内嵌响应单独限制响应与解码预算 | 6.7、6.9 |
| 6 并发 | 每共享后台未完成任务 20、生成占用 6、下载上限 3、解码默认 1。大图预览与解码共享名额，远端终态后取件不占生成名额 | 5.15、6.9 |
| 7 磁盘 | 整批接纳前动态预留，已提交任务优先取件。重启重建预留，空间不足不得自动删除用户图片 | 6.10 |
| 8 参考素材 | 按模型、上传及本地限制取适用边界，逐张校验上传，直链未知不抓取 | 6.11 |
| 9 文本 | 分别校验模型字符数、渲染后的 UTF-8 字节及序列化请求大小 | 6.11 |
| 10 错误指引 | 区分提交前拒绝与远端成功后取件受阻，明确收费提交状态和恢复动作。安全预算内静态尺寸偏差仍仅警告 | 6.7、6.12 |

#### 资源策略与压测初值

| 策略 | 长边 px | 单图像素 | 最大件数 | 单件 MiB | 单任务 MiB |
|---|---:|---:|---:|---:|---:|
| standardRaster | 8192 | 16777216 | 4 | 96 | 384 |
| largeRaster | 16384 | 67108864 | 1 | 320 | 320 |
| layeredRaster | 8192 | 16777216 | 6 | 96 | 576 |
| animatedGif | 沿用动画约束 | 按帧及动画预算 | 按模型 | 128 | 128 |
| vectorSvg | 沿用画布约束 | 按矢量安全规则 | 按模型 | 16 | 16 |

NB3 两款普通型号支持 8K 单图，两款拆层型号支持 1K、2K、4K 和 3–6 层。测试 1:8 与 8:1 等极端比例。普通多图仍按 ADR-03 已验证组合开放。未通过资源验证的组合在生成提交前明确阻止，不静默降档。

可接纳空间等于当前剩余空间减 2 GiB 默认保护空间，再减已接纳任务尚未消耗的预留。原子接纳时计入新增任务原件、必要临时文件和本地素材快照，复用项不重复预留。实际落盘同步扣减未消耗预留，完成或退出相应阶段时释放不再需要的部分。逻辑预留无法排除外部写入，写入前及下载期间复查，启动恢复预留后再接纳。

本地参考素材初值为最多 16 张参考图、每件 50000000 字节、每图 67108864 像素、每任务 256 MiB，蒙版和标注层计入总字节。公网直链未知大小不补零。按适用模型允许最多 32000 个 Unicode 字符，单条提示词 UTF-8 上限初值 128 KiB，模板展开后复验。普通 apiSeedanceNz JSON 上限初值 1 MiB，文件上传及 aiT8starOrg 内嵌请求沿用各自编码和限制。

#### 资源错误与恢复

按原因使用 RESOURCE_LIMIT_EXCEEDED、INSUFFICIENT_DISK_SPACE、REFERENCE_TOO_LARGE、REFERENCE_TOTAL_TOO_LARGE、ARTIFACT_TOO_LARGE、PIXEL_LIMIT_EXCEEDED。提交前提供具体错误码、phase、generation_submitted=false、retryable=false、中文 next_action 及适用的 required_bytes、available_bytes。远端已成功且资源不足时保留清单、原 ID 和已有文件，进入 recovery_pending，沿用 ADR-03 的 ARTIFACT_UNAVAILABLE 并以 cause 说明具体资源错误，指引释放空间或调整允许的预算后恢复。不得重新生成或将未知提交标为未发送。

<a id="adr-05-files"></a>
### 第二组　原件存储、文件生命周期与恢复（十一项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 目录 | 保留 images 扁平布局，新增同卷 staging 和独立 quarantine。按 SQLite 查询分类，避免移动旧原件及破坏受管路径校验 | 6.13 |
| 2 命名 | 受管原件以任务 UUID、索引及实际格式命名，业务名称只用于导出 | 6.13 |
| 3 索引 | image_index 从零开始且稳定，独立保存 z_index、is_background 和有依据的 layer_name，冲突时暂停相关登记 | 6.5、6.13 |
| 4 暂存 | 依据写入、校验、发布与登记阶段处理临时文件。保护在用、可恢复和归属不明的文件，不只按年龄删除 | 3.25、6.14 |
| 5 下载恢复 | 文件级恢复。仅从头下载未完成文件，本期不依赖 CDN 的 Range、ETag 或签名刷新行为 | 6.4、6.14 |
| 6 部分交付 | 首次缺件保持 recovery_pending，已核验登记的原件可查看及导出。返回进度与缺件证据，不宣告全量成功 | 6.3、6.15 |
| 7 恢复顺序 | 本地优先，远端仅取件或凭原 ID 查询，禁止重画。已结案走独立授权流程 | 6.15 |
| 8 证据期限 | 长期保留脱敏清单、摘要及必要收据，短期保护签名链接和内嵌响应，按有效期与恢复依赖回收 | 3.18、6.16 |
| 9 隔离 | 异常内容进入独立限额隔离区，阻止普通预览与导出。安全预算内的静态尺寸偏差无需隔离 | 6.16 |
| 10 清理权限 | 运行缓存按归属及依赖回收。用户原件沿用清单授权或显式开启的保留策略。工作区副本永不纳入 | 6.17 |
| 11 拆层清理 | 默认整组清理，按原件数量计算保留数，跨界保留整组。手动单层清理须说明影响并单独确认 | 6.17 |

#### 路径、命名与暂存

沿用数据目录根部 state.sqlite3 及其 SQLite 辅助文件。images/ 保存正式原件，staging/ 保存下载和校验中的文件，reference-staging/ 保存本地素材快照，responses/ 保存必要响应证据，quarantine/ 隔离异常，backups/ 保存迁移备份，logs/ 保存脱敏日志。保留旧路径兼容读取。正式文件名为 `{task_id}.{image_index}.{extension}`，按实测类型选 png、jpg、webp、gif、svg。不得采用提示词、商品名、幂等键、供应商文件名或 URL 文件名。供应商 zindex 可非零起始或不连续，不直接当作文件索引。恢复和重新查询均复用原映射。

以独占方式创建 `staging/{task_id}.{image_index}.{uuid}.partial`。流式计数和计算摘要，刷新到磁盘后完成校验，保全证据，再按 ADR-04 同卷原子发布并登记。写入中禁止清理。中断后先结束写入，能安全重取时只重下该文件。完整未校验则续验，已校验未登记则对账，登记完成后移除冗余临时副本。归属不明保留并报告，风险文件隔离。

#### 部分成果与恢复

交付进度包括 expected_count、reported_count、available_count、missing_count、available_indices、missing_indices 和 complete。字段归属与 ADR-02 的既有结果结构统一。未知数量或位置留空，有缺件或完整性未证实时不得标记完整。按实际能力给出 get_image、export_image、export_images、export_artifacts 和 recover_task。仅允许访问已登记且可用的原件，部分导出须提示缺件。交付后清理或丢失沿用 ADR-04 的历史状态规则。

恢复按以下顺序逐件执行，成功即停。已登记且摘要匹配的正式文件 → 已发布未登记的可信原件 → 已下载完整的受管候选 → 可安全使用的历史响应正文 → 有效下载地址 → 原供应商与凭据身份可核实且能力允许时用原远端 ID 查询最新地址。遵守候选确认与安全校验，失败说明原因。不切换模型、Provider 或幂等键，不降档、不以预览替代原件、不恢复主动清理项。已结案只走 inspect_closed_artifact 和 export_closed_artifact 授权流程。

#### 证据、隔离与授权清理

脱敏清单及原件元数据随任务历史保存，上传收据保留必要历史。上传 URL 到期清除密文，结果 URL 到期或确认无需恢复时清除密文，保留脱敏期限及使用记录。内嵌 Base64 正文受保护暂存，交付完成且不再依赖后回收。旧原始响应遵守原授权和恢复需求。API Key 不入业务库。

可信摘要冲突、危险 SVG、异常格式或需调查的归属冲突采用随机内部名称及非渲染扩展名隔离，记录原因、摘要、来源任务及时间。隔离区不列为正式结果，不经普通工具预览或导出。独立管理容量和清理，耗尽时停止新增异常内容留存并报告，不淘汰恢复证据。

后台仅自行回收已确认冗余的操作临时文件、过期链接密文及归属明确且无依赖的运行缓存。保护待恢复数据、在用素材快照、归属不明项，数据库及备份另行维护。正式原件手动删除须授权具体清单，自动清理默认关闭，显式开启后仅在后台运行时处理严格超过 90 天的合格原件。普通静态、GIF、SVG 按件，普通多图可按件或手动整组。拆层按整组完成交付时间判断日期，按件数保留时若删整组会低于要求，则保留边界组并预览实际数量。例如最新两组各六层，要求保留十件时实际保留十二件。手动单层例外须另行确认完整性影响。实施时同步调整 artifact-retention 的拆层例外，保留普通原件按生成时间计算的规则。

<a id="adr-05-formats"></a>
### 第三组　格式校验、完整性与 Host 预览（十一项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 格式识别 | 以完整解码或 SVG 安全解析及实际文件签名为准，依次参考 HTTP 类型、响应声明和 URL 后缀。HTML、错误 JSON 和未知二进制不得登记 | 6.18 |
| 2 原件保真 | 下载、登记、恢复、导出保持原字节及摘要，允许按实际内容命名和独立预览。禁止自动缩放、裁切、补画布、转码、移除 EXIF/ICC、展平 GIF 或栅格化替换 SVG | 6.1、6.18 |
| 3 精确尺寸 | 安全、完整且满足关键能力的普通静态图有任何像素偏差均成功并警告，无需确认。资源超限按第一组处理 | 6.1、6.18 |
| 4 比例与档位 | 明确比例的相对误差严格超过 1% 才提醒。auto 只报实测值，档位不推算像素，比例与档位并存时独立处理 | 6.18 |
| 5 格式偏差 | 普通静态互换且满足要求可警告交付。动画、矢量、明确透明要求或 PNG 图层能力缺失时保留安全候选，不报完整成功 | 6.18、6.21 |
| 6 GIF | 逐帧完整解码，核对真实动画、时序和资源。帧数及时长非关键偏差仅提示，画布偏差继续确认 | 6.19 |
| 7 SVG | 仅允许安全被动内容。分开处理安全但无法预览、尚不支持、损坏及危险文件，不改写原文 | 6.20 |
| 8 透明与图层 | 同时检查通道、实际透明像素、空层和画布对齐。异常层不影响其他合格层的保留 | 6.21 |
| 9 格式感知预览 | 透明预览保留 Alpha，动画用静态首帧，安全 SVG 可选栅格化。预览失败不影响原件 | 6.22 |
| 10 多图展示 | 单次最多一张预览，保留全组元数据。默认索引 0，不可用时注明实际选用索引。get_image 显式按索引访问 | 6.22、7.1 |
| 11 质量与恢复 | 区分正常、质量警告、需要恢复和安全隔离。每件允许多个警告，沿用现有状态机、ARTIFACT_UNAVAILABLE 和 cause | 6.23、7.8 |

#### 静态图与透明度

按第二组扩展名映射处理 PNG、JPEG、WebP、GIF、SVG。普通静态目标 800×1024 实得 796×1024 时仍 succeeded。warning_details 每项包含 code、severity、image_index、message，尺寸项另含 requested_size、actual_size、delta 三个宽高对象，差值按实际减请求计算，本例为 -4、0。比例按 ADR-03 公式，1:1 返回 1010×1000 不警告，1024×1000 警告。尺寸偏差不豁免资源、安全与图层检查。

区分 has_alpha_channel、has_transparency、alpha_min、alpha_max、fully_transparent。按有效像素检查，兼容调色板透明信息。普通 PNG 无透明要求。transparent 需要真实透明像素，opaque 出现透明像素时提示。拆层背景允许不透明，前景要求实际透明，完全透明的空层保留候选。画布不一致或缺层不能完成整组交付。核对 NB3 的 content.image_urls 和 layers[].url/zindex，主图别名不重复入库，保持背景在先和索引稳定。

#### GIF 与 SVG

GIF 逐帧读取，保留 animated、frame_count、durations_ms、total_duration_ms、loop、width、height。按实际时长逐帧比对，部分缺失时对应值及无法计算的总时长为未知并警告，循环信息缺失不推定无限循环。请求帧数范围与本地解码安全上限分开。安全预算内多帧时序偏差不阻断，单帧为动画缺失，截断仅补取，超预算暂停交付。

SVG 校验 UTF-8、XML、根元素、命名空间、有效画布或 viewBox、有限正宽高，以及字节、节点数、深度、路径复杂度。16 MiB 为压测初值，须与解析资源一并验证。拒绝脚本、事件属性、危险声明、外部实体、外部脚本或样式及网络资源、嵌入 HTML、未经允许的文件引用与可执行链接。危险内容隔离，未支持的结构留待检查，损坏或截断按证据重取，返回位图视为矢量缺失。

#### 预览契约

沿用 get_image(task_id, image_index=0, include_preview=true)。自动展示选索引 0 或第一张可用原件，拆层优先背景。显式指定索引不得静默替换。返回所有原件元数据的结果保留层序和可用性，单件注明 image_index、适用的 z_index、is_background、preview_available 与 preview_mime_type。通过 MCP ImageContent 展示，单次最多一张、长边 1024 px、编码后 1 MiB。不自动拼图或合成图层。

JPEG 使用 JPEG 缩略图，不透明 PNG 可用 PNG 或 JPEG，透明 PNG 保留透明度，WebP 按透明度选 PNG 或 JPEG。透明预览超限先缩小，仍超限则省略。GIF 仅预览首帧并说明动画原件。SVG 仅在有已验证的安全渲染器时生成 PNG，不强制新增依赖，禁止直接内联 SVG。请求预览但无法提供时保留路径并提醒，主动关闭预览不报错。工具返回图片与 Host 界面实际渲染分别验收。

#### 质量与恢复码表

沿用 ADR-02 的 warnings 字符串数组和 warning_details 结构化明细。普通质量警告允许继续工作。取件失败保留 phase=materialization、ARTIFACT_UNAVAILABLE 与具体 cause，按实际可执行动作提示，合格部分可交付。隔离件不可预览或导出。

| 类别 | 代码 |
|---|---|
| 质量警告 | SIZE_MISMATCH、ASPECT_RATIO_MISMATCH、FORMAT_MISMATCH、MIME_MISMATCH、FRAME_COUNT_MISMATCH、FRAME_DURATION_MISMATCH、LOOP_METADATA_MISSING、UNEXPECTED_TRANSPARENCY、PREVIEW_UNAVAILABLE |
| 关键能力或层组缺失 | ANIMATION_MISSING、VECTOR_MISSING、TRANSPARENCY_MISSING、LAYER_INCOMPLETE、LAYER_CANVAS_MISMATCH、EMPTY_LAYER |
| 解码与格式 | IMAGE_DECODE_FAILED、IMAGE_TRUNCATED、SVG_UNSUPPORTED |
| 安全隔离 | SVG_UNSAFE、ARTIFACT_DIGEST_CONFLICT |

第三组统一同义名称。读取早期 ADR-03 名称时分别映射 MIME_TYPE_MISMATCH → MIME_MISMATCH、ARTIFACT_DECODE_FAILED → IMAGE_DECODE_FAILED、ARTIFACT_HASH_MISMATCH → ARTIFACT_DIGEST_CONFLICT、VECTOR_OUTPUT_MISSING → VECTOR_MISSING、LAYER_GROUP_INCOMPLETE → LAYER_INCOMPLETE、SVG_UNSAFE_CONTENT → SVG_UNSAFE。保留原始证据，新输出不重复报告同一原因。仅有明确截断证据时使用 IMAGE_TRUNCATED，其他缺件及网络、存储原因沿用 ADR-03 和本章第一组。

<a id="adr-05-export"></a>
### 第四组　原件导出、批量归档与跨 Host 文件访问（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 单图 | 保留 export_image(task_id, destination, image_index=0) 及原回执字段，不增加必填参数 | 6.24 |
| 2 单任务 | export_images(task_id, destination_dir, filename_prefix?) 按稳定索引导出单图、多图或图层组的全部可用原件，缺件明确提示 | 6.3、6.24 |
| 3 跨任务 | 新增 export_artifacts(items, destination_dir)，显式映射最多 120 件，可跨批次。与第五组 get_runtime_status 一并计入 ADR-02 最终 30 个工具 | 6.24、7.4 |
| 4 命名 | 固定前缀或逐件指定文件名，支持中文和合法空格。暂不引入通用模板解释器 | 6.25 |
| 5 扩展名 | 缺省按实测格式补齐，明确指定错误后缀则拒绝并建议正确名称，禁止转码 | 6.25 |
| 6 路径 | 自选服务端可写本机普通目录，自动创建缺失子目录。无须配置导出根，拒绝不安全路径、受管数据目录和 UNC 网络共享 | 6.25 |
| 7 冲突 | 已有普通文件安全核对后同内容复用，内容不同拒绝，不提供强制覆盖参数 | 6.26 |
| 8 批量 | 整体预检、逐件复制、逐件报告。允许部分成功，重试复用一致副本，不回滚已完成文件 | 6.27 |
| 9 副本 | 实际复制原字节，导出文件与原件相互独立，不建立两者间的硬链接、符号链接或快捷方式 | 6.26 |
| 10 历史 | 即时回执加必要脱敏事件，不新增导出表，不长期保存普通目标绝对路径。已结案找回沿用专项授权与证据 | 6.28 |
| 11 Host 边界 | 文件落盘校验与 Host 工作区可见性分别报告。不猜测沙箱映射，不因 Host 未挂载而拒绝已明确的可写本机路径 | 6.28、7.9 |
| 12 错误 | 区分路径、权限、冲突、原件、空间及中断，提供可执行指引。不生成、不改变任务状态、不绕过安全校验 | 6.27、6.28 |

#### 工具选择与命名

单图 destination 为完整本机目标文件路径。单任务按 `{filename_prefix}_{image_index:02d}.{extension}` 命名，前缀缺省用完整 task_id，保留索引空位。跨任务 items 为 1–120 个 ExportItem，每项显式给出 task_id、image_index、filename。120 对应 20 个六层任务的原件数，来源不要求同一批次。按输入顺序返回处理结果。普通入口只读取已登记且可用的受管原件，不能绕过结案确认。

```json
{
  "items": [
    {"task_id":"11111111-1111-4111-8111-111111111111","image_index":0,"filename":"M01.png"},
    {"task_id":"22222222-2222-4222-8222-222222222222","image_index":2,"filename":"详情页 01"}
  ],
  "destination_dir":"D:/Products/Kneepads/Deliverables"
}
```

filename 和前缀限单个合法名称，拒绝路径分隔符、父目录跳转、控制字符、非法字符、Windows 保留设备名及尾随句点或空格。缺省后缀用第二组映射，JPEG 接受 .jpg 和 .jpeg。显式后缀冲突不静默修改。目标路径须为服务端本机绝对路径，拒绝相对路径、父目录跳转、链接、Junction、重解析点、设备路径、备用数据流及 MCP 内部受管数据目录。历史 EXPORT_ROOT 不限制自选目录。写入时再次安全核验路径，不能仅依赖字符串预检。

#### 复制、复用与批量回执

请求结构错误、目标根非法或批内目标重复时，写入前整批拒绝。补齐扩展名后按目标文件系统命名规则核对重复，避免大小写别名碰撞。单件原件缺失、损坏、扩展名错误或目标冲突不阻断其他可执行项。空间耗尽时停止后续复制并明确未执行项。

核验受管来源，在目标目录独占创建临时副本，逐件核对字节数及 SHA-256 后原子发布，不覆盖既有文件。已有目标或发布时遇同名竞争，安全打开普通文件核对长度和摘要，同内容返回 status=already_exists、content_identical=true、reused=true，内容不同返回 DESTINATION_CONFLICT。不得读取链接目标或披露无关文件内容。新写入返回 status=exported。中断只收尾本次临时文件，保留已交付文件。用户对副本的修改、移动或删除不影响原件，MCP 不追踪、同步或清理工作区副本。

沿用 ADR-02 外层回执，ok 表示工具操作，完整性看 data.complete。部分成功时 ok=true、status=partial_success。批量返回 requested_count、exported_count、reused_count、failed_count、未执行数、complete、destination_dir 和逐件 items。逐项关联输入位置、task_id、image_index，成功或复用保留 local_path、mime_type、bytes、sha256 和校验结果，失败或未执行项说明原因。单任务另列来源缺件，不能因可用项均复制完毕而误报完整。允许原请求安全重试。

只有实际核验副本后才报告 file_verified=true。MCP 无法判断 Host 权限时 host_access_verified=null。工作区相对意图由 Agent 先核实本机映射，无法映射则提示提供本机绝对路径，不改写到其他目录。历史结案导出继续核验候选摘要、用户授权、目标及有效期，保留专项记录与 closed 状态。

#### 导出错误与下一步

| 错误码 | 指引 |
|---|---|
| INVALID_EXPORT_PATH、HOST_PATH_UNMAPPED | 提供有效本机绝对路径或核实工作区映射 |
| EXPORT_PATH_UNSAFE、EXPORT_PERMISSION_DENIED | 改用安全、可写的本机普通目录 |
| INVALID_FILENAME、EXTENSION_MISMATCH | 修正名称或采用与实际格式一致的建议后缀 |
| DESTINATION_CONFLICT、DUPLICATE_DESTINATION | 更换冲突名称或修正重复映射 |
| ARTIFACT_UNAVAILABLE | 查询任务及允许的恢复动作，不重新生成 |
| INSUFFICIENT_DISK_SPACE | 释放空间后继续导出 |
| EXPORT_VERIFY_FAILED、EXPORT_INTERRUPTED | 检查目标存储，重试未完成项，不删除既有文件 |

<a id="adr-05-runtime"></a>
### 第五组　资源配置、运行时观测与维护诊断（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 配置入口 | 常用配置沿用 .env 及 ADR-01 凭据来源。配置目录内的 config.toml 可选，缺失使用内置默认值。SQLite 独立保存清理授权 | 7.10 |
| 2 解析与校验 | 使用 Python 3.12 tomllib 和 Pydantic，按模块定义类型、默认值、范围、中文错误及手册示例，不新增解析依赖 | 7.10、7.15 |
| 3 调节边界 | 仅允许在验证范围内调整资源，不向 Agent 暴露绕过授权、幂等、模型契约或安全检查的开关 | 7.10 |
| 4 生效 | 共享后台启动加载，无配置文件热更新。接入时提示配置差异，不创建第二个后台。清理授权确认后即时生效 | 7.10、7.12 |
| 5 只读状态 | 新增 get_runtime_status()，无参数、无供应商请求、不收费，不作为生成前置调用，不替代实际准入校验 | 7.4、7.11 |
| 6 磁盘压力 | 按可接纳空间与写入状态划分 normal、low、critical、exhausted，按实际预算准入，导出目标卷单独判断 | 6.10、7.11 |
| 7 空间统计 | 日常查询复用数据库、预留和卷统计，详细分类扫描仅按需执行，标明采集时间与估算范围 | 7.11、7.14 |
| 8 清理调度 | 复用单后台小时调度，按授权、文件身份和依赖逐项复核，撤权后不启动新删除，不拆图层组 | 6.17、7.12 |
| 9 日志 | 扩展本地结构化日志白名单和轮转，适配新型号与状态。不引入外部监控服务 | 4.13、7.13 |
| 10 维护 CLI | 统一 status、doctor、storage、config-check、upgrade-check，兼容原 backend_control，诊断默认只读且离线 | 3.26、7.14 |
| 11 远端证据 | 本地配置和最近远端观测独立表达，缺证据为 unverified。启动和诊断不隐式探测供应商 | 7.11、7.14 |
| 12 诊断报告 | doctor 仅在显式请求时写入指定本机路径，输出脱敏 JSON，不上传原始材料或报告 | 7.15 |

#### 配置与边界

凭据依次读取 .env、进程环境、用户级环境，缺失才查下一层，默认 Provider 沿用 ADR-01。资源只读取指定配置目录内的 config.toml 和内置默认值，不依赖 Host 工作目录。修改密钥、默认服务、并发、预算或日志需重启共享后台。普通工具参数和 TOML 均不能授权自动清理。

```toml
[concurrency]
max_unfinished = 20
max_generation = 6
max_downloads = 3
max_decodes = 1

[storage]
minimum_free_space_mib = 2048
reference_total_mib = 256

[preview]
enabled = true
max_long_edge = 1024
max_bytes = 1048576

[logging]
level = "INFO"
max_file_mib = 10
backup_count = 5

[maintenance]
cleanup_check_interval_seconds = 3600
```

未完成、生成、下载范围分别为 1–20、1–6、1–3，解码固定为 1。预览长边 256–1024，编码后 65536–1048576 字节。磁盘保护、轮转和文件预算仅在经验证的范围内调整，其余上下界待压测确定。不可放宽模型限制、尝试上限、未知不重发、幂等、SVG 安全、原件摘要、授权、路径、防覆盖及凭据隔离。

#### 状态与空间

沿用 ADR-02 返回外层。data.service 报名称、状态与实际版本，queue 报 capacity、unfinished、available、queued、generation_slots_held、generation_limit，workers 报下载和解码活动数及上限。attention 分列 unknown_tasks、recovery_pending_tasks、unresolved_slots，未决占用已包含在生成占用内。retention 报 enabled、retention_days。不得暴露密钥、环境原文、提示词、签名链接、目录清单或未脱敏诊断。

storage 报 status、free_bytes、reserved_bytes、protected_bytes、allocatable_bytes。可接纳字节为 max(0, 当前剩余 − 尚未消耗的预留 − 保护空间)。有余量且低于 5 GiB 初始提醒阈值为 low，仍按请求核算。余量为零时 critical，拒绝需新预留的任务，优先已接纳取件。实际写入受阻时 exhausted，暂停受影响落盘并保留恢复证据。其余为 normal。压力不触发未授权清理或重新生成。详细扫描分类为 originals、staging、references、responses、quarantine、database、backups、logs、unclassified，列出文件数、总字节、可清理和受保护字节，注明采集时间与估算标识。

按 Provider 分列 configured、configuration_status（configured、unconfigured、invalid_configuration）、remote_status（unverified、reachable、authentication_failed、rate_limited、unavailable）及 last_checked_at。仅使用已有证据，无观测时间则为空。可达不证明余额或型号可用，一次失败不推断整个服务的模型能力。

#### 调度与可观测性

启动先对账中断清理意图，再按授权检查。自动清理默认关闭，仅显式授权后处理严格超过 90 天的合格产物。仅后台运行时调度，间隔 900–86400 秒，默认 3600 秒，不注册系统计划任务。单轮初值 100 件、并发 1，整组跨界留待后续处理。每次删除前复核授权、文件身份与依赖，跳过导出、恢复、有效参考素材和其他受保护项。撤权停止新删除，单项故障隔离，停机保存未完成意图。

沿用本地 JSON 日志，默认 logs/imagegen.log 每文件 10 MiB、五份备份。按白名单记录启动关闭、版本、配置校验、排队与提交、远端状态变化、上传缓存、费用判断、下载解码耗时及规模、导出冲突、清理、隔离和迁移结果。型号和状态由新注册表及状态集合约束。禁止密钥、认证头、完整签名 URL、提示词、素材或图片正文、完整工作区路径、原始响应与确认凭据进入日志。保持 stdio 协议输出纯净。

#### 本地维护命令

`zhenzhen-imagegen` 保留服务启动入口，增加 status（后台连接、版本和状态）、doctor（综合诊断）、storage（按需分类扫描）、config-check（配置合法性与有效值）、upgrade-check（复用 ADR-04 只读预检）。保留 backend_control 的 status、stop、approve-cleanup、enable-auto-cleanup、approve-recovery 兼容路径。支持机器可读输出，如 `zhenzhen-imagegen doctor --json`。

诊断检查安装、实际版本、配置与凭据状态、数据目录权限、SQLite 版本和完整性、IPC、空间、校验失败及未决统计、缓存保护与版本兼容。默认不联网、不修复、不写业务库，后台离线时区分可核验项与跳过项。仅 `zhenzhen-imagegen doctor --report --output "D:/MCP-Diagnostics/imagegen-diagnostic.json"` 这类显式请求生成本机报告。列出环境摘要、服务与 Schema 版本、Provider 配置状态、有效限制、队列、空间、近期错误分类次数、通过/失败/跳过及中文建议。排除图片、配置原文、数据库、提示词、凭据及完整日志，不自动上传。

#### 尚待验证

- **上传验证 A**　上传文档已明确成功响应、限额和 429。尚需验证异常响应、签名有效期及编辑图层的实际行为。尤其两款拆层必须有一张图，上传闭环未通过前不得宣布 17 款全部可用。
- **待实测 B（首轮后部分解除，见文末修订）**　G 2.5、G 2.6、NB2 Lite 对普通 n>1 未说明完整列表路径。先以 n=1 为可交付基线，保留独立请求的 generate_batch。按 ADR-03 第五组逐型号取得真实响应证据后扩展，不借用 NB3 拆层字段。文档示例成功不等于订阅开通。
- **风险分级**　现有维护 L3 约束继续适用。交付还需独立维护工具、停写和断网恢复证据；与本轮服务重构分别验收。尚无可信模板建仓基线，保留 revision=null，不把模板更新混入本次方案。

## 8. ADR-06　工程模块重构与依赖边界

<a id="adr-06-architecture"></a>
### 第一组　整体架构与模块职责（十二项已确认）

现有 scheduler/engine.py、artifacts/recovery.py 和 mcp_api/backend.py 直接引用 T8 客户端。generation 与 artifacts、repository、prompts 存在包级双向导入。继续在上述位置增加 Provider 分支会扩大每次适配的改动范围。全量端口封装会增加单人维护成本。采用模块化单体，集中装配并在外部交互处使用必要的接口，分阶段复用已验证的后台、事务和文件安全逻辑。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 架构 | 单 Python 发行包，多个 stdio 进程经本地 IPC 连接每数据目录唯一的共享后台。全部 Provider 共享业务库及六个生成名额 | 1.4、3.31、7.16 |
| 2 包结构 | src/zhenzhen_imagegen/ 下十二个顶层模块，沿用原八个并新增 domain、application、runtime、maintenance。旧包仅保留必要兼容入口 | 1.4、7.0 |
| 3 领域 | domain 定义跨模块身份、任务与批次、状态迁移、交付进度、金额、预算、错误与警告。仅依赖标准库及必要基础类型 | 1.5、2.1 |
| 4 用例 | application 编排生成、估价、查询、恢复、导出、清理及运行状态。MCP 和维护入口复用用例，不重复授权、收费和恢复规则 | 1.5、7.16 |
| 5 生成请求 | generation 负责输入、规范化、组合校验、参考描述、请求快照、版本化摘要及幂等比较，不操作数据库、上传或调度 | 2.1、2.2、3.27 |
| 6 供应商 | providers 保留 ADR-01、ADR-03 的注册、路由、公共 Protocol、错误翻译及两个具体适配目录。适配器不决定收费重试，不写库或导出 | 2.1、4.7、7.16 |
| 7 调度 | scheduler 负责执行时机、选取就绪任务、占用协调、提交、轮询、下载排队、低频对账与安全退避，消费注入的公共接口 | 5.1、5.10、5.15、7.16 |
| 8 仓储 | repository 按业务聚合组织原生 SQLite 查询、迁移及事务，复用 DatabaseWorker，返回明确类型，禁止向协议层泄露 sqlite3.Row | 3.1、3.15、7.16 |
| 9 文件与模板 | artifacts 处理受管文件、素材快照、下载、校验、预览、原子发布、导出、清理和隔离。prompts 处理模板规则、变量、渲染和电商指导 | 2.2、6.13、6.24、7.16 |
| 10 协议与运行时 | mcp_api 注册 FastMCP 工具、Schema、资源和提示，转换协议错误、ImageContent 与 Elicitation。runtime 管理 IPC、启动、锁、健康状态、版本握手、WMI 和资源释放 | 3.31、7.1、7.16 |
| 11 装配与维护 | bootstrap 负责配置、凭据、日志及 composition.py 实例装配。maintenance 承载维护 CLI、状态、预检、诊断、存储统计和报告 | 7.10、7.14、7.15、7.16 |
| 12 依赖检查 | 复用 ast 和 pytest 检查禁止依赖、包级环和兼容包反向引用。迁移例外须说明依据与移除条件，随迁移收回 | 1.5、7.17 |

#### 主要调用与迁移分工

stdio 接入进程通过 mcp_api 转换请求，runtime 负责跨进程传输和后台生命周期，后台分派到 application。维护命令按需调用后台用例或本地只读检查。bootstrap/composition.py 在进程入口连接具体实现。运行调用顺序不要求各模块互相导入。

以现有 generation/admission.py 为例，模板渲染归 prompts，素材文件准备归 artifacts，请求规范化和摘要归 generation，原子查重、容量核对与入队归 repository，调用顺序归 application。scheduler 与 repository 协调生成占用，保持 ADR-03 的 20 个未完成任务、6 个生成名额、6 个查询名额（含最多 2 个低频对账）、3 个下载及默认 1 个解码。恢复决策归 application，远端响应解析归相应 Provider，artifacts 只执行文件操作。

任务、批次、提交尝试、远端关联、上传、费用、原件、清理、模板和事件按仓储操作划分，跨表原子动作可由同一事务方法完成。模板持久化归 repository，Prompt 和 Resource 注册归 mcp_api。沿用 providers/apiSeedanceNz 和 providers/aiT8starOrg 的目录命名，其他 Python 模块采用 snake_case。上述是职责边界，按实际需要拆文件，不为每张表建类或为每个概念建包。

#### 导入约束与验证

- domain 不导入其他业务实现或 FastMCP、httpx、SQLite、Pillow、WMI。generation 仅依赖领域及公共契约，prompts 和 repository 复用领域类型，不反向引用生成编排。
- providers 依赖领域及公共契约，具体适配器只通过注册与装配入口接入。artifacts 使用受控的文件与下载接口。两者均不依赖调度器或 MCP 协议。scheduler 不导入具体供应商或 FastMCP。
- application 使用业务模块与公共接口，不导入 FastMCP 或 WMI。mcp_api 只面向 SDK、用例接口和运行时客户端，runtime 不实现供应商规则。maintenance 复用诊断及用例接口。具体实现集中在组合根装配，其他模块不反向导入组合根。
- SQL 限仓储与迁移，FastMCP 限协议边界，新包不得依赖旧包。将绝对、相对及函数内导入纳入静态检查，配合真实导入、启动与替身用例验证。保留有依据的临时例外，不将静态通过等同于运行验收。
- 本次不引入依赖注入框架、ORM、分布式队列、动态插件、通用事件总线或独立 HTTP 管理服务。

<a id="adr-06-models"></a>
### 第二组　领域对象、DTO、Pydantic Schema 与 Provider 契约（十二项已确认）

现有 generation/contracts.py 混合模板输入、任务视图与错误定义，旧 GenerationRequest 绑定 T8 的 family、channel 及像素限制。若继续用同一个输入模型解析历史快照，新默认值可能改变历史路由和摘要。按职责确定类型归属，仅在语义、生命周期、可见性或版本发生变化时转换，避免逐层复制同一结构。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 五类职责 | 区分领域事实、应用 DTO、MCP Schema、供应商契约与持久化表示。共用语义只定义一次 | 2.13 |
| 2 领域类型 | 优先使用标准库不可变数据类、StrEnum、Decimal、NewType 或类型别名，嵌套集合也保持不可变 | 2.13 |
| 3 MCP 输入 | Pydantic 严格类型、拒绝额外字段，提供中文说明、必填性、默认行为、范围、条件及示例 | 2.4、2.14、7.4 |
| 4 统一入口 | Host 使用简洁统一请求，按注册表的型号和操作分支动态校验，不展开供应商 oneOf 或允许任意 JSON 透传 | 2.1、2.14 |
| 5 请求阶段 | 明确 GenerationRequestInput、NormalizedGenerationRequest 和 PreparedGenerationRequest，短期传输信息不参与稳定业务摘要 | 2.15、3.27 |
| 6 估价与生成 | 共享业务字段和规则，分别定义用例、幂等键必填性、授权、等待及副作用 | 2.9、2.10、2.15 |
| 7 供应商边界 | providers/contracts.py 定义公共能力和收发对象，原始请求及响应结构仅由各自适配目录解释 | 2.12、2.16、7.17 |
| 8 外部校验 | 出站只发已声明且校验通过的字段。响应可忽略无关扩展，关键事实须经严格核验，缺失、冲突或未知时保留脱敏证据 | 2.16 |
| 9 持久化 | 仓储显式转换行记录，快照按原版本解析。快照、摘要算法、数据库 Schema 和 Provider 契约版本独立演进 | 3.27、3.33 |
| 10 公开视图 | 保留 ADR-02 信封及显式字段映射，区分工具成功、任务受理、最终交付与当前文件可用性 | 2.11、2.17 |
| 11 模型复用 | 等价类型直接复用，仅序列化不同则在边界转换。转换函数简短且标注类型，不引入通用映射框架 | 2.13、2.17 |
| 12 自动验证 | 用 pytest、固定 OpenAPI 样本及 HTTP 替身做模型往返与契约漂移测试，纳入现有分层验证，不产生真实请求 | 2.16、3.33、7.18 |

#### 类型归属与转换

| 职责 | 归属 | 转换边界 |
|---|---|---|
| 领域对象 | domain | TaskStatus、Money、原件身份、交付进度、预算及警告语义。优先 frozen=True、slots=True 的 dataclass，内部使用 tuple、frozenset 等 |
| 应用 DTO | application、generation | 用例命令和结果承载业务意图，generation 定义规范化请求及快照规则，不依赖 FastMCP |
| MCP Schema | mcp_api/schemas | 输入采用 strict=True、extra="forbid"。公开视图显式组装，按需附加字段说明，内部新增属性不自动出现在响应 |
| 供应商契约 | providers/contracts.py、各适配目录 | 复用 ADR-03 四个 Protocol、上下文、回执和远端状态对象。私有 schemas、encoders、responses 负责具体 HTTP 字段 |
| 持久化表示 | repository、generation/snapshot.py | 仓储负责 SQLite 编码及读取，generation 维护版本化快照解析与摘要算法，应用层协调，仓储不反向依赖生成编排 |

Money、TaskStatus、WarningDetail 等不平行维护同义定义。字段含义、版本兼容、敏感信息或生命周期不同才独立建模。工具响应按需构造 TaskView、BatchView、ImageView、DeliveryView、CostView、ExportView、ExportBatchView 和 RuntimeStatusView，复用 Result、ErrorDetail、WarningDetail、ActionHint 的既定语义。保留 ok、data、error、warnings、warning_details，禁止直接序列化内部任务对象。

#### 请求准备与副作用

1. GenerationRequestInput 在 MCP 边界表达用户输入。保留省略信息、模板变量和参考来源。通用字段可由 ImageRequestFields 复用。生成输入要求 idempotency_key，估价可省略。先核对已有键，再按 ADR-01 路由与处理默认值，禁止将旧 T8 的必填字段和默认通道套给新模型。
2. NormalizedGenerationRequest 在 generation 中表达已解析路由、操作、规范化选项、模板结果和可信素材身份。应用层协调模板、文件与注册表，生成模块依据稳定信息建立版本化快照。用户提供的直链按既定摘要规则处理，短期签名和等待参数不改变新业务身份。
3. PreparedGenerationRequest 在 providers/contracts.py 表达可供编码的输入。按授权准备素材并复用有效链接，临时地址不回写稳定摘要。估价和提交可复用准备成果，提交前仍核对预算、授权、链接时效与计费输入一致性。纯估价不建任务、不占生成名额、不预扣、不触发生成，无上传授权不得外传素材。

#### 远端、历史与公开数据

MCP 输入及本地 TOML 拒绝未知字段，动态型号、状态、资源与授权在业务层核实。供应商私有响应可忽略无关新增字段。远端 ID、状态、结果列表、金额及币种、下载地址、受理或拒绝证据和图层数量顺序必须按分支核对。未知状态不推断成功或失败。Seedance 的 data.data.content.image_urls、layers 及 T8 的 choices 等字段路径不得进入调度、仓储、文件管理和 MCP 分派。

UTC 毫秒、0/1、金额文本与版本化 JSON 由仓储转换为明确的业务类型。公开时间为 UTC ISO 8601，金额为规范十进制字符串。加密 BLOB 只映射到内部受保护引用，不向 Agent 公开。历史记录按对应快照与摘要版本读取，保留旧默认值和原始身份，不让最新工具输入模型重解释旧数据。

往返验证覆盖业务对象写库及重读的业务等价性。漂移验证串联模型注册表、Host Schema、说明示例、运行时条件校验、适配编码和对应的固定 OpenAPI 分支；T8 按既有独立契约及脱敏样本回归。覆盖 30 个工具、23 个型号及 Seedance 18 个请求分支，验证关键字段缺失与无关扩展的不同处理。

<a id="adr-06-orchestration"></a>
### 第三组　应用用例编排、依赖注入与异步调用链（十二项已确认）

现有 GenerationService 按 execution_mode 选择等待路径并读取调度器私有方法 _row。保留旧调用的兼容语义，新调用将等待、持久化查询与供应商执行协议分开。复用构造注入、DatabaseWorker 和共享后台，避免为每个工具复制服务或引入 DI、全局 Unit of Work 框架。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 用例服务 | 按业务组织十个核心服务，30 个工具按职责复用，协议转换留在 mcp_api | 5.16、7.16 |
| 2 注入方式 | 使用有类型的显式构造函数注入。多实现、外部边界或替身需求明确时定义 Protocol。不使用全局服务定位器或在用例中读取凭据创建客户端 | 5.16、7.17 |
| 3 组合根 | bootstrap/composition.py 统一装配生产依赖并管理作用域。stdio 接入只建协议及 IPC 客户端，不另建数据库、调度器和供应商客户端 | 7.19 |
| 4 共享入口 | 单张包装成内部请求集合，与批量共用 submit_requests 流程，对外保留各自回执和批次身份 | 5.16 |
| 5 五个阶段 | 本地预检、原子接收、提交准备、生成执行、原件交付。入队不等于远端受理，远端成功不等于原件交付 | 5.16、5.17 |
| 6 全批准备 | 全批新增项完成必要授权、素材、估价及预算核对后逐项执行。已复用任务不受阻断影响，单项远端失败不重发整批 | 5.17 |
| 7 等待 | TaskWaitService 订阅本地变化并核对 SQLite 状态，不持有执行任务。等待超时或断线不增加尝试、不延长任务期限 | 5.4、5.18 |
| 8 授权 | Host 获取确认，后台验证并消费。无可用会话时持久化待确认事项、指引与期限，不长期保存 FastMCP Context | 5.19、7.3 |
| 9 事务 | application 决定调用顺序，repository 用 DatabaseWorker 执行显式原子操作，复核预期状态与 revision，外部等待不占写事务 | 3.24、5.20 |
| 10 取消 | 接入进程拥有当前交互与等待，共享后台拥有已接收任务。统一登记活动任务，仅保护关键持久化和收尾 | 5.18、5.20 |
| 11 生命周期 | 以 AsyncExitStack 管理启动、正常停机、部分初始化失败及资源释放。停机宽限期 30 秒，必要持久化和关闭可继续 | 7.19 |
| 12 编排验证 | 用类型化替身、可控时钟及四个故障注入点验证跨模块恢复，核对实际提交次数，不调用收费服务 | 5.20、7.20 |

#### 用例与实例归属

| application 模块 | 核心服务与职责 |
|---|---|
| generation、estimation | GenerationService 处理单张及批量生成，EstimationService 负责独立估价 |
| queries、waiting | TaskQueryService 统一任务、批次及历史读取，TaskWaitService 等待本地状态变化 |
| recovery、exports | RecoveryService 协调取件、确认和结案，ExportService 处理三种导出 |
| retention、templates | RetentionService 负责清理计划、授权与执行，TemplateService 管理模板 |
| capabilities、runtime_status | CapabilityService 发现 Provider 和型号，RuntimeStatusService 聚合运行状态 |

以上是逻辑职责，按需要组织文件。每个数据目录一个共享后台，配置、日志、DatabaseWorker、仓储、注册表、路由、资源管理、原件服务、调度器与用例实例随后台生命周期复用。每个可用 Provider 使用独立 HTTP 客户端，下载客户端另设。Request Context 限一次调用，Submission Context 限一次提交尝试，任务快照按任务持久化。维护入口复用相同业务规则。

#### 单张与批量共用流程

1. **本地预检。** 校验输入，先查原幂等键，再处理新请求路由、能力、模板、本地素材身份、资源及摘要。允许必要受管快照，失败安全收尾。不上传、不占生成名额、不提交。
2. **本地原子接收。** accept_batch 在 BEGIN IMMEDIATE 内复核幂等、队列与磁盘预留依据，登记任务、批次位置及快照。输入、幂等、容量或预留不满足时不部分接收新增项。提交成功后通知调度器。新契约 wait=false 可直接返回本地身份与当前进度，不能暗示授权、预算或远端受理已完成。
3. **提交前准备。** 校验必要上传授权，复用或上传素材，按需全批估价，核验逐项与批次预算及收费授权，复核链接时效。任一必要条件未满足，禁止本批新增项的首个生成 POST。纯估价另走 ADR-02 流程，不入生成队列。
4. **生成执行。** 逐项申请名额并持久化提交意图，再调用绑定供应商，保存受理、拒绝或不确定证据。同步解析或后台异步轮询，确认远端终态时保存结果证据并释放占用。可能仍在执行的未知任务按 ADR-03 保守占用。已受理项独立结算和恢复，不因后续拒绝撤销或重放。
5. **原件交付。** 依据已持久化的结果清单取件、校验、原子发布、登记原件与元数据，再更新交付状态并按需预览。缺件按 ADR-05 保留合格部分，仅补取缺件。

#### 等待、授权和中断

新契约默认 wait=false。同步和异步 Provider 均支持等待或立即返回，旧 execution_mode 经兼容入口保持语义。等待以 asyncio.Event 或 Condition 用作通知，开始、订阅后及唤醒时核对 SQLite 与版本，避免遗漏变化。多个等待者共享后台轮询。单次等待默认 60 秒、范围 1–120 秒，整批共用一次等待预算。超时按 ADR-02 返回现状及续查指引。正常期限自入队起 600 秒，符合条件的额外低频对账最多 30 分钟。

已有授权先核实覆盖范围。需要进一步确认且当前会话可交互时由 Host 发起 Elicitation。调用结束或交互不可用时，保存待确认事项及适用范围，返回可执行的 next_action，后续仅在授权有效时继续。按动作绑定任务或批次、Provider、型号与计费输入摘要、素材范围、费用上限、有效期限及任务版本。上传、生成收费、清理、结案和释放未决占用不能互相替代。正常期限内仍未获授权且未发出时按既有过期规则退出，不永久占位。续办入口见 [ADR-07 第三组](#adr-07-security)。实施前核定持久化字段，保持既有工具和任务状态集合。

Host 断线结束对应输入、交互和等待。已提交本地事务的任务由后台继续处理，不能将取消等同于远端撤销。按 ADR-04 事务表复用入队、上传登记与替换、估价与预算、授权核验、提交意图、受理、远端终态、原件登记、结案和释放等原子操作。授权消费与相应业务证据一致，冲突时重读。HTTP、图片处理及用户确认均在事务外。后台保留活动任务引用并收集结果，仅对远端身份、未知状态、发布后登记、授权消费和必要停机证据使用受控的 asyncio.shield，不屏蔽整个流程或延长期限。

#### 装配、启停与故障验证

加载配置和日志 → 获取目录锁 → 迁移预检、数据库初始化及核验 → 创建仓储和资源管理器 → 装配客户端、用例与调度器 → 对账任务、预留及清理意图 → 启动调度与清理 → 开放 IPC。缺 Provider 凭据仍开放适用本地能力。停机先停止接收和启动外部请求，等待在途任务最多 30 秒，保全未决状态及恢复证据，关闭客户端与执行器，最后关闭数据库并释放锁。部分启动失败时按已取得资源的依赖顺序释放。

| 故障位置 | 核验重点 |
|---|---|
| 本地事务提交后、调度通知前 | 持久化队列可重新发现，不能丢失任务或重复入队 |
| 生成 HTTP 已发出、响应未到 | 无可信受理证据时保留未知，不重新提交 |
| 已获远端 ID、正式登记前 | 有可信持久化证据则按原身份对账，仅内存收到且证据丢失时不得猜测或重发 |
| 原件已发布、SQLite 登记前 | 核对归属及摘要补登记，不重复生成或覆盖冲突文件 |

<a id="adr-06-migration"></a>
### 第四组　旧代码复用、兼容层与分阶段迁移（十二项已确认）

整体重写难以定位中间回归，完整复制新工程又会产生两套不断分化的业务实现。保留同一仓库、同一 Python 工程和已发布版本的恢复依据，按模块逐步替代。每阶段需可验证，正式交付前不改动成员安装。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 渐进替换 | 按依赖迁移模块并记录替代关系，验证通过后移除重复实现，最终只保留一套业务逻辑 | 1.6、8.5 |
| 2 复用分级 | 按 R1–R4 盘点算法、模块和约束，优先复用已验证行为，逐项关联替代测试 | 1.6 |
| 3 包名迁移 | zhenzhen_imagegen 独立运行，zhenzhen_gptimage 仅单向转发必要旧入口，禁止新包反向依赖 | 7.0、7.17、7.21 |
| 4 兼容范围 | 保留成员使用的命令、参数、Host 配置、凭据变量、工具与资源 URI，内部路径按依赖核实，不承诺全部永久兼容 | 7.21 |
| 5 发行切换 | 同步切换发行元数据、包资源、版本读取、启动器与 CI 包校验。用实际构建产物核验版本和资源完整性 | 7.22、8.3 |
| 6 历史请求 | LegacyRequestAdapter 在 MCP 输入边界转换旧请求，再进入统一用例。原有路由、摘要、执行语义及凭据隔离不变 | 2.18、3.27 |
| 7 数据切换 | 应用更名与 v5 升级受控切换。原安装保留数据目录，复用 ADR-04 备份、独占锁、迁移、恢复和核验流程 | 3.30、3.31、8.3 |
| 8 测试复用 | 保留业务和外部兼容用例，内部测试随职责迁移。过时约束注明替代依据，不靠删除失败用例通过回归 | 1.6、8.5 |
| 9 迁移顺序 | 按 P0–P6 验证，P2A 与 P2B 在公共契约稳定后可并行，P3 先用原件替身，P4 补齐文件集成 | 1.6、7.16、8.5 |
| 10 兼容退出 | 长期保留历史数据读取及恢复依据。过渡兼容入口满足退出条件且维护者明确批准后才停止支持 | 7.21、8.5 |
| 11 Git 协作 | 复用当前功能分支，获授权后分阶段提交，优先以一个完整可运行的功能 PR 面向 dev，沿用四级 CI | 8.1 |
| 12 完成判断 | 用业务回归矩阵和分层证据判断可交付性，模拟、实际安装、真实供应商与真实 Host 各自报告 | 8.2、8.3、8.4、8.5 |

#### 复用与替代清单

| 等级 | 当前对象 | 迁移要求 |
|---|---|---|
| R1 直接复用 | v1–v4 SQL、DatabaseWorker、原件 SHA-256 校验 | 保留历史 SQL 原文及摘要，调整资源定位、导入与必要类型 |
| R2 扩展复用 | 路径保护、原子发布、GIF/SVG 校验、模板、IPC、WMI、T8 客户端、日志和自动清理 | 保留成熟算法与原行为测试，补齐新契约、安全和平台验证 |
| R3 拆分重构 | generation/admission.py、generation/contracts.py、scheduler/engine.py、mcp_api/backend.py、artifacts/recovery.py、repository/tasks.py | 依前三组分离规则、编排、协议、调度、文件操作与事务，确保每项职责有归属 |
| R4 替代淘汰 | 全局六型号硬编码、核心模块构造 T8 请求、由上游协议决定新调用等待 | 分别由注册表、适配器和独立等待服务替代。保留适用的 T8 历史限制及旧调用测试，验证后移除冗余路径 |

按行为保留 test_artifact_export、test_recovery_crash、test_database、test_local_ipc、test_backend_ownership、test_new_image_formats 等测试。test_contracts、test_generation、test_async_provider 分列新旧契约。六型号、4096 像素、四个输出等旧断言按原适用范围保留，与新型号及六层边界分别验证。

#### 外部兼容与发行身份

新发行包 zhenzhen-imagegen-mcp 只维护 src/zhenzhen_imagegen/ 下的业务实现。旧 CLI `zhenzhen-gptimage`、`python -m zhenzhen_gptimage.mcp_api.main` 和 `python -m zhenzhen_gptimage.mcp_api.backend_control` 经薄入口调用新版实现。保留 --config-dir、--data-dir、--env-file、旧 Host 别名及原凭据变量，不向协议 stdout 写弃用提示。核实 shared_process 等内部模块是否有外部调用，启动器改用新路径。旧包不得承载第二套调度、迁移或 Provider 实现。

LegacyRequestAdapter 保留旧 family、channel、explicit_model、尺寸推导、execution_mode 和 t8-star 映射。先按原键识别历史契约，混用冲突定位字段。缺 T8 凭据不得改投 Seedance。新版完整型号走 ADR-01 路由。统一执行用例和历史快照解码各自保持职责。

集中核对 pyproject.toml、uv.lock、CLI、Wheel 两个包路径、sdist 清单、SQL v1–v5 资源、FastMCP 握手、IPC 双端及 scripts/ci/packages.py、scripts/ci/package_e2e.py。版本读取统一指向新版发行身份。验证实际安装无冲突残留，两个入口读同一版本、使用同一数据目录和后台。停接收并核对旧任务，停写备份应用与数据库，切换安装，持锁复检后升级，核对任务及原件，再开放调用。禁止新旧后台并写或旧程序写 v5。可恢复的下架型号仍可查询及导出，不重画。

历史 SQL、快照、摘要算法、原件、T8 历史查询和可用恢复、结案及授权证据长期保留。旧命令、参数适配及必要模块别名停止支持前须有替代入口、更新手册、真实 Host 升级验收、已发布的迁移说明、历史数据与恢复核验及维护者明确批准。不按日期或版本数自动淘汰。架构检查临时例外随对应依赖消除后复核撤销。

#### 实施阶段与验收

| 阶段 | 任务组 | 完成判断 |
|---|---|---|
| P0 | 1 | 固定契约、复用矩阵、历史测试与导入基线 |
| P1 | 2 | 领域类型、公共接口、规范化和历史请求转换可独立验证 |
| P2A / P2B | 3 / 4 | 仓储迁移与双 Provider 适配共用稳定契约，各自通过隔离验证 |
| P3 | 5 | 两条分支汇合，替身验证授权、预算、调度、等待、故障恢复和生成次数 |
| P4 | 6 | 接入真实本地文件，验证大图预算、摘要、预览、恢复、清理和跨任务导出 |
| P5 | 7 | 接通 MCP、IPC、配置、维护 CLI、新旧入口及包资源，完整业务链可运行 |
| P6 | 8 | 按授权分层完成集成、实际安装、升级恢复、供应商与 Host 验收及交付 |

复用 feature/refactor-image-provider-contracts。各阶段先做对应验证，提交按阶段可追溯，确有并行或隔离需求才增工作树。默认一个完整功能 PR 到 dev，不合入无法独立运行的中间集成版本。提交、推送、PR、合并、远端改名、真实收费和发布均按既有授权边界执行。

回归矩阵覆盖旧 Host、单后台、历史数据、重复计费、路由、素材外传、30 个工具发现、23 个型号、原件摘要、8K 与六层负载、匹配版本恢复、维护入口、依赖边界和发行包安装。复用已有证据，分别注明静态契约、离线单元、模拟集成、安装包、真实 Provider 和真实 Desktop 的覆盖及缺口。

## 9. ADR-07　非功能需求与工程质量保障

<a id="adr-07-performance"></a>
### 第一组　性能目标、资源消耗与负载基线（十二项已确认）

现有 tests/test_local_stress.py 以进程内替身和合成元数据验证 20 项、6 并发、幂等及查询，记录均值、最大值和整个 pytest 进程的峰值。保留行为验证，另测独立后台、完整文件处理和多 Host。以下时间与内存数值均为首轮建议目标，尚待实测校准。避免把远端波动、运行器差异和未校准的数值变为固定门禁。

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 指标分级 | 硬性限制按已确认 ADR 执行，性能目标验证后校准，供应商耗时、下载速度和限流率单独观测 | 1.7、8.10 |
| 2 参考环境 | Windows 11 x64、至少四核、16 GiB、本地 SSD、Python 3.12.14、stdio 共享后台、SQLite WAL、三个隔离 stdio 客户端、本地 HTTP 替身 | 1.7 |
| 3 启动 | 首次启动、冷启动、后台复用、发现及健康检查分别测量，迁移和大规模恢复单列 | 8.6 |
| 4 本地响应 | 分正常及满载测客户端端到端 P95，涵盖 stdio、IPC、校验和本地处理 | 8.6 |
| 5 异步接收 | 记录 T0–T7，分列预检、事务、返回、调度、排队和远端响应，禁止持久化前返回任务身份 | 8.6 |
| 6 负载 | L1–L6 覆盖单机、多 Host、双 Provider 与混合操作。满载新键拒绝，旧键可查且不重发 | 8.7 |
| 7 内存 | 分别测共享后台、各接入进程及整体开销，区分总峰值与单次处理相对基线的增量 | 6.9、8.8 |
| 8 图像 | 使用真实编码的合成图片，覆盖尺寸、比例、低压缩率、动画、透明及矢量复杂度 | 6.2、8.8 |
| 9 历史规模 | 以千、一万、十万条历史任务分级测查询与执行计划，暂不引入分库 | 3.16、8.9 |
| 10 稳定性 | 按需开展 5 分钟、30 分钟、2 小时分级验证，检查长期资源与故障恢复 | 8.10 |
| 11 统计 | 单调时钟、预热、样本量、分位数与失败数统一记录，低频样本不足不作稳定 P95 结论 | 1.7、8.10 |
| 12 门禁 | 正确性和安全边界阻断，性能退化依同环境可复现证据及影响评估，不另设固定百分比或日常长测门禁 | 8.1、8.10 |

#### 硬性边界与测量口径

沿用单批及全局未完成各 20、后台分配生成占用 6、上传 3、远端查询 6（含低频对账 2）、下载 3、解码 1、生成总尝试最多 3 次。未决占用独立授权释放的远端风险仍按 ADR-03 单列。正常期限 600 秒，单次 Agent 等待最多 120 秒，单次预览最多 1 张及 1 MiB，跨任务单次导出最多 120 件。配置更低时按实际生效上限验收。

参考环境另补 8 GiB 低配置和 32 GiB 以上混合负载，可使用资源压力模拟并标明差异。16 GiB 不作为成员安装门槛。记录提交或版本、Python、系统及硬件、输入与数据规模、并发、替身或真实来源、样本数、耗时、失败、内存、结论及盲区。用 time.perf_counter() 计时，业务时间戳仍用 UTC。高频场景预热后建议至少 100 次有效调用，报告 P50、P95、最大值、超时和失败数，不剔除慢样本。低频高开销场景先做 5–10 次，记录逐次结果、中位数和最大值，需要判定 P95 时补齐样本。

#### 启动与工具响应目标

首次启动不含下载安装 ≤10 秒，已初始化数据库冷启动 ≤5 秒，已有后台接入 ≤2 秒，工具发现与无迁移基础健康检查各 ≤1 秒，后台状态查询 ≤500 ms。正常启动暂保留现有 20 秒故障检测边界。数据库迁移、完整性扫描及大规模恢复单列耗时，升级提供独立进度与等待处理。

| 本地调用 | 正常 P95 | 满载 P95 |
|---|---:|---:|
| list_providers | 100 ms | — |
| get_capabilities、get_model_info | 150 ms | 300 ms |
| get_runtime_status、get_task | 200 ms | 500 ms |
| list_tasks 默认页 | 300 ms | 800 ms |
| get_prompt_template / render_prompt_template | 150 / 200 ms | — |
| generate_image / generate_batch（20 项），纯文本 wait=false | 500 / 2000 ms | — |
| 队列已满拒绝独立纯文本请求 | — | 500 ms |

从本地 MCP 客户端发起至收到工具结果。满载为三个隔离客户端、20 未完成、6 生成占用。快照文件、摘要、上游及用户交互分项记录。T0 收到请求，T1 完成本地预检，T2 原子接收提交，T3 返回本地身份，T4 开始提交准备，T5 获得生成名额，T6 发出生成请求，T7 获得供应商受理或响应。分别计算 T1−T0、T2−T1、T3−T0、T4−T2、T5−T4、T6−T5 和 T7−T6。T3 与 T4 可并行。有可用资源时 T4−T2、前置条件齐备时 T6−T5 的 P95 各 ≤500 ms。授权等待、限流、预算确认和排队另列。

#### 负载、进程与图片

L1 单 Host 单任务，L2 单 Host 六并发，L3 单 Host 单批 20，L4 三个隔离客户端共 20（8+6+6），L5 双 Provider 混合，L6 生成、下载、导出及查询并行。L4 用可控替身保持满载，提交第 21 个独立请求，核对拒绝且无额外生成，已有幂等键仍可命中，查询、恢复和导出可用。Codex Desktop 真实会话单独验收，无需多种 Desktop 共连。

空闲单个 stdio 进程 ≤150 MiB、共享后台 ≤250 MiB。后台排队 20 项未处理大图 ≤400 MiB，普通混合 ≤768 MiB，高负载总峰值 ≤1.5 GiB。单次 8K 或 4K 六层逐件处理额外峰值各 ≤1 GiB。记录工作集、私有提交内存、Python 分配、解码增量及多轮趋势。不能只看 tracemalloc 或以一次未回落断定泄漏。

| 本地合成样本 | 完整文件就绪至校验、解码及正式登记 P95 目标 |
|---|---:|
| 1024×1024 PNG | 1 秒 |
| 2048×2048 JPEG | 2 秒 |
| 4096×4096 PNG | 5 秒 |
| 8192×8192 PNG | 15 秒 |
| 4096×4096 PNG 六层整组 | 30 秒 |

预览单列。补测 8192×1024 和 1024×8192、透明 PNG、多帧 GIF、复杂 SVG 及高噪声低压缩率 PNG。样本用于本地预算验证，不推断供应商的固定像素承诺。

#### 历史查询、稳定性与分层执行

S/M/L 各为 1000、10000、100000 条合成任务，覆盖批次、两个 Provider、不同状态、尝试、图层、清理、估价结算及事件。L 档仓储 P95 初值为 task_id、幂等键及占用统计各 ≤100 ms，最近 20 条 ≤300 ms，Provider 与状态联合筛选及批次 20 项各 ≤500 ms。核对查询计划，避免高频全表扫描和反复解析快照。仓储耗时与端到端分列。

按风险选用开发专项 5 分钟、集成专项 30 分钟、获授权的高风险发布前 2 小时混合负载。模拟生成、查询、下载解码、导出、断连、HTTP 故障、恢复与清理，核对内存趋势、活动任务、连接、句柄、事务、名额、未决证据及临时文件。第二层验证快速并发、幂等和资源边界，第三层覆盖模拟混合负载、仓储及后台回收，第四层按授权覆盖大图压力、长稳、安装和真实 Host。越过硬限制、重复收费提交、查询触发生图、解码崩溃或可复现持续泄漏必须阻断。单次慢调用、共享运行器抖动及供应商变慢独立分析。可复现退化按同环境同输入的基线评估影响。

<a id="adr-07-reliability"></a>
### 第二组　可靠性、故障恢复、并发安全与数据一致性（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 副作用 | 按具体操作划分 EffectLevel。READ_ONLY 只读查询，REPEATABLE 可重复校验、预览或重读，DURABLE 入队、上传、发布和导出，SENSITIVE 收费生成、删除、结案和释放未决名额。授权与重试分别判断，分类不授予权限 | 2.19 |
| 2 全局幂等 | 同一共享库内幂等键跨 Host、跨状态唯一，逐次记录尝试。远端联合身份不跨任务复用。仅契约支持时传稳定上游键，仍遵守安全重试，不承诺上游恰好执行一次 | 2.19、5.21 |
| 3 中断恢复 | 使用下表 C0–C8 定位已有事实，不增加任务状态或表。无可信送达结论不得通过换键、模型或 Provider 自动重提 | 5.20、5.21 |
| 4 受理证据 | 优先原子登记受理事实，失败仅重试本地写入。必要时保全受保护的最小应急回执，重启后唯一核验再补登 | 3.34、5.21 |
| 5 SQLite | 仅对可恢复的本地冲突限次重试。提交结果不明先查事实。损坏或不支持的库进入维护，停止常规写入 | 3.34 |
| 6 多 Host | 同键单次接收，允许并行读取与共享等待。同任务恢复合并或串行，结案与恢复互查版本，结案与释放名额独立授权。拒绝过期轮询写入 | 5.22、6.29 |
| 7 锁顺序 | 生命周期与接收开关 → 批次或队列接收 → 任务按 task_id 排序 → 原件按 (task_id,image_index) 排序 → SQLite 短事务。按需持有，逆序释放 | 5.22、6.29 |
| 8 降级 | 服务模式 ready、degraded、maintenance_required、stopping 与任务状态及磁盘压力 normal、low、critical、exhausted 分离。按故障影响限制操作并保留安全诊断 | 5.23、7.23 |
| 9 时间 | UTC 绝对时间记录创建、截止、链接和授权有效期。HTTP、退避和等待采用单调时钟。重启按原绝对期限恢复，显著时钟异常暂停受影响的敏感动作 | 5.23 |
| 10 自动修复 | 只自动处理可核验且无歧义的事实。高风险操作按独立授权执行。doctor 只诊断 | 6.29、7.23 |
| 11 故障注入 | 用可控网络替身、同步屏障、时钟、独立 SQLite、临时文件与子进程覆盖 F01–F20，不对真实用户数据或上游注入破坏性故障 | 8.11 |
| 12 一致性 | 将 INV-01–12 作为跨模块断言，可复现的违反阻断受影响版本放行 | 8.11 |

#### 中断位置与允许动作

| 最后可核实的事实 | 恢复动作 |
|---|---|
| C0 本地已接收 | 读回原任务，复核授权和期限后继续准备 |
| C1 准备已获授权 | 复查授权、预算、资源和时效，持久化提交意图和名额后方可发送 |
| C2 提交意图与名额已提交事务 | 只有证明未发送时才能按原授权和重试规则继续。缺少发送标记不足以证明未发送 |
| C3 开始网络发送 | 发送事件可能未落盘。送达不明保留 unknown，禁止自动再发 |
| C4 可信受理 | 有持久化且无冲突的远端身份才按原 Provider、凭据身份和 ID 续查。仅内存可见且丢失后无证据则按未知处理 |
| C5 结果清单已持久化 | 只取件，按原恢复规则刷新可用地址，不重生成 |
| C6 完整下载并校验 | 复核候选、授权及摘要后发布 |
| C7 正式文件已发布 | 核对归属与摘要，补登缺失记录，禁止覆盖原件 |
| C8 正式登记完成 | 返回现有结果，尊重后续清理与结案事实 |

送达不明返回 `SUBMISSION_UNKNOWN`、`retryable=false`、`resubmit_allowed=false`。只按原身份及已有证据对账。可信拒绝或确定未发送仍按 ADR-03 判断。重启不重置自入队起 600 秒的期限、对账窗口、生成尝试、上传及查询计数，不延长过期授权或反复复用失效链接。

#### 回执和本地事务

SQLite 在同一事务中保存任务、Provider、凭据身份、远端 ID、尝试 ID、受理与接收时间及证据来源。若持续无法写库且受管存储可写，将上述最小事实及版本、完整性信息受保护地保存至 `<data-dir>/responses/<task_id>.<attempt_id>.receipt`。禁止包含 API 密钥、签名链接或原始响应，保护失败不得退回明文。启动时验证完整性、版本、归属、尝试与联合唯一性。相同事实幂等补登，冲突隔离并报告，不覆盖绑定。两处均不可写时报告证据丢失风险并暂停新增收费提交。

BUSY 有界等待，LOCKED 仅在可证实可恢复时重试。每次本地操作含首次最多 3 次，共用剩余时间预算，计入 busy_timeout=5000 ms 的等待，不能逐层放大。与生成、上传、查询尝试分开计数。FULL 暂停受影响写入，唯一约束冲突比对既有事实，外键失败不盲重试，revision 冲突回滚重读。不确定提交结果时先查原业务身份。

#### 并发与故障边界

事务内不等异步锁，持有任务锁时不等任务未来状态。外部等待前释放无关锁，不跨网络长期持有全局锁，返回后复核版本。跨任务批量导出逐件协调，独立目标可并行，读取期间保护原件。清理跳过恢复中的对象，手动和自动清理不得重复删除。锁超时只给脱敏诊断。

接收前资源不足则拒绝，快照或意图写入失败禁止生成 POST。无法写库暂停新增收费，已受理优先保全回执。远端成功但空间不足时停止下载，保留取件证据并在可写时记录 recovery_pending。已发布文件留待核对。导出盘满停止剩余导出，日志故障限制日志输出。仅在重新核实存储可写、空间、未决证据与名额后恢复收费提交。

自动修复限于可信未登记原件、已核实冗余临时文件、唯一可信回执、可推导的占用及过期敏感密文。旧版未核实候选、GIF 尺寸偏差、结案导出、未决结案、释放占用与正式删除须有相应确认，保留显式启用的超过 90 天自动清理策略。禁止虚构远端 ID、猜测凭据、自动缩放、覆盖费用或历史摘要、丢弃任务或重新生图。

#### 故障注入与验收断言

| 编号 | 按编号顺序注入 | 核对重点 |
|---|---|---|
| F01–F05 | 入队提交中断、写意图后停止、发出后断网、收到 ID 时库忙、登记 ID 后崩溃 | 查回唯一任务，禁止盲发，核对应急回执与原 ID 续查 |
| F06–F10 | 远端 ID 重复、持续 503、轮询断连、结果链接过期、下载盘满 | 拒绝错误绑定，禁止盲重提，仅按证据续查或取件 |
| F11–F15 | 发布后入库失败、摘要变化、恢复与结案竞争、导出与清理竞争、多 Host 同键 | 可信补登，冲突停止，原件与状态一致，同键唯一 |
| F16–F20 | 停机中收到响应、时钟跳变、库损坏或版本不支持、关闭自动清理、IPC 重连 | 保全证据，不延长期限，维护保护，停止新删除，复用原任务 |

- INV-01 一个幂等键至多一个任务。INV-02 已确认的本地接收有持久记录。INV-03 无持久提交意图不得生成。INV-04 未知结果不自动重绘。
- INV-05 查询、恢复、预览和导出不生成。INV-06 本地名额有界，显式释放未决占用仍披露远端风险。INV-07 尝试计数跨重启单调不减。INV-08 无证据不得重绑远端身份。
- INV-09 正式登记原件有身份和摘要。INV-10 操作不得超出授权范围。INV-11 清理不得触碰外部副本。INV-12 旧版本写入不得回退状态。

<a id="adr-07-security"></a>
### 第三组　安全边界与授权机制（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 信任边界 | 单用户本机运行，当前 Windows 用户为运行身份，共享后台最终校验。Host、Agent 参数、模板、图片、URL、外部响应和读取的持久化数据均须验证。不新增多租户、RBAC 或独立认证平台 | 2.20、7.24 |
| 2 独立凭据 | 沿用 ADR-01 来源优先级。apiSeedanceNz 使用 ZHENZHEN_IMAGE_API_KEY，aiT8starOrg 使用 ZHENZHEN_GPTIMAGEGEN_API_KEY。禁止工具传密钥、借用 Host 密钥、跨服务回退或命令行传密钥。缺失仅限制对应远端能力 | 4.17、7.24 |
| 3 凭据轮换 | 以原 Provider、凭据身份及远端 ID 续查。身份改变或历史身份未知暂停远端操作，恢复原凭据且核实后方可续查。本地历史、预览及已有原件导出继续可用 | 3.35、4.17 |
| 4 本地读取 | 允许工作区外及跨本地磁盘的指定合法参考图，不设固定根目录。仅按已支持格式校验签名、解码、大小及资源。拒绝敏感文件、内部配置、数据库、设备、目录、通配符和递归扫描，默认拒绝 UNC。重解析路径无法安全核实实际目标与权限时拒绝。不增加通用读文件工具 | 6.30 |
| 5 上传隐私 | 免费上传也要验证素材外传授权。上传与计费分项核对，可合并确认。缓存命中仍需本次使用授权 | 4.18、5.24 |
| 6 网络边界 | 禁止工具覆盖 base_url。API 与上传仅到已注册接口。自有公网直链校验后传递，不代抓取。下载仅用已核实的任务结果地址，遵守 ADR-03 的 TLS、代理、跳转和认证隔离规则 | 4.18 |
| 7 安全导出 | 允许指定合法可写本地目录，缺失时安全创建。沿用 ADR-05 更严格的导出路径限制。同内容幂等复用，异内容拒绝覆盖。复制原件，分别报告落盘和 Host 可见性，外部副本不纳入清理 | 6.30 |
| 8 分级授权 | 按下表及 EffectLevel 校验具体动作。工具可见、Host 允许调用或 Agent 传入 approved=true 均不能代替必要的业务授权 | 2.20、5.24 |
| 9 授权续办 | 先核验已有授权，再按当前 Host 协商能力请求 Elicitation，无法交互时提供本机交互确认。复用 get_task 与 recover_task，不增加第 31 个工具 | 3.35、5.19、5.24、7.24 |
| 10 脱敏 | 按类型和字段白名单区分运行日志、业务记录和工具返回。统一转换并脱敏 Provider 异常后再输出 | 7.13、7.25 |
| 11 共享后台 | 仅本机 IPC，校验连接身份与实例会话凭据，跨实例、跨数据目录及后台重启后不得复用。限制启动文件、令牌及 WMI 环境文件权限，只传必要字段，成功和失败均清理 | 7.24 |
| 12 安全验收 | 用隔离素材、模拟凭据和网络替身覆盖 SEC-01–20。真实 Host 的能力协商与交互另验，可复现的泄密、越权和敏感操作重复执行阻断受影响版本 | 8.12 |

#### 操作授权矩阵

| 操作 | 执行条件 |
|---|---|
| 模型、能力、工具说明、任务查询与等待 | 直接只读，无额外确认。凭据仅显示配置状态与可用性，不显示片段或指纹 |
| 原件、预览、普通导出、可信证据恢复 | 核实任务身份、权限、摘要及指定目标，在安全范围内直接执行 |
| 免费估价 | 无上传时直接执行，需上传时先核实素材外传授权 |
| 生成、收费增强 | 核实对应收费范围、预算及素材使用权，遵守全批准备要求 |
| GIF 尺寸偏差、旧版未核实候选、结案原件找回 | 按原契约独立确认。可信普通静态图尺寸不符仍只提示 SIZE_MISMATCH |
| 未决结案、释放未决占用 | 分别确认，释放须单独披露远端风险 |
| 手动清理、开启自动清理 | 分别确认具体计划或保留策略。关闭自动清理直接执行，停止新增删除 |

一次可验证确认可覆盖指定 Provider、模型、素材内容摘要及顺序、数量、费用上限、必要上传、免费估价、安全重试、有效期内的必要链接刷新与取件。增换素材、切换服务、扩大数量或费用、改变计费输入及超范围复用须重新确认。不得因拒绝上传而改用其他 Provider。凭据身份变化返回 CREDENTIAL_IDENTITY_MISMATCH、retryable=false、resubmit_allowed=false 和 restore_original_credential 指引，身份未知不能按当前密钥补绑。

#### 断线续办与防重放

1. 复用任务扩展与授权计划，绑定任务或批次、动作、原请求范围与摘要、有效期、任务版本和消费事实。先核对现有字段是否足够，再决定是否需要扩表。断线不取消已提交任务，不持久化 Host 会话或 FastMCP Context。
2. get_task 只读返回 authorization 的 required、action、provider、reference_count、generation_count、expires_at 及适用的费用范围，配合 allowed_actions、next_action 与 resubmit_allowed=false。仅有待办时提示相应续办入口。无交互能力时给出绑定具体计划与实例的本机确认步骤。
3. 对尚未发出且有待确认事项的原任务，recover_task 只办理授权，不执行生成 POST。确认界面明示批准后调度器可继续首次收费提交。执行端原子复核并消费授权，调度器在原期限内重新检查全批条件和提交意图。并发确认只生效一次。拒绝、失效、版本变化或超范围不得沿用原授权。
4. 已发出或送达不明时禁止通过续办重发。保留原对账和取件路径，遵守 INV-05。无有效授权且未提交时按正常期限退出。Host 未声明、不兼容和未验证分别记录，不从 SDK 支持推断现场可用。

#### 数据与网络隔离

日志限已验证的本地标识、事件、Provider、型号、尺寸、格式、HTTP 状态、耗时、次数、规模、阶段、进度、错误分类与脱敏授权结果等白名单。禁止密钥、认证头、Cookie、签名链接、图片正文、multipart 原文、完整提示词、模板变量值、原始响应、完整路径、确认原文和 IPC 令牌。业务历史和授权工具按需提供准确路径和业务内容。密钥不进业务表、日志、异常或工具结果。

API 禁止自动跳转，下载最多手动跟随三次。核实每跳目标与实际连接地址，防止 DNS 变化绕过限制，拒绝回环、内网、链路本地和云元数据目标，不向第三方转发认证头或敏感 Cookie。保持合法代理及受信 CA 支持。IPC 和本机保护不承诺抵御已完全控制当前 Windows 账户的进程。

#### 安全验收场景

| 编号 | 按编号顺序核对 |
|---|---|
| SEC-01–05 | 双 Provider 凭据隔离、缺密钥不切换、轮换不误绑、密钥不进日志及工具响应、伪装图片的敏感文件被拒 |
| SEC-06–10 | 未授权不上传、素材变化使旧授权失效、内部地址及恶意跳转被拒、下载不带 Provider 密钥、不同内容不覆盖 |
| SEC-11–15 | 非法路径不写内部文件、布尔值不能冒充确认、过期计划失效、多 Host 并发确认仅一次生效、旧会话及跨实例 IPC 被拒 |
| SEC-16–20 | 外部副本不清理、恢复不重绘、错误正文不泄露、断线后安全续办、WMI 启动失败无可读明文凭据残留 |

<a id="adr-07-observability"></a>
### 第四组　可观测性、结构化日志与故障诊断（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 本地架构 | JSON Lines 记录运行过程，SQLite task_events 保留业务事实，内存维护实时指标，按需生成本机脱敏报告。复用现有后台和仓储，不部署外部监控、采集器或遥测上传 | 3.36、7.26 |
| 2 调用关联 | trace_id 标识单次 MCP 调用或独立后台操作，batch_id、task_id、attempt_id 分别关联批次、任务和生成尝试。operation_id 标识上传、查询、下载或导出，backend_instance_id 标识后台本次运行。可信 provider_request_id 校验后按需记录 | 5.25、7.26 |
| 3 日志结构 | 每行一个 JSON 对象，含 schema_version、UTC timestamp、level、event、component。按事件校验可选字段及取值，耗时用单调时钟，型号和 Provider 取注册表。禁止序列化任意异常、请求或响应 | 7.13、7.26 |
| 4 事件目录 | 按模块集中定义稳定英文事件名。记录关键变化，同状态成功轮询只更新统计，不逐次写 INFO 或业务事件 | 3.36、5.25 |
| 5 严重程度 | 默认 INFO。维护者显式临时启用 DEBUG，所有等级执行相同脱敏。按业务影响区分 WARNING、ERROR、CRITICAL | 7.26 |
| 6 工具诊断 | 保留既有响应封装，区分本次操作能否重试、生成是否已发出和能否重提。提供可操作的中文指引及可关联标识 | 2.21、7.4 |
| 7 故障阶段 | 用下列 22 个细分阶段定位问题，兼容已确认的取件阶段和原因，不增加任务状态 | 2.21、5.25 |
| 8 事件时间线 | 向后兼容扩展 get_task，复用 task_events，默认不展开。重启后可查，历史证据不足明示，查询不产生远端请求、恢复或状态变更 | 2.22、3.36 |
| 9 运行状态 | status --json 从调度器和仓储读取当前负载，分清未完成容量与生成名额，不联网探测 Provider | 5.25、7.27 |
| 10 自诊断 | doctor 默认中文快速检查，支持 --json，--deep 显式开启深度文件摘要扫描。诊断不修复、不删除、不切换 Provider、不生成 | 7.14、7.27 |
| 11 日志管理 | 共享后台统一写主日志并轮转，接入进程在连接前仅向受控 stderr 写诊断。显式生成报告，运行日志轮转不影响任务证据 | 7.15、7.26 |
| 12 验收 | OBS-01–20 复用 F01–F20 与 SEC-01–20 中相同的故障环境和有效证据。分别核实业务结果、诊断内容和隐私 | 8.13 |

#### 日志与关联

跨请求和重启以本地 task_id 关联，独立操作可有不同 trace_id。不得用密钥或素材摘要作为追踪标识。供应商请求标识与受保护的远端任务 ID 分开处理。按需记录 phase、outcome、duration_ms、型号、状态、错误或警告码、数量和尺寸等白名单字段。示例为一条脱敏日志。

```json
{"schema_version":1,"timestamp":"2026-12-20T10:15:30.125Z","level":"WARNING","event":"artifact.size_mismatch","component":"artifacts","phase":"artifact_validation","requested_width":800,"requested_height":1024,"actual_width":796,"actual_height":1024,"warning_code":"SIZE_MISMATCH","outcome":"succeeded"}
```

| 模块 | 代表事件 |
|---|---|
| 运行及配置 | runtime.started、runtime.stopping、runtime.client_connected、config.validated、credential.unavailable |
| 调度与授权 | task.admitted、task.reused、queue.rejected、authorization.required、budget.evaluated |
| 供应商 | upload.completed、upload.cache_hit、generation.submitted、generation.submission_unknown、generation.retry_scheduled、remote.status_changed |
| 原件与交付 | download.completed、artifact.size_mismatch、artifact.registered、artifact.partial_delivery、export.completed |
| 恢复与存储 | recovery.completed、cleanup.completed、storage.write_failed |

正常生成、幂等命中、待授权、满队列拒绝和用户取消记 INFO。可继续的尺寸警告、安全重试和限流记 WARNING。余额不足、取件失败需恢复和提交未知记 ERROR。库损坏或受理证据主备保存均失败记 CRITICAL。沿用 ADR-05 的 logs/imagegen.log，每文件 10 MiB、五份备份，约 60 MiB。日志不可写时限制输出并报告诊断能力受损，不改变任务事实。stdout 专用于 stdio 协议。

#### 工具错误、阶段与时间线

沿用 ADR-02 的 code、message、phase、cause、retryable、resubmit_allowed、generation_submitted、next_action，按需补 trace_id 和经过校验的 details。保留原字段定位、error.next_action 字符串、error.suggested_action、任务 ActionHint、warnings 字符串数组与 warning_details。建议参数须满足完整模型约束。静态图尺寸偏差按原尺寸成功登记并给出结构化警告。SUBMISSION_UNKNOWN 的 generation_submitted=null，retryable 和 resubmit_allowed 均为 false，提示潜在费用及查询原任务。下载可重试不能推导生成可重提。

| 分类 | 诊断阶段 |
|---|---|
| 接收与准备 | configuration、authentication、validation、admission、queue、authorization、reference_preparation、reference_upload、cost_estimation |
| 生成与交付 | generation_submission、remote_polling、response_parsing、artifact_download、artifact_validation、artifact_publication、artifact_registration |
| 其他 | preview、export、recovery、cleanup、persistence、runtime |

日志 phase 使用细分阶段。已有工具约定 phase=materialization 的取件失败保留该值、ARTIFACT_UNAVAILABLE 与具体 cause，由 details.phase 补充细分阶段。下载超时仅重试取件，链接过期按原身份核实新地址，损坏件按证据重取，发布后登记失败核实原件补登，空间不足提示释放空间后恢复。

`get_task(task_id?, idempotency_key?, include_events=false, event_limit=20)` 保留原定位规则。仅显式展开时返回最近的脱敏业务事件，event_limit 为 1–100 的整数。按时间及 event_id 稳定取最近记录，展示发生时间、事件、状态变化、原因与适用的尝试信息。识别限量截断与历史缺失，不从轮转日志虚构业务事实，不返回日志原文。

#### 状态与诊断报告

`zhenzhen-imagegen status --json` 展示后台模式、版本、运行时长、客户端数、队列容量与余量、生成名额上限与已占用数、未决占用子集、上传下载解码活动数、凭据配置及磁盘状态。未决名额不重复相加。列出排队、待授权、对账、待恢复数量、最老未完成任务等待时长、最近成功提交与取件时间、当前进程错误分类计数。缺少证据不填假零值，密钥配置不代表远端可用。

doctor 分 installation、configuration、credentials、runtime、database、storage、tasks、artifacts、security 九类。分别给出 PASS、WARNING、FAIL、SKIPPED 和中文建议，区分未配置、后台离线、能力未验证和实际失败。默认离线且只读，专项深度检查也不得改写业务状态。仅按 ADR-05 的 --report --output 显式写指定本机 JSON 报告。除既有脱敏规则外，排除用户名、设备名、完整路径、授权原文及完整日志，禁止自动上传。

#### 可观测性验收场景

| 编号 | 按编号顺序核对 |
|---|---|
| OBS-01–05 | 日志逐行合法 JSON、时间与事件及模块规范、单任务跨模块关联、批量逐项追踪、三个隔离客户端共享后台轮转 |
| OBS-06–10 | 双 Provider 与新型号、尺寸偏差警告且成功、未知禁止重发、区分下载和生成失败、SQLite 写入阶段定位 |
| OBS-11–15 | 下一步可执行、事件重启可查、轮转不影响证据、日志不可写不破坏任务、容量及名额统计准确 |
| OBS-16–20 | doctor 默认无外部请求、诊断不改业务状态、DEBUG 脱敏、报告无隐私或凭据、stdio 协议纯净 |

<a id="adr-07-verification"></a>
### 第五组　测试策略、契约测试与发布质量门禁（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 四级 CI | 沿用工程主规范。feature 推送不触发 CI，面向 dev 的 PR 仅单元及组件，dev → main 仅契约及集成。获授权且 main 可追溯至第三层通过的候选后才执行端到端和全量回归，核验发行包后另行放行 | 1.8、8.1、8.3 |
| 2 目录 | 随 P0–P6 渐进整理 tests，保留有效测试和共享样本。真实调用隔离且默认关闭，PR 不依赖真实密钥、绘图费用或发布权限 | 1.8 |
| 3 型号契约 | apiSeedanceNz 17 个、aiT8starOrg 6 个型号逐一离线验收，独立样本覆盖最小、典型、非法和边界输入，区分不适用与未验证 | 4.19、8.4 |
| 4 契约变更 | 记录契约版本和摘要，比较本地基线及候选，列出字段、型号和影响。禁止自动在线覆盖契约或改写实现 | 1.9、4.19 |
| 5 MCP 契约 | 验证真实 stdio 暴露的 30 个工具、七个新资源、型号资源模板、四个旧 URI 和既有 Prompt。验证合法调用及错误纠正 | 7.28 |
| 6 模拟服务 | httpx.MockTransport 验证编码和解析，隔离 HTTP 服务验证延时、断连、轮询、下载中断和多进程。只通过测试依赖注入地址，保留正式工具网络边界 | 4.2、4.20、5.26 |
| 7 故障矩阵 | F01–20、INV-01–12、SEC-01–20、OBS-01–20 共 72 项，逐条指向实际断言。相同场景可复用，按风险和本层职责分配 | 5.26、8.11、8.12、8.13、8.14 |
| 8 历史库 | 使用合成或脱敏隔离库验证升级、恢复、幂等和损坏保护，不在成员生产库注入故障 | 3.37 |
| 9 原件 | 对最终文件核验字节、格式、可打开性和特有属性，核对异常提示、恢复及导出，不凭 HTTP 成功或任务状态判定交付 | 6.31 |
| 10 真实供应商 | 按 Provider、型号、能力分列证据，两轮按需抽样。每轮执行前核定费用、任务数、提交上限及重试边界，送达不明不重发 | 8.2、8.4、8.15 |
| 11 Desktop | 仅在 Codex Desktop 验配置、Agent 自主调用、交付与恢复。正式发布后按实际发行版和指定配置复验 | 8.3、8.16 |
| 12 放行与证据 | 按缺陷影响分级，受影响的必交范围不得带缺陷放行。区分候选、发行和现场结论，保留必要证据并分类清理 | 8.5、8.17 |

#### 分层执行与契约来源

候选更新重验本层，必需结果缺失、跳过、取消、失败或过期则停止合并。合并后核对提交与候选的一致性，dev/main 推送不重复跑 CI，合并或标签不触发 CD。不一致时停止推进并通过 PR 复验。同输入、同条件的有效证据可引用，不拼接替代第四层。

tests/ 下按 unit（领域、校验、路由、费用、安全）、component（适配、仓储、调度、原件、日志）、contract（mcp、api_seedance_nz、ai_t8star_org）、integration（后台、恢复、迁移、并发）、e2e（安装、Host、工作流）、live（按 Provider）组织。fixtures 共享请求、响应、图片、数据库，conftest.py 复用装配。Python 路径用 snake_case，对外保留 camelCase Provider ID。不为搬目录重写有效用例。

四份 refs/api-contracts/ 内的 OpenAPI 和原 T8 契约分别提供依据。期望值独立于被测注册表。逐型号核对精确 ID、归属、路径、方法、必填与默认值、类型、枚举、尺寸路由、分辨率、质量、格式、参考图数量、n、GIF/SVG、蒙版与标注互斥、上传、估价、增强、异步查询、响应解析和错误映射。新增型号须补注册与样本，删除型号或新增必填字段阻断不兼容能力。改名、类型、枚举缩减、默认值、路径和响应变化须核对路由、历史及恢复影响。枚举扩大和新增可选字段记录后评估。

通过 initialize、tools/list、resources/list、resources/templates/list、prompts/list 及代表性读取与 tools/call，检查名称、用途、必填、默认、枚举、范围、条件、示例、危险操作提示、错误定位与 content、structuredContent 的实际序列化结果。对有副作用的调用使用隔离数据及替身。

#### 故障、历史与原件

模拟 queued → running → running → succeeded 后下载，并覆盖 POST 已接收但回包前断开再重启。后者无可信受理证据时保持 unknown，生成 POST 仍为一次。分别计数生成、上传、查询、原件写入、授权消费、删除与名额占用释放。一个用例关联多项时须逐项核对断言，例如断网场景分别核实 F03、INV-04 和 OBS-08。

数据库样本包含空库、v1–v4 各历史库、已升级目标库、迁移中断库、未来版本库、损坏库。按适用范围比较任务数、幂等键、状态、路由、远端 ID、尝试数、原件路径与摘要、模板及代号、费用与授权、未决名额、清理和结案找回。失败后核验原数据及可信备份可安全恢复。

PNG、JPEG、WebP 核验签名、解码、尺寸、摘要及适用透明度。GIF 核验帧数、时长、动画与字节，SVG 核验 XML、安全、矢量及原件。多图核验顺序、缺项、索引与独立摘要，六层核验数量、顺序、画布、透明度及逐层导出，8K 核验尺寸、峰值及可打开性。保留请求 800×1024、实际 796×1024 静态图回归，按实际尺寸登记并提示 SIZE_MISMATCH，可直接预览导出，无额外确认或再生成。另验 GIF 偏差确认、损坏、伪装、恶意 SVG、超限及缺层。

#### 真实验证与费用

按 Provider × 型号 × 能力记录 documented、contract_validated、integration_validated、live_verified、partially_verified、blocked 或 unverified 及证据范围。离线、替身和真实证据分列。不得从同系列、单一格式或通道外推。普通多图仅按已验证组合开放。

| 第一轮代表性任务 | 规划数 |
|---|---:|
| 四个新系列基础文生图 | 4 |
| 上传并图生图 | 2 |
| 多参考图、GIF、SVG 各一 | 3 |
| 普通多图 | 2 |
| 8K | 1 |
| 两类六层拆分 | 2 |
| T8 旧通道回归 | 2 |
| 合计，可合并覆盖 | 16 |

规划数不构成授权或费用上限。第二轮按缺口选未覆盖型号、价格档位差异、G 2.5/2.6 官方及 NB2 Lite 多图、低价参考图和 GIF、NB3 8K、拆层嵌套及 T8 通道差异。每轮先列 Provider、型号、操作、尺寸、格式、图片与素材数、预估与最高费用、最多提交次数和安全重试政策。使用非客户测试素材，估价可用时优先免费估价，涉及上传先核授权。标注不可估价项，单列增强、多图、GIF 拼图及拆层成本。任务、提交尝试、计费图片数分开核算。不得擅自升档、增加额度或重提未知请求。

#### Desktop 与缺陷分级

当前使用范围收敛至 Codex Desktop，开发联调、发行候选、升级与发布后现场均只验该 Host。Claude Desktop 和 DeepSeek Harness Desktop 暂停使用，保留已有兼容能力与历史证据，不要求复测。并发和幂等由隔离多客户端回归覆盖。

在 Codex Desktop 先核实生效配置、新旧别名、共享后台连接及工具资源发现。再用自然语言验证模型选择、参考图估价不生成、错误纠正、历史故障判定和指定目录导出。最后核实原件定位、预览、导出、交互确认或回退与恢复。优先复用已有原件，区分 MCP 落盘、工作区挂载及 Host 渲染。隔离、发行候选和正式现场分列，发布后复验不得提前记为通过。

以下 P0–P2 表示缺陷等级，与 ADR-06 迁移阶段 P0–P6 分列。

- P0 阻断发布。包括未授权收费、重复或未知重发、用户数据丢失或覆盖、迁移损坏、泄密、硬限额失效、跨账户误绑、越权删除或外传、发行包无法安全安装升级恢复。
- P1 阻断受影响能力。包括型号或参数失配、上传失败、多图或图层缺失误报完成、动画或矢量丢失、核心工具不可用、必需 Host 验收失败、关键错误缺少可执行恢复指引。已确认的交付范围须修复或由维护者明确调整，不能静默缩减。
- P2 可跟踪优化。限非关键诊断缺项、可接受的性能波动、文案及有安全替代路径的非核心展示差异，不得降级硬门禁。

真实原件和脱敏调用账本保留于 Git 忽略的 `.cache/validation/<candidate>/`，按 provider、hosts、migration、artifacts、diagnostics 分类。仅将可公开的候选与提交、对象、环境、结论、覆盖、未测项、限制、缺陷处理及必要脱敏摘要纳入版本控制。按既有登记和授权规则收尾临时库、模拟服务、临时 Host 条目和无保留价值的测试产物，核查遗留，保护用户配置及验收证据。

<a id="adr-07-maintenance"></a>
### 第六组　版本兼容、依赖管理与长期演进（十二项已确认）

| 决定 | 约定 | 验收任务 |
|---|---|---|
| 1 发行版本 | 从 v0.1.9 规划至 v0.2.0。PATCH 修正兼容缺陷，MINOR 增加兼容能力，稳定期 MAJOR 表达不兼容变更。0.x 仍须评审兼容性，v1.0.0 另议 | 1.10、7.29 |
| 2 版本维度 | 按实际变化独立演进十种标识，允许整数、语义版本或稳定摘要。无关版本不联动升级，不因发行号变化重迁数据库或作废历史任务 | 1.10、3.38 |
| 3 项目更名 | 采用 ADR-06 的新名称和薄转发入口。旧安装目录、配置、T8 密钥变量、库、任务、幂等键及原件路径长期兼容。原 Host 别名可沿用，旧参数和资源 URI 按既定规则转换 | 7.2、7.21、7.29、8.0 |
| 4 公共契约 | 工具是公共 API。兼容新增应保持旧调用语义。删改工具或字段、改类型、默认路由、必填、费用、状态、错误、导出及授权均须审查。扩展枚举检查旧客户端容忍度 | 2.23、7.28 |
| 5 废弃 | active → deprecated → removal_candidate → removed。旧 CLI 与模块退出须具备等效替代、手册迁移说明、Codex Desktop 升级验证、历史读取恢复、公开变更说明及维护者明确批准。时间或版本数不能单独触发移除 | 7.21、8.18 |
| 6 依赖 | 沿用 Python 3.12.14、uv 0.14.0 与 FastMCP 2 基线。直接使用的 Pydantic 和 MCP SDK 显式声明。运行依赖声明已验证范围，uv.lock 锁定解析结果。单独核实并固定 Hatchling，测试工具隔离，保留 Windows 条件 | 1.11、7.29 |
| 7 更新风险 | 定期审查依赖及安全问题，检查锁差异、新增传递依赖和旧版恢复依据。优先最小有效修复，不捆绑无关大版本，不在正式安装时无约束选最新版 | 1.11、8.18 |
| 8 新型号 | 比较 OpenAPI → 注册精确 ID → 声明能力及约束 → 必要映射 → 契约样本 → MCP 发现 → 按授权实测。相同语义不改队列、核心表、IPC、幂等、导出及工具注册 | 2.24、4.21 |
| 9 新 Provider | 域名 camelCase ID、独立凭据、固定端点、型号注册、请求编码、响应解析、错误转换及适用的上传、估价、任务和原件适配。项目内显式注册，核心依能力和标准化结果工作 | 4.21、7.17 |
| 10 复杂度 | 使用 Ruff Format、Ruff Check、Pyright、导入边界和契约回归。按职责、依赖和可测试性拆分，避免无类型数据跨层、异常吞没、重复限制或重试、全局可变状态，不按行数或类数设硬门禁 | 1.11、7.17 |
| 11 决策与债务 | OpenSpec design.md 记录背景、约束、备选、理由、影响、兼容迁移、验证和替代关系。归档历史不改写。仅对实际遗留在现有任务或问题记录标识、模块、原因、风险、退出条件与测试 | 1.1、1.10、8.18 |
| 12 范围 | 保留图像型号、格式、参考图、Provider、任务协议、估价计费、MCP、Host 与数据演进空间。新增业务语义单独评审，不预建额外基础设施 | 1.10、4.21 |

#### 版本归属和影响判断

- service_version 对应发行版。ipc_protocol_version 管接入与后台握手，database_schema_version 管 SQLite，capabilities_version 管可发现能力，tool_contract_version 管公开输入输出。
- provider_contract_version 按 Provider 跟踪接口，model_registry_version 跟踪模型与能力，snapshot_version 和 digest_version 分别保护快照解析及幂等比较，log_schema_version 对应日志中的 schema_version。复用现有表示，无须把十个标识都加到握手、任务表或工具返回。
- 文案修复只影响发行版本。新增型号评估注册表与能力，编码变化评估对应 Provider，DDL 变化评估数据库，摘要算法或后台通信变化分别评估对应版本。旧调用先识别旧契约，已有任务不随默认 Provider 改投。get_task 省略事件参数仍兼容。

#### 维护成本与替代方案

保留当前锁定基线以隔离 SDK 与业务迁移风险。开发辅助工具小修验证相关工具及单元，HTTPX、Pillow 更新复核网络、解码和原件，FastMCP、MCP SDK、Pydantic 重大变化复核 Schema、协议、序列化和 Host，Python 或 SQLite 变化复核安装、迁移与恢复。各项按现行四级 CI 的对应阶段执行。只有基线无法满足已批准需求时才单列必要升级。

复用单机后台、SQLite 和现有问题跟踪机制，避免两套业务实现或重复台账。当前不引入微服务、Redis、PostgreSQL、Celery、Kubernetes、Web 管理后台、动态插件市场或企业 RBAC。不做自动比价、跨 Provider 自动故障转移或视频生成。未来按实际业务价值、授权风险与维护成本另行审议。

<a id="readiness-review"></a>
## 10. 整体设计一致性与实施准备评审

**结论**　已确认 343 项设计决定，目标 v0.2.0。已将审阅基线转入正式 OpenSpec 变更，后续以本目录为准。已授权按任务实施；真实收费验证、远端改名与发布未授权。以下为现有决定的衔接检查及待办，不增加 ADR 决定。

| 检查范围 | 已核对的事实 | 实施前或放行前的处理 |
|---|---|---|
| 变更归属 | 正式规划现归档于 openspec/changes/archive/2026-12-31-refactor-image-provider-contracts/。现有 strict-credential-fallback、fix-desktop-mcp-compatibility 与凭据、Host 部分重叠。模板 revision=null | 1.1 对照现行主规范与已有变更，保留仅缺失回退、历史兼容和责任边界。以本次增量规范执行严格校验，不将本次文档自检当作 OpenSpec 验收 |
| Provider 与模型 | 四份本地契约均为单数 image 路径。18 个请求分支覆盖 17 个新 ID，另保留 T8 六个型号与原通道。27 个请求示例结构校验通过 | 1.9、4.19 固定独立基线。区分请求合法与输出可交付。G 2.6 官方 GIF 比例待核实，上传契约不在这四份文件中，按第 7 节 A/B 缺口处理 |
| 批量与费用 | generate_batch 的独立任务与单任务 n>1 的结果数分开。生产入口对未验证的普通多图预先拦截，单靠该入口无法取得首份真实证据 | 8.15 在获准后使用隔离的适配器验证用例取证，再核对正式入口。不得放宽正式门禁。首轮规划 16 项可合并，不等于全覆盖、提交授权或费用上限 |
| 授权与恢复 | 早期授权检查、C0 本地接收、首次提交及取件是独立动作。5.19 属编排，但授权字段影响 v5 迁移；已回审并新增 authorization_plans，合计 28 表 | 先由 2.23、3.35 核对续办输入与原子消费字段，再定稿 3.1 的 v5 DDL。授权范围和消费事实须在短事务内核验。5.19 只办理授权，5.24 调度首次提交，未知不重发 |
| 架构与任务依赖 | 第 2 组含工具定义，第 7 组才接 FastMCP。第 3、4 组依赖同一请求、回执、错误及清单。第 5 组编排早于第 6 组真实文件接入 | P1 先固定领域契约和端口。工具定义用独立模型，编排先用文件替身。P2 两路均完成后再集成，任务号不等同于逐行执行顺序 |
| 发布兼容 | pyproject.toml 目前 0.1.9，旧模块和 v1–v4 资源路径仍在构建定义与 scripts/ci/packages.py。源码直接导入 pydantic 和 mcp.types，运行依赖未显式声明两者，Hatchling 未固定 | 1.11、7.29 同步锁文件、构建基线、wheel/sdist、SQL v1–v5、旧入口和新包检查。Ruff/Pyright 已有脚本检查，业务目录实际覆盖另核。勿用旧包检查的成功代替新发行包验收 |
| 发布与现场 | 第四层发行候选和发布后真实安装属于不同时间点。维护 L3 的独立维护和断网恢复仍需证据 | 8.3、8.16、8.17 分开登记既有安装升级、候选验收、发布放行和正式现场。未实测不得标通过，缺少必要恢复能力时停止放行 |

**关键路径**　正式变更及基线 → 领域与工具契约 → SQLite 与 Provider 两路 → 调度及恢复 → 原件与资源 → MCP、运行时及打包 → 分层验收。真实样本、维护交付和 Host 现场按依赖及授权分别推进。第 8 组中的远端更名、合并、发布等操作不属于离线开发前提。

## Risks / Trade-offs

- 历史凭据规则回退 → `strict-credential-fallback` 已勾选 3/3，其“凭据来源隔离”与当前主规范同名块逐字一致。本次在其基础上按字段扩展双密钥。后续处理旧变更时不得将旧单密钥增量盖回双服务规范。
- Desktop 文本能力遗漏 → `fix-desktop-mcp-compatibility` 已勾选 6/6。其“文本结果兼容”尚未见于 image-results 主规范，现行 server.py 已同时输出 JSON 文本、structuredContent 与 isError。本变更在 mcp-tool-contracts 约束扩展字段、等待和错误的一致性，不重复新增旧同名条款。旧增量仍需独立同步核对。Claude 历史目录争用以现行 shared-local-backend 唯一后台规则为准。旧版 Host 证据不作 v0.2.0 验收。
- 生成重放 → 提交回执中的 rejected 只分类。自动生成重试必须同时满足 ADR-03 第四组的未送达证明、临时性、授权和期限。错误码本身不足以重试。
- 单件可用与整组成功混淆 → 由清单核对总数、证据和逐件摘要。缺少可复核的多图结构时保留能力限制。
- 基线缺失 → .template.json 的 revision 为 null，无法核实模板差异，本次不推进模板版本。

## Migration Plan

按第 8 节 P0–P6 和[任务表](tasks.md)执行。先冻结输入、授权及受理事实，再并行核验存储与网络。升级时先停写、核实占用并一致备份，完成 v5 迁移及证据重建才启用新接收。失败时隔离现场，按 ADR-04 复核原版本和备份，保护升级后新增数据，禁止旧程序直接写新库。发布前验收和发布后现场分列。

## Open Questions

可延后核实的外部事实包括官方 GIF 比例、上传异常与签名时效、各型号多图及拆层响应。未取得证据前只开放已确认组合。3.35 回审确认采用 28 表，新增独立授权计划。

### ADR-03 两轮证据修订

依据[首轮](round1.md)及[第二轮 A 组](round2a-results.md)更新待实测 B。仅开放 apiSeedanceNz 五组 n=2、1k 纯文生图。G 2.5 Flare 和 Sunburst 用 low，G 2.6 Flare 和 Sunburst 用 medium，均指定 1:1、png。zhenzhen-image-nb-2-lite 仅限 16:9，不传格式和质量，出站用 metadata.resolution。五组均不叠加增强或其他可选绘图参数。沿用一次估价、一次任务的授权与恢复。data.data.content.image_urls 数组是普通双图唯一清单，索引不压缩，缺项、重复项不得补位，超量或混入拆层结构拒绝整份清单。保留可用原件并按原任务恢复。单图 URL 不足以证明完整交付。

仅该提供方将 ¥ 归一为 CNY，查询数字行号与匹配的 task_id 可共存。规划和调度共用参考图索引并复核字节。缺报价且有预算时停止，明确超时或模型通道拒绝时提供脱敏诊断，不推断退款、不自动换通道或重发。

继续执行标准代理决策。逐跳先验证地址并固定 IP，保留 Host、SNI 和证书校验。代理连接中断时后续下载尝试可轮换同域已校验地址，不增加次数，不自动直连。运营者可在进程 NO_PROXY 精确指定素材域名后仅恢复下载。不得全局预置例外或回显签名链接。

A1、A2 的最后一次查询已成功但保留 UNKNOWN_STATUS。接收可信成功或失败终态时，在同一版本校验事务将 last_poll_error 清空、poll_failure_count 归零。保留累计轮询、历史事件、真实终态失败类别及占用释放规则。未知状态持续期间和仅本地到期时不清除未决错误，不猜测未留存的状态值。

### ADR-03 与 ADR-05 补充决定 · 代理下载兼容（C + D）

1. 仅代理下载将每跳全部已校验候选稳定排序为 IPv4 在前，直连保持解析顺序。任一禁用地址仍拒绝整跳。不可关闭 IPv6 或交由代理重新解析素材域名。
2. HTTPS 经代理且固定 IPv6 时，局部适配 CONNECT 目标及其 Host 为 [IPv6]:port。隧道内保留原始 Host、SNI 和证书验证。优先用 HTTPX 公开 URL/传输接口，避免修改第三方库或引入独立连接池。版本升级用真实报文测试防止遗漏或双重括号。
3. 每件原件本轮下载独立跟踪失败地址，逐跳重新解析，优先用未试过的当前候选。已全部失败时在现有三次操作和截止期限内循环。恢复新一轮重新选择。并发任务及图层不共享失败名单。
4. 保留任务 phase=materialization、现有原因码和 next_action。下载失败附 download_diagnostic，标明 dns_resolution、proxy_connect、tls_handshake、response_headers 或 response_body，地址族（未选择时为空）、代理布尔值和该件尝试次数。仅保存白名单字段，不输出地址、代理凭据或签名。恢复成功清除当前提示，历史事件保留。
5. 不自动直连，不修改系统代理，不增加重试或生成次数。保留重定向、地址固定、凭据隔离、摘要与格式安全边界。仅经授权用 C2 旧链接复验，不调生成、估价或上传。

<a id="d1-scope"></a>
### ADR-07 补充决定 · 第四轮验收范围

本决定替代此前对以下能力的真实补测要求，历史结果和接口参数范围保留。不得扩大已验证组合、自动切换供应商、删除旧数据或将未测试写为通过。

- 1.3 以真实上传成功和普通双图证据，结合公开 429 契约、空正文与非 JSON 限流替身、退避和禁止依赖生成的验证收尾。真实 429 正文仍未见，待自然命中补证，禁止刻意耗尽配额。
- 8.4 标准版六层和低价版三层分别引用 13、C2。低价版补验 D1，显式 num_layers=4、2K、单参考 B.png，验证有序清单、原件、透明度、预览、导出与结算。默认推荐值为四层，若失败需按证据重新评估推荐策略，未知不算成功。五层未实测，六层历史超时两次，保留参数并提示风险。
- Seedance SVG 只有静态契约及离线验证，Flare 三次估价不可用。要求预算时无报价停止。不能将无报价当成免费或证明生成不支持。aiT8starOrg 保留离线回归及原有入口，历史实测不外推到新版。上述受限项不要求再付费取证。
- D1 独立授权仅一次必要上传、一次预算估价、一次提交，关闭增强，预估上限 CNY 0.50。无有效同币种报价、超预算或次数用尽则停止。生成结果未知仅保留原任务及对账证据，绝不重发。按原代理策略取件，不能自动直连。

## 阶段 B 补充决策 · Windows 维护 L3

应用切换与入口分开。现有 Wheel 和源码包继续提供，另建当前用户权限的 Windows x64 单文件独立工具，使用系统 .NET Framework 4.x WinForms 和编译器承载离线 Python。直接将同一工具留存在实例的私有维护目录，避免要求已损坏程序或全局 uv 可用。与公共 Inno 入口相比减少一次入口部署与卸载注册，同时需自行验证内嵌材料、运行时、操作状态和恢复。成本是运行时的额外空间及隔离副本的保留。[实施和故障边界](../../../../installer/README.md)。

支持原 v0.1.9、shared v4 目录至 v0.2.0 的本地升级。使用固定旧版文件摘要、启动锁与后台独占锁、SQLite 一致性备份、现有迁移和回退校验。新装无旧版可退。发现新增写入或缺失证据时先保留现场。原版源码、虚拟环境及配置不覆盖，正式机需另行核对原版可运行性。成员手册改用私有解释器，源码入口仍供兼容。发布工作流只验收和保留候选，不推送、打标签或发布。阶段 B 的离线演练不代替 8.3、8.16 和 8.17。
