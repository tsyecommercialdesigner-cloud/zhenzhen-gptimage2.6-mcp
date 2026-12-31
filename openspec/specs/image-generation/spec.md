# image-generation Specification

## Purpose

提供统一的同步图像生成行为，使六个目标模型通过 Generations、Flux 格式或 Chat 接口使用，同时明确尺寸路由、参考图输入及不同接口的限制。

## Requirements

### Requirement: 通道与请求校验
系统 SHALL 对 aiT8starOrg 六个 2.6 型号默认使用 Generations，选型优先级为 Generations、Flux、Chat，失败不自动切换。普通生成 prompt 与 template_code 恰选一个，拆层按专用契约执行。

#### Scenario: 默认生成
- **WHEN** 旧版调用者提交有效请求但省略 channel 和执行模式
- **THEN** 使用 Generations 同步生成，返回任务状态与结果

#### Scenario: Flux 带参考图
- **WHEN** Flux 请求包含参考图
- **THEN** 发送前拒绝，不静默丢弃参考图

### Requirement: 尺寸与型号路由
系统 SHALL 对 aiT8starOrg 原有静态 Generations/Flux 请求要求 1–4096 的整数宽高，按长边 ≤1024、≤2048、≤4096 在选定系列内路由基础、2k、4k 型号；显式型号必须一致。SVG/GIF 按其格式请求规则允许 auto 和比例。

#### Scenario: 路由到 2k
- **WHEN** flare 请求宽高为 2048×1024
- **THEN** 型号固定为 gpt-image-2.6-flare-2k，重试不改变型号

### Requirement: Chat 不定制尺寸
系统 SHALL 对 Chat 拒绝 width/height、不发送 size，并在能力说明及结果 warnings 提示尺寸不可定制；无显式型号时选择系列基础型号。

#### Scenario: Chat 返回不同尺寸
- **WHEN** Chat 返回有效图片
- **THEN** 保存实际尺寸，不因型号名暗示的尺寸不同判定失败，不自动缩放原图

### Requirement: 参数映射和同步响应
系统 SHALL 对 aiT8starOrg 保留 Generations、Flux 和 Chat 原有支持组合及同步默认，前两者使用 /v1/images/generations，Chat 使用 /v1/chat/completions，不自动跨通道切换。旧静态请求保持已验证参数映射，Generations 参考图使用 PNG data URL，Chat 使用 text/image_url 且 stream=false。

#### Scenario: 解析 Chat 结果
- **WHEN** message.content 包含 Markdown 图片和相同下载链接
- **THEN** 提取并去重图片目标，普通文本不作为图片成功结果

#### Scenario: 原有同步通道
- **WHEN** 旧请求未选择新通道和输出格式
- **THEN** 保持原有默认行为和同步接口请求

### Requirement: GIF 异步生成
系统 SHALL 对 aiT8starOrg 提供已验证的 flare 基础型号 GIF 显式异步模式，并在提交后持久化远程任务 ID 后查询结果；其他未经验证的异步组合在提交前拒绝。

#### Scenario: 同步默认
- **WHEN** 旧版 T8 调用者不指定执行模式
- **THEN** 使用原有同步路径和旧幂等行为

### Requirement: SVG 与 GIF 请求
系统 SHALL 对 aiT8starOrg 提供显式 SVG、GIF 文生图输出格式，并在提交前验证型号、尺寸、帧参数和 SVG 绘制模型；未确认的组合明确拒绝。比例使用 `aspect_ratio`，auto 不发送尺寸字段，像素尺寸使用可选 `size`；供应商可能将 `size` 转换为比例。

#### Scenario: SVG 绘制模型
- **WHEN** 请求 T8 SVG 生图且所选通道支持该参数组合
- **THEN** 使用已配置的 SVG 绘制模型、单图数量和供应商格式参数

#### Scenario: SVG 型号限制
- **WHEN** 请求 T8 SVG 且路由结果不是已验证的 `gpt-image-2.6-flare` 基础型号
- **THEN** 提交前拒绝并说明目前仅开放已验证的 Flare 型号，不自动切换型号

#### Scenario: GIF 带参考图
- **WHEN** GIF 请求包含参考图且所选通道未确认支持该组合
- **THEN** 在远程提交前明确拒绝，不丢弃参考图

#### Scenario: 不支持的格式和接口组合
- **WHEN** 请求的格式和通道组合未经支持
- **THEN** 提交前返回明确错误，不静默降级为静态图片

#### Scenario: SVG 与 GIF 仅支持文本
- **WHEN** T8 SVG 或 GIF 请求包含参考图、蒙版或标注层
- **THEN** 提交前拒绝，不忽略输入

#### Scenario: 供应商 GIF 拼图尺寸超限
- **WHEN** 已确认适用该拼图规则的通道收到 4 帧、1024×1024 单帧 GIF 请求
- **THEN** 提交前拒绝，并提示缩小单帧或减少帧数

#### Scenario: 供应商 SVG 画布面积不足
- **WHEN** 已确认适用该画布规则的通道收到 512×512 的 SVG 请求
- **THEN** 提交前拒绝，并说明画布面积低于最低要求

