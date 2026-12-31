# P6 故障、安全与诊断证据

对应 8.11–8.14。表中名称是 tests/contract 的 pytest 函数（省略 test_）。可在该目录以 -k 名称选择。层 3 为本机契约与集成，含仓储组件、非联网替身、独立文件及进程。层 2 另见单元与组件脚本。H 为[真实 Desktop 隔离会话](desktop.md)，不算第四层正式发布或现场复验。S 见[调度检查点](scheduling.md)，R 见[仓储](sqlite.md)，A 见[原件](artifacts.md)，N 见[适配器](providers.md)，D 见[Desktop](desktop.md)，P 见[本轮测量](p6.md)。数字是替身计数或断言，纯 SQL、文件与协议检查无生成路径。标有“部分”的项只认可列出的断言。

## 故障注入与重启

| 编号 | 层与用例 | 故障、动作与断言 | 证据及边界 |
|---|---|---|---|
| F01 | 3 failure_rollback、single | 入队写中断回滚，已提交未批准不发送，按键复用 | R、S C0，事务替身 |
| F02 | 3 additional_cuts | intent 提交后抛错，重启 unknown，尝试 1、生成 0 | S C2，不推测未送达 |
| F03 | 3 crash、drop_backend | 断流或子进程退出 73，无 ID 时生成 1、查询 0、占用 1 | S C3，保留对账风险 |
| F04 | 3 additional_cuts、receipt | 写 evidence 失败，保护回执后重启，生成、查、取各 1 | S C4、R，模拟库写失败 |
| F05 | 3 crash | 已存 ID 后停止，重启按原 ID 查 1、写 1、消费授权 1 | S C4 |
| F06 | 3 remote | 同账户重复 ID 事务拒绝，另一身份允许，错误尝试不可绑定 | R，直接 SQL |
| F07 | 3 poll、operator_quote_and_partial | 503 多轮查询，生成仍 1，不将查询当生成重试 | S，提交失败边界另见 unknown_submission |
| F08 | 3 stop_during_query | 查询中断、重启，生成 1、查 2、取 1 | S，不按等待结束重绘 |
| F09 | 3 refresh_once | 链接 403，只刷新一次，再取成功 | A，独立取件路径 |
| F10 | 3 disk_and_resume | 空间为 0 时阻断写入，恢复空间后续办 | A，部分，未实际填满磁盘 |
| F11 | 3 publication_cut | 文件发布后登记失败，重启核验补登，生成、查询、取件各 1 | S C7 |
| F12 | 3 approval_content_and_version、untrusted_group | 素材或候选内容变化，旧授权不可继续，不采信整组 | S、A |
| F13 | 3 late_poll_after_close | 对账在途时结案，迟到结果不能重开 closed | S，覆盖异步交错 |
| F14 | 3 revoke_and_shared_lock、race_and_redaction | 导出占锁与清理竞争，复核撤销，冲突目标保留 | A |
| F15 | 3 concurrent、race_and_confirmation | 四连接每次两个相同键，只建一条，复用 7，三路授权仅提交 1 | R、S |
| F16 | 3 stop_grace、crash | 停机在途保留已知 ID，无 ID 不盲发，超过宽限不启动新请求 | S C3–4 |
| F17 | 3 expired_and_disk | 单调钟偏移 90 秒阻断调度，过期任务不延长期限 | S，未调整系统钟 |
| F18 | 3 block、restore | 损坏或未知版本拒绝写入，验证备份后再恢复 | R，隔离库 |
| F19 | 3 revoke_and_shared_lock | 清理等待期间关闭开关，释放锁后停止新删除 | A |
| F20 | 3 ipc_controls、three_stdio、single | 旧连接失效，新客户端原键取同一 ID，重启查询不再提交 | D、P、S，分段验证 |

## 不变量

| 编号 | 层与用例 | 检查点 | 证据 |
|---|---|---|---|
| INV-01 | 3 concurrent | 唯一键与复用行数 | R、F15 |
| INV-02 | 3 admission_timeline | 身份应答后独立连接读到所有 ID，T2 早于 T3 | P |
| INV-03 | 3 additional_cuts | 写意图中断后无新生成，保留尝试 | S C2 |
| INV-04 | 3 crash | 未知不自动重发，消费一次 | S C3 |
| INV-05 | 3 three_stdio、closed | 读、恢复、预览及导出不增加提交 | P、A |
| INV-06 | 3 unknown_release、all_slot_states | 未决 6，独立释放后才有第七次，关闭仍计名额 | S、R |
| INV-07 | 3 safe_retry_restart | 重启后沿用已消耗次数，受总预算限制 | S |
| INV-08 | 3 remote、receipts | 头体冲突、跨尝试错绑不写错误身份 | R、N |
| INV-09 | 3 publication_cut、candidate | 登记前比对身份和文件摘要 | S C7、R |
| INV-10 | 3 release、approval_content_and_version | 授权动作、内容、版本和期限约束 | R、S |
| INV-11 | 3 retention、revoke_and_shared_lock | 清理只针对托管产物，撤销后不删 | A |
| INV-12 | 3 remote、late_poll_after_close | 旧 revision 拒绝，迟到结果不回退终态 | R、S |

## 安全

