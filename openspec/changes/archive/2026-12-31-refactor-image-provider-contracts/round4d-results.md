# 第四轮 D1 低价四层验收（2026-12-31）

依据[第四轮决定](design.md#d1-scope)执行。开发版隔离应用使用独立 SQLite 和原有代理路径。只调用 apiSeedanceNz，未改代理配置、未增强、未重发。未进行正式安装或 Desktop 验收。

## 实际结果

- [D1 脱敏请求与响应](../../../../refs/api-contracts/nano-banana-3-series/examples/d1.json)。模型 zhenzhen-image-nb-3-layer-decomposition-lowprice。复用 C2 的自制 B.png（54043 字节，摘要已核对），上传一次。估价和生成共用同一条新链接。显式指定 2K、num_layers=4，不传 prompt、layers 或 n。本次验证四层组合，未测上游省略参数时的默认值。
- 授权与实际均为上传 1 次、免费估价 1 次、生成提交 1 次。请求前核实固定报价 ¥0.50，预估上限 CNY 0.50。每个操作使用独占标记。约 120 秒观察到 SUCCESS，约 127 秒整组登记成功。usage.amount 和本地结算均 ¥0.50，按一个任务结算。
- layers 与 image_urls 长度均为四，链接互异且按 zindex 0–3 一一对应。四份 get_image 预览块均返回，export_images 导出四件，按序重新打开、逐字节及 SHA-256 核对全部一致。没有手动恢复或直连。SQLite 仅一条 succeeded 任务，attempt_count=1，generation_slot_held=0，last_poll_error 为空，poll_failure_count=0。

| 索引 | 尺寸及格式 | 颜色与 Alpha | 字节 |
|---|---|---|---:|
| 0 | 2048×2048 PNG | RGB 背景 | 373135 |
| 1 | 2048×2048 PNG | RGBA，0–255 | 4677121 |
| 2 | 2048×2048 PNG | RGBA，0–255 | 3762152 |
| 3 | 2048×2048 PNG | RGBA，0–255 | 4520675 |

## 收尾

- 1.3 见[上传与限流证据](baseline.md)。六次上传成功，真实 429 正文待自然补证。模拟空正文和非 JSON 均验证退避及依赖生成阻断。
- 8.4 见[型号矩阵](p6.md#current-84)。低价 2K 三层和四层通过，保留四层推荐。五层未测，六层两次超时。Seedance SVG 无真实生成证据，预算要求下缺报价停止。T8 仅保留兼容实现与离线回归，不再安排真实补测。get_model_info 的 conditions 与[接入说明](../../../../docs/imagegen-setup.md)同步披露。
- 离线 pytest 定向执行 test_provider_baseline、test_planning、test_provider_transport、test_artifact_pipeline、test_desktop 和 test_scheduling 中的型号发现、D1 出站、双图、拆层、SVG/GIF、上传限流、历史错误与 T8 路由等用例，84 通过、241 未选。含 1.3 的 17 项，不重复计数。修改的 Python 文件 Ruff 及 Pyright 通过。
- 本机保留 .cache/validation/p6-round4d-20261231/ 下受保护回执、独立数据库、四份原件、verified.json 和脱敏流水。临时替身、测试目录与重复导出副本清理，公开样本不含真实链接、任务标识或凭据。
