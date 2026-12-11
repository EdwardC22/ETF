# 沪深交易所 ETF 份额采集与本地 Web 看板

纯 Python 3.13 标准库实现（零第三方依赖），直接从**上海证券交易所**与**深圳证券交易所**官方接口拉取每日 ETF 份额与净值数据，写入本地 SQLite 数据库并导出每日变动 CSV，同时提供交互式本地 Web 看板进行资金排行、全市场趋势与个基历史走势分析。

## 目录结构

- [etf_dashboard.py](etf_dashboard.py)：本地 Web 看板服务端（纯标准库 HTTP 服务 + SQLite WAL 感知缓存）
- [frontend/](frontend/)：统一 **Vue 3 + Vite** 前端工程源码（包含 `apps/etf` 与 `apps/stock` 单文件组件 `.vue` 源码及共享工具，内置构建产物位于 `frontend/dist/etf/` 与 `frontend/dist/stock/`）
- [archive/legacy_frontend/](archive/legacy_frontend/)：原原生 HTML/CSS/JS 前端历史归档
- [etf_updater.py](etf_updater.py)：沪深交易所 ETF 份额采集、回溯与 CSV 汇总工具
- [start_dashboard.bat](start_dashboard.bat)：双击启动本地 Web 看板并自动打开浏览器
- [run_daily.bat](run_daily.bat)：每日自动同步入口（执行 `daily --catchup`）
- [install_task.ps1](install_task.ps1)：Windows 任务计划安装 / 状态查询 / 卸载脚本
- [test_etf_updater.py](test_etf_updater.py) / [test_etf_dashboard.py](test_etf_dashboard.py)：单元测试与看板接口测试

运行后自动生成的本地目录（均已在 `.gitignore` 中忽略）：
- `data/etf_shares.db`：SQLite 本地历史数据库
- `output/daily/etf_summary_YYYYMMDD.csv`：每日全市场 ETF 份额变动与规模汇总表（UTF-8 BOM，Excel 可直接打开）
- `logs/etf_updater.log`：采集运行日志与每日净申购 / 净赎回前 5 名摘要

---

## 快速开始

### 1. 拉取数据（首次使用或补充历史）
```powershell
# 拉取最近一段时间历史数据（示例：近一个月）
python etf_updater.py backfill --start 2026-11-01 --end 2026-12-04

# 之后每日运行增量更新并自动补漏
python etf_updater.py daily --catchup
```

### 2. 启动本地 Web 看板
直接双击 [start_dashboard.bat](start_dashboard.bat)，或在命令行运行：
```powershell
python etf_dashboard.py --open
```
启动后在浏览器访问 `http://127.0.0.1:8765/`。

---

## 看板主要功能

- **资金排行与个基走势**：
  - 顶部 KPI 卡片展示跟踪 ETF 总数、全市场总份额（亿份）、区间净申赎（亿份）、申赎家数分布以及连增 / 连减（≥3 日）家数，支持切换历史交易日回看。
  - 左侧列表支持 `1日 / 5日 / 10日 / 20日 / 60日` 统计周期、沪深市场筛选、快捷标签（净申购、净赎回、连增≥3日、连减≥3日、大份额≥50亿、异动≥5%）、代码/简称检索、多列排序、近 20 日迷你走势图，以及一键导出当前结果 CSV。
  - 右侧个基双图联动（份额走势 + `MA5`/`MA20` 均线 + 每日净申赎柱状图），支持十字线悬浮明细、滚轮缩放、拖拽平移与双击复位。
- **全市场趋势**：展示全市场、沪市、深市总份额及每日净申赎变化，下方提供净申购 / 净赎回 Top 15 横向柱状图，点击可直达对应个基。
- **数据与同步状态**：查看数据库概况、同步历史和运行日志，并支持页面内一键触发同步交易所最新数据。

---

## 命令行参考

```powershell
# 查看本地数据库统计与最近同步记录
python etf_updater.py status

# 拉取最新交易日并自动补齐缺口
python etf_updater.py daily --catchup

# 按日期区间回溯历史数据（market 可选 all / sse / szse）
python etf_updater.py backfill --start 2026-11-04 --end 2026-12-04 --market all

# 仅根据本地数据库重新导出指定日期的汇总 CSV
python etf_updater.py export --date 20261204
```

---

## 定时自动更新（Windows 任务计划）

交易所通常在 **T+1 交易日早 08:30（北京时间，即 UTC+09:00 本地时间 09:30）** 完成上一交易日 ETF 确认份额披露，脚本默认在 **每个工作日 10:05（北京时间 09:05）** 自动同步：

```powershell
# 注册定时任务（建议以管理员身份运行 PowerShell）
powershell -ExecutionPolicy Bypass -File install_task.ps1 -Action Install

# 修改运行时间（例如改为 10:30）
powershell -ExecutionPolicy Bypass -File install_task.ps1 -Action Install -Time "10:30"

# 查看任务状态
powershell -ExecutionPolicy Bypass -File install_task.ps1 -Action Status

# 卸载任务
powershell -ExecutionPolicy Bypass -File install_task.ps1 -Action Uninstall
```

---

## 个股实时查询终端（单只股票查询 App）

项目同时提供纯标准库实现的单只股票查询应用，支持 A 股（沪市/深市/科创板/创业板）、北交所、场内 ETF、港股与美股查询：

- [stock_data.py](stock_data.py)：多市场代码规范化、腾讯/东财双源行情/分时/K线解析、新浪/东财/腾讯盘口主力散户资金流向聚合、`MA`/`MACD`/`RSI` 指标计算与本地 SQLite 缓存
- [stock_app.py](stock_app.py)：本地个股查询 Web 服务与命令行查询入口（默认端口 `8766`，提供 `/api/stock/quote`、`/api/stock/kline`、`/api/stock/intraday`、`/api/stock/fundflow` 等接口，托管 `frontend/dist/stock/`）
- [frontend/apps/stock/](frontend/apps/stock/)：个股查询 Vue 3 单文件组件源码（支持分时/K线双图联动、主力与散户买卖拆解、分档资金对比、多日净流/累计净流图表及资金 CSV 导出）
- [start_stock_app.bat](start_stock_app.bat)：双击启动个股查询 Web 应用并打开浏览器
- [test_stock_app.py](test_stock_app.py)：个股查询引擎与 HTTP 接口离线测试套件

```powershell
# 启动本地个股查询 Web 应用（访问 http://127.0.0.1:8766/）
python stock_app.py --open

# 命令行直接查询单只股票实时行情（支持代码或中文简称）
python stock_app.py --query 600519
python stock_app.py --query 贵州茅台
python stock_app.py --query 00700
python stock_app.py --query NVDA
```

---

## Vue 3 前端开发与构建（可选）

`frontend/dist/etf/` 与 `frontend/dist/stock/` 已内置编译好的 Vue 3 前端静态资源，日常运行 Python 服务端**无需启动 Node**。如需二次开发 Vue 3 组件：

```powershell
# 安装前端依赖（仅首次或更新依赖时需要）
npm --prefix frontend install

# 构建全部前端产物到 frontend/dist/etf 与 frontend/dist/stock
npm --prefix frontend run build

# 启动 Vite 热更新开发服务（自动代理 /api 到本地 Python 服务）
npm --prefix frontend run dev:stock   # http://127.0.0.1:5173 -> 8766
npm --prefix frontend run dev:etf     # http://127.0.0.1:5174 -> 8765
```