| 编号 | 层与用例 | 可核对断言 | 证据与范围 |
|---|---|---|---|
| SEC-01 | 3 credentials、creation | 独立客户端及凭据，不跨 Provider 发送 | N |
| SEC-02 | 3 no_key_offline、config_lifecycle | 缺凭据离线发现仍可用，不发网络请求、不代换服务 | D |
| SEC-03 | 3 credentials、approval_content_and_version | 身份变化拒绝复用旧授权，计数 0 | N、S |
| SEC-04 | 3 event_stream、offline_cli、security_and_diagnostics | 哨兵不进入 DEBUG、诊断或公开负载 | D |
| SEC-05 | 3 unavailable_log_and_disguised_reference、local | 文本伪装 PNG、敏感路径、硬链接被拒，异常不回显内容 | A、P |
| SEC-06 | 3+H ipc_controls、estimates | 拒绝不上传，授权与工具许可分开，三端确认路径有差异 | D，两端本机一次，Codex 原生及缓存 |
| SEC-07 | 3 local、security_and_diagnostics | 摘要变化拒绝复读，授权素材集合不可更换 | A、S |
| SEC-08 | 3 pinning、direct_links | 逐跳校验地址，重绑定、回环及不合法直链拦截 | N，未观测代理出口 |
| SEC-09 | 3 pinning | 取件及重定向不带 Authorization 或 Cookie | N |
| SEC-10 | 3 race_and_redaction、copy_faults | 目标抢占时保留异内容，不截断原件 | A |
| SEC-11 | 3 preflight、junction、local | 非法名、内部路径及重解析点拒绝 | A |
| SEC-12 | 3 real_graph、batch_confirm_and_slot | approved=true 不授权生成或结案 | D |
| SEC-13 | 3 release、security_and_diagnostics | 到期即无效，动作不可换用 | R |
| SEC-14 | 3 race_and_confirmation、approval_content_and_version | 并行恢复只有一个成功，重复批准失败，提交 1 | S，非三真实 Host 同时批准 |
| SEC-15 | 3+H ipc_controls | 旧令牌、身份和已消费挑战拒绝，DeepSeek 隔离实例切换 | D |
| SEC-16 | 3 retention、revoke_and_shared_lock | 清理计划不扩大到外部副本 | A，另见 INV-11 |
| SEC-17 | 3 restart_during_download、closed | 恢复只续下载或导出，生成保持 1 或无生成路径 | A、S |
| SEC-18 | 3 network_error、upload_error_scrub | 错误体和网络异常敏感哨兵不透出 | N |
| SEC-19 | 3 stop_during_query、ipc_controls | 断线后按原任务查，旧挑战不可复用 | D、S |
| SEC-20 | 3 wmi_boundary | WMI 异常不暴露哨兵，命令行无凭据，临时目录空，COM 释放 | D，注入失败而非修改系统服务 |

## 可观测性

| 编号 | 层与用例 | 可核对断言 | 证据与范围 |
|---|---|---|---|
| OBS-01 | 3 event_stream、three_stdio | 轮转前后逐行 JSON 解码 | D、P |
| OBS-02 | 3 three_stdio | at 为整数毫秒，事件、组件非空，模块由固定映射给出 | P，未证明每条代表事件均发出 |
| OBS-03 | 3 three_stdio、remote | 同一 task_id 关联调度提交、轮询、数据库记录及 MCP 查询日志 | R、P，不在网络日志写请求正文 |
| OBS-04 | 3 three_stdio | 两阶段均含 20 个任务、三个批次 | P |
| OBS-05 | 3 three_stdio | 共享后台三个客户端在满载时强制轮转，后续查询继续 | P，未在三真实 Desktop 触发日志轮转 |
| OBS-06 | 3 event_stream | 注册型号和状态集合逐个覆盖 | D，注入日志 |
| OBS-07 | 3+H d05、three_stdio | 尺寸不符时按原件成功交付，保留警告 | A、D，工具结果与日志级别分列 |
| OBS-08 | 3 crash、unknown_submission | 无响应为 unknown，不再提交 | S C3 |
| OBS-09 | 3 disk_and_resume、restart_during_download、poll | 下载次数独立，取件失败不改生成次数 | A、S |
| OBS-10 | 3 sql_failure_phase、additional_cuts、failure_rollback | 触发器拒绝入队时记录 repository / admission / ERROR，任务行数与网络请求为 0，异常哨兵不外泄 | S、R、P，回执和登记另以注入点核对 |
| OBS-11 | 3+H input_errors、wait_and_queries | 可执行纠正，等待超时沿用原 ID | D |
| OBS-12 | 3 remote、safe_retry_restart | 重开连接查事件，重启沿用尝试键与次数 | R、S |
| OBS-13 | 3 three_stdio | 轮转后全部成功，原 ID 仍可查 | P |
| OBS-14 | 3 event_stream、unavailable_log_and_disguised_reference | 日志路径为文件时降级，重启仍查到成功，生成 1 | D、P |
| OBS-15 | 3 all_slot_states、three_stdio | 逐状态核对占用，满载 20/6、完成归零 | P |
| OBS-16 | 3 no_key_offline、offline_cli | 离线 doctor 无需凭据或启动服务 | D，非系统级抓包 |
| OBS-17 | 3 offline_cli | 空目录不建库，深检前后库文件字节相等 | D |
| OBS-18 | 3 event_stream | DEBUG 过滤提示词、签名 URL 和原日志正文 | D |
| OBS-19 | 3 offline_cli | 显式报告与标准输出一致，路径与哨兵未泄露 | D |
| OBS-20 | 3+H stdio、three_stdio | initialize、工具发现、调用及图片内容可解析 | D、P，第三方弃用提醒在 stderr |

以上是场景与断言的对应关系。生产日志仍以概要事件为主，不能仅凭轮转文件还原全部故障阶段或证明各业务事件的日志等级。共享后台轮转由隔离客户端覆盖，无需三端实机共连。未列出的业务日志事件留待分级复核。若确认影响未知结果判定或恢复引导，按 P1 处理。未以日志替代事务证据，未把隔离通过外推为真实计费与发布通过。
