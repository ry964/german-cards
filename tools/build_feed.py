#!/usr/bin/env python3
"""把 App 和「给 AI 看的纯文本」一起生成到 _site/，由 GitHub Actions 部署到 GitHub Pages。
本地预览：python3 tools/build_feed.py && python3 -m http.server -d _site 8000
算法常量必须和 index.html 保持一致。"""
import json, shutil, pathlib, datetime, re, collections

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
INTERVALS = [0, 2, 4, 8, 16, 30, 60]
REVIEW_LIMIT, NEW_LIMIT, DAY_START_BJT = 20, 5, 4
LEVEL = ["刚学 / 忘了", "初步", "熟悉中", "较熟", "熟练", "牢固", "牢固"]
SHELL = ["index.html", "sw.js", "manifest.webmanifest", "icon.svg", "icon-192.png", "icon-512.png"]
BASE = "https://ry964.github.io/german-cards"  # 仓库名或用户名变了就改这里（AGENTS.md 里同步改）


def day_key(ms):
    return datetime.datetime.fromtimestamp(ms / 1000 + (8 - DAY_START_BJT) * 3600, datetime.timezone.utc).strftime("%Y-%m-%d")


def now_ms():
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def lines_de_zh(front):
    de, zh, ls = [], [], front.split("\n")
    for i, l in enumerate(ls):
        if l.strip().startswith("逐词英文"):
            j = i - 1
            while j >= 0 and not ls[j].strip():
                j -= 1
            if j >= 0:
                de.append(re.sub(r"^[A-Za-zÄÖÜäöü]+:\s", "", ls[j].strip()))
        elif l.strip().startswith("中文意思"):
            zh.append(l.strip()[4:].strip())
    return de, zh


def clip(text, limit):
    """按句读/词边界截断，不切断德语词，截断补「…」。"""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in "。；！？;.!?，, ":
        k = cut.rfind(sep)
        if k > limit * 0.6:
            return cut[:k + 1].rstrip() + "…"
    return cut + "…"


