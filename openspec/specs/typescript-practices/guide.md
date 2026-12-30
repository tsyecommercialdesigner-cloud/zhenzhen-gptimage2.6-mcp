# TypeScript 代码风格指南

规范性要求见 [spec.md](spec.md)。Node.js 与包管理要求同时适用于使用该工具链的 JavaScript 项目。TypeScript 编码与类型检查规则仅用于 TypeScript，纯指令技能和其他语言项目无需引入相关工具。

## 验证方式的选择

按[工程总则](../engineering-practices/guide.md#结果导向与最小充分验证原则)保留适用 ADR 和必需检查。多包项目可使用项目锁定的构建与类型检查入口。核实受影响的包都被检查，任一包失败能传递到当前作业。不能因示例采用单包命令而要求重复执行。类型检查通过不能证明运行时对非法 JSON 的处理，仍须验证实际拒绝行为。

## 命名与文件

- 自有源码文件默认 kebab-case，例如 `task-result.ts`；测试默认同名加 `.spec.ts`。既有框架、生成器或测试框架要求其他名称时记录依据并保持一致，不机械重命名。
- 变量与函数 camelCase，类和接口 PascalCase，不变配置常量 SCREAMING_SNAKE_CASE；布尔变量使用 is、has、can、should 等表达含义的前缀。
- 技能入口仍固定为 `SKILL.md`，规范入口为 `spec.md`；语言源码命名规则不覆盖这些格式要求。

## 函数与注释

- 函数保持单一职责，默认不超过 30 个非空非注释行；超过时先考虑拆分，确需保持完整流程时说明理由并评审。
- 参数默认不超过 4 个，更多时使用具有明确类型的参数对象。
- 对外 public 方法提供 JSDoc，说明用途、参数、返回及重要错误；内部注释解释原因与约束，避免复述代码。删除失效的注释代码，禁止空 catch 吞错。

## 类型与配置

- 自有代码禁止用 any 逃避校验，未知输入用 unknown 并收窄；Record<string, unknown> 只适用于真实的键值对象，不是任意值的替代。
- 纯数据结构优先 interface，可选属性使用 `?`；区分字段缺失与字段存在但值为 undefined，协议要求后者时保留其语义。
- 默认以 enum 表达命名枚举；已有契约采用联合字面量或 const 对象时按兼容性保留并说明选择，不将不同表示机械互换。
- 秘密、账号凭据和环境相关 URL、端口不硬编码；允许经说明的非秘密默认值，并提供配置入口。

## 日志与错误

- 使用项目日志与错误约定，诊断不得污染机器可读输出；MCP stdio 的 stdout 仅供协议使用。
- 不强制所有项目依赖 NestJS。采用 NestJS 时使用其 Logger；HTTP 层按语义使用适用的异常类。MCP 层遵循 MCP 错误契约，Skill 脚本遵循退出码与输出契约。
- 普通 TypeScript 可使用类型化领域错误或 Error，再在边界映射并脱敏；不得为套用框架习惯丢失原始诊断或改变接口语义。

## 验证

使用项目锁定的格式、lint、类型检查和测试入口；如未配置则明确缺口，不声称 AI 或规则文件保证了命名、注释和返回格式。生成代码与人工代码接受相同检查。

## Node.js 工具链安装验收

按[工作流接入说明](../engineering-practices/guide.md#工作流触发与检查结果)在[分层脚本](../engineering-practices/guide.md#脚本适配与本地验证)调用已声明的 `package.json` 脚本或锁定的项目测试运行器。例如，`dev.ps1` 分别调用 `pnpm run test:unit` 和 `pnpm run test:component`，`main.ps1` 分别调用 `pnpm run test:contract` 和 `pnpm run test:integration`。这些名称仅作示例，已有 npm 项目使用对应的 `npm run` 命令。禁用监听模式，不得用 `--if-present` 或允许零用例的参数掩盖缺失。

例如，完成冻结安装后，保留 `param($Report)`，在 `dev.ps1` 的单元测试块接入本地 Vitest。其他组按实际布局更换目录，包脚本方式须确认报告参数已传给运行器。每组生成独立报告，不能因任务命中缓存而复用旧文件。

```powershell
Write-CiNote 'pnpm exec vitest run tests/unit'
pnpm exec vitest run tests/unit --reporter=junit "--outputFile=$Report"
```

避免在运行测试时隐式重装依赖。pnpm 11 可在 `pnpm-workspace.yaml` 配置 `verifyDepsBeforeRun: error`。检查本地和 CI 实际使用的存储设置，依赖漂移时回到受控的冻结安装步骤，禁止自动改锁或全局放开构建权限。

`release.ps1` 对发行物运行端到端测试并独立发现全部回归用例。含 TypeScript 源码时执行锁定的类型检查，纯 JavaScript 项目无需添加编译器。每个入口核对各脚本的退出码，将实际 Node.js 和包管理器版本、测试范围、数量及结果写入本步摘要。

遵守[四级门禁](../engineering-practices/guide.md#四级-ci-与发布门禁)。第二层只准备测试必需环境，第三层按[项目 CI 验收流程](../engineering-practices/guide.md#工具链安装与兼容性验收)实测安装与依赖复现，第四层用发行包完成端到端和全量回归测试。以下为 Windows 默认组合，其他平台按项目指定的安装方式验证，不要求 NVM for Windows。

1. 在隔离的 Windows 运行器安装 NVM for Windows `2.0.1`，核对路径和 `nvm --version`。依次执行 `nvm install 24.24.0` 和 `nvm use 24.24.0`。新开进程核对 `node`、`npm` 的解析路径及 `process.execPath`、`process.version`、`process.arch`，确认指向刚安装的 Node.js。
2. 核验并记录该发行版配套的 `npm --version` 和 `npm prefix -g`，确认前缀属于本次隔离环境。使用 pnpm 的项目通过该 npm 执行 `npm install --global pnpm@11.25.0`。核实入口指向该前缀下的普通版 pnpm，在空目录和项目目录均复查 Node.js、npm 的实际路径和版本及 `pnpm --version`。排除预装副本、Corepack 转发或 pnpm 自行下载其他运行时的影响。
3. 隔离 `NODE_PATH`、祖先目录的 `node_modules` 和既有全局依赖。用提交的 `pnpm-lock.yaml` 执行 `pnpm install --frozen-lockfile`。已有 npm 项目按约定改用 `npm ci`，不额外安装 pnpm 或转换锁文件。
4. 仅执行当前层的测试及必要构建。含 TypeScript 时用锁定的编译器构建，独立的严格类型检查纳入发布前验收。用目标 Node.js 启动交付入口，按实际依赖验证模块解析、动态加载和原生模块 ABI。

## 按维护风险选择交付方式

维护 L1 随整包保留原运行条件，维护 L2 在独立版本目录准备依赖并验证回切，维护 L3 另验自包含独立工具和迁移恢复。优先交付已构建的 JavaScript 和匹配依赖。切回时检查 `process.execPath`、模块解析、原生扩展 ABI 和 pnpm 链接目标，禁止要求成员重新编译。

普通成员操作指南只列获准入口、可观察结果和求助方式。维护者技术说明记录受支持环境、实际路径、锁定依据和离线恢复方法。复用企业已批准的工具，按影响范围隔离依赖，避免把安装或排障命令交给业务人员。

## 固定版本维护与离线恢复

仅在维护 L3 或实际交付独立工具时，另验其自包含能力和应用损坏时的独立启动。应用的依赖恢复与工具自身运行分开验证。按[固定版本维护要求](../engineering-practices/guide.md#固定版本免-api-维护与离线恢复机制)检查下载器、包管理器、安装脚本和子进程，确认固定版本操作对 GitHub REST 和 GraphQL 均为零请求。发布时处理会隐式访问 API 的依赖，禁止让成员端临时解析发行信息。

Node.js 的 `fetch` 或 HTTP 日志无法覆盖所有原生模块和 `child_process` 调用。使用 pnpm 时检查实际注册表、Git 依赖及安装生命周期脚本，核实其代理设置和下载行为。按[网络风险分级](../engineering-practices/guide.md#风险分级的网络行为验收机制)在相关链路变化时补验代理失效和受限出站行为。断网恢复时复核本地材料与失败分支，缺件须停止，禁止在线补齐。专项取证按风险选择，常规发布无需 ETW。

保留原版本可直接执行的 JavaScript、资源、原生模块及完整运行依赖。复查 pnpm 链接目标是否仍在受保护的恢复范围内。若必须重建，仅用已验证的本地输入和可用工具，禁止从注册表、Git 或安装脚本下载。`--frozen-lockfile` 只约束锁文件，`--offline` 仍需备齐离线材料并隔离生命周期脚本的外部访问。核对 `process.execPath`、模块实际路径、架构及 ABI，直接运行已恢复的入口。

切换前验证原版可恢复。验收时隔离普通缓存、断开外网并破坏测试副本的现用依赖，保留已核验的独立恢复材料。验证回退无隐式下载，恢复后与原锁或发行清单相符。必要的企业运行时缺失或已撤销时停止并联系 IT，禁止静默降级或改用全局替代品。

## 企业版 Node.js

遵循[企业标准运行环境](../engineering-practices/guide.md#企业标准运行环境)。发布端用精确锁定的工具链编译，优先交付已构建的 JavaScript 入口及必要运行资源。企业由 IT 使用 [NVM for Windows 2.0.1](https://github.com/nvm-windows/nvm/releases/tag/v2.0.1) 管理 [Node.js 24.24.0](https://nodejs.org/en/blog/release/v24.24.0)，通过配套 npm 安装普通版 pnpm `11.25.0`。项目核对自身兼容范围与企业批准记录，不据此改写已有 `engines.node`。替代部署方式由 IT 审批和验证。

按[长期安全更新策略](../engineering-practices/guide.md#长期安全更新策略)对照 [Node.js 安全公告](https://nodejs.org/en/blog/vulnerability)评估修复。逐项核对适用的 Windows 架构、锁定安装、原生扩展和 Host 入口，ABI 相同仍须实测。涉及 TLS 或 HTTP/2 时复测实际调用，包括适用的代理、证书验证和错误处理。本地 stdio 服务或脚本若调用外部 API，也要覆盖出站请求。

在实际执行账号下核对入口、`process.execPath`、`process.version`、架构、模块格式及原生扩展 ABI。切换或回退 Node.js 后核对 `nvm default`、`npm prefix --global` 和 pnpm 实际路径，确认全局包仍在目标账号和选定版本下可用。核实 `packageManager`、运行时声明及目录中的选版文件是否会触发下载或切换。使用已核验的稳定入口，从不同工作目录验证启动和恢复。依赖齐备时直接运行 JavaScript，不要求启动时执行 pnpm 或安装编译器。

npm 用于安装普通版 pnpm，不因此引入 `package-lock.json`。既有 npm 项目保留原锁。不得借用独立版 pnpm、Corepack 或目录选版机制切换 Node.js。

确需准备依赖时，由安装流程使用获准的包管理器和包源，检查版本、锁格式、安装参数和生命周期脚本，在项目专属目录按锁安装。不得通过 Corepack、`npx` 或安装脚本绕过策略下载工具。能力不足时停止并联系 IT。启动和回退均验证实际模块来源，不修改全局安装或依赖其他项目的 `node_modules`。

## pnpm 与严格类型检查

默认使用 Node.js `24.24.0`。Windows 上通过 NVM for Windows `2.0.1` 安装并选择该版本，核实 node 与 npm 的实际路径后，在受控环境执行 `npm install --global pnpm@11.25.0`。使用普通版 pnpm，在 `package.json` 中声明 `"packageManager": "pnpm@11.25.0"` 并提交 `pnpm-lock.yaml`。已有项目保留经验证的版本声明，迁移时同步更新锁和验收证据。CI 与本地开发、构建、发布使用相同的精确版本，通过 `pnpm install --frozen-lockfile` 安装，锁不一致即失败。源码构建阶段必须安装开发依赖，必要时显式 `--prod=false`；仅无构建的运行安装可用 `--prod`。生命周期构建权限按实际版本和依赖审查，不全局绕过限制。
已有 npm 项目可继续 `npm ci` 和 package-lock.json；记录依据、版本和验证，不同时维护同一项目的多个竞争锁文件。包管理器解决依赖复现，类型严格性由编译器与检查配置落实。

按[分层版本策略](../engineering-practices/guide.md#工具链分层版本管理)记录 Node.js、包管理器和 TypeScript 编译器的精确构建版本。使用项目 `packageManager` 声明的工具或受控的项目专用副本完成固定版本构建。

实际交付的独立维护工具与按需提供的自包含应用均按[私有运行环境管理](../engineering-practices/guide.md#私有运行环境管理)分别构建。随包提供私有运行时、编译产物、运行依赖和静态资源，验证模块格式、动态加载及目标平台的原生模块 ABI。排查指向构建机或 pnpm 存储目录的外部链接，隔离 `NODE_PATH`，不得依赖上级目录的 `node_modules` 或在成员端通过安装脚本补下载组件。

仅非自包含渠道按实际需要检查外部工具。使用外部 Node.js 运行已构建入口时核验兼容范围、模块格式及适用的原生模块 ABI。需要安装依赖时还须核验包管理器、锁文件格式和实际安装参数，不强制替换全局版本。

在实际 tsconfig 中合并如下要求，继承配置不得将 strict 子检查悄悄关闭；例外须具体说明与验证：

```json
{
  "compilerOptions": {
    "strict": true
  }
}
```

将 TypeScript 作为锁定开发依赖，实际 package.json 配置 typecheck 脚本，常见单项目入口为 `tsc --noEmit`；project references 等布局采用经验证的等效命令。在本地和发布前 CI 执行 `pnpm run typecheck` 并检查退出码，仅转译或打包成功不能代替类型检查。外部JSON和工具参数仍需运行时校验；不以 any、无依据断言或忽略注释绕过错误。

参考：[pnpm 安装](https://pnpm.io/cli/install)、[TypeScript strict](https://www.typescriptlang.org/tsconfig/strict.html)。

## Windows 发行与执行

[Windows 安装 EXE](../engineering-practices/guide.md#windows-单文件安装与独立维护程序交付规范)应能双击启动，不让成员进入终端。优先随安装器交付已构建的 JavaScript 和必要资源。按实际封装验证动态加载、`.node` 模块与运行时 ABI。独立维护引擎在没有全局 Node.js、包管理器或应用 `node_modules` 时仍能运行。企业版应用复用获准环境，不在安装时切换全局 Node.js 版本。

默认按[轻量内部分发](../engineering-practices/guide.md#轻量级内部分发与非集中管理终端兼容机制)在独立工作站复用兼容环境。采用标准环境时，获授权的维护者可按上述 IT 职责逐台准备。核实实际 Host 可找到 nvm 选定的运行时，检查全局前缀和项目依赖隔离。仅运行已构建产物时无须调用 pnpm。只在实际使用集中管理时追加受管路径和策略验证。

当入口使用 npm 或 pnpm 时，核对 PowerShell 和实际 Host 分别解析到的命令与 Node.js 路径。若命中 `.ps1` 包装器，按有效策略验证脚本及其发布者。不得因脚本受阻自动改走其他包装器。自包含渠道验证随包运行时和原生模块，不要求成员补装包管理器。

按[工程指南](../engineering-practices/guide.md#windows-发行信任与执行兼容性规范)核验冻结包与锁定依赖，无需逐个签署普通 `.js` 文件。实际分发的原生文件和维护入口单独判断签名要求。保留下载标记观测、实际命令路径和脱敏错误，复验更新及离线回退后的入口。开发机运行成功不能证明成员端可用。

## 分层验证与成本控制

分开查看安装、编译和各测试组的耗时。纯逻辑和组件优先使用隔离夹具，第三层验证实际模块加载、入口及接口契约。只在承诺浏览器支持或依赖原生模块时引入对应矩阵。独立验证冷安装的场景不使用预热缓存，第四层完整发现不得继承 PR 的文件过滤条件。 对照[CI 耗时优化目标](../engineering-practices/guide.md#ci-耗时优化目标)比较同类运行，缓存命中不能替代冷启动或隔离复现证据。

## 外部接口与证据测试

TypeScript 从 `unknown` 校验响应，区分字段缺失、`null`、空数组、类型错误与请求失败。类型断言、非空断言或首项不能证明归属。用可辨识联合表达已核实、证据不足和冲突，表驱动回放脱敏输入。 从规范和独立样本先写预期，保持必要事实不变时改动辅助字段，再单独破坏来源、身份、时序或摘要。对照[回放矩阵](../engineering-practices/guide.md#第三层历史证据回放)确认两类错误均能被发现。发布端取证不向成员端引入 GitHub API 依赖。
