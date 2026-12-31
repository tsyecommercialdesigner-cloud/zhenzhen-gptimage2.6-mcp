# Spec Delta

## MODIFIED Requirements

### Requirement: 能力与恢复说明
系统 SHALL 提供 capabilities 与 recovery-guide Resource，说明验证范围、双服务路由、仅适用于 aiT8starOrg 的 Generations → Flux → Chat 优先级及未知结果的处理路径。

#### Scenario: 选择 Chat
- **WHEN** Agent 读取能力说明并选择 Chat
- **THEN** 说明明确要求调用前提示用户尺寸不可定制，不将未验证组合标为已验证

### Requirement: 格式与验证说明
系统 SHALL 向 Host 说明 SVG/GIF 格式、动态原件与静态预览的区别、渠道限制及各组合的验证状态，不把供应商文档支持表述为本项目实测通过。

#### Scenario: 查询新格式能力
- **WHEN** Host 查询 SVG 或 GIF 能力
- **THEN** 说明 T8 和 G 2.6 全系列 GIF/SVG 的纯文字限制及各自真实验证范围，并说明 GIF 预览可能是静态首帧、原件保留动画及尺寸不符的处理方式，SVG 原件保留矢量内容

## ADDED Requirements

### Requirement: 资源与旧 URI
系统 SHALL 提供 imagegen:// 下的 capabilities、providers、models、prompt-guide、recovery-guide、tool-examples、cost-guide 和 models/{provider}/{model} 模板，保留 optimize_ecommerce_prompt。

#### Scenario: 旧资源查询
- **WHEN** Host 读取 gptimage:// 下的 capabilities、prompt-guide、recovery-guide 或 tool-guide
- **THEN** 前三者映射同名资源，tool-guide 映射 tool-examples，区分 Agent 本地优化和另需收费授权的供应商增强
