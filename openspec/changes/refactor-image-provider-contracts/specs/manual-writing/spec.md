## MODIFIED Requirements

### Requirement: 安装启动与凭据说明
手册 SHALL 说明 Windows 默认安装目录 `D:\MCP\zhenzhen-imagegen-mcp`、锁定依赖安装、日常启动、实际配置定位和密钥来源。仅在来源缺失时回退，空值、非法值、重复及文件读取或解析失败应报告错误。

#### Scenario: 空凭据字段
- **WHEN** 已定义的密钥字段为空且下级环境存在旧值
- **THEN** 文档说明配置报错，不使用旧值；成员可填写该字段或删除字段以启用回退

#### Scenario: 新装和旧安装并存
- **WHEN** 维护者准备新版安装与升级手册
- **THEN** 新装使用 `zhenzhen-imagegen-mcp`、`zhenzhen-imagegen` 和 `ZHENZHEN_IMAGE_API_KEY`，升级保留已有目录、Host 别名、旧命令、实际数据目录和 `ZHENZHEN_GPTIMAGEGEN_API_KEY`。区分候选与正式发布。