def main():
    cards = json.loads((ROOT / "data/cards.json").read_text(encoding="utf-8"))
    state = json.loads((ROOT / "data/progress.json").read_text(encoding="utf-8"))
    prog = state.get("progress", {})
    today = day_key(now_ms())
    daily = state.get("daily", {})
    if daily.get("d") != today:
        daily = {"d": today, "n": 0, "k": 0}
    cards.sort(key=lambda c: c["sort_order"])

    p = lambda c: prog.get(str(c["id"]))
    is_new = lambda c: not p(c) or not p(c).get("due")
    is_due = lambda c: is_new(c) or day_key(p(c)["due"]) <= today
    is_lesson = lambda c: bool(c.get("lesson_date")) and c["lesson_date"] == today
    q_review = max(0, REVIEW_LIMIT - daily.get("k", 0))
    q_new = max(0, NEW_LIMIT - daily.get("n", 0))
    due = sorted([c for c in cards if not is_new(c) and is_due(c) and not is_lesson(c)],
                 key=lambda c: (p(c)["due"], c["sort_order"]))[:q_review]
    lesson = [c for c in cards if is_lesson(c) and is_new(c)]
    fresh = [c for c in cards if is_new(c) and not is_lesson(c)][:q_new]
    queue = {c["id"]: "到期复习（长期计划）" for c in due}
    queue.update({c["id"]: "今天新学（睡前复习）" for c in lesson})
    queue.update({c["id"]: "渐进新卡" for c in fresh})

    def lesson_label(c):
        m = re.search(r"第[一二三四五六七八九十百\d]+(至[一二三四五六七八九十百\d]+)?课", c.get("source", ""))
        return m.group(0) if m else "（教材未标课次，见出处）"

    def enrich(c):
        pr = p(c) or {}
        de, zh = lines_de_zh(c["front"])
        box = pr.get("box", 0)
        return {
            "编号": c["sort_order"], "id": c["id"], "德语": de, "中文": zh,
            "例句": [e for e in c.get("example", "").split(" / ") if e],
            "课次": lesson_label(c), "新学日期": c.get("lesson_date") or "（长期计划）", "出处": c.get("source", ""),
            "主题": c["topic"], "语法点": c["rule"], "题型": c["card_type"], "等级": c.get("level", "A1"), "标签": c.get("tags", []),
            "待核对": c.get("needs_review", False),
            "掌握程度": LEVEL[box] if pr.get("due") else "新卡（未自评）", "掌握盒号": box, "自评次数": pr.get("seen", 0),
            "复习间隔天数": INTERVALS[box] if pr.get("due") else 0,
            "下次复习日期": day_key(pr["due"]) if pr.get("due") else "",
            "今日到期": c["id"] in queue, "今日队列": queue.get(c["id"], ""),
            "正面全文": c["front"], "背面自测": c["back"],
        }

    rich = [enrich(c) for c in cards]
    gen = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M 北京时间")
    head = f"逻辑日 {today}（北京时间凌晨 4 点换日）| 共 {len(cards)} 张 | 生成于 {gen}（每次有新卡或进度同步都会重新生成，另每天 04:05 定时重建）"

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    for f in SHELL:
        shutil.copy(ROOT / f, OUT / f)
    shutil.copytree(ROOT / "data", OUT / "data")
    (OUT / ".nojekyll").write_text("")

    def w(name, text):
        (OUT / name).write_text(text, encoding="utf-8")

    # cards.txt
    out = [f"德语语法卡 · 全量卡片（纯文本）", head,
           "说明：「编号 #」＝卡片顺序号，陪练按它查卡；「德语」「中文」为自动抽取，完整卡面一律以「正面全文」「背面自测」为准。", ""]
    for r in rich:
        out += [f"===== #{r['编号']} (id {r['id']}) =====",
                "德语：" + " ｜ ".join(r["德语"]) if r["德语"] else "德语：（见正面全文）",
                "中文：" + " ｜ ".join(r["中文"]) if r["中文"] else "中文：（见正面全文）",
                "例句：" + " ｜ ".join(r["例句"]),
                f"课次：{r['课次']}　新学日期：{r['新学日期']}", f"出处：{r['出处']}",
                f"主题：{r['主题']}　题型：{r['题型']}　等级：{r['等级']}", f"语法点：{r['语法点']}",
                "标签：" + "、".join(r["标签"]),
                f"掌握程度：{r['掌握程度']}（盒号 {r['掌握盒号']}，自评 {r['自评次数']} 次）　下次复习日期：{r['下次复习日期'] or '—'}",
                f"今日队列：{r['今日队列'] or '—'}",
                "--- 正面全文 ---", r["正面全文"], "--- 背面自测 ---", r["背面自测"], ""]
    w("cards.txt", "\n".join(out))
    w("cards.json", json.dumps({"说明": "只读数据；完整卡面见「正面全文」「背面自测」；原始数据在 data/cards.json", "逻辑日": today,
                               "生成时间": gen, "卡片总数": len(rich), "卡片": rich}, ensure_ascii=False, indent=1))

    # today
    groups = [("到期复习（长期计划）", due), ("今天新学（睡前复习）", lesson), ("渐进新卡", fresh)]
    tj = {"逻辑日": today, "共": len(queue),
          "配额": {"复习上限": REVIEW_LIMIT, "复习已用": daily.get("k", 0), "复习剩余": q_review,
                 "新卡上限": NEW_LIMIT, "新卡已用": daily.get("n", 0), "新卡剩余": q_new}}
    tt = [f"今日待复习（选取按到期日、展示按编号）", head, f"共 {len(queue)} 张", ""]
    for name, lst in groups:
        lst = sorted(lst, key=lambda c: c["sort_order"])
        tj[name] = [enrich(c) for c in lst]
        tt.append(f"########## {name}：{len(lst)} 张 ##########")
        for c in lst:
            r = enrich(c)
            tt += [f"===== #{r['编号']} (id {r['id']}) · {r['主题']} · {r['掌握程度']} =====", "--- 正面全文 ---", r["正面全文"],
                   "--- 背面自测 ---", r["背面自测"], ""]
        tt.append("")
    w("today.json", json.dumps(tj, ensure_ascii=False, indent=1))
    w("today.txt", "\n".join(tt))

    # summary
    by_topic = collections.OrderedDict()
    for c in cards:
        by_topic.setdefault(c["topic"], []).append(c)
    batches = collections.OrderedDict()
    for c in cards:
        batches.setdefault(c.get("lesson_date") or "（长期计划）", []).append(c)
    mastery = collections.Counter(r["掌握程度"] for r in rich)
    summary = {"逻辑日": today, "生成时间": gen, "卡片总数": len(cards), "有进度的卡": sum(1 for r in rich if r["自评次数"]),
               "今日待复习": len(queue), "其中到期复习": len(due), "其中今天新学": len(lesson), "其中渐进新卡": len(fresh),
               "按主题": {k: len(v) for k, v in by_topic.items()}, "按掌握程度": dict(mastery),
               "按新学批次": {k: len(v) for k, v in batches.items()}}
    w("summary.json", json.dumps(summary, ensure_ascii=False, indent=1))

    # knowledge.md
    km = ["# 德语 A1 知识地图（自动生成）", "", f"- {head}", f"- 共 {len(cards)} 张卡，{len(by_topic)} 个主题。能练什么只认这里列出的卡。", "",
          "## 一、按主题（括号内为卡片编号 #）", ""]
    for t, lst in by_topic.items():
        nums = [c["sort_order"] for c in lst]
        km.append(f"### {t}（{len(lst)} 张）")
        km += [f"- #{c['sort_order']}. {clip(c['rule'], 140)}" for c in lst]
        km.append("")
    km += ["## 二、按日期的新学批次（课程表里列了但这里没有的 = 还没学）", ""]
    for k, lst in batches.items():
        if k.startswith("（"):
            km.append(f"- 长期计划卡：{len(lst)} 张")
        else:
            km.append(f"- {k}：{len(lst)} 张，编号 #{lst[0]['sort_order']}–#{lst[-1]['sort_order']}，主题 " + "、".join(dict.fromkeys(c["topic"] for c in lst)))
    km += ["", "## 三、不教的边界",
           "- 不做词汇卡（单个生词交给背单词软件）；不做定冠词/不定冠词变格表、人称代词 1–4 格变格表（学习者自制自背）。",
           "- 不教 A2 及以上语法；不提前教课程表里有、卡片库里还没有的内容。",
           "- 讲解：大白话，术语第一次出现给一句白话定义；德语句子配「逐词英文」+「中文意思」。", "",
           "## 四、复习口径",
           f"- 间隔 {INTERVALS} 天；每天长期到期复习上限 {REVIEW_LIMIT}，长期新卡渐进 {NEW_LIMIT}；当天新学（lesson_date=今天）整批进队列、不受配额限制。",
           "- 北京时间凌晨 4 点换日。忘了→明天再见；模糊→升一级、半间隔；记得→升一级、完整间隔。"]
    w("knowledge.md", "\n".join(km))

    # course notes
    cn = ROOT / "course-notes.md"
    w("course-notes.txt", f"课程安排备注（给 AI 的背景，不是学习卡）\n{head}\n今日待复习 {len(queue)} 张；最近批次：" +
      "、".join(f"{k} {len(v)} 张" for k, v in list(batches.items())[-3:] if not k.startswith("（")) +
      "\n课程表是「计划」≠「已掌握」：能练什么只认 cards.json / today.txt。\n\n" + (cn.read_text(encoding="utf-8") if cn.exists() else ""))

    # brief.txt —— 一页纸
    links = [("一页纸（本页）", "brief.txt"), ("全部卡片全文", "cards.txt"), ("全部卡片 JSON", "cards.json"),
             ("今日待复习全文", "today.txt"), ("今日待复习 JSON", "today.json"), ("统计", "summary.json"),
             ("知识地图", "knowledge.md"), ("课程安排备注", "course-notes.txt"), ("接手手册（给 AI）", "AGENTS.md"),
             ("复习 App", "")]
    br = ["德语语法卡 · 一页纸（给 Claude / GPT 等 AI）", head, "",
          "【我们在做什么】学习者 Rui 在学德语 A1，把课本/课堂照片发给 AI，AI 做成「先教后测」的语法规则卡，放在 GitHub 仓库 ry964/german-cards，"
          "GitHub Pages 上的 PWA 复习，进度通过 GitHub 同步。任何 AI 接手先读 AGENTS.md。", "",
          f"【此刻进度】共 {len(cards)} 张 / {len(by_topic)} 个主题；掌握分布：" + "、".join(f"{k} {v}" for k, v in mastery.items()),
          "【主题】" + "、".join(f"{k} {len(v)}" for k, v in by_topic.items()),
          "【新学批次】" + "、".join(f"{k} {len(v)} 张" for k, v in batches.items() if not k.startswith("（")), "",
          f"【今日待复习】共 {len(queue)} 张（到期复习 {len(due)} / 今天新学 {len(lesson)} / 渐进新卡 {len(fresh)}）"]
    for name, lst in groups:
        for c in sorted(lst, key=lambda c: c["sort_order"]):
            br.append(f"  #{c['sort_order']} [{name[:4]}] {c['topic']}：{clip(c['rule'], 200)}")
    br += ["  （逐卡全文见 today.txt）", "",
           "【知识边界】只练卡片库里有的；不做词汇卡、不做变格表、不教 A2；课程表是计划不是已掌握。",
           f"【复习机制】间隔 {INTERVALS} 天；长期到期上限 {REVIEW_LIMIT}/天、新卡 {NEW_LIMIT}/天；当天新学整批睡前复习；北京时间 4 点换日。", "",
           "【链接】（公开、免登录、无需参数）"] + [f"  {n}：{BASE}/{u}" for n, u in links]
    w("brief.txt", "\n".join(br))
    shutil.copy(ROOT / "AGENTS.md", OUT / "AGENTS.md")
    w("llms.txt", "\n".join(br))
    print(f"built _site: {len(cards)} cards, today {len(queue)} ({today})")


if __name__ == "__main__":
    main()
