#!/usr/bin/env python3
"""把 App 和「给 AI 看的纯文本」一起生成到 _site/，由 GitHub Actions 部署到 GitHub Pages。
本地预览：python3 tools/build_feed.py && python3 -m http.server -d _site 8000
算法常量必须和 index.html 保持一致。"""
import json, shutil, pathlib, datetime, re, collections

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
INTERVALS = [0, 2, 4, 8, 16, 30, 60]
REVIEW_LIMIT, NEW_LIMIT, DAY_START_BJT = 50, 10, 4  # 单位：句子卡（每张原卡的 items）
LEVEL = ["刚学", "初步", "熟悉中", "较熟", "熟练", "牢固", "牢固"]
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

    # 复习单位是句子卡：id = 原卡 id-序号；没自评过的句子继承原卡进度（和 index.html 的 upgradeState 一致）
    items = []
    for c in cards:
        for x in c.get("items", []):
            items.append({**x, "id": f'{c["id"]}-{x["n"]}', "label": f'#{c["sort_order"]}-{x["n"]}', "card": c,
                          "sort": c["sort_order"] * 1000 + x["n"]})

    def p(it):
        r = prog.get(it["id"])
        if r:
            return r
        par = prog.get(str(it["card"]["id"]))
        return {"box": par.get("box", 0), "due": par["due"], "seen": 0} if par and par.get("due") else None
    is_new = lambda it: not p(it) or not p(it).get("due")
    is_due = lambda it: is_new(it) or day_key(p(it)["due"]) <= today
    is_lesson = lambda it: bool(it["card"].get("lesson_date")) and it["card"]["lesson_date"] == today
    q_review = max(0, REVIEW_LIMIT - daily.get("k", 0))
    q_new = max(0, NEW_LIMIT - daily.get("n", 0))
    due = sorted([it for it in items if not is_new(it) and is_due(it) and not is_lesson(it)],
                 key=lambda it: (p(it)["due"], it["sort"]))[:q_review]
    lesson = [it for it in items if is_lesson(it) and is_new(it)]
    fresh = [it for it in items if is_new(it) and not is_lesson(it)][:q_new]
    queue = {it["id"]: "到期复习（长期计划）" for it in due}
    queue.update({it["id"]: "今天新学（睡前复习）" for it in lesson})
    queue.update({it["id"]: "渐进新句" for it in fresh})

    def level(it):
        pr = p(it) or {}
        return LEVEL[pr.get("box", 0)] if pr.get("due") else "新句子"

    def item_line(it):
        pr = p(it) or {}
        nxt = day_key(pr["due"]) if pr.get("due") else "—"
        if it.get("kind") == "dq":
            head = [f'{it["label"]}  德语问：{it["q"]}', f'    答：{it["de"]}', f'    中文：{it["zh"]}']
        else:
            head = [f'{it["label"]}  中：{it["zh"]}' + (f'（意思：{it["cn"]}）' if it.get("cn") else ""), f'    德：{it["de"]}']
        return head + [f'    重点：{it["focus"]}',
                f'    掌握：{level(it)}　下次：{nxt}' + (f'　今日：{queue[it["id"]]}' if it["id"] in queue else "")]

    def lesson_label(c):
        m = re.search(r"第[一二三四五六七八九十百\d]+(至[一二三四五六七八九十百\d]+)?课", c.get("source", ""))
        return m.group(0) if m else "（教材未标课次，见出处）"

    def enrich(c):
        pr = prog.get(str(c["id"])) or {}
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
            "今日到期": any(it["card"] is c for it in items if it["id"] in queue),
            "正面全文": c["front"], "背面自测": c["back"],
            "句子卡": [{"编号": it["label"], "中文提示": it["zh"], "中文意思": it.get("cn", ""), "德语问": it.get("q", ""), "德语": it["de"],
                      "逐词英文": it.get("gloss", ""), "重点": it["focus"],
                      "类型": {"qa": "问答", "dq": "德语问德语答"}.get(it.get("kind"), "说句子"), "掌握程度": level(it),
                      "下次复习日期": day_key(p(it)["due"]) if p(it) and p(it).get("due") else "",
                      "今日队列": queue.get(it["id"], "")} for it in items if it["card"] is c],
        }

    rich = [enrich(c) for c in cards]
    gen = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M 北京时间")
    head = f"逻辑日 {today}（北京时间凌晨 4 点换日）| 共 {len(cards)} 张原卡、{len(items)} 句 | 生成于 {gen}（每次有新卡或进度同步都会重新生成，另每天 04:05 定时重建）"

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    for f in SHELL:
        shutil.copy(ROOT / f, OUT / f)
    # 源文件分开存放，Pages 仍发布含所有录音的单文件首页。
    import hashlib
    page = OUT / "index.html"
    src = page.read_bytes()
    extra = (ROOT / "book-audio.js").read_bytes()
    tag = b'<script src="./book-audio.js"></script>\n'
    slot = b'...globalThis.bookAudio'
    prefix = b'globalThis.bookAudio={'
    if (src.count(tag) != 1 or src.count(slot) != 1
            or not extra.startswith(prefix) or not extra.endswith(b'};\n')):
        raise ValueError("Invalid book audio bundle")
    merged = src.replace(tag, b"").replace(slot, extra[len(prefix):-3])
    digest = hashlib.sha256(merged).hexdigest()
    if f"const EXPECT='{digest}'" not in (OUT / "sw.js").read_text(encoding="utf-8"):
        raise ValueError("Page does not match the offline release")
    page.write_bytes(merged)
    shutil.copytree(ROOT / "data", OUT / "data", ignore=shutil.ignore_patterns("vocab*.json", "a1_wordlist.json"))
    if (ROOT / "audio").exists():
        shutil.copytree(ROOT / "audio", OUT / "audio")   # 发音录音（tools/build_audio.py 生成）
    (OUT / ".nojekyll").write_text("")

    def w(name, text):
        (OUT / name).write_text(text, encoding="utf-8")

    # cards.txt
    out = [f"德语语法卡 · 全量卡片（纯文本）", head,
           "说明：「#65」＝原卡编号，「#65-1」＝它下面的第 1 张句子卡。复习和出题以句子卡为单位：看中文（或场景）说德语；「德语问」类是听德语提问、用德语回答；「重点」是这句要记住的一点。",
           "「讲解（原卡正面全文）」是背景，第一次学时看；「原卡自测」是旧版自测，留作参考。", ""]
    for r in rich:
        out += [f"===== #{r['编号']} (id {r['id']}) =====",
                "德语：" + " ｜ ".join(r["德语"]) if r["德语"] else "德语：（见正面全文）",
                "中文：" + " ｜ ".join(r["中文"]) if r["中文"] else "中文：（见正面全文）",
                "例句：" + " ｜ ".join(r["例句"]),
                f"课次：{r['课次']}　新学日期：{r['新学日期']}", f"出处：{r['出处']}",
                f"主题：{r['主题']}　题型：{r['题型']}　等级：{r['等级']}", f"语法点：{r['语法点']}",
                "标签：" + "、".join(r["标签"]),
                "--- 句子卡 ---"] + [l for it in items if it["card"]["id"] == r["id"] for l in item_line(it)] + [
                "--- 讲解（原卡正面全文）---", r["正面全文"], "--- 原卡自测 ---", r["背面自测"], ""]
    w("cards.txt", "\n".join(out))
    w("cards.json", json.dumps({"说明": "只读数据；完整卡面见「正面全文」「背面自测」；原始数据在 data/cards.json", "逻辑日": today,
                               "生成时间": gen, "卡片总数": len(rich), "卡片": rich}, ensure_ascii=False, indent=1))

    # today
    groups = [("到期复习（长期计划）", due), ("今天新学（睡前复习）", lesson), ("渐进新句", fresh)]
    tj = {"逻辑日": today, "共": len(queue),
          "配额": {"复习上限": REVIEW_LIMIT, "复习已用": daily.get("k", 0), "复习剩余": q_review,
                 "新卡上限": NEW_LIMIT, "新卡已用": daily.get("n", 0), "新卡剩余": q_new}}
    tt = [f"今日待复习（选取按到期日、展示按编号；单位是句子卡）", head, f"共 {len(queue)} 句", ""]
    for name, lst in groups:
        lst = sorted(lst, key=lambda it: it["sort"])
        tj[name] = [{"编号": it["label"], "中文提示": it["zh"], "德语问": it.get("q", ""), "德语": it["de"], "重点": it["focus"], "掌握程度": level(it),
                     "原卡": it["card"]["sort_order"], "主题": it["card"]["topic"]} for it in lst]
        tt.append(f"########## {name}：{len(lst)} 句 ##########")
        seen = set()
        for it in lst:
            c = it["card"]
            if c["id"] not in seen:
                seen.add(c["id"])
                tt += ["", f"===== 原卡 #{c['sort_order']} · {c['topic']} =====", "--- 讲解（原卡正面全文）---", c["front"], "--- 今天要练的句子 ---"]
            tt += item_line(it)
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
    mastery = collections.Counter(level(it) for it in items)
    summary = {"逻辑日": today, "生成时间": gen, "原卡总数": len(cards), "句子卡总数": len(items),
               "今日待复习（句）": len(queue), "其中到期复习": len(due), "其中今天新学": len(lesson), "其中渐进新句": len(fresh),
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
           f"- 复习单位是句子卡（一句一卡，看中文说德语）。间隔 {INTERVALS} 天；每天长期到期复习上限 {REVIEW_LIMIT} 句，长期新句渐进 {NEW_LIMIT} 句；当天新学（lesson_date=今天）整批进队列、不受配额限制。",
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
          "【我们在做什么】学习者 Rui 在学德语 A1，把课本/课堂照片发给 AI，AI 做成语法卡：每张原卡有一段讲解，下面拆成几张「句子卡」，"
          "一句一卡、看中文说德语。放在 GitHub 仓库 ry964/german-cards，GitHub Pages 上的 PWA 复习，进度通过 GitHub 同步。任何 AI 接手先读 AGENTS.md。", "",
          f"【此刻进度】共 {len(cards)} 张原卡、{len(items)} 句 / {len(by_topic)} 个主题；句子掌握分布：" + "、".join(f"{k} {v}" for k, v in mastery.items()),
          "【主题】" + "、".join(f"{k} {len(v)}" for k, v in by_topic.items()),
          "【新学批次】" + "、".join(f"{k} {len(v)} 张" for k, v in batches.items() if not k.startswith("（")), "",
          f"【今日待复习】共 {len(queue)} 句（到期复习 {len(due)} / 今天新学 {len(lesson)} / 渐进新句 {len(fresh)}）"]
    for name, lst in groups:
        for it in sorted(lst, key=lambda it: it["sort"]):
            br.append(f"  {it['label']} [{name[:4]}] " + (f"{it['q']} → {it['de']}" if it.get("kind") == "dq" else f"{it['zh']} → {it['de']}"))
    br += ["  （逐句和讲解见 today.txt）", "",
           "【知识边界】只练卡片库里有的；不做词汇卡、不做变格表、不教 A2；课程表是计划不是已掌握。",
           f"【复习机制】一句一卡，看中文说德语；间隔 {INTERVALS} 天；长期到期上限 {REVIEW_LIMIT} 句/天、新句 {NEW_LIMIT} 句/天；当天新学整批睡前复习；北京时间 4 点换日。", "",
           "【链接】（公开、免登录、无需参数）"] + [f"  {n}：{BASE}/{u}" for n, u in links]
    w("brief.txt", "\n".join(br))
    shutil.copy(ROOT / "AGENTS.md", OUT / "AGENTS.md")
    w("llms.txt", "\n".join(br))
    print(f"built _site: {len(cards)} cards / {len(items)} items, today {len(queue)} ({today})")


if __name__ == "__main__":
    main()
