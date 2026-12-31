
# 第 4 组双 Provider 离线验收

## 覆盖范围

- 4.1、4.7、4.10–4.13、4.17–4.18、4.20–4.21 见 `tests/contract/test_network_policy.py`、`test_provider_ports.py`、`tests/unit/test_architecture.py` 和 `tests/test_shared_launch.py`。启动层按服务隔离账户、代理、连接池和凭据。凭据来源用注入数据验证，WMI 核对受限传递。隔离 HTTPS 验证自定义 CA、主机名、慢响应、断连和截断。DNS 变化、代理选路及跳转通过替身验证，代理外侧的真实连接未观测。
- 4.2–4.6、4.8–4.9、4.14–4.16、4.19 见 `tests/contract/test_provider_transport.py`、`test_planning.py` 和旧版 T8 回归。`test_all` 逐型号核对最小请求、路由、鉴权及返回，`test_reference_matrix` 用独立上限验证最大值和越界。`test_examples_on_wire` 对四系列 2/5/7/4 个分支读取上游示例，比较编码结果及原始 Schema。27 例中 25 例按原值核对，另两例先断言拒绝普通多图，再单独构造单张变体。生产路径不自动减量。
- 参考上限按型号区分。G 2.5 低价 15，其余 G 静态 16，官方 GIF/SVG 零参考，低价 GIF 允许参考。NB 常规 14，拆层恰好 1。T8 按旧本地参考限制最多 4，通道及格式约束另计。T8 不适用新上传、估价和增强计费。仅基础 Flare 的 images GIF 允许异步，SVG 仍限基础 Flare。
- 上传和缓存复用都复核授权与大小。混合输入按原顺序投影，公网直链无需客户端抓取。四系列共享同一账户每分钟 120 次估价额度，第 121 次在本地拦截。费用上限、增强独立计费、拒绝和未知结果分别断言。头部与正文 ID 冲突或写入超时均不得自动重提。

## 验证与限制

隔离 Python 环境执行以下定向测试，退出码 0，422 通过，FastMCP/Authlib 产生两条弃用警告。新包、契约与单元测试 Ruff 和 Pyright 通过。`uv lock --offline --check`、离线构建和 `scripts/ci/packages.py inspect` 通过。

```powershell
python -m pytest -q tests/contract/test_provider_transport.py tests/contract/test_network_policy.py tests/contract/test_provider_ports.py tests/contract/test_planning.py tests/contract/test_provider_baseline.py tests/contract/test_contract_diff.py tests/contract/test_wire_roundtrip.py tests/contract/test_contract_replay.py tests/contract/test_sql_state.py tests/contract/test_v5_migration.py tests/unit/test_architecture.py tests/unit/test_offline_collection.py tests/test_t8_star_provider.py tests/test_async_provider.py tests/test_new_image_formats.py tests/test_shared_launch.py tests/test_ci_policy.py
```

未访问真实供应商、上传真实文件、提交收费任务、操作正式数据库或开展 Desktop 验收。上传成功与 429 为替身样本，普通多图响应缺少实际证据，保留 1.3 未完成，普通多图继续在出站前拒绝。后续取得授权样本后核对结果路径、数量与错误结构，再复验对应能力。调度恢复及正式 MCP 入口接入由后续组完成。

## 两轮后续状态

上文为实施时点基线。上传与双图证据见[首轮](round1.md)及[第二轮 A 组](round2a-results.md)。当前仅开放 A1–A5 五组精确双图，低价 GIF 依 A6 限文生图。上传 429 正文仍缺真实样本。
