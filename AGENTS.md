# Project Working Agreement

Codex CLI 与 Agy CLI 共用本文件。Agy CLI 另读 [GEMINI.md](GEMINI.md)，Claude Code 从 [CLAUDE.md](CLAUDE.md) 进入。

## Project Context

- 项目目标：为电商运营 Agent 提供本地 stdio 图片生成、任务查询恢复、原件导出及受控清理。使用 Python 3.12.14、FastMCP 2、httpx、SQLite 与共享后台，供应商为 t8-star。业务事实以代码、依赖和当前变更文档为准。
- Python 默认由 uv `0.14.0` 管理版本和依赖，使用 Python `3.12.14`、Ruff 和 Pyright。TypeScript / JavaScript 默认使用 Node.js `24.24.0`，Windows 上由 NVM for Windows `2.0.1` 管理。通过 npm 安装普通版 pnpm `11.25.0`。TypeScript 启用严格类型检查，既有项目保留有依据的兼容路径。命令默认 Windows PowerShell；规划用简体中文，保留 OpenSpec 英文标题与关键字。

## Project Setup

首次建项或迁移先读根目录 [PROJECT_SETUP.md](PROJECT_SETUP.md)。以当前项目根为工作区，逐项核对两份工作流、三份测试脚本及两份规则，保留隐藏目录。识别实际技术栈和交付方式，替换脚本占位项并填写真实命令。已有项目先比较差异，保留本地适配，禁止整包覆盖。

使用 GitHub 模板时先核对 `mcp-server-template`、目标所有者和可见性。只生成默认分支，在新仓库从 `main` 的同一初始提交建立 `dev`，从 `dev` 开 `feature/*`。确认工作区和远端都指向新项目，再修改文件。已有分支先检查共同祖先，不得重置或强推。

