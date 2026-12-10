"""给每张句子卡（和逐词小块里的每个德语词）生成真人感发音，存到 audio/，App 直接播放。

声音来源（按优先级）：
  1. 微软 Azure 官方接口：有 AZURE_SPEECH_KEY + AZURE_SPEECH_REGION 时用（目前没配，用户注册 Azure 没成功）。
  2. Edge 神经语音（AUDIO_ENGINE=edge，GitHub Actions 里默认用这个）：微软同款神经语音，不用账号。
     句子用女声，「德语问」的问句和对话里的另一方用男声。这是 Edge 浏览器朗读功能的非官方接口，可能哪天失效：
     失效的句子自动改用 Piper 补上（下次运行会再试 Edge）。
  3. 开源 Piper：环境变量 PIPER_MODEL 指向 de_DE-thorsten-high.onnx。既是 Edge 的后备，也能单独用。
  都没有：什么也不做，保留现有录音。

文件名＝声音来源＋声音＋文字的哈希，文字一改就会重新生成；不再用到的旧文件会删掉。
清单 audio/index.json：{"engine": ..., "files": {"<句子id>:de": {"f": 文件名, "t": 文字哈希}, "<句子id>:q": ..., "w:<词>": ...,
  "v:<生词id>": 背单词页的词, "vx:<生词id>": 背单词页里不是句子卡的例句}}

用法：python3 tools/build_audio.py [--max N]
  退出码 0＝全部完成；3＝这一轮生成了 N 个、还有没做完的（GitHub Actions 会分批提交后接着跑）；其他＝出错。
"""
import hashlib, json, os, pathlib, re, subprocess, sys, tempfile, time, urllib.request, urllib.error, wave
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
AUDIO = ROOT / "audio"
MANIFEST = AUDIO / "index.json"

# 卡面写法 → 朗读写法。尽量别用：录音必须和卡上的字一模一样，否则用户会觉得「语音和文字对不上」（2026-12-07）。
# 遇到 TTS 会读错的写法（比如价格写成 2,79 Euro），直接把卡上的德语改成说出口的样子。键按「#编号-n」。
SAY_OVERRIDE = {}


def sha(s, n=16):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:n]


def clean(t):
    t = re.sub(r"\s*[↘↗]", "", t)
    t = t.replace(" / ", ". ")
    return t.strip()


def units(cards):
    """返回 [(key, 文字哈希, [(声音 A/B, 朗读文字), ...])]"""
    out, words = [], {}
    for c in sorted(cards, key=lambda c: c["sort_order"]):
        for it in c.get("items", []):
            iid, label = f'{c["id"]}-{it["n"]}', f'#{c["sort_order"]}-{it["n"]}'
            kind = it.get("kind", "say")
            if kind == "qa":
                continue
            if kind == "dq":
                out.append((iid + ":q", sha(it["q"], 8), [("B", clean(it["q"]))]))
            text = SAY_OVERRIDE.get(label, it["de"])
            turns = [clean(x) for x in re.split(r"\s+–\s+", text) if clean(x)]
            segs = [("A" if i % 2 == 0 else "B", t) for i, t in enumerate(turns)]
            out.append((iid + ":de", sha(it["de"], 8), segs))
            for tok in (it.get("gloss") or "").split(" · "):
                w = tok.split("=", 1)[0].strip().replace("-", " ")
                if len(w) >= 1 and re.search(r"[A-Za-zÄÖÜäöüß0-9]", w) and not w.startswith(("’", "'")):
                    words[w] = 1
    for w in words:
        out.append(("w:" + w, sha(w, 8), [("A", w)]))
    return out


def vocab_units(vocab):
    """背单词页（words.html）：每个词念一遍（名词带冠词）；例句如果不是现成的句子卡录音，单独生成。
    显示里带括号的（umfahren（可分）/（不可分））重音不同、TTS 分不出，不单独念词，App 改放例句。"""
    out = []
    for v in vocab:
        say = re.sub(r"\s+", " ", v["de"]).strip()
        if "（" not in say:
            out.append(("v:" + v["id"], sha(say, 8), [("A", say)]))
        ex = v.get("ex") or {}
        if ex.get("de") and not ex.get("key"):
            out.append(("vx:" + v["id"], sha(ex["de"], 8), [("A", clean(ex["de"]))]))
    return out


