# generation-costs Specification

## Purpose

支持成员在提交前了解绘图预估费用和可能发生的增强费用，约束跨供应商批次的新增预算，并在任务结束后区分实际结算、退款与缺失证据。

## Requirements

### Requirement: 独立估价与批量汇总
系统 SHALL 通过 estimate_image_cost 和 estimate_batch_cost 复用生成校验，纯询价不建生成任务、不占名额、不触发增强或生成，必要上传仍须授权。

#### Scenario: 混合估价
- **WHEN** 批次含可估价项、已复用项及不支持报价的 aiT8starOrg 项
- **THEN** 最多 20 项，按 input_index 逐项报告，复用不计新增，分币种精确汇总，标明不完整，不将缺报价当零或跨服务代估

#### Scenario: 先报价
- **WHEN** 用户要求看到报价后决定
- **THEN** 返回估价并等待有效授权，不因已报价自动提交

### Requirement: 预算与增强费
系统 SHALL 对批量、n 大于一、指定预算或明确要求报价的请求按需估价。按币种检查 max_cost 和 max_total_cost，仅约束绘图预估。适用时单项映射 X-Max-Cost，本地核对批次新增总额。

#### Scenario: 超限或缺必要报价
- **WHEN** 预算超限、币种不一致、缺预算所需报价或用户要求保证实扣上限
- **THEN** 停止全批新增提交并说明限制，不降档或删预算

#### Scenario: 无报价能力
- **WHEN** 无预算、无需先报价且已有范围匹配的生成授权
- **THEN** 可带明确警告继续，不编造报价

#### Scenario: 提示词增强
- **WHEN** 请求开启默认关闭的 enhance_prompt
- **THEN** 要求非空 prompt 和独立费用授权，enhance_style 依赖开启；说明增强费不含在绘图预算中且生成失败仍可能发生

### Requirement: 结算事实
系统 SHALL 分别展示估价、实扣、退款、增强费用和证据状态，单项及历史结果保持一致。

#### Scenario: 无结算凭证
- **WHEN** 仅有报价或远端失败状态
- **THEN** 未知金额及时间留空，禁止从余额变化推断实扣或退款