### Requirement: 凭据来源隔离
系统 SHALL 为 apiSeedanceNz 使用 ZHENZHEN_IMAGE_API_KEY，为 aiT8starOrg 使用 ZHENZHEN_GPTIMAGEGEN_API_KEY。逐字段按指定配置目录 .env、进程、Windows 用户级环境读取。仅缺失才回退。已定义空白、非法、重复或文件不可读、解析失败时明确失败，不向父目录搜索，不借用另一服务、Host 或低优先级密钥。可归属单服务的错误仅阻断该服务远程操作，仍可本地查询与导出。禁止记录或持久化明文密钥。

#### Scenario: 本地配置缺失
- **WHEN** .env 和进程均未定义该字段且用户环境有密钥
- **THEN** 使用该值认证，日志和任务记录不含密钥

#### Scenario: 文件字段为空
- **WHEN** .env 已定义目标字段但值为空或空白，且进程或用户环境存在密钥
- **THEN** 返回配置错误，不回退或发送请求

#### Scenario: 进程字段为空
- **WHEN** .env 中目标字段缺失而进程环境已定义空值，且用户环境存在密钥
- **THEN** 返回配置错误，不回退到用户环境

#### Scenario: 目标字段重复或文件不可解析
- **WHEN** .env 重复定义目标字段或无法读取、解析
- **THEN** 返回脱敏配置错误，不使用环境中的密钥

### Requirement: 新请求的模型归属
系统 SHALL 支持 apiSeedanceNz 四系列 17 个完整型号和 aiT8starOrg 原有六个型号。新请求依次按显式 provider、唯一完整 model、配置默认服务（初始 apiSeedanceNz）路由。禁止自动切换服务、通道、型号或价格档位。

#### Scenario: 缺省型号
- **WHEN** 没有 model 且目标服务未配置默认型号
- **THEN** 要求选择完整型号并返回合法候选，不猜测收费型号

#### Scenario: 归属冲突
- **WHEN** 显式服务与型号或旧专用字段冲突
- **THEN** 报冲突并定位字段，未知型号直接拒绝，缺少对应密钥不改投

#### Scenario: 旧调用
- **WHEN** 仅有旧 family、explicit_model 或 t8-star 标识
- **THEN** 沿用原 T8 尺寸、通道和执行语义，不受新默认服务影响

### Requirement: Seedance 分支参数与交付
系统 SHALL 按完整型号、操作与格式选择契约，保持省略与 auto 的差别。通过 POST /v1/image/generations 提交和 GET /v1/image/generations/{task_id} 查询。禁止把 T8 的宽高推导规则套用到新型号。

#### Scenario: 分辨率映射
- **WHEN** 请求适用档位
- **THEN** G 2.5 与 G 2.6 官方静态分支使用顶层小写 resolution，G 2.6 低价和 NB2 使用 metadata.resolution 小写，NB3 绘图顶层及拆层 metadata 内使用大写。精确尺寸优先时报告 RESOLUTION_IGNORED

#### Scenario: 参考上限
- **WHEN** 提交超过分支上限的输入
- **THEN** G 2.5 官方最多 16 张、低价 15 张，G 2.6 可用分支最多 16 张，NB2 和 NB3 普通最多 14 张，超限明确拒绝

#### Scenario: 拆层
- **WHEN** 选择任一 NB3 拆层型号
- **THEN** 恰需一张参考图，提示词可省略，层数和逐层描述互斥，支持 3–6 层、默认 4 层，默认 2K，拒绝 8K 拆层

#### Scenario: 普通多图
- **WHEN** 请求 n 大于一且该型号格式尚无完整结果列表证据
- **THEN** 提交前说明限制，禁止静默降到一张、拆成多个收费任务或借用拆层结构

### Requirement: 型号特有格式
系统 SHALL 按分支约束校验尺寸、质量、压缩、背景、输出及帧参数，拒绝不支持的组合。

#### Scenario: 官方 GIF 或 SVG
- **WHEN** 使用 G 2.6 官方型号
- **THEN** 仅接受文字；GIF 默认每帧 512×512、9 帧、200ms，校验 2–16 帧、最小 20ms、10ms 步长和适用拼图约束；SVG 需要 svg.model=gpt-5.4-mini，不将其当作顶层型号

#### Scenario: 低价 GIF
- **WHEN** 选择 G 2.6 低价 GIF 并附参考图
- **THEN** 在上传、估价、生成前拒绝 references，不静默删除。纯文字 GIF 限定 1k，拒绝帧参数，静态编辑不受影响

#### Scenario: 静态压缩
- **WHEN** JPEG 要求透明背景或 PNG 要求有损压缩参数
- **THEN** 发送前指出不兼容字段，不静默转码

#### Scenario: 两轮双图白名单
- **WHEN** 请求 apiSeedanceNz 双图
- **THEN** 仅开放 apiSeedanceNz 五组 n=2、1k 纯文生图。G 2.5 Flare 和 Sunburst 用 low，G 2.6 Flare 和 Sunburst 用 medium，均指定 1:1、png。zhenzhen-image-nb-2-lite 仅限 16:9，不传格式和质量，出站用 metadata.resolution。禁止参考图、增强和额外绘图控制。发现、估价和生成共用条件，不拆单
