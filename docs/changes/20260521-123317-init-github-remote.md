# 20260521-123317 — 初始化 GitHub 远端并首次推送

## 背景
项目仅有一个本地 commit (`30a734a Initial commit: openJobsPredator`)，
未配置 git remote。需要把诊断脚本相关的新增文件入库，并把整个仓库推到
`https://github.com/NickWang1980/cv-generator`（空仓库）。

## 变更
1. `.gitignore` 新增条目，忽略 `.claude/settings.local.json`（Claude Code 本地
   权限设置，不入版本库）。
2. 新增 `git remote add origin https://github.com/NickWang1980/cv-generator.git`。
3. 提交以下未跟踪文件：
   - `scripts/diag_linkedin_scrape.py` — LinkedIn 抓取诊断脚本
   - `docs/changes/20260517-044219-diag-linkedin-scrape.md` — 该脚本的变更记录
   - `.gitignore` — 上述新增忽略条目
   - 本文件 `docs/changes/20260521-123317-init-github-remote.md`
4. `git push -u origin main` 推送到空仓库。

## 未包含
- `.claude/settings.local.json` — 按用户选择不入库

## 重启 / build
无。仅版本控制操作，不影响运行时。
