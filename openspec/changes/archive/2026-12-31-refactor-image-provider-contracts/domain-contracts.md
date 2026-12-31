# P1 领域模型与 Agent 契约

## 实施边界

本阶段以 [P0 基线](baseline.md) 为输入。[工具 Schema](../../../../src/zhenzhen_imagegen/mcp_api/schemas/tools.py) 提供 30 个工具的独立输入模型和示例。[处理入口](../../../../src/zhenzhen_imagegen/mcp_api/handlers.py) 用应用端口验证发现、生成、估价、等待和查询。测试替身提供任务、模板、时钟相关事实、报价和回执。实际 Host 仍使用 v0.1.9 入口，未将替身注册到运行服务。

| 任务 | 交付及证据 |
|---|---|
| 2.1–2.7、2.12、2.24 | [目录](../../../../src/zhenzhen_imagegen/providers/registry.py)、[路由](../../../../src/zhenzhen_imagegen/providers/router.py)、[规则](../../../../src/zhenzhen_imagegen/generation/rules.py)。[路由测试](../../../../tests/unit/test_router.py)覆盖静态注册、同名与凭据隔离。[规划测试](../../../../tests/contract/test_planning.py)核对 23 型号、引用顺序、编辑和拆层。四系列共用一个字段投影函数，按型号声明分支，避免复制相同校验。[示例回验](../../../../tests/contract/test_wire_roundtrip.py)逐项核对 25 个请求体及 2 个拒绝。按[第二轮 A 组](round2a-results.md)更新后，Lite 双图按原值通过，未验证的多图参数及低价带图 GIF 被拒绝。 |
| 2.8–2.11、2.14、2.17、2.19–2.22 | [Agent 测试](../../../../tests/contract/test_agent_contract.py)验证单批一次等待、估价和预算、未知与安全重试、事件、脱敏、诊断及公开视图。估价替身无生成权限，重用项不计入新增金额。 |
| 2.13、2.15、2.18 | [快照](../../../../src/zhenzhen_imagegen/generation/snapshot.py)与[请求转换](../../../../src/zhenzhen_imagegen/application/planning.py)分开保存调用输入身份、规范化摘要和临时传输链接。[重放测试](../../../../tests/contract/test_contract_replay.py)验证嵌套不可变、旧入口、历史模板和素材不可读时仍复用原任务。 |
| 2.16 | [适配器端口测试](../../../../tests/contract/test_provider_ports.py)只注入本地回执，检查服务隔离、扩展字段、状态差异及证据冲突。真实 HTTP、下载、图层响应嵌套和结算证据仍由后续阶段验证。 |
| 2.23 | [续办样本](../../../../tests/fixtures/contracts/resume.json)、[记录转换](../../../../src/zhenzhen_imagegen/repository/authorization.py)、[往返与拒绝测试](../../../../tests/contract/test_authorization_record.py)。 |

## 2.23 兼容性与迁移输入

- 历史输入从旧入口转发至同一份 T8 校验与摘要函数。历史凭据隔离，`t8-star` 仅作别名。保留原始版本、默认同步和通道、尺寸推导以及键身份。新调用默认不等待，先查键、再按显式服务、完整 ID、配置默认值选择；无型号默认时要求选择。查询或重用已受理任务不要求当前远端凭据。恢复远端操作另验原身份。
- 新摘要版本 2。存储时一并保存原调用输入摘要和规范化快照摘要，以便重放先比原意图，再复用冻结结果。等待、调用次数、临时上传签名不加入指纹。自带公网链接按输入身份区分，签名原文不写入公开视图。
- 旧调用不引入默认估价或预算。新金额用十进制字符串和币种，未报价、未结算均保留缺失事实。审批金额不覆盖增强费。未知送达时提交事实为空，禁止重发。旧 `error.next_action` 和 `warnings` 仍提供字符串，新增结构化建议与警告供新版消费。
- 保留历史 cancelled 可读，新增 uploading、running，未知远端状态不推断本地成功。扩展结果索引到 5。旧客户端若以禁止额外字段的模型解析完整新信封，须保留旧入口或显式选择旧字段；本阶段仅验证旧字段投影及新端读取旧结果。22 个原工具和 8 个新增工具均有参数样本，实际 FastMCP 注册与 Host 验收归第 7、8 组。

## 交给 3.35、5.19 的事实

1. 由服务端保存计划 ID、任务或批次身份、动作、Provider、型号、任务版本、计费输入摘要、有序素材身份、数量、费用上限和币种、凭据身份、过期时间、批准和消费时间。记录版本 1 是逻辑转换样本，未决定 SQLite 表数量。凭据身份只能来自受保护的本地证据，样本值为虚构标识。禁止保存会话、Context、明文密钥或确认口令。
2. `pending` 未批准。叠加 `approved` 后须核对未过期、未消费、未发出及范围不变。叠加 `consumed` 后拒绝复用。身份未知或变化拒绝远端操作。原件本地读取不依赖远端身份。3.35 先验证现有表能保存事实，再定稿 3.1 的 v5 DDL。
3. `get_task` 只返回脱敏待办。未发出且待确认时，提示用 `recover_task` 办理确认。5.19 只办理授权，5.24 由调度器在原截止时间内复核全批并原子消费，送达不明禁止重发。此处只验证纯判定和数据往返，数据库事务、并发消费与重启恢复尚未验证。

## 本轮验证

- 第 2 组 24/24，累计 34/200。独立缓存环境使用测试占位凭据，未调用真实供应商。以下最终复验退出码均为 0。
- `python -m pytest -q -p no:cacheprovider tests/unit tests/contract tests/test_generation.py tests/test_contracts.py tests/test_t8_star_provider.py tests/test_async_provider.py tests/test_new_image_formats.py tests/test_prompt_templates.py tests/test_mcp_surface.py tests/test_config.py tests/test_ci_policy.py` 使用独立 basetemp，261 通过。FastMCP/Authlib 引入两条弃用警告，涉及 jose 和 httpx 兼容层。
- Ruff 0.16.5 格式与规则、Pyright 1.1.407 覆盖 src/zhenzhen_imagegen、tests/unit、tests/contract，零错误。两层 CI 脚本通过 PowerShell 语法解析，未执行远端 CI。
- `uv lock --check`、独立环境 `uv sync --locked --offline`、`uv pip check`、离线构建、wheel 新旧入口文件核对通过。原 .venv 启动程序被占用，未强制停止进程，原安装清单无缺失且六个旧型号仍可导入。专用环境、构建件和临时测试目录已移除。
- `openspec validate refactor-image-provider-contracts --type change --strict` 和全项目严格校验通过（20/20），`git diff --check` 通过。未变更主规范，未归档。
