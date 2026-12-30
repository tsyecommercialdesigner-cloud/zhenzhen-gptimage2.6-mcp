# Python 实践指南

规范性要求见 [主规范](spec.md)。依赖锁定、CI/CD、凭据和测试清理沿用 [工程指南](../engineering-practices/guide.md)，本分类只补充 Python 特有约定。

## 验证方式的选择

按[工程总则](../engineering-practices/guide.md#结果导向与最小充分验证原则)保留适用 ADR 和必需检查。若项目已用 `unittest` 覆盖适用场景，无需仅为复刻 `pytest` 示例再引入一个框架。核实实际解释器、测试发现范围、失败退出码和既有 CI 所需的报告。Ruff 与 Pyright 通过不能证明外部输入被正确拒绝，仍须用实际输入验证拒绝行为。

## 适用范围与版本

仅适用于实际存在的 Python 代码；纯指令 Skill 不需要 Python 环境。默认由 uv `0.14.0` 统一管理解释器版本、虚拟环境与依赖。Ruff 负责格式与 lint，Pyright 负责静态类型检查，测试由项目实际采用的框架完成。
显式声明的 Python 版本优先；未显式声明时默认使用 **3.12.14**。实施前核对用户约定、项目元数据、`.python-version`、CI 与部署约束；范围声明不能误当成完全未声明。范围内尚未选定具体解释器时可选兼容的 3.12.14，否则按声明选择并记录。冲突先解决，不静默覆盖或升级现有环境。
新项目将选定解释器版本写入 `.python-version`，在 `pyproject.toml` 记录真实支持范围，并使 CI、开发与应用私有解释器版本一致；精确运行时版本与兼容版本范围分别表达。Pyright 的 `pythonVersion` 使用语言版本 `3.12`，不是补丁号 `3.12.14`。已有项目保留有依据的工具链和版本，记录差异、验证方式及适用范围。

升级到 [uv 0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0) 时保留旧缓存。新缓存的 wheel 按内容去重，支持硬链接时可在不同 wheel 间复用相同文件。各项目仍使用独立虚拟环境。Windows 默认使用系统证书库，经过代理时核对受信任的根证书。排查兼容性时可按次使用 `--tls-ca-store bundled`，保持 TLS 校验开启。

## Python 工具链安装验收

按[工作流接入说明](../engineering-practices/guide.md#工作流触发与检查结果)调用项目既有命令。将 pytest 等命令放入[分层脚本](../engineering-practices/guide.md#脚本适配与本地验证)的对应测试块。`dev.ps1` 分别运行单元、组件测试，`main.ps1` 分别运行契约、集成测试。逐项核实收集数、执行数和退出码，不能用最后一条命令的成功覆盖先前失败。其他测试框架遵循相同要求。

例如，在已按锁准备的环境中，保留 `param($Report)`，用以下命令替换 `dev.ps1` 中的单元测试占位语句。其他组按实际布局改用对应目录或标记，每组单独输出本次 JUnit XML。pytest 未收集到用例时不得把退出码 5 改为成功。

```powershell
Write-CiNote 'uv run --no-sync python -m pytest tests/unit'
uv run --no-sync python -m pytest tests/unit "--junitxml=$Report"
```

`release.ps1` 对最终发行物执行端到端验收，独立发现全部回归用例，按项目配置运行 Ruff、Pyright 等锁定工具。不要沿用 PR 的筛选参数。每个入口把实际解释器、测试范围、数量及结果写入本步摘要。

遵守[四级门禁](../engineering-practices/guide.md#四级-ci-与发布门禁)。第二层只准备测试必需环境，第三层按[项目 CI 验收流程](../engineering-practices/guide.md#工具链安装与兼容性验收)实测安装与依赖复现，第四层用发行包完成端到端和全量回归测试。以下命令使用默认组合，已有项目按已核定的精确版本调整。

1. 在作业专用目录安装 uv `0.14.0`，核验可执行文件路径和 `uv --version`。隔离受管 Python 目录、uv 缓存和项目虚拟环境，排除外部 `VIRTUAL_ENV`、`PYTHONPATH` 和用户级包的影响。
2. 用已核验的 uv 执行 `uv python install 3.12.14`。通过 `uv python find --system --managed-python --no-python-downloads 3.12.14` 定位基础解释器，确认路径属于本次受管目录。下载清单中有该版本或系统 Python 版本相同均不足以证明安装成功。
3. 有 `uv.lock` 时以该解释器绝对路径作为 `--python` 参数执行 `uv sync --locked --no-python-downloads`。项目要求的锁文件缺失时直接失败。应用与维护工具按各自的锁文件分别验证。
4. 在实际运行进程核对 `sys.executable`、`sys.base_prefix`、`sys.version_info` 和架构。虚拟环境入口应位于项目环境，基础路径应与受管解释器一致。仅执行当前层的测试，在仅有运行依赖的环境验证真实导入、原生扩展和入口行为。

## 按维护风险选择交付方式

维护 L1 随整包保留原运行条件，维护 L2 在独立版本目录准备依赖并验证回切，维护 L3 另验自包含独立工具和迁移恢复。在实际运行路径准备并验证受隔离的环境。切回时检查解释器、`sys.prefix`、模块和资源路径。不得把复制 `.venv` 到新路径当作可靠恢复。

普通成员操作指南只列获准入口、可观察结果和求助方式。维护者技术说明记录受支持环境、实际路径、锁定依据和离线恢复方法。复用企业已批准的工具，按影响范围隔离依赖，避免把安装或排障命令交给业务人员。

## 固定版本维护与离线恢复

仅在维护 L3 或实际交付独立工具时，另验其自包含能力和应用损坏时的独立启动。应用的依赖恢复与工具自身运行分开验证。按[固定版本维护要求](../engineering-practices/guide.md#固定版本免-api-维护与离线恢复机制)检查下载器、包管理器、安装脚本和子进程，确认固定版本操作对 GitHub REST 和 GraphQL 均为零请求。发布时处理会隐式访问 API 的依赖，禁止让成员端临时解析发行信息。

Python HTTP 客户端的记录只覆盖已接入的调用。若通过 `subprocess` 调用 uv 或 Git，核对实际可执行路径、参数、包源和子进程继承的代理设置。检查 uv 是否会获取解释器或补齐依赖。按[网络风险分级](../engineering-practices/guide.md#风险分级的网络行为验收机制)在相关链路变化时补验代理失效和受限出站行为。断网恢复时复核本地材料与失败分支，缺件须停止，禁止在线补齐。专项取证按风险选择，常规发布无需 ETW。

保留经验证且在原路径可用的原版环境，或保存与原锁、解释器、平台和 ABI 匹配的本地 wheel 等完整离线输入。不要假设复制到其他路径的 `.venv` 可用。确需重建时，使用已批准的解释器和本地依赖，禁止访问包索引、Git 源或下载解释器。使用 uv 时结合已验证的离线模式与禁用解释器下载设置，单用 `--locked` 或 `--no-python-downloads` 无法保证断网恢复。核对实际解释器、模块及动态库来源，复跑本地入口。

切换前验证原版可恢复。验收时隔离普通缓存、断开外网并破坏测试副本的现用依赖，保留已核验的独立恢复材料。验证回退无隐式下载，恢复后与原锁或发行清单相符。必要的企业运行时缺失或已撤销时停止并联系 IT，禁止静默降级或改用全局替代品。

## 企业版 Python

遵循[企业标准运行环境](../engineering-practices/guide.md#企业标准运行环境)。企业 Python 统一由 IT 通过 uv 安装、更新和退役。采用 uv `0.14.0` 时核实其内置下载清单、目标架构与受管构建来源。该版本是默认选型，不作为所有项目运行时的统一下限。现行基线为 `3.12.14`，其他精确版本由 IT 另行验证并通过 uv 管理。确认部署和执行账号使用相同的受管解释器目录，核对项目环境的 `sys.base_prefix`、实际路径和补丁版本。开发、构建、发布与 CI 的 uv 精确锁定。企业设备上的 uv 按实测兼容范围、锁格式和所用参数检测，无需与 CI 同版。

- 使用经核验的解释器路径，自动依据 `uv.lock` 或已有等效锁准备项目专属虚拟环境。调用 uv 时预检与执行使用同一获准路径。禁止另装 uv、写入系统包目录或依赖临时缓存恢复旧版。
- 项目不得隐式获取解释器。使用目标版本实测支持的 [`--no-python-downloads`](https://docs.astral.sh/uv/concepts/python-versions/) 或等效受控配置，覆盖预检和执行。查找基础解释器时可配合 `--managed-python` 和精确版本，避免选到其他来源的 Python。该选项仅限制 Python 下载，依赖来源和断网条件另行核验。若不能落实限制或找不到批准的解释器，停止并联系 IT。
- 日常调用优先直接使用已准备的虚拟环境入口。IT 更新工具后复核解释器、模块及原生扩展兼容性，不静默换用系统默认 Python。
- 按[长期安全更新策略](../engineering-practices/guide.md#长期安全更新策略)分别评估 CPython、uv 和锁定依赖。升级解释器补丁时核对 `.python-version`、项目支持范围和构建输入，按需更新锁文件并在隔离环境重建验证。仅更新 uv 时验证锁格式与实际安装参数。不得为回退绕过精确版本约束，原版仅支持已撤销解释器时停止并协调修复。

## 自包含交付

按[私有运行环境管理](../engineering-practices/guide.md#私有运行环境管理)构建自包含应用及所选的独立维护工具。发布端从各自的锁定依赖生成可迁移的运行目录或可执行文件，包含匹配的解释器、标准库、运行依赖、原生扩展与数据文件。不得直接复制依赖开发机路径的 `.venv`。仅在自包含应用实际运行确需 uv 时随包提供已核验的私有副本，不作为企业版缺少 uv 时的自动替代。

在目标安装路径从不同工作目录启动，验证动态导入、扩展库、证书与资源查找。隔离 `PYTHONPATH`、用户级 site-packages 和外部虚拟环境。删除测试实例的应用运行目录后，按本级方案验证恢复，交付独立工具时另验其启动和恢复能力。

## 用户环境的 uv 预检

遵循[工具链分层版本管理](../engineering-practices/guide.md#工具链分层版本管理)。项目 Python 按选定补丁版本运行，`uv.lock` 精确锁定项目依赖。CI/CD 使用固定版本的 uv。以下预检仅适用于需要外部 uv 的非自包含渠道。安装器和维护工具须记录实际调用的 uv 路径与版本，预检和执行使用同一可执行文件。

以下为预检逻辑示例。两个版本值须用可靠的版本解析器转换为可比较对象，禁止按字符串排序。`MINIMUM_SUPPORTED_UV` 取自该项目已验证的兼容矩阵。检测函数由项目实现，使用当前操作实际需要的锁文件和参数。

```python
if uv_version < MINIMUM_SUPPORTED_UV:
    raise MaintenanceError("UV_VERSION_TOO_OLD")
if not supports_lock_format(uv_path, lock_file):
    raise MaintenanceError("UV_LOCK_FORMAT_UNSUPPORTED")
if not supports_commands(uv_path, required_commands):
    raise MaintenanceError("UV_COMMAND_UNSUPPORTED")
```

- 先处理工具缺失、版本解析失败或有依据的版本排除项。无法判断时说明未验证原因，不误报为版本过低。
- 核对目标 `uv.lock` 的格式与修订及实际选项。例如安装用 `uv sync --locked --no-dev`，有额外依赖时检查 `--extra`，启动用 `uv --directory … run --no-sync`。按实际路径取舍。帮助文本只能辅助检查参数，锁格式和组合行为要用隔离副本实测，禁止在用户目录试写或重新生成锁文件。
- 企业版不兼容时停止并报告实际路径与能力差距，交由维护者或 IT 修复。独立维护工具自身不依赖企业 Python 或 uv，须验证企业工具不可用时仍能诊断和安全恢复。

## 命名、格式与函数

- 以 PEP 8 为基础，项目内部一致性优先；模块、函数、变量用 snake_case，类用 PascalCase，常量用大写下划线。
- 新项目由 Ruff 统一格式，默认行宽 88；这是团队选择，不是 Python 强制要求，既有 100 等配置可保留。仅调整格式时不改变公共接口或协议字段。
- 函数保持单一职责，不机械限制行数。公开接口用 docstring 说明参数、返回值、异常及副作用；注释解释原因，文档风格在项目内统一。
- 禁止可变默认参数意外共享状态；避免导入时执行网络请求、修改配置或发起业务调用。

## 类型与数据结构

- 公开接口和关键数据边界提供类型标注，新项目 Pyright 默认 strict。已有项目可按路径逐步严格化，明确覆盖范围、遗留问题及迁移计划。
- 限制 Any 和类型忽略；必要例外注明原因并局限到最小边界，禁止批量排除业务代码以制造通过。第三方缺失类型时优先补充 stub 或适配边界，不能用 cast 冒充运行时验证。
- 外部 JSON、文件、环境变量和工具参数仍执行运行时校验。类型检查通过不保证外部数据合法。
- 按用途选择普通类、dataclass、TypedDict 或其他适当结构，不强制依赖 Pydantic。TypedDict 描述字典形状，不自动进行运行时校验。

## 异常、日志和资源

- 捕获能处理的具体异常，转换异常时保留异常链；禁止裸 except 或空 except 静默吞错。边界兜底必须报告失败并保留脱敏诊断。
- 日志不包含密钥或私有载荷，遵守宿主及脚本的输出通道契约。
- 文件明确编码（文本默认 UTF-8）和路径基准，优先 pathlib 与上下文管理器；不依赖调用方工作目录定位资源或配置。
- 仅在有并发或 I/O 需要时采用异步；避免阻塞事件循环。按实际库选择异步接口或受控线程转移，明确超时、取消、任务和资源清理；不要吞掉取消或将其视为外部操作已撤销。

## 配置与实际检查

将 Ruff 和 Pyright 纳入锁定开发工具；检查前先安装开发依赖。Pyright 安装渠道按项目选择并锁定：如采用 Python 分发包装器，须核对其对应上游版本及 Node 运行依赖；编辑器与 CI 使用同一配置和目标环境。不因工具缺失而在检查阶段临时下载未锁定版本。
以下为新项目采用 uv 管理检查入口时的示例；既有项目使用已验证的等效入口。测试命令须按实际 pytest、unittest 等配置另行填写，不能把占位命令当成已执行。

```powershell
uv sync --locked
if ($LASTEXITCODE -ne 0) { throw '开发依赖安装失败。' }
uv run --no-sync ruff format --check .
if ($LASTEXITCODE -ne 0) { throw '格式检查失败。' }
uv run --no-sync ruff check .
if ($LASTEXITCODE -ne 0) { throw 'Lint 检查失败。' }
uv run --no-sync pyright
if ($LASTEXITCODE -ne 0) { throw '类型检查失败。' }
```

适用的 `pyproject.toml` 片段如下；合并到已有配置，不覆盖其他内容。若存在 `pyrightconfig.json`，明确唯一生效配置，避免双份设置漂移。检查范围覆盖实际源码、脚本及测试，按项目布局声明，不填不存在的目录。

```toml
[tool.ruff]
line-length = 88
target-version = "py312"

[tool.pyright]
typeCheckingMode = "strict"
pythonVersion = "3.12"
venvPath = "."
venv = ".venv"
```

其他显式 Python 版本同步调整 target-version、pythonVersion 和 CI；平台按实际支持范围验证，不把本机 Windows 结果推广为所有平台。分别报告格式、lint、类型、测试及集成检查结果，未执行项明确列出。

## 核对来源

- [PEP 8](https://peps.python.org/pep-0008/)：命名、格式与项目一致性。
- [Ruff](https://docs.astral.sh/ruff/)：格式及 lint 配置。
- [Pyright 配置](https://github.com/microsoft/pyright/blob/main/docs/configuration.md)：严格模式、语言版本及环境。
- [Python 类型规范](https://typing.python.org/en/latest/spec/index.html)：静态类型与运行时行为的边界。

## 本类型集成要求

MCP Python 实现 SHALL 保持协议 stdout 纯净、日志写 stderr，校验 SDK 边界类型并按协议映射错误。 使用适用异步接口或受控隔离，验证错误、取消和资源释放，不把普通日志写入协议通道。

## Windows 发行与执行

[Windows 安装 EXE](../engineering-practices/guide.md#windows-单文件安装与独立维护程序交付规范)应能双击启动，不让成员进入终端。可直接封装已有 Python 维护逻辑或由引导程序调用已核验的私有引擎。核对解包位置、实际解释器、动态导入、资源和 DLL 来源。移除临时解包目录后从保留入口重启，确保恢复无需原应用的 `.venv`、系统 Python 或 uv。企业版应用按既有基线准备隔离环境。

默认按[轻量内部分发](../engineering-practices/guide.md#轻量级内部分发与非集中管理终端兼容机制)在独立工作站复用兼容环境。采用标准环境时，获授权的维护者可按上述 IT 职责逐台准备。核实 Host 使用项目虚拟环境的解释器，检查用户目录差异和 `uv.lock` 对应的依赖。不要把维护者账号下安装的 Python 当作员工可用的证据。只在实际使用集中管理时追加受管路径和策略验证。

按实际调用核对 `sys.executable`、虚拟环境归属及原生模块加载路径。直接调用批准的解释器无需先执行 `Activate.ps1`。若交付流程依赖该脚本或其他 PowerShell 启动器，须验证其签名要求与有效策略。冻结为 EXE 时检查最终文件及实际释放和加载的组件，不能只测试源代码。

按[工程指南](../engineering-practices/guide.md#windows-发行信任与执行兼容性规范)核验冻结包与锁定依赖，无需逐个签署普通 `.py` 文件。实际分发的原生文件和维护入口单独判断签名要求。保留下载标记观测、实际命令路径和脱敏错误，复验更新及离线回退后的入口。开发机运行成功不能证明成员端可用。

## 分层验证与成本控制

先查看 pytest 收集与各组耗时。纯逻辑使用本地夹具，组件用受控替身，第三层验证实际入口、依赖及适用协议。复用同一作业内已验证的环境前确认测试不会污染后续用例。涉及原生扩展、存储迁移或并发写入时补齐实际支持的组合和恢复用例。 对照[CI 耗时优化目标](../engineering-practices/guide.md#ci-耗时优化目标)比较同类运行，缓存命中不能替代冷启动或隔离复现证据。

## 外部接口与证据测试

Python 在解析边界显式区分字段缺失、`None`、空数组、类型错误和调用异常。需要区分缺失时用哨兵值。不要用 `payload.get("pull_requests") or []` 掩盖错误，禁止以单元素解包认定历史归属。使用参数化测试或 `subTest` 回放脱敏输入。 从规范和独立样本先写预期，保持必要事实不变时改动辅助字段，再单独破坏来源、身份、时序或摘要。对照[回放矩阵](../engineering-practices/guide.md#第三层历史证据回放)确认两类错误均能被发现。发布端取证不向成员端引入 GitHub API 依赖。
