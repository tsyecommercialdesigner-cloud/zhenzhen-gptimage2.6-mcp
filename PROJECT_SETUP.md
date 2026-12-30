# MCP Server 项目初始化指南

本指南供项目维护者和 Agent 首次建项或迁移时使用。日常协作遵循 [AGENTS.md](AGENTS.md)，最终用户的安装和使用说明写入 `MANUAL.md`。

## 1. 创建项目并核对根目录

### 选择 Git 对象格式

- **新建独立仓库默认采用 SHA-256**。GitHub 建仓页面提供哈希算法选项时显式选择 SHA-256。用完整目录在本地首次建仓时执行 `git init -b main --object-format=sha256`，确保空远端格式一致。
- **已有 SHA-1 仓库保持现状**。克隆、派生或保留历史导入时沿用来源格式。不要在已有仓库重新初始化，也不修改全局 Git 默认值。
- 在目标仓库的本地克隆中运行 `git rev-parse --show-object-format=storage`，将 `sha1` 或 `sha256` 记入首次适配 PR。模板生成入口未提供选项时同样要核实结果。新仓库若为 SHA-1，先排查是否漏选，因平台或必要工具限制保留 SHA-1 时注明原因。无法识别格式时停止接入。

### 通过 GitHub 模板建项

1. 确认有权读取私有模板 [mcp-server-template](https://github.com/tsyecommercialdesigner-cloud/mcp-server-template) 并在目标账号下建仓。核对仓库所有者、`Private`、`Template repository` 和默认分支 `main`。选择 **Use this template → Create a new repository**。无需手动抄录提交 ID。
2. 填写新仓库的所有者和名称，按授权选择可见性，默认选 **Private**。公开前先审查全部模板文件及分发权限。**不勾选 Include all branches**，只从默认分支生成。GitHub 从模板分别生成的分支可能没有共同历史。
3. 切换到**新项目仓库**，确认默认分支是 `main`。在分支选择器中从 `main` 创建 `dev`，确认两者指向同一初始提交。再从 `dev` 创建 `feature/project-setup`，在此接入真实测试和项目配置。分支已存在或默认分支不符时，先按[分支初始化指南](openspec/specs/git-collaboration/guide.md#新项目的分支初始化)核实，禁止覆盖。
4. 核对新仓库的 Actions 权限、环境、变量、密钥及有效规则。按需在目标仓库单独配置，禁止把凭据写入模板。建仓不会自动完成测试适配或启用规则，首次合入仍须执行第 3、4 节。

### 建立模板版本基线

Agent 接到首次初始化任务后，在 `feature/project-setup` 适配业务文件前，主动读取 [.template.json](.template.json) 并按[模板基线说明](TEMPLATE_SYNC.md#1-核实模板基线)核实来源。此步骤由 Agent 执行，无需用户单独下令，创建仓库本身不会触发写入。

- `revision` 为 `null` 时，比对项目生成时的初始快照与模板历史。唯一确认后自动写入模板原生的完整提交 ID，复读核对差异，随首次适配 PR 送审。
- 已有有效基线时保留原值，不追随模板 `main` 前移。证据不足、来源异常或读取失败时保留现场并报告原因，标记基线未核实。

### 完整交付与存量迁移

无法使用私有模板时，可从获准交付的完整项目目录建项，保留隐藏文件，排除原仓库的 `.git/`。同样从新项目的初始提交建立长期分支。后续由业务项目中的 Agent 主动检查，是否同步由项目决定。

以本文件所在目录为项目根。新建项目时使用这份模板的**全部内容**，包括 `.template.json`、`TEMPLATE_SYNC.md`、`.github/`、`.gitignore`、`.codex/`、`.claude/`、`.agents/`、`scripts/` 和 `openspec/`。只复制 `openspec/` 会遗漏工作流、规则、测试入口及 Hooks。核对实际 OpenSpec 配置与宿主信任设置，在 `AGENTS.md` 填写项目目标、技术栈和真实命令。

旧项目尚无主动检查指引时，首次由维护者或受托 Agent 从获准模板读取[同步指南](TEMPLATE_SYNC.md)，先核实历史来源与基线，再按差异引入指南和 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md` 中的适用指引。保留项目已有指令。模板仓库更新不会改写已创建的项目。

完成接入后，Agent 在开始新 OpenSpec 变更、收到检查或同步请求、准备正式发布时执行[主动检查](TEMPLATE_SYNC.md#主动检查)。先简报影响，复用仍适用的记录。拟同步时复核三方差异，获准后在 `feature/sync-template` 三方合并，单独送审。按下表核对工作流、脚本和规则，保留项目测试、权限限制和自定义逻辑。冲突先请维护者确认，仍有未处理差异时保留原基线。

下列七个 GitHub 初始化文件已随完整模板交付。项目无需访问规范维护仓库或运行其同步脚本。先按第 2 节接入真实命令，再按第 3、4 节核验 Actions 运行和远端规则。

| 预置文件 | 首次接入时核对 |
| --- | --- |
| [.github/workflows/ci.yml](.github/workflows/ci.yml) | PR 唯一必需作业 `quality`，按目标分支选择一层 |
| [.github/workflows/release.yml](.github/workflows/release.yml) | 仅授权发布前从 `main` 手动发起 `release-quality` |
| [scripts/ci/dev.ps1](scripts/ci/dev.ps1) | `prepare`、`unit`、`component` |
| [scripts/ci/main.ps1](scripts/ci/main.ps1) | `toolchain`、`contract`、`integration` |
| [scripts/ci/release.ps1](scripts/ci/release.ps1) | `preflight`、`build`、`e2e`、`regression` |
| [.github/rulesets/dev.json](.github/rulesets/dev.json) | 仅匹配 `refs/heads/dev` |
| [.github/rulesets/main.json](.github/rulesets/main.json) | 仅匹配 `refs/heads/main` |

### 核对第七项规范 windows-installer

模板在 `openspec/specs/windows-installer/` 内置[主规范](openspec/specs/windows-installer/spec.md)、[接入指南](openspec/specs/windows-installer/guide.md)、[ADR-002](openspec/specs/windows-installer/ADR-002-windows-installer.md)、[服务器示例](openspec/specs/windows-installer/installer.example.toml)、[技能示例](openspec/specs/windows-installer/installer.agent-skills.example.toml)、[JSON Schema](openspec/specs/windows-installer/installer.schema.json)、[适配接口](openspec/specs/windows-installer/ADAPTER_CONTRACT.md)及[验收矩阵](openspec/specs/windows-installer/ACCEPTANCE.md)。另含 [Inno Setup 接入说明](openspec/specs/windows-installer/inno-setup/README.md)、[公共脚本](openspec/specs/windows-installer/inno-setup/setup.iss)和[可编译示例](openspec/specs/windows-installer/inno-setup/project.example.iss)。核对十一份文件均来自同一模板版本。保留项目自己的 `installer/project.iss`。无需访问规范维护仓库。

在项目根使用 OpenSpec 2.0 核对规范发现与格式。原始模板有七项规范，已有项目可包含其他业务规范。

```powershell
openspec list --specs
openspec show windows-installer --type spec
openspec validate windows-installer --type spec --strict
```

先按工程规范判断部署方式和维护等级。无 Windows 安装器需求时无需创建 `installer/` 或安装编译器。涉及安装器时先读主规范，按需阅读同目录附件。采用通用配置且项目尚无配置时，才将服务器示例（1.1 的 `project.type = "mcp-server"`，保留维护等级）另存为 `installer/installer.toml`，替换占位值并按指南执行本地 Schema 校验和语义复核。OpenSpec 命令不会代验 TOML 或证明 EXE 可用。旧项目按[同步指南](TEMPLATE_SYNC.md#3-按文件归属选择性合并)接入。

仅选用 Inno Setup 时，构建端锁定 **Inno Setup 7.1.1 x64** 正式基线，按 [ADR-002](openspec/specs/windows-installer/ADR-002-windows-installer.md#正式基线的验收依据)核实官方发行件及实际编译器。可直接复用公共验收记录，无需重复试编译最小示例。接入时验证项目自己的构建与适配，按[长期版本维护策略](openspec/specs/windows-installer/ADR-002-windows-installer.md#长期版本维护策略)评估已有版本差异，禁止自动替换工具链。

### 可选接入 Beads

不用 Beads 可跳过。需要跨会话同步时，先确认任务和记忆能否向仓库全部读者开放，再按[原生引用与同步](openspec/specs/git-collaboration/guide.md#beads-原生引用与同步)核对当前项目的目标及忽略规则。默认复用工程仓库，不继承模板的数据库或远端地址。公开前按[公开数据边界](openspec/specs/engineering-practices/spec.md#requirement-beads-原生单仓库同步与公开数据边界)检查已有历史，仅在需要隔离时另配私有远端。建项本身不授权发布任务数据。

### Agy CLI 工作区规则

在独立项目根启动 `agy`。[工作区发现规则](https://antigravity.google/docs/customization-discovery/#workspace-folders-and-parent-directories)从启动目录和显式添加的目录向上查到各自的仓库根。打开父仓库不会自动加载下层模板，直接在嵌套模板中启动则可能同时加载父级规则。验证模板时使用独立仓库。

本项目将 [AGENTS.md](AGENTS.md) 和 [GEMINI.md](GEMINI.md) 并列放在根目录。前者维护公共约定，后者只补充 Agy 操作要点。两者均无需 YAML 文件头。[官方规则说明](https://antigravity.google/docs/rules/#managing-rules-in-antigravity-cli)也支持将入口放在 `.agents/` 下，或在 `.agents/rules/*.md` 直接放置带有效 `trigger` 文件头的模块。规则会累加，不要重复部署同一内容或依赖加载顺序覆盖冲突。个人 `~/.gemini/` 规则留在本机。

接入或更新后新开会话，用 [`/context`](https://antigravity.google/docs/cli/commands/context/) 查看 **System files** 中两个入口的实际路径。让主会话说明本项目的默认合并目标和发布授权边界，核对是否与公共约定一致。路径缺失或结论冲突时，先检查工作区、上级及个人规则，核实前暂停受影响的操作。

按实际使用的宿主分别验收 Antigravity App 和 CLI 的[写入 Hook](.agents/hooks.json)。审阅脚本后，按[Skill 指南](openspec/specs/skill-writing/guide.md#1-写入与校验)准备 Python 环境，在 `AGENTS.md` 填入真实手册校验命令。App 在本地受信项目中打开独立工作区，确认宿主实际使用的 Python 和依赖。CLI 在项目根重启 `agy`，用 `/hooks` 核对 `writing-guards` 的两个事件与两个脚本。

在隔离副本用 `write_file`、`edit_file` 分别检查写前辅助事件和 `PostToolUse` 反馈。即使写前提示不可见，写后也能据两份规范路径补读。验证根手册及本地副本的显式校验、无效 Skill 的诊断与 Agent 修正后复验、合规文件不重写和无关文件静默。核实原始工具输出仍可见。按[工程指南](openspec/specs/engineering-practices/guide.md#手册写入-hook-的接入与验收)记录覆盖缺口，验证显式校验路径。仅发现配置不能证明实际触发。

## 2. 接入真实测试

**初始脚本会主动失败。** 在 `scripts/ci/` 各脚本的项目适配区逐项替换 `*_NOT_CONFIGURED`，不要删除必需检查。保留退出码传播、首个关键失败即停止和本步摘要。按实际技术栈选用 [Python 实践](openspec/specs/python-practices/guide.md#python-工具链安装验收)或 [TypeScript 与 JavaScript 实践](openspec/specs/typescript-practices/guide.md#nodejs-工具链安装验收)。每组测试向 `$Report` 写入本次 JUnit XML，或提供等效的原生报告校验。拒绝空套件、旧报告和跳过的必需项。

- 明确启动方式、传输、工具及资源边界。第二层隔离外部依赖，第三层通过真实客户端验证初始化、协议发现、参数契约和调用。提供内置 Skills 时核对同版分发与宿主加载。
- 按[维护风险](openspec/specs/engineering-practices/guide.md#按项目风险分级的软件维护与简化交付机制)选择整包替换、版本目录切换或自包含独立工具。发布前使用同批应用包、适用工具和隔离数据，按本级来源范围验收安装、更新、安全失败和离线恢复至实际原版。

在 `AGENTS.md` 填写[手册校验](openspec/specs/manual-writing/guide.md#手册写入与校验)的实际命令及本地目标路径用法。合并 `/.local/manuals/` 忽略规则，在现有构建与发布验收入口落实[发行排除](openspec/specs/engineering-practices/guide.md#本地实施副本与发行排除)。检查无本地副本也能验收，有模拟副本时不会进入 Git、产物或上传内容。

在已确认测试资源隔离的环境中，使用 PowerShell 7.4+ 从根目录按需选择一个入口。检查控制台、退出码和两组实际测试数。`main.ps1` 的工具链安装和依赖复现属于第三层集成验收。详见[脚本适配与本地验证](openspec/specs/engineering-practices/guide.md#脚本适配与本地验证)。

```powershell
pwsh -NoProfile -File ./scripts/ci/dev.ps1
```

```powershell
pwsh -NoProfile -File ./scripts/ci/main.ps1
```

本地通过不能替代远端 PR 结果。初始化时不得启动 `release.ps1` 或伪造工作流上下文来验证第四层。

## 首次适配与日常交付

从首次适配起遵守[两阶段合并、独立授权发布](openspec/specs/git-collaboration/guide.md#交付授权范围)。检查以下三种指令的处理结果，无须为演示创建额外 PR 或触发发布。

- 只要求发 PR 时，默认向 `dev` 送审。要求日常合并时，在本层通过并合入 `dev` 后停止。
- 明确要求推进到 `main` 时才汇总累计变更并发起第二个 PR。尚未获准时将第三层和未核实的 `main` 保护如实标为待验证，后续在真实 PR 上完成核验。配置规则的权限不包含发起或合并 PR。
- 合入 `main` 后不自动启动发布验收或发布。分别核实候选、发布验收和正式放行范围。

## 3. 验证两条 PR 路径

先核对目标仓库、Actions 可用性、默认分支、`dev` 和 `main`、现有工作流及组织规则。创建远端仓库、推送、合并、改权限或启用规则均须有相应授权。首轮验证保留已有保护，禁止直接推送 `dev` 或 `main`。

| [四级 CI](openspec/specs/engineering-practices/spec.md#requirement-四级-ci-固定触发边界) | 验收标准 |
| --- | --- |
| 1 · 功能分支推送 | `push` 不触发 CI。已有 PR 的候选更新仅通过 PR 事件运行一次 |
| 2 · PR → `dev` | 只运行单元与组件测试，含同步 PR |
| 3 · `dev → main` PR | 只运行契约与集成测试。默认使用普通 merge commit 保留祖先关系 |
| 4 · 授权发布前 | 仅此时运行端到端与独立发现的全量回归，核验最终发行物 |

先用真实 PR 验证第二层，按下一节确认 `dev` 门禁并取得合并授权后合入。获准推进后再用 `dev → main` PR 验证第三层，同样在合入前确认 `main` 门禁。检查 `.github/workflows/ci.yml`、`pull_request` 事件、源提交、目标基线、受测候选及 `quality` 的实际步骤。仅接受 `success`，候选或基线变更须重新核验。合并后推送和标签推送均不触发 CI。规则套用后复验失败阻断和修复放行，保留 PR 与运行链接。

## 4. 核实 GitHub 端的合并门禁

### 分阶段配置

首次初始化通过 GitHub.com 公开发行的项目时，Agent 获得目标仓库的规则管理授权后，优先用维护端已认证的 `gh` 操作。仅提交 JSON 不会启用保护。配置授权不包含合并或发布权限。普通成员无需安装 `gh` 或提供账号、令牌。

| 阶段 | 写入前必须通过的真实 PR | 合入前核验 |
| --- | --- | --- |
| 先配置 `dev` | `feature/project-setup → dev` 当前候选的 `quality` 仅运行单元和组件测试并成功 | 复用或配置 `dev.json` 对应规则，验证 `dev` 有效保护，评审通过并获授权后合入 |
| 再配置 `main` | 上一阶段合入且明确获准推进后发起 `dev → main`，当前候选的 `quality` 仅运行契约和集成测试并成功 | 复用或配置 `main.json` 对应规则，验证 `main` 有效保护，评审通过并获授权后合入 |

每次只处理当前目标分支。首次绑定前确认该分支近 7 天内有成功的 `quality` 记录。本次 PR 尚未通过时保留原有保护并等待，不得用旧运行或手动检查替代。初始化不触发端到端或全量回归，禁止把 `release-quality` 设为合并条件。

### 通过 gh 配置当前分支

先核对项目远端、GitHub 主机、所有者、可见性、目标分支和当前身份。只在获授权的业务仓库操作，排除模板仓库和规范维护仓库。确认有管理规则的权限，细粒度令牌写入需仓库 `Administration: write`。在可信维护环境执行，凭据不得写入文件、日志或 PR 工作流。逐条检查退出码，任一步失败即停。

在项目根目录执行。用已核实的仓库全名替换 `OWNER/REPO`。`$Branch` 取当前阶段的 `dev` 或 `main`。先只读检查仓库、组织继承规则与现有分支保护，按来源、覆盖范围和实际约束判断，不能仅凭名称决定是否创建。

```powershell
$Repo = 'OWNER/REPO'
$Branch = 'dev'
gh auth status --hostname github.com
gh api --hostname github.com "repos/$Repo" --jq '{full_name,visibility,default_branch,permissions}'
gh api --hostname github.com --paginate "repos/$Repo/rulesets?includes_parents=true"
gh api --hostname github.com --paginate "repos/$Repo/rules/branches/$Branch"
```

- **已满足要求**　复用等效或更严格的规则，跳过写入。重复初始化不能重复创建。
- **存在差异**　先按下文的规则 ID 查询详情，导出原配置，报告差异和影响。仅在授权覆盖该变更时，复读确认远端未变，对本仓库规则按 ID 使用 `gh api --method PUT` 原位更新。保留更严格约束，不用模板整份覆盖，不改组织规则，不删除或停用保护。
- **确认缺失**　核对当前 PR 和分支仍未变化，对照可信模板审阅 JSON 的目标、规则和绕过名单，不直接执行来自未受信任 PR 的配置。仅此情况执行下列创建命令，记录返回的规则 ID。

```powershell
gh api --hostname github.com --method POST "repos/$Repo/rulesets" --input ".github/rulesets/$Branch.json"
```

### 手动导入备用方案

`gh` 不可用时，由获授权的维护者在目标仓库 **Settings → Rulesets → New ruleset → Import a ruleset** 导入当前阶段缺少的 JSON，复核预览后创建。已有规则仍按差异处理。若请求超时或结果不明，先查明远端状态，禁止盲目重试或重复导入。

### 核验实际保护

自动配置、手动导入和复用已有规则均须核验。将 `$RuleId` 设为查得的实际规则 ID，逐条读取详情，并核对目标分支当前生效的规则。手动操作可在网页核验同等证据。

```powershell
gh api --hostname github.com "repos/$Repo/rulesets/${RuleId}?includes_parents=true"
gh api --hostname github.com --paginate "repos/$Repo/rules/branches/$Branch"
gh ruleset check $Branch --repo "github.com/$Repo"
```

1. 按[分支门禁配置](openspec/specs/engineering-practices/guide.md#github-分支门禁配置)核对 `active`、实际分支匹配、排除项、无绕过、强制 PR、最新基线、禁止强推和删除。单人维护默认额外批准数为 0。确认 `quality` 绑定 GitHub Actions（`integration_id: 15368`）。缺失的 `bypass_actors` 不能视为空名单。
2. 用受控 PR 验证本层检查未完成或失败时无法合并。合入前刷新源提交、目标基线和检查结果，仅放行当前候选。留存分支、规则来源及 ID、处理结果、PR 与运行链接。
3. 缺少授权、权限不足、API 失败或保护无法核实时，停止本阶段和后续合并，报告已完成项及恢复步骤。排除问题后重新读取现状，从未完成阶段继续。公开发行项目不得用人工承诺替代平台保护。

私有仓库确认不支持 Rulesets 时保持私有，保留已有保护并执行 [Agent 合并前核验](openspec/specs/git-collaboration/pr-review-guide.md#agent-合并前核验)。当前账号无权查看规则时报告未核实，不得据此认定平台不支持，也不得擅自公开仓库或升级套餐。

## 5. 留存初始化结果

在首次适配 PR 说明模板来源、项目初始提交、匹配依据和 `revision` 结果或未核实原因。记录新仓库可见性与分支基线、七个 GitHub 初始化文件和安装契约完整性的核对情况、已接入的命令、两条 PR 的验收证据、实际生效的规则或私有仓库核验方式。区分已完成、失败和未验证项。工作流、规则或脚本变更后复核受影响的门禁。

公共工作流和 CI 脚本长期兼容两种 Git 对象格式。按项目实际格式校验，`sha1` 使用 40 位、`sha256` 使用 64 位小写十六进制提交 ID。使用支持该格式的 Git 与检出 Action。按[发布资格核验](openspec/specs/engineering-practices/guide.md#3-发布资格和手册回填)核对本项目的完整提交，不能沿用模板仓库的提交号。发行物仍使用 SHA-256 摘要。

`main` 为稳定发布候选。获授权后才在默认分支已有 `release.yml` 的仓库从 `main` 发起发布验收，输入 `tag`、实际合并提交 `target_sha` 和合入前成功的第三层 `quality_run_id`。按[历史核验流程](openspec/specs/git-collaboration/guide.md#合并前核验与发布历史核验)同步接入两份工作流，核实第三层原件和保留期。修改证据格式或必需步骤名时同步适配核验器和回放测试。复核 `release-quality` 和同批附件摘要，取得单独授权后才可正式发布。