class Azure:
    def __init__(self, key, region):
        self.key, self.region = key, region
        self.voices = {"A": os.environ.get("AZURE_VOICE_A", "de-DE-KatjaNeural"), "B": os.environ.get("AZURE_VOICE_B", "de-DE-ConradNeural")}
        self.id = "azure:" + self.voices["A"] + "+" + self.voices["B"]
        self.last = 0.0

    def synth(self, segs, path):
        ssml = "<speak version='1.0' xml:lang='de-DE' xmlns='http://www.w3.org/2001/10/synthesis'>" + "".join(
            f"<voice name='{self.voices[v]}'>{escape(t)}</voice>" for v, t in segs) + "</speak>"
        url = f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1"
        for attempt in range(8):
            wait = 3.3 - (time.time() - self.last)          # 免费档每分钟最多 20 次
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            req = urllib.request.Request(url, data=ssml.encode("utf-8"), method="POST", headers={
                "Ocp-Apim-Subscription-Key": self.key, "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3", "User-Agent": "german-cards"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    path.write_bytes(r.read())
                return
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503):
                    time.sleep(float(e.headers.get("Retry-After") or 15))
                    continue
                raise SystemExit(f"Azure 返回 {e.code}：{e.read()[:300]!r}（检查密钥和区域）")
            except urllib.error.URLError:
                time.sleep(10)
        raise SystemExit("Azure 多次重试仍失败")


class Edge:
    """Edge 朗读的神经语音（edge-tts）。一段一段合成，对话按轮换人，中间留 0.35 秒停顿。失败返回 False。"""
    def __init__(self):
        import edge_tts  # noqa
        self.edge_tts = edge_tts
        self.voices = {"A": os.environ.get("EDGE_VOICE_A", "de-DE-KatjaNeural"), "B": os.environ.get("EDGE_VOICE_B", "de-DE-ConradNeural")}
        self.id = "edge:" + self.voices["A"] + "+" + self.voices["B"]
        self.fails = 0
        with tempfile.TemporaryDirectory() as d:
            sil = pathlib.Path(d) / "s.mp3"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.35",
                            "-c:a", "libmp3lame", "-b:a", "48k", str(sil)], check=True)
            self.silence = sil.read_bytes()

    def _one(self, voice, text):
        import asyncio
        for attempt in range(4):
            try:
                buf = bytearray()
                async def run():
                    async for ch in self.edge_tts.Communicate(text, voice).stream():
                        if ch["type"] == "audio":
                            buf.extend(ch["data"])
                asyncio.run(run())
                if buf:
                    time.sleep(0.2)
                    return bytes(buf)
            except Exception as e:  # 网络或服务端问题：等一下再试
                print(f"  Edge 出错（第 {attempt + 1} 次）：{e}", flush=True)
            time.sleep(3 * (attempt + 1))
        return None

    def synth(self, segs, path):
        if self.fails >= 15:          # 连续失败太多，说明通道已失效，这一轮不再试
            return False
        parts = []
        for v, t in segs:
            b = self._one(self.voices[v], t)
            if b is None:
                self.fails += 1
                return False
            parts.append(b)
        self.fails = 0
        path.write_bytes(self.silence.join(parts))
        return True


class Piper:
    def __init__(self, model):
        from piper import PiperVoice  # noqa
        self.voice = PiperVoice.load(model)
        self.id = "piper:" + pathlib.Path(model).stem

    def synth(self, segs, path):
        text = " ".join(t for _, t in segs)
        with tempfile.TemporaryDirectory() as d:
            wav = pathlib.Path(d) / "a.wav"
            with wave.open(str(wav), "wb") as w:
                self.voice.synthesize_wav(text, w)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "libmp3lame", "-b:a", "64k", str(path)], check=True)


def main():
    max_new = int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 10 ** 9
    key, region, model = os.environ.get("AZURE_SPEECH_KEY"), os.environ.get("AZURE_SPEECH_REGION"), os.environ.get("PIPER_MODEL")
    backup = Piper(model) if model and pathlib.Path(model).exists() else None
    if key and region:
        eng = Azure(key.strip(), region.strip())
    elif os.environ.get("AUDIO_ENGINE") == "edge":
        eng = Edge()
    elif backup:
        eng, backup = backup, None
    else:
        print("没有 AZURE_SPEECH_KEY / PIPER_MODEL，跳过发音生成，保留现有录音。")
        return 0
    cards = json.loads((ROOT / "data" / "cards.json").read_text(encoding="utf-8"))
    vf = ROOT / "data" / "vocab.json"
    vocab = json.loads(vf.read_text(encoding="utf-8"))["words"] if vf.exists() else []
    AUDIO.mkdir(exist_ok=True)
    old = json.loads(MANIFEST.read_text(encoding="utf-8")).get("files", {}) if MANIFEST.exists() else {}
    files, made, pending, fell = {}, 0, 0, 0
    for key_, th, segs in units(cards) + vocab_units(vocab):
        name = sha(eng.id + "|" + json.dumps(segs, ensure_ascii=False)) + ".mp3"
        if (AUDIO / name).exists():
            files[key_] = {"f": name, "t": th}
            continue
        bname = sha(backup.id + "|" + json.dumps(segs, ensure_ascii=False)) + ".mp3" if backup else None
        if made >= max_new:
            pending += 1
            o = old.get(key_)                       # 还没轮到的：文字没变就先用旧录音
            if o and o.get("t") == th and (AUDIO / o["f"]).exists():
                files[key_] = o
            continue
        ok = eng.synth(segs, AUDIO / name)
        if ok is False:                              # Edge 失败：用 Piper 补上，下次运行再试 Edge
            if not backup:
                raise SystemExit(f"{key_} 生成失败，也没有 Piper 后备")
            if not (AUDIO / bname).exists():
                backup.synth(segs, AUDIO / bname)
            files[key_] = {"f": bname, "t": th}
            fell += 1
        else:
            files[key_] = {"f": name, "t": th}
        made += 1
        if made % 25 == 0:
            print(f"  已生成 {made} 个……", flush=True)
    MANIFEST.write_text(json.dumps({"engine": eng.id, "files": files}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    if not pending:                                  # 全部完成才清理不再用到的文件
        keep = {v["f"] for v in files.values()}
        gone = [p for p in AUDIO.glob("*.mp3") if p.name not in keep]
        for p in gone:
            p.unlink()
        print(f"{eng.id}：新生成 {made} 个（其中 Piper 补上 {fell} 个），共 {len(files)} 条，删掉旧文件 {len(gone)} 个。")
        return 0
    print(f"{eng.id}：这一轮新生成 {made} 个，还剩 {pending} 个。")
    return 3


if __name__ == "__main__":
    sys.exit(main())
