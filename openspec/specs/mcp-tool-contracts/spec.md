# mcp-tool-contracts Specification

## Purpose

让 MCP 客户端与 Agent 能发现工具用途、正确构造参数、理解约束及安全处理错误和结果，并保留现有业务契约。

## Requirements

### Requirement: 工具参数可发现
系统 SHALL 在 MCP 工具发现结果中为所有公开工具和输入字段提供用途、类型、必填性、默认值及适用约束；生成、查询和导出工具 SHALL 包含可直接构造参数的示例或明确指向可被客户端读取的示例资源。

#### Scenario: Agent 查询单张生成工具
- **WHEN** 客户端发现 `generate_image`
- **THEN** 描述明确 `request` 嵌套结构、必填键、普通任务提示词或模板二选一、拆层可省略提示词、尺寸和型号选择，并提供有效例子

### Requirement: 条件规则与运行时一致
系统 SHALL 将现有可用的跨字段规则表达在兼容的输入 Schema 或工具说明中，并在服务端执行；描述、Schema 和实际校验不得相互矛盾或拒绝既有合法请求。

#### Scenario: 参考图格式不支持
- **WHEN** Agent 查阅参考图参数
- **THEN** 分别说明 T8 原 PNG 限制和新服务上传、直链及分支数量，标明禁止参考图的格式与通道

#### Scenario: 异步与格式限制
- **WHEN** Agent 查阅执行模式及 SVG/GIF 参数
- **THEN** 明确当前实现开放的组合、尺寸和图生图限制，不将供应商实测结果误述为服务已开放的能力

### Requirement: 可操作且脱敏的参数错误
系统 SHALL 对可识别的参数校验错误报告字段路径、约束原因和修正建议；不回显用户输入值、路径、凭据、提示词或内部堆栈，并保持错误编码与原有任务安全语义。

#### Scenario: 互斥字段同时提供
- **WHEN** 请求同时提供提示词与模板代号
- **THEN** 参数错误指出相关字段只能选择一个，不回显提示词内容且不提交生成

#### Scenario: 畸形参数或未知字段
- **WHEN** 输入类型不符或包含未知字段
- **THEN** 错误明确指出安全的字段位置和修正方向，既不泄露原值也不触发远程请求

### Requirement: 安全调用与结果指引
系统 SHALL 说明幂等键复用与冲突、同步和异步返回、查询、原件导出、未知结果和恢复流程，避免将结果不明误判为可安全重新生成。

#### Scenario: 提交结果不明
- **WHEN** Agent 收到结果未知或连接中断
- **THEN** 指引使用原任务 ID 或幂等键查询，不自动使用新键重新提交

### Requirement: 实际 Host 传参验收
项目 SHALL 仅在 Codex Desktop 实际会话验收 Agent 基于 MCP 契约构造参数，记录安装版本、配置目录、工具参数及结果。调用前核实配置已应用。其他 Host 暂不参与验收，离线多客户端回归不能替代 Codex Desktop 会话证据。

#### Scenario: 无收费验证
- **WHEN** 使用受控替身或既有任务进行验收
- **THEN** 验证有效与无效参数、纠错及查询导出，并明确该结果不证明真实供应商生成能力

#### Scenario: 真实生成需授权
- **WHEN** 验收需要提交可能收费的生成请求
- **THEN** 先取得用户对次数及范围的明确授权，结果不明时不盲目重复提交

### Requirement: 可解释的能力与恢复决策
系统 SHALL 在工具发现结果、能力查询和指南中保持一致的约束与示例。能力证据 SHALL 区分本地接受、当前已开放和供应商实测，实测注明适用组合及证据范围。恢复类工具 SHALL 公开参数、前置条件、副作用和结果示例。

#### Scenario: 精确尺寸与档位
- **WHEN** Agent 查看静态图与 GIF 或 SVG 的尺寸约束
- **THEN** 明确 16 倍数规则的本地适用范围，仅对旧 T8 尺寸推导说明 1024 长边仍是基础档、超过 1024 才进入 2k，并说明请求尺寸与供应商实际输出可能不同

