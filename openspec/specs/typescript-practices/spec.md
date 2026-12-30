# typescript-practices Specification

## Purpose

统一 TypeScript 与 JavaScript 的 Node.js 和包管理要求，并为 TypeScript 代码规定风格、类型检查与验证方式。

详细说明见 [guide.md](guide.md)。

## Requirements

### Requirement: 按验收条件选择验证方式

项目 SHALL 按[工程总则](../engineering-practices/spec.md#requirement-总则-结果导向与最小充分验证原则)区分已批准的工具链约束和可替换的示例命令。

#### Scenario: 调整验证入口
- **WHEN** 调整 Node.js 测试入口、TypeScript 构建布局或类型检查命令
- **THEN** 保留适用的 Node.js、包管理器、锁文件和类型检查要求，以实际执行验证运行时行为。在既定约束内允许等效入口。核对本层必需用例的实际收集、失败传播和报告，禁止因参考示例额外强制安装第二套框架。

### Requirement: 适用范围与命名
项目 SHALL 将本分类的 Node.js 和包管理要求应用于实际使用该工具链的 TypeScript 与 JavaScript 项目。TypeScript 专属的命名、格式和类型规则仅适用于 TypeScript 代码，记录既有框架例外。

#### Scenario: 适用范围与命名验收
- **WHEN** 项目无 TypeScript 或框架要求固定名称
- **THEN** 跳过不适用的 TypeScript 要求或保留有依据的名称，纯 JavaScript 项目无需引入 TypeScript 编译器。

### Requirement: 函数与文档
项目 SHALL 保持单一职责，按指南控制函数长度与参数数量，对外方法提供 JSDoc，注释解释原因。

#### Scenario: 函数与文档验收
- **WHEN** 函数超过默认预算或错误被捕获
- **THEN** 拆分或说明例外；不得空 catch 吞错或保留失效注释代码。

### Requirement: 类型与配置
项目 SHALL 校验 unknown 输入，禁止 any 逃避类型约束；按真实语义定义可选属性和枚举，隔离秘密及环境配置。

#### Scenario: 类型与配置验收
- **WHEN** 外部数据或配置进入接口
- **THEN** 收窄并验证类型，保留缺失与 undefined 的语义差异，不泄露或硬编码凭据。

### Requirement: 日志错误与验证
项目 SHALL 按运行边界使用日志和错误契约，对生成与人工代码执行相同实际检查。

#### Scenario: 日志错误与验证验收
- **WHEN** 项目并非 NestJS 或只完成 AI 审阅
- **THEN** 不强加 NestJS 依赖，不以助手指令代替 lint、类型检查、测试和契约验证。

### Requirement: Node.js 版本与包管理器

项目 SHALL 默认使用 Node.js `24.24.0`，Windows 上由 NVM for Windows `2.0.1` 安装和选择版本。使用配套 npm 安装普通版 pnpm `11.25.0`，按项目锁文件复现依赖。

#### Scenario: 新建 TypeScript 或 JavaScript 项目
- **WHEN** 准备开发、构建或发布环境
- **THEN** 先核对实际 Node.js 和 npm，再验证普通版 pnpm 的来源与精确版本。项目不得依赖独立版 pnpm 管理解释器，不因 npm 安装 pnpm 而改换项目锁文件。

### Requirement: 按维护风险交付 Node.js 运行依赖

项目 SHALL 依据[维护风险](../engineering-practices/guide.md#按项目风险分级的软件维护与简化交付机制)选择依赖准备和恢复方式。维护 L1 随整包保留原运行条件，维护 L2 在独立版本目录准备依赖并验证回切，维护 L3 另验自包含独立工具和迁移恢复。

#### Scenario: 更新或恢复运行环境
- **WHEN** 更新程序包、运行时或项目依赖
- **THEN** 保留可用原版及必要依赖，切换前验证恢复条件，恢复后核对Node.js 版本、JavaScript 入口、模块实际来源及原生扩展 ABI。普通成员按提示操作，由受信流程或维护者核验锁定依据和加载路径，禁止改动全局工具链。

### Requirement: 固定版本维护与离线恢复

公开发行的应用及实际交付的独立维护工具 SHALL 按[固定版本免 API 维护与离线恢复机制](../engineering-practices/guide.md#固定版本免-api-维护与离线恢复机制)核验 Node.js 依赖及子进程。成员端固定版本维护不得调用 GitHub REST API 或 GraphQL API。

#### Scenario: 维护路径涉及原生调用
- **WHEN** Node.js 维护流程调用 pnpm、Git、生命周期脚本或原生模块
- **THEN** 按[风险分级](../engineering-practices/guide.md#风险分级的网络行为验收机制)核实直接与间接访问。仅凭 Node.js 的请求记录不得推断其他进程的网络行为。链路变化时补验受影响路径，异常或关键证据不足时专项核验。

#### Scenario: 本地环境受损且无法联网
- **WHEN** 在空缓存的隔离实例中损坏现用依赖并恢复更新前的版本
- **THEN** 按[依赖恢复指南](guide.md#固定版本维护与离线恢复)仅用经过验证的本地材料恢复，检查运行时路径、模块解析来源、原生扩展 ABI 与实际入口。必要材料不足或运行环境已失去安全批准时停止，不下载、不改全局环境。

### Requirement: Node.js 工具链安装验收

使用 Node.js 工具链的项目 SHALL 按[Node.js 工具链安装验收](guide.md#nodejs-工具链安装验收)在[第三层集成测试](../engineering-practices/spec.md#requirement-四级-ci-固定触发边界)中实际安装并核验 Node.js、配套 npm 和项目包管理器，冻结安装依赖并验证交付入口。Windows 默认经 NVM for Windows 安装和选版。

项目 SHALL 按[工作流接入规范](../engineering-practices/spec.md#requirement-github-actions-工作流接入)将 TypeScript 或 JavaScript 项目的实际测试脚本接入 `ci.yml` 的 `quality` 和 `release.yml` 的 `release-quality`。按目标分支选层，不额外触发推送 CI，不用构建或类型检查代替测试。

#### Scenario: 配置 TypeScript 或 JavaScript 测试入口
- **WHEN** 将锁定的项目测试运行器接入[分层脚本](../engineering-practices/guide.md#脚本适配与本地验证)
- **THEN** `dev.ps1` 和 `main.ps1` 分组执行对应层测试，使用非监听模式，逐组核对退出码和独立报告。`release.ps1` 按完整配置重新发现回归用例，禁止复用 PR 的目录过滤。

#### Scenario: 项目测试脚本缺失
- **WHEN** 项目未配置该层必需命令、未发现适用测试或任一测试进程失败
- **THEN** 工作流须失败，禁止通过忽略缺失脚本、空套件放行或只报告最后一条命令的结果。

#### Scenario: 项目目录改变实际工具版本
- **WHEN** 切换 Node.js 或进入项目目录后，同名入口、全局前缀或项目配置可能改变命令解析
- **THEN** 复核实际进程及包管理器来源和版本。发现预装工具替代、未经批准的版本切换或锁文件不匹配时停止。纯 JavaScript 项目验证运行行为，无需增加 TypeScript 编译步骤。

### Requirement: 包管理与严格类型检查
项目 SHALL 默认使用 pnpm，在开发、构建和发布环境固定版本并提交 pnpm-lock.yaml，通过冻结锁文件安装；含 TypeScript 源码时启用 strict 并将独立类型检查纳入发布前完整验收。已有 npm 等项目可保留有依据的兼容路径。

#### Scenario: 新项目与既有项目
- **WHEN** 选择包管理器或调整类型配置
- **THEN** 分别验证依赖复现和适用的类型检查。记录既有工具链例外且不静默迁移锁文件。

#### Scenario: Node.js 安全更新
- **WHEN** nvm、Node.js、npm 或 pnpm 的安全修复影响项目
- **THEN** 按[企业版 Node.js](guide.md#企业版-nodejs)区分候选版本与正式批准版本，验证锁定安装、运行入口、原生模块及受影响的网络行为。仅允许回退到仍获安全批准且经验证兼容的运行时。

#### Scenario: 受管设备运行 TypeScript 构建产物或 JavaScript 入口
- **WHEN** 企业版需要本地 Node.js
- **THEN** 按[企业版 Node.js](guide.md#企业版-nodejs)验证 IT 通过 nvm 管理的 Node.js 与已构建入口。需要安装依赖时检查 npm 安装的普通版 pnpm 或既有项目所需的包管理器，核实版本、锁格式与必要参数。不得要求成员安装编译器、擅自更换全局工具或借用其他项目的模块。

#### Scenario: 企业运行时与项目选版冲突
- **WHEN** 项目声明、全局命令转发或当前目录会触发未经批准的下载或版本切换
- **THEN** 停止相关操作并报告给维护者或 IT，不改项目锁和全局环境。使用获准的例外部署时复验同一入口及原生扩展。

#### Scenario: 自包含交付 TypeScript 应用或维护工具
- **WHEN** 生成并验收各平台的发行物
- **THEN** 在发布端完成锁定安装和编译，随包提供已构建入口、私有 Node.js 或等效运行时、运行依赖和资源。应用与维护工具分别验证模块加载和原生组件兼容性，成员无需全局 Node.js、包管理器或编译器。

#### Scenario: 用户机器已有 Node.js 或包管理器
- **WHEN** 非自包含渠道确需使用外部 Node.js 或包管理器
- **THEN** 按[分层版本策略](../engineering-practices/guide.md#工具链分层版本管理)核对所需运行时及包管理器的兼容性和实际能力。仅在组织允许的源码构建环境使用专属固定工具链。预构建交付无需安装未使用的编译工具。不得仅因全局版本与 CI 不同就强制替换。

### Requirement: Windows Node.js 入口信任与执行兼容性

项目 SHALL 按[Windows 发行信任与执行兼容性规范](../engineering-practices/guide.md#windows-发行信任与执行兼容性规范)核实交付给成员的 Node.js 执行链。按实际使用范围覆盖`node.exe`、`.node` 扩展、DLL、命令包装器和打包程序。

#### Scenario: Windows 单文件入口调用 Node.js 组件
- **WHEN** 安装或维护 EXE 使用 Node.js 组件
- **THEN** 遵循[单文件交付规范](../engineering-practices/guide.md#windows-单文件安装与独立维护程序交付规范)，分别核验安装入口、实际执行的组件和目标应用。无需成员调用 nvm、npm、pnpm 或运行命令包装器。独立维护工具使用随附的运行时或等效独立可执行程序，核实模块、资源和原生扩展来源。

#### Scenario: 在独立工作站使用内部发行包
- **WHEN** 成员电脑没有集中部署服务
- **THEN** 按[轻量内部分发](../engineering-practices/guide.md#轻量级内部分发与非集中管理终端兼容机制)在实际账号验证入口。优先交付已构建产物，验证实际 Node.js 路径与模块加载。仅在确需准备依赖时使用获准的包管理器，不让成员安装编译工具。自包含包使用随包组件，不额外要求全局工具。

#### Scenario: 实际入口或其子进程受安全策略限制
- **WHEN** 在 Windows 验证下载后的发行物，或执行链、签名及策略有变化
- **THEN** 在成员身份和真实宿主下验证允许的路径。必要组件不可信或被阻止时报告失败位置，停止切换并保留可恢复状态。不得静默改用其他解释器、全局工具或放宽执行策略。

### Requirement: 按风险配置语言测试和控制 CI 成本

TypeScript / JavaScript 项目 SHALL 按[工程指南](../engineering-practices/guide.md#风险驱动的验收范围与-ci-耗时)根据实际支持的运行环境、依赖和交付风险选择测试组合，保留声明支持范围及必需的隔离、锁定和复现验证。耗时目标不得变成额外的失败条件。

#### Scenario: 优化安装与测试耗时
- **WHEN** 尝试复用缓存、调整矩阵或合并重复准备步骤
- **THEN** 复用受信的包下载缓存时，按平台、Node.js、包管理器与锁文件区分缓存。执行冻结安装并验证生效版本。禁止用旧 `node_modules`、构建缓存或仅变更文件模式代替当前必需测试。 对阶段性候选验证累计影响，保留本层两组真实报告及发布前完整发现。

### Requirement: 外部响应与业务证据分离

项目 SHALL 遵循[外部系统契约与证据核验](../engineering-practices/guide.md#外部系统契约与证据核验)，在运行时验证外部输入，区分提示字段、强制事实和调用失败，复用既有核验器。

#### Scenario: 外部响应合法变化或证据损坏
- **WHEN** 接口返回缺失、空值、多项或冲突数据
- **THEN** 依据契约解析并由独立证据核验业务事实，分别测试合法变化通过和必要证据缺失或冲突被拒。不得用默认值、首项或强制类型转换制造唯一性。
