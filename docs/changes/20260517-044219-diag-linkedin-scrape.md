# 20260517-044219 — LinkedIn 抓取诊断脚本

## 背景
前一轮 import job `01KRS57TK006P8JEWMJ5QJT00V` 抓取结果为 `linkedin_url:1, headline:0, ..., experiences:0`（`linkedin_url:1` 是传入 URL 的回写，scraper 实际什么也没拿到）。需要先复现并定位"selectors 失效 vs cookie 失效 vs DOM 漂移"中的哪一种。

## 新增
- `scripts/diag_linkedin_scrape.py`  
  独立 headed Chromium 诊断脚本：
  - 复用 `data/diag/li_state.json` 里的 storage_state（首次跑时引导登录并保存）
  - 调 `LinkedInProfileScraper().scrape(ctx, url)` 看每个 section 实际抓到什么
  - 把渲染后的完整 HTML dump 到 `logs/diag-linkedin-<UTC-ts>.html` 便于离线改选择器
  - 检测最终 URL 是否落在 `authwall` / `/login`，提示 cookie 状态
  - 不写应用 DB，不动 worker，不改 `.env`

## 不影响
- 不修改 `.env`（`PLAYWRIGHT_HEADLESS=true` 保持不变）
- 不改任何业务代码、不改 scraper、不改 worker
- 上一轮诊断的 3 个 bug 仍然待办：
  1. scraper 输出 shape 不匹配 persistence（`packages/scrapers/linkedin_profile.py:54-63` vs `apps/worker/tasks/profile_import.py:77,115`）
  2. WS 事件双发（`apps/api/ws/import_progress.py:56-57`、`apps/api/ws/search.py:57-58`）
  3. scraper 选择器/cookie 问题——本脚本就是为复现 #3 而写

## 运行方式
```powershell
.venv\Scripts\Activate.ps1
python -m scripts.diag_linkedin_scrape
# 或指定 URL：
python -m scripts.diag_linkedin_scrape https://www.linkedin.com/in/<slug>
```

## 重启/build
无需重启服务、无需 build。脚本独立运行，不接 Redis、不接 Celery、不接 API。
