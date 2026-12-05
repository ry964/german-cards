# 德语语法卡（Rui 的个人学习项目）

德语 A1 语法规则卡 + 间隔复习 App。卡片由 AI 根据课本 / 课堂照片制作，学习者本人只复习、不编辑。

> 这是个人项目，**不接受外部 Issue / Pull Request**。只有仓库主人和他授权的 AI 会修改。

## 给接手的 AI：从这里开始

1. **先整份读 [AGENTS.md](AGENTS.md)**：协作节奏、做卡口径、复习算法、技术操作都在里面，自包含。
2. 再读此刻进度：<https://ry964.github.io/german-cards/brief.txt>
3. 三条铁律（详见 AGENTS.md §0）：
   - 用户说「发完了 / 做卡吧」之前，只归档 + 忠实转录，**不建卡**；
   - 卡片永远**先教后测**：正面大白话讲规则，背面「自测：」；
   - 只改 `data/cards.json` 可以直接提交；改 App 外壳（`index.html` / `sw.js` / `tools/` / `.github/`）要用户当轮说「发布」。
4. 加卡：在 `data/cards.json` 末尾追加 → `python3 tools/validate.py`（0 错误）→ `git pull --rebase` → 提交推送。`sort_order`（#编号）只往后加，永不重排。

没有仓库写权限的 AI（比如只能聊天的）：读下面的链接、写出符合口径的卡片 JSON，交给用户或有权限的 AI 提交，**别假装已经写入**。

## 链接（公开、免登录）

| 用途 | 地址 |
| --- | --- |
| 复习 App（手机打开 → 分享 → 添加到主屏幕） | https://ry964.github.io/german-cards/ |
| 一页纸（进度 + 今日任务 + 边界） | https://ry964.github.io/german-cards/brief.txt |
| 全部卡片全文 / JSON | `/cards.txt` · `/cards.json` |
| 今日待复习 | `/today.txt` · `/today.json` |
| 知识地图 / 课程备注 / 统计 | `/knowledge.md` · `/course-notes.txt` · `/summary.json` |

## 仓库结构

```
data/cards.json      全部卡片（唯一数据源）
data/progress.json   复习进度（App 自动写入，别手动改）
index.html sw.js …   复习 App（PWA）
tools/               validate.py 校验 · build_feed.py 生成 App 和给 AI 的纯文本
extract/             课堂照片的逐日忠实转录
course-notes.md      课程安排备注（给 AI 的背景，不进卡片）
docs/                历史存档（WorkBuddy 时期交接文档）
```

每次推送由 GitHub Actions 校验并部署到 GitHub Pages（另每天北京时间 04:05 重建），全程免费。
