"""找出课程里出现、但既不在 A1 官方词表、也还没收进 data/vocab.json 的词。加新卡或新听写原文之后跑一次。

用法：pip install simplemma && python3 tools/vocab_check.py
输出的是候选：人名地名、发音练习片段、数字这类不用收；真正的新词按 data/vocab.json 的格式补进去（AGENTS.md §5.7）。
"""
import json, pathlib, re, sys
try:
    import simplemma
except ImportError:
    sys.exit("先装词形还原库：pip install simplemma")

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT / "data"
cards = json.loads((D / "cards.json").read_text(encoding="utf-8"))
texts = json.loads((D / "texts.json").read_text(encoding="utf-8"))
a1 = json.loads((D / "a1_wordlist.json").read_text(encoding="utf-8"))
vocab = json.loads((D / "vocab.json").read_text(encoding="utf-8"))["words"]

def norm(h):
    h = h.split(",")[0]; h = re.sub(r"\(.*?\)", "", h); h = re.sub(r"\s-[ÄÖÜäöü].*$", "", h)
    return h.replace("–", "").strip()
KNOWN = set()
for h in a1["entries"]:
    for part in re.split(r"[/ ]", norm(h)):
        part = part.strip("-.").strip()
        if part: KNOWN.add(part.lower())
KNOWN |= {w.lower() for w in a1["groups"]}
# 代词、冠词、物主词等功能词：不算生词
KNOWN |= set("""ich du er sie es wir ihr mich dich ihn uns euch mir dir ihm ihnen der die das den dem des ein eine einen einem einer eines
mein dein sein unser euer kein dieser jeder am im ins zum zur vom beim ans aufs""".split())
for v in vocab:
    for w in [v.get("lem", ""), re.sub(r"^(der|die|das) |（.*?）|!$", "", v["de"]).strip()]:
        for part in w.split():
            if part: KNOWN.add(part.lower())
# 不用收的：人名地名、发音练习片段、英文借词感叹
IGNORE = set("""max anna hans hanna antonia philip leoni snow miriam hannes alex berlin shanghai münchen nanjing beijing hamburg rom
susanne peter thomas maria monika xiaoming harbin peking shenzhen university business hotpot ok hi hey cool tschau wow ah
ch schp scht sik snake sp st su takt zoo fanta""".split())

# 词形还原库认错的变位形式 → 原形（遇到新的就往这里加）
ALIAS = {"gefällt": "gefallen", "weißt": "wissen", "fängt": "anfangen", "buchstabiert": "buchstabieren", "gerne": "gern",
         "wieviel": "wie", "anderen": "ander", "gute": "gut", "hast": "haben", "mach": "machen"}
UML = str.maketrans("äöü", "aou")

def known(lem, tok):
    l, t = lem.lower(), tok.lower()
    l2 = simplemma.lemmatize(t, lang="de").lower()
    if any(x in KNOWN or x in IGNORE for x in (l, t, l2, ALIAS.get(t, ""))): return True
    for suf in ("in", "innen"):
        if l.endswith(suf) and (l[: -len(suf)] in KNOWN or l[: -len(suf)].translate(UML) in KNOWN): return True
    if re.fullmatch(r"[a-zäöüß]*(zig|zehn|hundert|tausend|ßig)", l): return True   # 数字
    return False

found = {}
def scan(text, src):
    for tok in re.findall(r"[A-Za-zÄÖÜäöüß]+(?:-[A-Za-zÄÖÜäöüß]+)?", text):
        if len(tok) < 2 or re.fullmatch(r"[A-Z](-[A-Z])+", tok): continue
        lem = simplemma.lemmatize(tok, lang="de")
        if not known(lem, tok): found.setdefault(lem, (tok, src))
for c in sorted(cards, key=lambda c: int(c["sort_order"])):
    for it in c.get("items", []):
        scan(it["de"] + " " + it.get("q", ""), f"#{c['sort_order']}-{it['n']}")
for t in texts:
    scan(re.sub(r"\b[ABC]: ", "", t["text"]), f"原文{t['n']}")
if not found:
    print("没有新词：课程里的词要么在 A1 词表里，要么已经在 data/vocab.json 里。")
else:
    print(f"{len(found)} 个候选（不在 A1 词表、也不在 vocab.json）：")
    for lem, (tok, src) in sorted(found.items(), key=lambda kv: kv[0].lower()):
        print(f"  {lem}（原文写作 {tok}）  {src}")
