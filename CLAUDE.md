# Claude Code Project Guide

## Shared Project Rules

按[流程精简与验收成本控制](openspec/specs/engineering-practices/spec.md#requirement-单人全栈开发模式下的工程流程精简与验收成本控制)集中审阅，引用有效证据，临时资源按生命周期交接。模板先查版本，按需详查。

开始工作时先读取并遵守根目录 [AGENTS.md](AGENTS.md)。项目背景、真实命令和公共协作规则以该文件及仓库现状为依据。首次建项或迁移时按 [PROJECT_SETUP.md](PROJECT_SETUP.md) 核对预置文件、测试入口和平台门禁。从 GitHub 模板建项时只选默认分支，确认在新项目内从 `main` 建立 `dev`，再从 `dev` 创建功能分支。分开报告模板文件、实际测试和远端保护的核验结果。未获授权不得变更远端配置。

首次初始化新项目时，按 [TEMPLATE_SYNC.md](TEMPLATE_SYNC.md#1-核实模板基线) 自动核对 [.template.json](.template.json)。依据项目初始快照唯一确认模板提交后，主动将 `revision` 从 `null` 填为完整提交 ID。保留有效值，无法确认时不写入并报告。不得改写模板仓库。

首次初始化公开发行项目时，按[分阶段配置](PROJECT_SETUP.md#分阶段配置)在授权范围内通过 `gh` 自动配置并核验 Rulesets。先处理 `dev`，明确要求推进后再处理 `main`。每阶段须当前 PR 的 `quality` 成功、目标分支保护生效并取得合并授权后才能合入。复用已有保护，必要时由维护者手动导入。配置失败或证据不足时停止合并并报告。

已有项目开始新的 OpenSpec 变更、收到检查或同步请求、准备正式发布时，按[主动检查](TEMPLATE_SYNC.md#主动检查)只读核对模板版本。相同即止，有差异先报告，无法核实则说明原因。发布前报告候选尚未采纳的重要修订。仅按授权在 `feature/sync-template` 三方合并并独立送审，保留 Claude Code 现有权限、自定义 Hooks 和项目指引。敏感变更及冲突先请维护者确认。部分同步、存在未决项或验证失败时保留原基线。

写入根手册或 `.local/manuals/<正式标签>/MANUAL.md` 时，执行 [AGENTS.md 的读写要求](AGENTS.md#openspec-workflow)和[手册校验流程](openspec/specs/manual-writing/guide.md#手册写入与校验)。`PreToolUse` 仅辅助提醒。按 `PostToolUse` 写后复核手册和 Skill，未读完先补读，主动纠正明确偏差并显式复验。合规不重写，受阻时报告。手册始终逐份显式校验。按[本地回填机制](openspec/specs/engineering-practices/spec.md#requirement-发布后手册本地回填与延迟合入机制)将实施副本留在本地，不提交、不上传、不打包。

按[实际权限](openspec/specs/engineering-practices/guide.md#本地与云端-agent-分工)处理。本地 Agent 下版本主动比对副本。云端 Agent 无副本时核实发行事实并说明现场经验未知，复核脱敏建议后随正常 PR 合入适用内容。无需等待同步，严重错误立即纠正。

写入 `SKILL.md` 后核对[撰写主规范](openspec/specs/skill-writing/spec.md)与[撰写指南](openspec/specs/skill-writing/guide.md)。按 [AGENTS.md](AGENTS.md#commands) 复核行为，校验失败或反馈缺失时显式复验。

## OpenSpec

涉及 OpenSpec 变更时使用 OpenSpec 2.0 Skills，先通过 status / instructions 获取当前状态和指引，再规划、修订、实施、同步或归档；按依赖准备所需产物并集中审阅，明确 apply 后实施。
默认配置为 `openspec/config.yaml`，当前变更为 `openspec/changes/<change-name>/`，主规范为 `openspec/specs/<capability-path>/spec.md`；使用 store 等配置时，以实际返回的根目录和产物路径为准。
只读取当前阶段已存在且适用的产物，详细规则按 AGENTS.md 的链接查阅。

## Review Focus

- 涉及 Windows 安装器或维护路径时先读[Windows 安装维护主规范](openspec/specs/windows-installer/spec.md)，按 AGENTS.md 选读服务器路径的本地附件，核实等级与 MCP 发现，随附技能另验。依照 [ADR-002](openspec/specs/windows-installer/ADR-002-windows-installer.md) 区分公共基线与项目已验收组合。核对适配结果及外层安装完成后业务失败的恢复路径。按 AGENTS.md 复核 Windows 双击 EXE、分级维护和签名要求。核对无需命令的成员流程以及删除下载件后的恢复路径，不能将联网引导当作离线安装。内部默认以独立工作站为准，检查是否误将集中部署或专项审计设为必需。区分摘要匹配、发布者可信和策略允许执行，核实真实下载与恢复的验收范围，不以开发机成功代替。采用[公共安装模板](openspec/specs/windows-installer/inno-setup/README.md)时，构建端锁定正式基线 Inno Setup 7.1.1 x64，引用同版 `setup.iss`。不得发布示例或以入口安装成功代替业务复验。

- proposal：动机、范围、能力映射与影响。
- specs：可观察行为、成功/失败场景与验收条件。
- design：模块、契约、决策理由与技术权衡。
- tasks：依赖、交付物与验证方式。

## 关键门禁

按[工程总则](openspec/specs/engineering-practices/spec.md#requirement-总则-结果导向与最小充分验证原则)区分强制结果与可选手段。遵守适用 ADR，允许等效验证。仅缺少示例工具不阻断，必要证据不足时说明缺口并停止相应放行。

遵守[网络行为验收分级](openspec/specs/engineering-practices/guide.md#风险分级的网络行为验收机制)。区分断网可恢复与未尝试联网。常规发布无需系统级审计，专项按实际风险和合规要求取证，关键疑点未解不得放行。

项目根目录默认保持最新 `dev`。从最新 `dev` 建 `feature/*`，合并后按[工作区收尾](openspec/specs/git-collaboration/guide.md#工作区与工作树收尾)核查占用、独有提交及本地文件（含忽略项）。创建方按授权回收，存在遗失风险时先验证恢复。安全时返回 `dev`，受阻则保留现场并交接。

启用 Beads 远端同步时遵循 [AGENTS.md](AGENTS.md)。与公开仓库同步的内容必须可公开，工程 PR 和清理均排除 [Dolt 专用引用](openspec/specs/git-collaboration/guide.md#beads-原生引用与同步)。

默认长期保留 `dev` 和 `main`。按[分支清理规则](openspec/specs/git-collaboration/guide.md#已合并功能分支自动清理机制)分别核验本地和远端的工作、依赖及授权。仅合并不含删除，明确预授权范围内无需再问。仅暂停有疑点的对象，复扫并报告。历史批量清理先确认清单和试恢复。

按 [AGENTS.md](AGENTS.md#关键门禁) 和[候选评审清单](openspec/specs/git-collaboration/pr-review-guide.md#验收范围与阶段性候选)复核范围。仅发 PR 时止于送审。未指定目标的功能合并止于 `dev`，明确要求后才向 `main` 发起整批 PR。合入后止于候选，发布需独立授权。耗时建议不改变四级 CI、Rulesets 或安全与数据保护要求。

改动关键门禁前，按[外部系统契约与证据核验](openspec/specs/engineering-practices/guide.md#外部系统契约与证据核验)查找既有核验逻辑和兼容路径。逐项说明新增条件的依据，独立验证误拒绝与误放行。禁止把单次观测、运行标题或 PR 列表长度当成业务约束。区分[合并前与历史核验](openspec/specs/git-collaboration/guide.md#合并前核验与发布历史核验)，证据冲突未解时停止并报告。