首次初始化新项目时，主动按[模板基线说明](TEMPLATE_SYNC.md#1-核实模板基线)核实来源和项目初始快照，无需另行指令。仅当 [.template.json](.template.json) 的 `revision` 为 `null` 且唯一确认实际模板提交时，在 `feature/project-setup` 自动填入完整提交 ID。保留有效值，无法核实时保持原值并报告，禁止按模板最新提交猜填。模板仓库本身保留 `null`。

已有项目开始新的 OpenSpec 变更、收到检查或同步请求、准备正式发布时，按[主动检查](TEMPLATE_SYNC.md#主动检查)只读比较可信 `revision` 与模板 `main`。相同即止，普通编辑和连续对话不重复检查。发布前核对实际候选并报告重要遗漏。无法核实时保留原值并报告，可继续无关工作。

有差异先简报影响，复用未变路径的有效结论。同步前复核三方快照及项目定制。仅按同步授权在 `feature/sync-template` 选择性合并，单独提 PR。保留项目定制，禁止覆盖业务资产或导入模板历史。冲突以及涉及权限、安全策略、Agent 指令或可执行行为的变更先请维护者确认。部分同步、仍有未决项或验证失败时不推进 `revision`。

首次初始化 GitHub 公开发行项目时，获规则管理授权后按[分阶段配置](PROJECT_SETUP.md#分阶段配置)用 `gh` 自动核对和配置 Rulesets。先在目标为 `dev` 的真实 PR 通过 `quality` 后核验 `dev` 门禁，合入后待明确要求推进至 `main` 时再对 `dev → main` 重复此流程。复用等效或更严格规则。`gh` 不可用时保留手动导入。分别报告文件、测试及有效保护，无法核实则停止合并。未经授权不得创建远端仓库、更改可见性或权限、启用或修改规则。

## OpenSpec Workflow

- 变更涉及外部 API 时按[实测回流规范](openspec/specs/api-evidence/spec.md)和[检查步骤](openspec/specs/api-evidence/guide.md)在验收、归档前分别运行 `scripts/check-api-evidence.ps1` 的 acceptance、archive 检查。失败停止相应步骤。离线验证不授权收费或跨仓发送。

- 手册和 Skill 按[写入 Hook 指南](openspec/specs/engineering-practices/guide.md#手册写入-hook-的接入与验收)以 `PostToolUse` 写后复核为主，`PreToolUse` 仅辅助。若未完整阅读当前两份规范或上下文已失效，写后立即补读。Agent 主动纠正已获授权且有依据的问题，修正后显式复验。合规不重写，缺少依据、权限或无进展时停下并报告。工具报错时核对部分写入，问题未解决前不交付。
- 先判断实际影响。文字勘误和已批准范围内的小修复无需另建变更。涉及 OpenSpec 变更时使用 OpenSpec 2.0 Skills 定位当前 change，目标不明确先澄清。
- 通过 `openspec status` 和 `openspec instructions` 获取状态、指引与真实输出路径；使用 store 等配置时以其返回路径为准。
- 核实项目实际使用的 OpenSpec 配置（如 `openspec/config.yaml`），读取当前阶段已存在且适用的 proposal、specs、design、tasks；未创建或跳过的产物按指引处理。
- OpenSpec 产物可集中审阅，明确 apply 后实施。需求或设计变化时先修订文档并检查一致性，再实施。
- 创建、编辑、重写或回填根手册或 `.local/manuals/<正式标签>/MANUAL.md` 后，按[手册主规范](openspec/specs/manual-writing/spec.md)和[手册指南](openspec/specs/manual-writing/guide.md)逐份复核并显式校验，不能依赖提醒。一份手册只写下载、安装、配置、升级、维护、使用，按需就近标明维护者操作。命令默认用 PowerShell。MCP 配置按 TOML、JSON、YAML 各写一份适用片段，复核本级升级与安全恢复。修复后复验，通过前不得用于实施或提交。
- 创建、编辑、覆盖或改名写入 `SKILL.md` 后，按本项目[Skill 撰写主规范](openspec/specs/skill-writing/spec.md)和[撰写指南](openspec/specs/skill-writing/guide.md)校验全部受影响的入口，复核触发、工具契约与失败路径。缺少有效结构结果时显式校验，修复并复验后再提交。
- 按需读取 [工程主规范](openspec/specs/engineering-practices/spec.md)，细节见各分类的 guide.md；涉及 Python 时读 [Python 规范](openspec/specs/python-practices/spec.md)，涉及 TypeScript 时读 [语言规范](openspec/specs/typescript-practices/spec.md)，提交或评审时读 [Git 协作规范](openspec/specs/git-collaboration/spec.md)。

## Engineering Practices

- 面向 Windows 本地普通成员时，按[单文件交付规范](openspec/specs/engineering-practices/guide.md#windows-单文件安装与独立维护程序交付规范)默认提供双击 EXE。按状态展示操作，自动核验和准备材料。手册不让成员运行脚本、取清单或填写摘要。L1 可用便携包，L2 优先轻量入口，L3 必须有自包含独立工具。声明例外理由，发布前验证删除下载件后的维护及断网恢复。

- 涉及 Windows 安装器设计、开发、配置、构建、升级、回滚、卸载、评审或发布验收时，先读[Windows 安装维护主规范](openspec/specs/windows-installer/spec.md)，再按[指南](openspec/specs/windows-installer/guide.md)选读 [ADR-002](openspec/specs/windows-installer/ADR-002-windows-installer.md)、示例与 Schema、适配接口或验收矩阵。选择服务器示例并核实等级、授权、真实路径和回执。内置技能另验加载，不得以技能配置替代服务器验收。优先复用 Python 维护逻辑，NSIS 备选。保留项目 `installer/` 定制，不凭安装器退出码判定成功。采用[公共安装模板](openspec/specs/windows-installer/inno-setup/README.md)时，构建端锁定正式基线 Inno Setup 7.1.1 x64，引用同版 `setup.iss`。复用公共验收证据，遇版本、安全或平台变化按 [ADR-002](openspec/specs/windows-installer/ADR-002-windows-installer.md#长期版本维护策略)确定复验范围，不自动升级。不得发布示例或以入口安装成功代替业务复验。无关任务不加载附件。

- 内部 Windows 交付默认采用[独立工作站](openspec/specs/engineering-practices/guide.md#轻量级内部分发与非集中管理终端兼容机制)，优先复用已有环境，按需由获授权的维护者逐台准备。集中管理为可选扩展，不预设域、证书服务或重型审计。

- 涉及 Windows 交付时按[发行信任规范](openspec/specs/engineering-practices/guide.md#windows-发行信任与执行兼容性规范)核对签名分级、下载来源标记和真实执行策略。应用与实际提供的独立维护工具分别核验，确认原安装损坏时仍有受信的恢复入口。发布前用普通账号实测下载与离线恢复，未验证项如实报告。不得替成员解锁文件、降低防护或自行信任发布者。

- `main` 是稳定发布候选分支。普通成员只使用经过完整验收的[正式 Release](openspec/specs/engineering-practices/spec.md#requirement-稳定发布候选与稳定交付版本)安装和更新。main/dev 日常不强求 SHA 一致；main 独有实际变更经同步 PR 回流，正式发布后按需对齐须遵守项目 PR 门禁，细则见 Git 协作规范。

- 涉及工作流、异步任务或用户确认时，先核对[Skills、Tasks 与 Elicitation](openspec/specs/engineering-practices/guide.md#67-协议版本与可选能力)的版本与实际 Host 支持。三项独立选用，执行端须校验授权并防止重复副作用。
- 提供业务 Skill 时遵守[内置 Skills 的分发与维护](openspec/specs/engineering-practices/guide.md#68-内置-skills-的分发与维护)。优先随项目发布一份权威源码。按 Host 选择本地 MCP 读取或经授权的原生安装，避免重复启用。同步检查发布、升级、回滚、卸载与手册。

- 执行[工具链分层版本管理](openspec/specs/engineering-practices/guide.md#工具链分层版本管理)。开发、构建和发布应精确锁定，用户安装与维护优先验证兼容范围和必要能力，不得无依据要求更换全局工具链。
- 立项和风险变化时按[维护分级](openspec/specs/engineering-practices/guide.md#按项目风险分级的软件维护与简化交付机制)填写[生命周期决策表](openspec/specs/engineering-practices/guide.md#立项决策表)。维护 L1 整包替换，维护 L2 优先保留原目录并切换入口，维护 L3 使用自包含独立工具。说明新增机制的必要性、复用方案和成本，验证应用损坏时的安全恢复条件。
- 首次发布前完成手册一致性核对，每次发布前确保根手册步骤可用。发布后立即核对正式记录、附件及入口，按[本地实施副本与发行排除](openspec/specs/engineering-practices/guide.md#本地实施副本与发行排除)在有读写权限的实施机更新对应版本副本。无权限时明确报告未执行。默认不改根手册、不另建分支或提交、推送、提 PR。禁止打包或上传副本。
- 下版本按[实际访问权限](openspec/specs/engineering-practices/guide.md#本地与云端-agent-分工)处理。本地 Agent 主动比对标签原文、可读副本与当前根手册。云端 Agent 无副本时自动从可信发行记录核对版本、固定入口、包名与摘要，说明现场经验未知。不得索要或上传完整副本。
- 对已有改动或获准提供的脱敏建议按目标版本复核，[随正常功能变更合入](openspec/specs/git-collaboration/guide.md#手册变更合入)。无需等待本地同步。当前版本的安全、数据风险或严重操作障碍立即纠正，不等待下一版本。

- 修改遵守当前规范与设计边界；新增架构决策说明备选、理由和影响。任务须有交付物及可执行完成判断，测试与必要文档随任务交付。
- 通过 GitHub 公开发行的项目须为 `dev`、`main` 启用 [Rulesets](openspec/specs/engineering-practices/guide.md#github-分支门禁配置)。私有仓库不支持 Rulesets 时仍须执行 [Agent 合并前核验](openspec/specs/git-collaboration/pr-review-guide.md#agent-合并前核验)。按[工作流接入说明](openspec/specs/engineering-practices/guide.md#工作流触发与检查结果)核对预置工作流与[分层脚本](openspec/specs/engineering-practices/guide.md#脚本适配与本地验证)的调用关系。两个目标分支统一要求 `quality`，`release-quality` 仅用于授权发布前验收。当前候选的 `quality` 或本层任一必需作业未成功时停止，禁止绕过或直接推送。
- 遵守[四级 CI 固定触发边界](openspec/specs/engineering-practices/spec.md#requirement-四级-ci-固定触发边界)。功能分支推送不跑 CI，PR 须通过本层测试与评审后才可合并，合并后核对提交，仅授权发布前运行端到端和全量回归测试；未经授权不提交、推送、合并或发布。
- 保留用户配置与数据；接口校验、授权和副作用控制由实现落实，详细要求见工程主规范。

## Verification

- 任务独占且当场释放的测试资源沿用日志。跨会话、共享、系统安装或配置改动须登记，清理异常及时补记。接管时仅核对相关清单、实际占用和遗留，按[资源接管要求](openspec/specs/engineering-practices/spec.md#requirement-测试资源持久登记与接管)处理。

- 使用真实存在的验证命令；记录执行内容、退出结果、关键输出及未验证项。测试未运行或失败不记为通过。
- 发现缺陷时重新打开任务或补充修复任务；按任务引用测试结论，清理本次专用资源、恢复临时改动并复查残留；细则见[测试收尾要求](openspec/specs/engineering-practices/spec.md#requirement-测试结论归档与主动清理)。

## Commands

- Skill 校验命令为 `python -I -X utf8 scripts/hooks/guard_skill_write.py skills/example/SKILL.md`，用实际入口或交付目录替换示例。准备与 CI 见[写入与校验](openspec/specs/skill-writing/guide.md#1-写入与校验)。
- 手册校验：Windows PowerShell 7.4+ 下用 `uv sync --locked` 准备环境，运行 `./scripts/ci/check-manual.ps1`。本机副本使用 `./scripts/ci/check-manual.ps1 .local/manuals/v0.1.9/MANUAL.md`，按实际正式标签替换。另按[手册指南](openspec/specs/manual-writing/guide.md#手册写入与校验)人工复核
- 本地测试在完成适配后按需执行 `pwsh -NoProfile -File ./scripts/ci/dev.ps1` 或 `pwsh -NoProfile -File ./scripts/ci/main.ps1`。本地结果不能替代 PR。`release.ps1` 仅由授权的第四层工作流调用。
- 代码检查：`uv lock --check`、`openspec validate --specs --strict`，分层测试和静态检查见 [接入记录](docs/project-setup.md)
- 开发构建：`uv build --out-dir dist`。本地 stdio 入口为 `uv run --no-sync zhenzhen-gptimage --config-dir "$PWD" --data-dir "$PWD/runtime-data"`，成员配置以 [MANUAL](MANUAL.md) 为准，不用正式数据做隔离测试
- OpenSpec 校验：`openspec validate "<change-name>" --type change --strict`；实际 change 名称与参数以已安装版本和指引为准。

## Completion Report

- 报告完成的任务与文档修订、实际验证结果、阻塞和未验证事项，以及主规范同步与归档的实际状态。

## 关键门禁

按[流程精简与验收成本控制](openspec/specs/engineering-practices/spec.md#requirement-单人全栈开发模式下的工程流程精简与验收成本控制)判定审阅范围。用已有记录说明结果、未覆盖项及证据位置，同一候选同条件下不重复制作报告。

先读[结果导向与最小充分验证原则](openspec/specs/engineering-practices/spec.md#requirement-总则-结果导向与最小充分验证原则)。明确业务结果、禁止发生的后果和验收条件，再选择负担最小且证据充分的方法。新增强制约束须说明依据、风险、替代方案和维护成本。不得擅自把示例设为门禁、放宽已批准的 ADR 或隐瞒未验证项。

维护链路按[网络风险分级](openspec/specs/engineering-practices/guide.md#风险分级的网络行为验收机制)验收。保留公开固定版本免账号、免 GitHub API、完整性核验和断网恢复。链路变化补验子进程和代理行为，高风险或关键证据不足时专项核验。说明证据范围与盲区，不虚报零请求，不将 ETW 设为常规硬门禁。

按[轻量级 Git 工作区与 Worktree 生命周期管理规范](openspec/specs/engineering-practices/spec.md#requirement-轻量级-git-工作区与-worktree-生命周期管理规范)执行。项目根目录默认保持最新 `dev`，新功能从最新远端 `dev` 创建 `feature/*`，不直接在长期分支开发。仅在并行开发、隔离验证或保留现场时按需增加工作树。先查能否复用，创建方负责按授权收尾或交接。仅对有遗失风险的内容做[可恢复备份](openspec/specs/git-collaboration/guide.md#清理判断与可恢复备份)，验证前保留现场。发布及回填后按正式标签核对实施手册，保留本地副本。

启用 Beads 远端同步时默认复用工程仓库，写入前按[公开数据边界](openspec/specs/engineering-practices/spec.md#requirement-beads-原生单仓库同步与公开数据边界)确认读者范围。仅按授权同步，需保密时先脱敏或隔离。按[原生引用与同步](openspec/specs/git-collaboration/guide.md#beads-原生引用与同步)保护 `refs/dolt/data` 和 `refs/heads/__dolt_remote_info__`，不为它们发 PR 或清理。

按[功能分支生命周期管理](openspec/specs/engineering-practices/spec.md#requirement-功能分支生命周期管理)默认长期保留 `main` 和 `dev`。按[分支清理规则](openspec/specs/git-collaboration/guide.md#已合并功能分支自动清理机制)分别核对本地和远端的实际提交、活动依赖、待保留资料和授权。只有合并授权不删分支，已明确预授权的范围无需重复确认。收尾时清理符合条件的一侧，保留有疑点的一侧，复查两端及保留提交并报告。历史批量清理另行确认，先验证清单和恢复。保护长期分支和发布标签。

按[交付授权范围](openspec/specs/git-collaboration/guide.md#交付授权范围)执行。仅要求开发时不提交或推送，仅要求推送时不发 PR，仅要求发 PR 时不合并。日常功能 PR 默认面向 `dev`，合并后核对远端提交和文件树，按[工作区收尾](openspec/specs/git-collaboration/guide.md#工作区与工作树收尾)检查独有提交和本地文件（含忽略项），安全时回到最新 `dev`。分别报告远端与本地结果、遗留项和接续条件，默认到此停止。只有明确要求才汇总累计变更并向 `main` 发起 PR。合入 `main` 后止于稳定发布候选，发布验收与正式放行须分别核实授权。

按[风险与耗时指南](openspec/specs/engineering-practices/guide.md#风险驱动的验收范围与-ci-耗时)在现有 PR 说明本层覆盖和不适用依据。耗时仅供优化，禁止据此增设门禁、删减必要测试或虚构测试对象。各功能分别通过第二层后可在 `dev` 积累，获准推进的[阶段性候选](openspec/specs/git-collaboration/guide.md#阶段性发布候选)整体执行第三层。候选变化须重验。

改动关键门禁前，按[外部系统契约与证据核验](openspec/specs/engineering-practices/guide.md#外部系统契约与证据核验)查找既有核验逻辑和兼容路径。逐项说明新增条件的依据，独立验证误拒绝与误放行。禁止把单次观测、运行标题或 PR 列表长度当成业务约束。区分[合并前与历史核验](openspec/specs/git-collaboration/guide.md#合并前核验与发布历史核验)，证据冲突未解时停止并报告。
