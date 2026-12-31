# 首轮供应商实测

对应 [P6](p6.md) 的 1.3、8.4、8.15。按 01–16 串行，最多 16 次生成提交、2 次本地素材上传、14 次免费估价（另获准增加 1 次），总预算 ¥20。不开启增强，不重发生成。X-Max-Cost 约束预估，最终以 usage 为准。原件与脱敏流水在本机 Git 忽略的 `.cache/validation/p6-round1-20261231/`。不公开账号、远端任务 ID、签名 URL 或原始回包。

开发版使用独立数据库和真实供应商。通过应用入口核对任务、原件解码、导出副本 SHA-256 与结算。供应商响应采样单列；不替代 Codex Desktop 或正式安装验收。

## 复现与处理

- 01 第一次估价在本机记录阶段中断，按一次估价计。第二次取得 ¥0.032358 历史报价，币种符号导致提交前失败。仅在 apiSeedanceNz 响应端将 ¥ 映射到 CNY，核对同一计费输入并复用第二次原报价，生成只提交一次。查询的整数 id 与字符串 task_id 并存，后者与回执一致。修复后从原数据库续查，仍拒绝冲突的字符串 ID 或不匹配的 task_id。
- 05 首次本地登记后未发出上传，规划和调度使用不同的参考文件索引。改为同一后台共用一个索引，保留读取时摘要校验。新增真实装配配合替身的回归测试。上传成功后，代理下载出现 RemoteProtocolError。仅在隔离验收进程将 media.seedance.nz 加入 NO_PROXY，保留地址、证书和原件检查，通过 recover_task 下载，未重发生成。
- 05、06 分别上传自制 PNG 8379、54043 字节，回包均为 image、有效期 86400 秒。07 通过原任务确认外传，核对供应商 request_data.images 与两条上传结果的顺序完全一致。08 按修订范围仅发送文字及 GIF 选项。参考图 GIF 不计入本轮。
- 本地执行 tests/contract/test_desktop.py 和 tests/contract/test_provider_transport.py，共 119 项通过。包含币种、双 ID、冲突 ID 与本地参考图端到端替身验证。

## 逐项结果

16 项均已按序处理。15 次生成提交中成功 13 项、明确失败 2 项，另 1 项估价不可用，未提交。上传 2 次，免费估价 15 次，无生成重发。共取得 20 份原件，其中 16 份通过应用导出复核，另外 4 份为直接采样。未将剩余的生成次数转给其他任务。

01–14 的型号省略共同前缀 `zhenzhen-image-`。报价是提交前预估，结算取任务查询 usage.amount，单位为元。

| 编号 | 型号及条件 | 报价 | 结算 | 结果 |
|---|---|---:|---:|---|
| 01 | g-v2.5-flare low | 0.032358 | 0.034526 | 1024×1024 PNG，原 ID 续查成功 |
| 02 | g-v2.6-flare medium | 0.214532 | 0.248324 | 1024×1024 PNG |
| 03 | nb-2 | 0.105 | 0.105 | 1024×1024 JPEG |
| 04 | nb-3 | 0.241956 | 0.223316 | 1024×1024 JPEG |
| 05 | g-v2.5-lowprice 编辑 | 0.044626 | 0.044624 | 1254×1254 PNG，恢复下载成功 |
| 06 | nb-3-lowprice 编辑 | 0.0945 | 0.0945 | 1024×1024 PNG |
| 07 | nb-pro 双参考 | 0.175 | 0.175 | 1024×1024 JPEG |
| 08 | g-v2.6-lowprice 纯文字、auto | 0.044 | 0.044 | GIF 502×335，9 帧各 200 ms，循环，逐帧解码通过 |
| 09 | g-v2.6-flare SVG 1536×1024，gpt-5.4-mini | 不可用 | 未提交 | estimate_available=false，预算检查拒绝，无法判断 SVG 生成能力 |
| 10 | g-v2.5-flare low，n=2 | 0.064714 | 0.068756 | 供应商采样，2 张 1024×1024 PNG |
| 11 | g-v2.6-sunburst medium，n=2 | 0.33642 | 0.496526 | 供应商采样，2 张 1024×1024 PNG |
| 12 | nb-3 8K | 2.163366 | 2.157154 | 8192×8192 JPEG |
| 13 | nb-3-layer-decomposition，2K 六层 | 3.806328 | 2.453780 | 6 张 2048×2048 PNG，分别导出并核对摘要 |
| 14 | nb-3-layer-decomposition-lowprice，2K 六层 | 0.50 | 0 | 约 500 秒后远端明确 FAILURE，生成服务超时，未重试 |
| 15 | aiT8starOrg gpt-image-2.6-flare，Images 同步 | 不支持 | 待对账 | 1024×1024 PNG，原任务恢复下载后导出成功 |
| 16 | aiT8starOrg gpt-image-2.6-sunburst，Chat 同步 | 不支持 | 待对账 | HTTP 400，供应商明确拒绝该模型用于 Chat Completions，未改道 |

