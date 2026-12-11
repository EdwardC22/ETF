# 原生 HTML / CSS / JS 旧版前端归档

本目录保留了迁移至 **Vue 3 + Vite** 之前（提交 `066eecc`）的原始前端代码，仅供历史参考：

- `web/`：原沪深 ETF 份额看板原生前端（`index.html`、`styles.css`、`app.js`）
- `stock_web/`：原个股实时查询终端原生前端（`index.html`、`styles.css`、`app.js`）

当前项目已全面切换至 `frontend/` 下的 Vue 3 单文件组件工程，构建产物位于 `frontend/dist/etf/` 与 `frontend/dist/stock/`，并由 [etf_dashboard.py](../../etf_dashboard.py) 与 [stock_app.py](../../stock_app.py) 直接托管。
