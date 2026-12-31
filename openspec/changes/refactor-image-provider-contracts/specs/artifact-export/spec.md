# Spec Delta

## ADDED Requirements

### Requirement: 多件原件导出
系统 SHALL 允许 export_images 导出同任务多图或图层，export_artifacts 按输入顺序导出 1–120 个显式指定任务、索引和文件名的原件，保留索引空位，报告逐件结果与缺件。

#### Scenario: 目录与可见性
- **WHEN** 目标为自选本机合法目录
- **THEN** 可安全创建缺失目录，分别报告实际落盘和 Host 可见性，不能用预览或未确认的结案文件代替已登记原件

#### Scenario: 同名竞争
- **WHEN** 目标已存在或发布时遇到竞争
- **THEN** 安全核验普通文件，内容相同返回 already_exists 和复用标识，内容不同返回 DESTINATION_CONFLICT，不覆盖；磁盘满停止后续导出并保留已完成副本

#### Scenario: 路径越界
- **WHEN** 目标是 UNC、受管内部目录、设备、重解析路径或单件名含父目录跳转
- **THEN** 拒绝不安全写入，绝不将外部副本纳入运行数据清理

## MODIFIED Requirements

### Requirement: 原件导出
系统 SHALL 支持以任务 ID 和图片索引将已登记的可用原件导出至用户指定的服务器本机绝对路径，返回目标路径、格式、字节数及摘要，不触发生成或改变原件。

#### Scenario: 导出 GIF 或 SVG
- **WHEN** 用户请求导出已保存的 GIF 或 SVG
- **THEN** 目标文件字节与原件一致，动画或矢量内容保持不变

#### Scenario: 目标已存在
- **WHEN** 目标文件已存在
- **THEN** 不覆盖；若安全核验内容相同则复用，若内容不同则报告冲突，无法安全核实时拒绝
