# Spec Delta

## MODIFIED Requirements

### Requirement: 安全重试预算
系统 SHALL 仅对能证明未送达的临时生成故障在原期限和授权内重试，含首次最多 3 次。固定服务、型号、通道、快照与适用上游键，重启不清零，不能单凭超时、429 或 5xx 重放。上传、估价、查询、下载和本地事务独立计数。

#### Scenario: 读取超时
- **WHEN** 请求已发送但响应读取超时
- **THEN** 标记 unknown，不自动重试或跨通道重新生成

#### Scenario: 两次可安全重试失败
- **WHEN** 前两次明确未发送且剩余期限允许
- **THEN** 退避后允许第三次尝试，第三次失败不再自动生成

### Requirement: 状态恢复与本地恢复
系统 SHALL 启动恢复已提交状态，保守处理提交窗口；完整响应已持久化的 recovery_pending 任务可恢复解析、缺件下载、校验及登记，必要时仅凭原可信 ID 查询，单次恢复预算 600 秒。recovery_pending 表示需要处理已有响应或材料，恢复可用性与失败原因 SHALL 单独返回。

#### Scenario: 响应已保存但落盘中断
- **WHEN** recover_task 处理具备可靠响应的任务
- **THEN** 优先使用本地证据，仅按需查询原 ID 或取件，生成 attempt_count 不增加

#### Scenario: 提交结果未知
- **WHEN** 同步提交可能已送达但结果未知
- **THEN** 标记 unknown，不自动重发或换通道

#### Scenario: 异步远程 ID 已持久化后重启
- **WHEN** GIF 异步任务已持久化远程任务 ID，进程中断并重启
- **THEN** 查询同一远程任务并恢复结果处理，不重新提交生成

### Requirement: 显式结案
系统 SHALL 允许 unknown/recovery_pending 按 expected_status 显式结案，记录原因并释放队列容量；已知远程任务未达终态时拒绝结案，对终态不明的提交默认继续占用生成名额，释放须另行授权。并发状态冲突报错，重复结案不重复释放容量。结案须由用户确认，并说明它会终止常规恢复、不会取消供应商请求，及当前原件或候选是否可找回。

#### Scenario: 重复结案
- **WHEN** 已 closed 任务再次收到结案请求
- **THEN** 返回原结案结果，保留原原因及幂等记录

## ADDED Requirements

### Requirement: 受理身份与证据恢复
系统 SHALL 先持久化提交意图、生成占用、尝试和稳定身份。apiSeedanceNz 使用独立持久 UUID 作为 Idempotency-Key，T8 不附加无契约依据的请求头。远端身份按服务、凭据身份、远端 ID 唯一绑定。

#### Scenario: 提交中断
- **WHEN** 意图已落库且无法证明未发送或收到可信受理
- **THEN** 保留 unknown 及 SUBMISSION_UNKNOWN，generation_submitted=null，retryable 和 resubmit_allowed 均为 false，不换键、模型或服务重发

#### Scenario: 凭据变化
- **WHEN** 新凭据不能证明与原任务一致
- **THEN** 暂停续查，明确凭据不匹配或身份未知，已有本地原件仍可读

#### Scenario: 受理证据冲突
- **WHEN** 响应头与正文标识矛盾或同一远端身份已绑定另一任务
- **THEN** 保留证据并停止自动绑定和查询，不覆盖原任务

#### Scenario: 受理后写库失败
- **WHEN** 可安全保存最小受保护回执
- **THEN** 重启后核验完整性、版本、归属和尝试再补登；双重保存失败时暂停新增收费并报告风险，禁止明文降级

### Requirement: 超时对账与原件恢复
系统 SHALL 在原 600 秒期限后仅对有可信 ID 的未决任务按原身份低频查询与取件，每 60 秒一次，最多 30 分钟，同时最多两个且计入六个查询名额，重启不重置期限。

#### Scenario: 无 ID 或窗口已结束
- **WHEN** 无法继续自动对账
- **THEN** 保留未决证据和适用的手动动作，不上传、估价或重绘

#### Scenario: 远端成功但本地缺件
- **WHEN** 已发布一件未登记，另一件地址过期
- **THEN** 先核对所属及摘要补登，再凭原 ID 在能力允许时刷新缺件地址，仅补缺件，不覆盖已交付原件

### Requirement: 独立释放未决占用
系统 SHALL 将未决生成名额与结案分开。release_unresolved_slot=true 仅请求风险确认，已结案仍占用时允许通过 expected_status=closed 补办。

#### Scenario: 独立确认
- **WHEN** 用户已理解不取消远端、可能收费及实际远端并发可能超过六的风险并明确批准
- **THEN** 复核任务版本和占用，记录原因及授权后只释放一次，既有结案不变，重复请求或迟到终态不得二次释放

### Requirement: 远端终态的轮询诊断
系统 SHALL 在接受有效远端终态的事务内清除当前轮询错误并重置连续失败次数，保留历史事件与累计轮询信息。

#### Scenario: 未知状态后取得终态
- **WHEN** 轮询曾记录 UNKNOWN_STATUS，随后同一远端任务返回成功或失败
- **THEN** last_poll_error 为空且 poll_failure_count 为零，失败仍显示真实原因，迟到旧版本写入不能覆盖终态
