# 第二轮 B 组真实验收

2026-12-31，开发版隔离后台通过应用入口调用 apiSeedanceNz。依据[第二轮方案](round2.md)，授权上限为生成 4 次、免费估价 4 次、上传 1 次，预算 ¥2。限制每项报价不超过 ¥0.50，提交前核对币种、原报价及剩余额度。每项独立数据库和幂等键，按操作创建独占记录。仅 B3 上传一次自制海报。生成、估价、上传实际次数分别为 4、4、1。无增强、无生成重发、无未知提交。报价上限不保证最终实扣上限。

| 案例 | 精确型号（省略 zhenzhen-image-） | 实际输出 | 估价 / 结算（元） | 查询次数 |
|---|---|---|---:|---:|
| [B1](../../../../refs/api-contracts/nano-banana-2-series/examples/b1.json) | nb-2.1 | 1024×1024 JPEG | 0.105 / 0.105 | 6 |
| [B2](../../../../refs/api-contracts/nano-banana-2-series/examples/b2.json) | nb-2.1-lowprice | 2048×2048 PNG | 0.08 / 0.08 | 7 |
| [B3](../../../../refs/api-contracts/nano-banana-2-series/examples/b3.json) | nb-pro-lowprice | 1024×1024 PNG | 0.09 / 0.09 | 23 |
| [B4](../../../../refs/api-contracts/nano-banana-2-series/examples/b4.json) | nb-flash | 1024×1024 PNG | 0.0525 / 0.0525 | 3 |

四次均为 1:1 单图。B2 指定 2k，其余 1k，未指定格式和质量。估价和生成发送相同模型请求体。B3 上传 54043 字节 PNG，核对 images[0] 与上传直链一致。目视确认蓝杯主体和 SUMMER CUP 字样保留，背景变为浅灰。四份原件均可解码，export_image 副本逐一与原件和登记 SHA-256 相符。查询 usage.amount 合计 ¥0.3275，预算剩余 ¥1.6725。

B2 远端 SUCCESS 后发生 DOWNLOAD_PROXY_INTERRUPTED 类代理中断，本地 recovery_pending。原代理恢复仍失败，按用户追加授权仅在本轮隔离子进程将 media.seedance.nz 加入 NO_PROXY，保留 TLS 与地址固定，使用原任务恢复成功。B3、B4 沿用该进程级例外。四条数据库记录均为 succeeded，attempt_count=1，generation_slot_held=0，远端 completed，last_poll_error 为空且 poll_failure_count=0。没有更改持久代理设置。

[首轮](round1.md)、[第二轮 A 组](round2a-results.md)和本组共 28 个案例、26 次生成、34 份原件，已确认 ¥7.708570，仍排除 T8 两单与 A6 未确认费用。17 个 Seedance 型号均有真实案例，低价拆层仍无成功原件，SVG 只验证估价不可用。8.4 的专项缺口不随矩阵执行完成而关闭。未进行正式安装或 Codex Desktop 验收。

本地受保护回执、独占记录、脱敏操作账本和原件位于 Git 忽略的 .cache/validation/p6-round2b-20261231/。公开材料仅保留结论和脱敏节选。