10、11 通过独立供应商探针直接取样，使用稳定幂等键和 X-Max-Cost。两次 GET 响应均在 `data.data.content.image_urls` 返回长度为 2 的数组，索引 0 同时等于 `data.result_url` 和 `data.data.content.image_url`。每组两个 URL 和两个文件摘要均不同。仅证明这两组供应商成功路径，未测试 MCP 多图导出、缺项及乱序处理，未开放普通多图。

13 的 `data.data.content.layers` 包含 6 项，zindex 从 0 到 5，逐项 URL 与 image_urls 同序匹配。底图 RGB，另 5 层 RGBA 的透明度均覆盖 0–255。14 未取得低价拆层原件，无法据此确认相同的响应结构。01–14 的 usage 合计 ¥6.145506，未将不可用的估价作为零元报价。

15 也遇到代理下载连接中断，隔离进程针对 webstatic.aiproxy.vip 直连成功。响应报告 total_tokens=1788。令牌 total_used 初期差值为零，随后增加 150000 个额度单位，按 quota_per_unit=500000 折合 0.3 个平台计价单位。用户同意在 T8 费用待核实时继续 16。16 的用量差值暂为零。两项均无逐单人民币费用回执，令牌累计差值可能存在延迟和其他用量，不能直接认作该单实扣。¥20 总预算尚未完成最终对账。

后续需另行授权才可补测。保留 1.3、8.4、8.15 未完成，缺口包括真实上传限流证据、NB2 Lite 多图、普通多图应用路径、SVG、低价拆层及 T8 Chat 的可用范围。第 16 项只覆盖本次账户、型号和通道组合，不能外推其他型号或分组。

## 首轮后的离线复验

8.19、8.20 已修正。开发版开放 10、11 的两组精确参数，在 get_model_info 查看 double_example。使用本机保护的两份真实响应和四份原件，分别以 MockTransport 回放估价、提交、查询和下载，出站体逐字段与首轮一致，export_images 按原顺序输出，4 份副本与原件逐字节相同。未访问供应商或新增扣费。参数冲突、缺首件、重复和超量响应由合成测试覆盖。离线回放不等于新版本真实 Host 重测。

代理中断时在既有重试预算内重新解析并优先选择其他已验证的公网地址，保持代理、Host 和 TLS 校验。单 IP 或代理不接受 IP 隧道时仍可能失败，返回 DOWNLOAD_PROXY_INTERRUPTED 和显式 NO_PROXY 恢复指引。只允许在网络策略许可时由维护者为实际素材域名单独设置例外。首轮为 media.seedance.nz 与 webstatic.aiproxy.vip，不默认放行。不宣称已验证生产代理。

回归范围为 tests/contract 下的 test_desktop、test_network_policy、test_provider_transport、test_planning、test_provider_baseline、test_agent_contract、test_scheduling、test_artifact_pipeline。相关 346 项通过，另有 2 条 Authlib 弃用警告。后续详见[第二轮方案](round2.md)。