#### Scenario: 提交结果未知
- **WHEN** 返回 SUBMISSION_UNKNOWN
- **THEN** 指引保留原任务和幂等键，查询同一任务，说明可能已受理和产生费用，以及未经用户授权不得另行提交

#### Scenario: 参数与后处理错误
- **WHEN** 参数有效但恢复失败
- **THEN** 返回脱敏的后处理原因、可采取的操作和任务标识，不报告 INVALID_ARGUMENT；参数非法时仍准确指出可公开的字段及修正方法

#### Scenario: 用户查看可用动作
- **WHEN** 已保存的静态图尺寸不符，或者任务可显式结案
- **THEN** 静态图通过 SIZE_MISMATCH 报告实际尺寸，提示可正常使用原件；对结案等操作，明确用户确认和后果

#### Scenario: 首轮错误诊断
- **WHEN** 预算估价不可用、远端明确超时或 Chat 明确拒绝模型
- **THEN** 区分未提交、已提交失败和通道拒绝，提供脱敏指引，不推断免费或重发

#### Scenario: Agent 查询受限型号
- **WHEN** Agent 查询 apiSeedanceNz 的 SVG、低价拆层或 aiT8starOrg 型号详情
- **THEN** 系统 SHALL 区分契约支持与真实验证范围，提示 SVG 生成未验证及预算保护、低价六层历史超时、T8 仅保留兼容回归，不将历史样本当作新版实测

### Requirement: 工具发现与纠错
系统 SHALL 保留 22 个旧工具，新增 list_providers、get_model_info、estimate_image_cost、estimate_batch_cost、wait_image_tasks、export_images、export_artifacts 和只读 get_runtime_status，共 30 个工具，以英文描述用途、适用条件、单位、示例与副作用，以中文提供可操作纠错。核心流程可只用工具完成。

#### Scenario: 模型选择
- **WHEN** Agent 通过 list_providers、get_capabilities 和 get_model_info 查询
- **THEN** 按服务和完整型号提供约束、合法示例、验证范围和不可用原因，区分配置状态与可调用性

#### Scenario: 字段冲突
- **WHEN** 批次中某项校验失败
- **THEN** 定位项及字段，说明约束和合法修正，不回显敏感输入。保留 error.next_action 字符串、结构化建议及 warnings 字符串数组和 warning_details

### Requirement: 跨服务结果与等待
系统 SHALL 对新 generate_image(request) 和 generate_batch(requests) 默认 wait=false，持久接收后返回本地身份。文本 JSON 与 structuredContent 的任务、费用、警告、错误及原件定位一致，保留 isError 和适用预览。

#### Scenario: 等待超时
- **WHEN** 显式等待或调用 wait_image_tasks 达到本次等待上限
- **THEN** wait_image_tasks 要求 1–20 个本地 task_ids 或一个 batch_id 恰选一项，return_when 默认 all，可选 any。整批共用一次等待，默认 60 秒，接受 1–120 秒，返回当前状态、ok=true、wait_completed=false、wait_timeout=true 和续查动作，不取消或重新提交

#### Scenario: 仅文本 Host
- **WHEN** 模型只读文本结果
- **THEN** 仍能解析任务、真实原件路径、错误和警告，区分已接收、已完成和已落盘

### Requirement: 断线授权续办
系统 SHALL 仅按可核实的任务或批次、动作、版本、费用、素材身份与有效期消费授权。优先复用有效确认，再尝试当前 Host 交互，不可用时提示本机确认。

#### Scenario: 首次提交前断线
- **WHEN** 任务仍有待确认事项
- **THEN** get_task 只读显示范围与后续动作，recover_task 仅办理授权并提示后续可能收费，调度器复核后才可执行原首次提交

#### Scenario: 并发或失效确认
- **WHEN** 两个 Host 同时确认、仅传 approved=true、授权过期或输入已变
- **THEN** 有效授权最多消费一次，无有效确认不执行，已发出或送达不明的任务禁止通过续办重发
