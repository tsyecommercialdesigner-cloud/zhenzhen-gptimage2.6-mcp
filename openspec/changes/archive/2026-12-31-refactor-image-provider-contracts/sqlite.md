# P2 SQLite 与兼容

## 3.35 授权字段回审

v4 的 image_acceptance_records 和 static_size_candidates 只确认尺寸，closure_records 只记结案，recovery_exports 只记已导出原件。后台 _recovery_plans 在进程内。slot_release_records 只记录已释放名额。以上均不能表示未发出任务的待确认、分项授权与一次性消费。

确认增加 authorization_plans。逻辑样本见 [resume.json](../../../../tests/fixtures/contracts/resume.json)。subject 映射到 task_id 或 batch_id。保留 schema_version、plan_id、action、provider、model、task_version、request_digest、assets_json、generation_count、max_amount、currency、credential_identity、expires_at、approved_at、consumed_at，另记 rejected_at。批准和消费分别判定，不用审批结果替代发送证据。旧凭据身份未知时禁止绑定当前账户，可信原件的本地读取和导出不需要账户。

## v5 迁移定稿

[DDL](../../../../src/zhenzhen_imagegen/repository/schema_v5.sql) 和 [迁移入口](../../../../src/zhenzhen_imagegen/repository/migration.py) 保留四份历史脚本。21 张旧表中重建 tasks、attempts、remote_tasks、reference_assets、image_artifacts，扩展 task_events、pending_image_artifacts，原样保留 14 张。新增授权、费用、预算、上传缓存、上传关联、结果清单和释放记录共七张，含迁移记录共 28 张。

共享后台持有目录锁后执行只读预检。旧版排队、退避或尚未对账的提交阻止切换。不会推断缺失的旧凭据身份。SQLite backup API 包含 WAL 已提交事实，备份目录附随机标识防止碰撞。逐版本在独立事务中对比原字段、校验和、结构、外键和完整性。旧库缺件单列。未提交失败回滚本步，已提交则重启核验。恢复须先确认备份摘要，在内存重放迁移后对比现库业务事实和原件清单，只向不存在的新目录还原；发生差异或不能核实即保留现场。

## 离线验收与交接

| 任务 | 证据和边界 |
|---|---|
| 3.1、3.8、3.26–3.32、3.37–3.38 | [迁移矩阵](../../../../tests/contract/test_v5_migration.py) 覆盖空库、v1–v4、v5、四阶段中断、未来版本和损坏库。另测磁盘不足、错误校验和、损坏备份、锁竞争与跨版本拒绝。维护还原使用隔离的旧仓储源码、锁文件、合成配置、SQLite 及真实格式 PNG，未升级成员安装。 |
| 3.2、3.4、3.6–3.7、3.9、3.12–3.16、3.23–3.24、3.36 | [事务矩阵](../../../../tests/contract/test_sql_state.py) 及迁移矩阵验证同键竞争、三个客户端共享 worker、旧摘要重放、远端身份、限额、查询计划和九项操作失败回滚。混合失败与结案且无成果按 failed 汇总，未知或待恢复优先。 |
| 3.3、3.11、3.17–3.18、3.33–3.35 | [字段核对](../../../../tests/contract/test_sql_authorization.py) 与事务矩阵。Windows 当前用户 DPAPI 实测，跨用户、换设备、保护不可用为故障模拟。上传使用本地替身。回执仅允许补登同一尝试，保护或存储失败暂停提交并报告风险。 |
| 3.5、3.13、3.19、3.22 | 分币种按任务去重，分别返回实扣、退款、增强费用及未知数。过期、凭据轮换和版本变化不能消费原授权。仅结案不释放未决占用。 |
| 3.10、3.20–3.21、3.25 | 验证受管路径与摘要、静态尺寸警告、四图和六层、候选拦截、历史候选找回及中断补登记。使用合成文件与已校验元数据，真实解码和内容安全由第 6 组继续验收。 |

运行 Python 3.12 隔离环境下的定向 pytest，205 项通过，退出码 0。复验用例为

```powershell
uv run --no-sync python -m pytest -q tests/contract/test_sql_authorization.py tests/contract/test_sql_state.py tests/contract/test_v5_migration.py tests/contract/test_authorization_record.py tests/contract/test_contract_replay.py tests/unit/test_architecture.py tests/unit/test_offline_collection.py tests/test_backend_ownership.py tests/test_startup_lock.py tests/test_startup_coordinator.py tests/test_database.py tests/test_repository_tasks.py tests/test_ci_policy.py tests/contract/test_planning.py tests/test_shared_launch.py
```

Ruff check 和 format --check、Pyright、uv lock --offline --check、uv sync --locked --offline、uv build --offline 与 scripts/ci/packages.py inspect 通过。第三层脚本已接入，未运行远端 CI。没有上传、生成、真实扣费、生产库操作或 Desktop 联调。旧入口仍服务 v4，v5 由新装配入口持锁打开。后台进程竞争使用隔离旧入口，双 Provider 的 WMI 白名单使用模拟 COM，版本握手按独立契约验证。第 4、5、7 组继续接入真实 Provider、调度和 IPC，维护交付按后续任务验证。
