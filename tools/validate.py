#!/usr/bin/env python3
"""写卡前/提交前校验：python3 tools/validate.py
对应手册 AGENTS.md §4.6 校验清单。有错误时退出码 1（GitHub Action 也会跑它，失败就不部署）。"""
import json, re, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
REQUIRED = ["id", "sort_order", "card_type", "topic", "level", "tags", "source",
            "lesson_date", "needs_review", "rule", "example", "front", "back"]
CARD_TYPES = {"规则触发", "例外清单", "最小对立", "例句填空", "场景决策", "错误更正", "场景表达"}
BANNED = ["名D", "名A", "先三后四", "间三直四"]  # 黑话缩写
# 逐词英文里的语法标注：「Fahrrad=bike[n. Akk]」「Ich=I[Sg. Nom]」「mit=with[+Dat]」
GRAM = re.compile(r"^((m\.|f\.|n\.|Pl\.|Sg\.) )?(Nom|Gen|Dat|Akk)$|^\+(Akk|Dat|Gen)$")


def main():
    cards = json.loads((ROOT / "data/cards.json").read_text(encoding="utf-8"))
    errs, warns = [], []
    ids, sorts, legacy = set(), [], []
    seen_de, n_items = {}, 0
    for c in cards:
        tag = f"#{c.get('sort_order')} (id {c.get('id')})"
        for k in REQUIRED:
            if k not in c:
                errs.append(f"{tag} 缺字段 {k}")
        if c["id"] in ids:
            errs.append(f"{tag} id 重复")
        ids.add(c["id"]); sorts.append(c["sort_order"])
        front, back = c.get("front", ""), c.get("back", "")
        if not back.startswith("自测"):
            errs.append(f"{tag} back 必须以「自测：」开头")
        if "自测：" in front:
            errs.append(f"{tag} front 不得含「自测：」")
        for field in ("front", "back", "rule"):
            v = c.get(field, "")
            if "**" in v or re.search(r"^#{1,6} ", v, re.M):
                errs.append(f"{tag} {field} 有 Markdown 残留（** 或 #）")
            if "\\n" in v:
                errs.append(f"{tag} {field} 含字面量 \\n（应为真实换行）")
            for b in BANNED:
                if b in v:
                    errs.append(f"{tag} {field} 含黑话「{b}」")
        if c.get("card_type") not in CARD_TYPES:
            errs.append(f"{tag} card_type「{c.get('card_type')}」不在题型清单 {sorted(CARD_TYPES)}")
        de = len(re.findall(r"^\s*逐词英文", front, re.M)); zh = len(re.findall(r"^\s*中文意思", front, re.M))
        if de == 0 or zh == 0:
            (legacy.append(c["sort_order"]) if c["id"] <= 130 else errs.append(f"{tag} 新卡正面必须有「逐词英文 / 中文意思」成对句子"))
        elif de != zh:
            errs.append(f"{tag} 逐词英文({de}) 与 中文意思({zh}) 数量不成对")
        if c.get("lesson_date") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["lesson_date"]):
            errs.append(f"{tag} lesson_date 格式应为 YYYY-MM-DD 或 null")
        if not c.get("tags"):
            warns.append(f"{tag} tags 为空")
        # 句子卡（§4.9）：每张原卡至少 1 句；一句一卡，看中文说德语
        its = c.get("items")
        if not isinstance(its, list) or not its:
            errs.append(f"{tag} 缺少句子卡 items（每张卡至少拆出 1 句，见 AGENTS.md §4.9）")
            its = []
        for k, it in enumerate(its, 1):
            itag = f"#{c.get('sort_order')}-{k}"
            if it.get("n") != k:
                errs.append(f"{itag} 序号 n 应为 {k}（从 1 连续，只往后加）")
            for f in ("zh", "de", "focus"):
                if not str(it.get(f, "")).strip():
                    errs.append(f"{itag} 缺 {f}")
            if it.get("kind", "say") not in ("say", "qa", "dq"):
                errs.append(f"{itag} kind 只能是 say、qa 或 dq")
            if it.get("kind") == "dq" and not str(it.get("q", "")).strip():
                errs.append(f"{itag} dq（德语问德语答）缺德语问句 q")
            if len(it.get("focus", "")) > 45:
                warns.append(f"{itag} 重点超过 45 字，只写一个点")
            for f in ("zh", "de", "focus", "gloss", "q", "cn"):
                v = str(it.get(f, ""))
                if "**" in v or "\\n" in v or "\n" in v:
                    errs.append(f"{itag} {f} 有 Markdown 残留或换行")
            g = it.get("gloss", "")
            if g and any("=" not in t for t in g.split(" · ")):
                errs.append(f"{itag} gloss 格式应为「德语=英文 · 德语=英文」")
            for t in g.split(" · ") if g else []:
                m = re.search(r"\[([^\]]*)\]$", t)
                if m and not GRAM.match(m.group(1)):
                    errs.append(f"{itag} 语法标注「{m.group(1)}」格式不对，应为 m./f./n./Pl./Sg. ＋ Nom/Gen/Dat/Akk，或介词 +Dat / +Akk")
            key = (it.get("q", "") + " → " + it.get("de", "")).strip()
            if key in seen_de:
                warns.append(f"{itag} 德语和 {seen_de[key]} 重复")
            seen_de.setdefault(key, itag)
            n_items += 1
    if sorted(sorts) != list(range(1, len(cards) + 1)):
        errs.append("sort_order 不是从 1 开始连续不重复（# 编号被陪练 AI 引用，只能往后追加，不要重排）")

    prog = json.loads((ROOT / "data/progress.json").read_text(encoding="utf-8"))
    for k in prog.get("progress", {}):
        if int(k.split("-")[0]) not in ids:
            warns.append(f"progress 里有不存在的卡 id {k}")

    if legacy:
        warns.append(f"{len(legacy)} 张旧卡正面没有「逐词英文 / 中文意思」（WorkBuddy 早期卡，#{legacy[0]}…#{legacy[-1]}）；新卡必须有")
    for w in warns:
        print("⚠️ ", w)
    for e in errs:
        print("❌", e)
    print(f"共 {len(cards)} 张卡、{n_items} 句；错误 {len(errs)}，提醒 {len(warns)}")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
