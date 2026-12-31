# 第 6 组原件与资源离线验收

## 范围

本轮在 Windows 隔离目录使用 v5 SQLite、合成文件、受控时钟和 HTTP 替身。没有使用正式数据、上传真实素材或向供应商提交生成。沿用 [P3 调度验收](scheduling.md) 的 474 项测试，增加 [P4 原件专项](../../../../tests/contract/test_artifact_pipeline.py) 63 项。按现有迁移顺序，开发包通过 [后台装配](../../../../src/zhenzhen_imagegen/bootstrap/composition.py) 使用真实文件实现，旧安装入口和正式版本未切换。

## 证据

| 任务 | 核对结果 |
|---|---|
| 6.8–6.12、6.2 | 五种预算分开校验。并发接纳在 SQLite 写事务内核对整批新增项，复用不重复占用。重启按未完成任务、已登记项、暂存和素材快照重算，保留 2 GiB。外部占满后仅恢复取件。六类限制分别核对提交前和取件阶段。 |
| 6.9、6.11 | 20 项队列、6 个生成名额、3 个下载、1 个解码。下载按 256 KiB 分块，检查无长度和错误长度，按实收字节限制。16 个本地 PNG 和无参考图的混合批次在替身中产生 16 次上传、2 次提交。另测 32000 个多字节字符、模板展开、转义 JSON、直链未知、编辑层累计量及 T8 独立预算。 |
| 6.1、6.6、6.18–6.21、6.23 | D05 请求 800×1024，实际 796×1024，差值 −4、0。成功并原样导出，摘要相同。验证 1% 比例边界、实测格式、调色板、空层、帧数和时长、GIF 严格确认及 SVG 安全边界。旧码按同义表读取。 |
| 6.4、6.5、6.13–6.15 | 两种 NB3 拆层型号各测 3–6 层。六层缺索引 2、4 后只补缺件。另用 test_replay_order 组合四件已登记、一件已发布未登记、一件完整未验，禁用下载后补齐，生成及 HTTP 调用计数均为零。归属不明文件保留。中断仅重取未完成文件，不发送 Range。 |
| 6.7、6.15、6.16 | 本地证据优先，受保护正文、有效链接、原 ID 查询依次兜底。模拟 403 后用原 ID 取回新地址，共提交 1 次、查询 2 次。复用 test_crash 的原子发布断点。危险 SVG、摘要冲突隔离并记录脱敏事件，容量耗尽不淘汰旧证据。回收仅处理到期密文、完成交付的结果来源和确认无依赖的快照。 |
| 6.17、6.29 | 沿用本变更 [清理增量规范](specs/artifact-retention/spec.md)。默认关闭，严格超过 90 天才符合自动清理。普通原件按件，拆层按完成时间，保留十件时两组六层实际保留十二件。单层另行确认。验证撤权、并行导出、清理互斥、跳过恢复任务和不触及工作区副本。 |
| 6.3、6.24–6.28、6.30、6.31 | 三个导出入口验证原件和副本、跨任务映射、补后缀重名、120/121 边界、中文、重解析属性模拟、硬链接、UNC、非本机路径、权限、竞争、空间不足与中断。相同内容可复用，冲突不覆盖。结案原件须核对摘要和专门授权，复制前后任务记录相同。file_verified 和 host_access_verified 分开。 |

## 资源测量

test_8k 在 Windows 进程读取 PeakWorkingSetSize。使用合成 RGBA PNG，覆盖 8192×8192、16384×2048、2048×16384，执行检查、缩略、按摘要导出和复开。初次进程峰值增量 860196864 字节。直接读取已有 Alpha 通道后，专项复测基线 100618240 字节，峰值 931770368 字节，增量约 793 MiB。解码期间事件循环可推进。峰值包含合成和复开，受进程此前分配影响，不能单独归因于解码。保留单解码和现行资源初值。独立后台、接入进程及低压缩率组合测量仍属 8.8。

## 6.22 三端预览

透明缩略图、GIF 首帧提示、可选 SVG 渲染回调与无渲染器回退、关闭预览、默认与指定索引、全组元数据、单个 ImageContent 和编码预算均已离线核对。三个 Desktop 的实际会话、原件摘要及打开限制见[第 7 组验收记录](desktop.md)。

## 复验

以下定向回归通过 537 项，FastMCP 依赖出现两条 Authlib 弃用提醒。Ruff 检查、格式、Pyright、离线锁检查、离线构建及包检查通过。未运行发布全量验收。

```powershell
python -m pytest -p no:cacheprovider -q --tb=short tests/contract/test_provider_transport.py tests/contract/test_network_policy.py tests/contract/test_provider_ports.py tests/contract/test_planning.py tests/contract/test_provider_baseline.py tests/contract/test_contract_diff.py tests/contract/test_wire_roundtrip.py tests/contract/test_contract_replay.py tests/contract/test_sql_state.py tests/contract/test_v5_migration.py tests/unit/test_architecture.py tests/unit/test_offline_collection.py tests/test_t8_star_provider.py tests/test_async_provider.py tests/test_new_image_formats.py tests/test_shared_launch.py tests/test_ci_policy.py tests/contract/test_scheduling.py tests/contract/test_sql_authorization.py tests/contract/test_artifact_pipeline.py
```
