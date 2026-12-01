# -*- coding: utf-8 -*-
"""四家合註閱讀頁的資料：月光藏 B000029（已下載的 JSON）→ sijia/data/vNN.json

    python tools/build_sijia.py

- 原文照月光藏的排法：本論黑字，四家箋註分色（巴紅、語綠、妙藍、札褐），每段箋註前有圓形小標。
- 一段太長時，在「第N、」科文處切開（書上也是在這裡分段、插入白話），方便逐段寫筆記。
- 白話：《四家合註白話校註集》第二冊（掃描 PDF）裡已校對過的段落（書/四家合註/_build/白話校註集_2_校.json），
  用 guanglun-slides 的 四家合註白話.py 配到原文；沒校過的先不放。
- 目前只做第二冊＝共下士道＝月光藏卷六～卷十一（volume 7～12）。
"""
import html
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(r"C:\Users\User\Dropbox\廣論內容\書\四家合註\_raw\B000029")
OUT = ROOT / "sijia" / "data"
SCRIPTS = r"C:\Users\User\.claude\skills\guanglun-slides\scripts"

BOOKS = [{"id": 2, "title": "第二冊　共下士道", "vols": [7, 8, 9, 10, 11, 12]}]

LAB = {"ba": "ba", "yu": "yu", "miao": "mi", "jha": "jh"}
CN_NUM = "一二三四五六七八九十"

# OCR 沒抓到、人工照書補打的語譯：{段落代號: 文字}，{巴}…{/} 是巴註彩色小字（語、妙、札同理）
ADDF = Path(r"C:\Users\User\Dropbox\廣論內容\書\四家合註\_build\白話校註集_2_補語譯.json")
ADD_DATA = {k: v for k, v in json.load(open(ADDF, encoding="utf-8")).items() if k != "說明"} if ADDF.exists() else {}
# 白話被分到前一段的：在這句話之前切開，後半搬到下一段（人工對照書本確認）
MOVE = {"11-52": ("11-53", "第三科、哪個業的果報最先成熟")}
COLTOK = {"{巴}": "\ue011", "{語}": "\ue012", "{妙}": "\ue013", "{札}": "\ue014", "{/}": "\ue010"}


def colorize(t):
    for a, b in COLTOK.items():
        t = t.replace(a, b)
    return t


def move_parts(byid):
    for src, (dst, key) in MOVE.items():
        a, b = byid.get(src), byid.get(dst)
        if not a or not a.get("bh") or not b:
            continue
        full = "\n".join(x["t"] for x in a["bh"])
        plain = re.sub("[\ue000\ue010-\ue014]", "", full)
        k = plain.find(key)
        if k <= 0:
            continue
        n = i = 0                                   # 純文字位置 → 含記號的位置
        while i < len(full) and n < k:
            if not ("\ue000" <= full[i] <= "\ue014"):
                n += 1
            i += 1
        while i > 0 and "\ue010" < full[i - 1] <= "\ue014":   # 緊貼的「顏色開始」記號跟著後半
            i -= 1
        head, tail = full[:i].rstrip("\n"), full[i:]
        open_col = re.findall("[\ue010-\ue014]", head)
        if open_col and open_col[-1] != "\ue010":     # 前半結尾還在顏色裡：前半補結束、後半補開始
            head += "\ue010"; tail = open_col[-1] + tail
        p = a["bh"][0]["p"]
        a["bh"] = [{"t": head, "p": p}]
        b["bh"] = [{"t": tail, "p": p}] + b.get("bh", [])


def conv_span(cls, inner):
    cs = cls.split()
    out = []
    who = [LAB[c.split("-")[-1]] for c in cs if c.startswith("supannotation-")]
    marks = [LAB[c.split("-")[-1]] for c in cs if c.startswith("super-supannotation-")]
    if "scripture-outline" in cs:
        out.append("o")
    if who:
        out.append(who[0])
    if "super_" in cs:
        out.append("sp")
    if "sub_" in cs:
        out.append("sb")
    if "font-tibetan" in cs:
        out.append("tb")
    pre = "".join(f'<i class="m {m}"></i>' for m in marks)
    text = inner.replace("&nbsp;", " ")
    if marks and not text.strip():
        return pre
    if not out:
        return pre + text
    return pre + f'<span class="{" ".join(out)}">{text}</span>'


def clean_para(h):
    h = re.sub(r'<span class="toc-anchor"[^>]*></span>', "", h)
    # 月光藏的 span 不巢狀，逐一轉成短 class
    h = re.sub(r'<span class="([^"]*)">(.*?)</span>', lambda m: conv_span(m.group(1), m.group(2)), h, flags=re.S)
    h = re.sub(r'<span class="o">(\s*)</span>', r"\1", h)
    return h.strip()


def plain(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h)).replace("\xa0", " ")


KE = re.compile(r'(?=(?:<i class="m \w+"></i>)*<span class="o[^"]*">\s*第[' + CN_NUM + r'百]+[、者])')


def split_para(h):
    """在段中的「第N、」科文處切開；太短的片段併回前面。"""
    parts = [p for p in KE.split(h) if p.strip()]
    out = []
    for p in parts:
        if out and len(plain(out[-1]).strip()) < 25:
            out[-1] += p
        else:
            out.append(p)
    return out


def load_vol(v):
    d = json.load(open(RAW / f"vol_{v:03d}.json", encoding="utf-8"))
    body = d["body"]
    body = body[body.find("<body"):]
    items = []
    for m in re.finditer(r"<(h2|p)[^>]*>(.*?)</\1>", body, flags=re.S):
        tag, inner = m.group(1), m.group(2)
        if tag == "h2":
            items.append({"h": plain(inner).strip()})
            continue
        for seg in split_para(clean_para(inner)):
            items.append({"t": seg})
    return d, items


def toc_label(seg):
    m = re.match(r'(?:<i class="m \w+"></i>)*<span class="o[^"]*">', seg)
    if not m:
        return None
    t = plain(seg)
    t = re.split(r"[：:]", t, maxsplit=1)[0].strip()
    t = re.sub(r"[，,]?分[" + CN_NUM + r"]+$", "", t)
    if len(t) < 6:                      # 「第二者」這種太短的，帶上後面幾個字
        t = plain(seg).strip()[:22] + "…"
    return t[:40] if t else None


# 網頁上人工校正過的白話（「我的筆記」頁匯出的 JSON，多份可合併成一個檔）：{段落代號: 校正後全文}
WEBFIX = Path(r"C:\Users\User\Dropbox\廣論內容\書\四家合註\_build\白話校註集_2_網頁校正.json")
WEBFIX_DATA = json.load(open(WEBFIX, encoding="utf-8")) if WEBFIX.exists() else {}
YIYI = Path(r"C:\Users\User\Dropbox\廣論內容\書\四家合註\_build\白話校註集_2_語譯.json")
HAN = re.compile(r"[\u4e00-\u9fff]")
VAR = str.maketrans({"歸": "皈", "眾": "衆", "說": "説", "爲": "為", "眞": "真", "著": "着", "於": "于", "煙": "烟"})


def norm(s):
    return "".join(HAN.findall(s)).translate(VAR)


def attach_yiyi(all_items):
    """本機 OCR 切出的「語譯」（白話校註集_2_語譯.json，每條帶前面那一區合註的辨識文字 zone）
    → 每段原文找 zone 重疊最多的那條語譯；同一條語譯涵蓋連續幾段時，放在最後一段後面。"""
    yy = json.load(open(YIYI, encoding="utf-8"))
    segs = [it for it in all_items if "t" in it]
    stext = [norm(plain(it["t"])) for it in segs]
    # 書的版面是 合註 → 語譯 → 校勘 → 註釋，所以語譯前面那區文字的「結尾」就是它翻譯的那段合註的結尾。
    # 每條語譯拿 zone 最後 60 字，找最像的原文段（照順序往後找，不回頭）。
    lo, hit, miss = 0, 0, []
    owner = {}              # 原文段 index → [(白話, 書頁)]
    for y in yy:
        tail = norm(y["zone"])[-60:]
        if len(tail) < 12:      # 前面沒有合註（語譯被校勘或換頁切成兩條）→ 跟著前一條
            if hit:
                owner.setdefault(lo, []).append((y["白話"], y["起頁"] - 13, y.get("已校", False)))
                hit += 1
            continue
        grams = [tail[j:j + 4] for j in range(max(1, len(tail) - 3))]
        best, sc = None, 0.0
        for i in range(max(0, lo - 2), min(len(segs), lo + 40)):
            h = sum(1 for g in grams if g in stext[i]) / max(1, len(grams))
            if h >= sc and h > 0:
                best, sc = i, h
        if best is None or sc < 0.2:
            miss.append((y["起頁"], round(sc, 2)))
            continue
        # 合註結尾的最後十幾字落在哪一段，才是語譯翻到的最後一段（短段如「第二者：違此五因，為輕殺生。」常被前一段蓋過）
        end = tail[-12:]
        eg = [end[j:j + 4] for j in range(len(end) - 3)]
        for i in range(best + 1, min(len(segs), best + 4)):
            if sum(1 for g in eg if g in stext[i]) >= max(2, len(eg) // 3):
                best = i
        owner.setdefault(best, []).append((y["白話"], y["起頁"] - 13, y.get("已校", False)))
        lo, hit = best, hit + 1
    # 一條語譯翻的是前一條之後到這一段為止的好幾段原文：在句子邊界切開，分給各段（見 split_yiyi）
    prev = -1
    for k in sorted(owner):
        group = list(range(prev + 1, k + 1))
        text = "\n".join(t for t, _, _ in owner[k])
        ok = all(o for _, _, o in owner[k])          # 人工校對過的語譯
        page = owner[k][0][1]
        parts = split_yiyi(text, [stext[i] for i in group]) if len(group) > 1 else [text]
        # 切點常落在科名標題之後：某份白話尾巴只剩「第二科、依據：」這種標題，就移到下一份開頭
        for j in range(len(parts) - 1):
            m = re.search(r"(\n?[-]*第[一二三四五六七八九十]+科[^。！？：\n]{0,30}：[-]*)\s*$", parts[j])
            if m and len(norm(parts[j][:m.start()])) > 10:
                parts[j], parts[j + 1] = parts[j][:m.start()], m.group(1).lstrip("\n") + parts[j + 1]
        for i, part in zip(group, parts):
            # 白話開頭「第科、」漏了數字（上標小字沒辨識到）：照原文段開頭的「第N、」補
            m = re.match(r"^(第[一二三四五六七八九十]+)", stext[i])
            if m and re.match(r"^\s*第科", part):
                part = re.sub(r"^(\s*)第科", lambda x: x.group(1) + m.group(1) + "科", part, count=1)
            if part.strip():
                segs[i].setdefault("bh", []).append({"t": part.strip(), "p": page, **({"ok": 1} if ok else {})})
        prev = k
    print(f"語譯 {len(yy)} 條，配上 {hit} 條；沒配上（起頁, 分數）：{miss[:40]}")
    return hit


def split_yiyi(text, seg_texts):
    """把一段白話切成 len(seg_texts) 份，各對一段原文。
    只在句末（。；！？」或換行）切；切法用動態規劃，讓每份白話和它那段原文共有的兩字詞（殺生、意樂、加行…）最多
    （Dice 係數：2×共有 ÷ 兩邊總數）。原文段很短（只有科文）時那份可以是空的。"""
    sents = [x for x in re.findall(r"[^。！？：]*(?:[。！？：][」』）]*\n?|$)", text) if x]
    if not sents:
        return [text] + [""] * (len(seg_texts) - 1)
    bg = lambda s: {s[i:i + 2] for i in range(len(s) - 1)}
    A = [bg(t) for t in seg_texts]
    m, n = len(sents), len(seg_texts)
    cache = {}

    def part_bg(a, b):
        if (a, b) not in cache:
            cache[(a, b)] = bg(norm("".join(sents[a:b])))
        return cache[(a, b)]

    ORD = re.compile(r"^(第[一二三四五六七八九十]+|初)")
    lead = [ORD.match(t).group(1) if ORD.match(t) else None for t in seg_texts]

    def score(j, a, b):
        if a == b:
            return 0.0
        B = part_bg(a, b)
        v = 2 * len(A[j] & B) / (len(A[j]) + len(B) or 1)
        # 原文段以「第二、」開頭，白話那份也以「第二科／第二」開頭 → 加分（科的起點對齊）
        if lead[j] and norm(sents[a])[:len(lead[j])] == lead[j]:
            v += 0.3
        return v
    NEG = -1e9
    f = [[NEG] * (m + 1) for _ in range(n + 1)]
    back = [[0] * (m + 1) for _ in range(n + 1)]
    f[0][0] = 0.0
    for j in range(1, n + 1):
        for b in range(m + 1):
            for a in range(b + 1):
                if f[j - 1][a] == NEG:
                    continue
                v = f[j - 1][a] + score(j - 1, a, b)
                if v > f[j][b]:
                    f[j][b], back[j][b] = v, a
    cuts, b = [], m
    for j in range(n, 0, -1):
        a = back[j][b]; cuts.append((a, b)); b = a
    cuts.reverse()
    return ["".join(sents[a:b]).strip("\n") for a, b in cuts]


def attach_baihua(items):
    """（舊）用「第N科」切出的已校白話。沒有語譯檔時才用。"""
    sys.path.insert(0, SCRIPTS)
    try:
        import importlib
        bh = importlib.import_module("四家合註白話")
    except Exception as e:
        print("（白話略過：", e, "）")
        return 0
    bh.MIN_PAGE = 36
    idx = [i for i, it in enumerate(items) if "t" in it]
    res = bh.for_lesson([plain(items[i]["t"]) for i in idx])
    # 同一段白話涵蓋連續幾段原文時，白話放在最後一段後面
    last = {}
    for k, r in enumerate(res):
        if not r:
            continue
        first = r["same"] if "same" in r else k
        last[first] = k
    n = 0
    for first, k in last.items():
        r = res[first]
        items[idx[k]].setdefault("bh", []).append({"t": r["白話"], "p": (r.get("頁") or 13) - 13})
        n += 1
    return n


GENERIC = re.compile(r"第[一二三四五六七八九十]+|初|事|意樂|加行|究竟|決疑|正說|略示|廣說|自宗|破之|輕|果|想|煩惱|等起|支分|異熟|等流|增上|性相|相徵|攝義|勝利|於法|於僧|其輕|引滿|定不定")
KPBOOK = Path(r"C:\Users\User\Dropbox\廣論內容\書\四家合註\_build\科判表_2.json")
OCRDIR = Path(r"C:\Users\User\Dropbox\廣論內容\書\四家合註\_build\ocr_2")
PDF_OFF = 13          # PDF 頁碼 − 書頁碼
# 主幹：書上科判表的哪一科（以科號路徑認）＝ 學習單元
TRUNKS = [(("庚一", "辛一"), "念死無常"), (("庚一", "辛二"), "三惡趣苦"), (("庚二", "辛一"), "皈依三寶"),
          (("庚二", "辛二"), "深信業果"), (("己二",), "下士意樂之量・除遣邪執"), (("己三",), None)]


def book_kepan(segs):
    """書上的科判表（_tools/科判表_解析.py 產生）→ 網頁科判樹 [科號, 標題, 起始段, 子節點, 書頁]。
    每科用書頁碼＋標題找原文段：先用 OCR 全書文字定出每段原文在書的哪一頁，
    再在該頁前後的段落裡找標題最像的；找不到就用涵蓋那一頁的第一段。段落只能往後，不回頭。"""
    import difflib
    # 1. 全書 OCR 文字（每個字屬於哪一頁）
    S, owner = [], []
    for f in sorted(OCRDIR.glob("p*.json")):
        pg = int(f.stem[1:])
        d = json.load(open(f, encoding="utf-8-sig"))
        t = norm("".join(l["t"] for l in sorted(d["lines"], key=lambda l: (l["y"], l["x"]))))
        S.append(t); owner += [pg] * len(t)
    S = "".join(S)
    idx = {}
    for i in range(len(S) - 3):
        idx.setdefault(S[i:i + 4], []).append(i)
    # 2. 每段原文的起頁（4 字片段投票，照順序）
    texts = [norm(plain(it["t"])) for it in segs]
    win = int(len(S) / max(1, len(set(owner))) * 12)      # 只往後找約 12 頁，避免跳到後文重複的句子
    start, prev = [], 0
    for k in texts:
        votes = {}
        for j in range(0, max(1, min(len(k), 200) - 3), 2):
            for p in idx.get(k[j:j + 4], ()):
                if prev <= p - j <= prev + win:
                    votes[(p - j) // 40] = votes.get((p - j) // 40, 0) + 1
        best = max(votes, key=votes.get) * 40 if votes else prev
        start.append(max(best, prev)); prev = start[-1]
    spg = [owner[min(s, len(owner) - 1)] - PDF_OFF for s in start]       # 書頁碼
    if os.environ.get("SJDEBUG"):
        print("段落起頁：", [(segs[i]["id"], spg[i]) for i in range(len(segs))])
    # 3. 每一科找段落
    tree = json.load(open(KPBOOK, encoding="utf-8"))
    heads = [t[:40] for t in texts]
    idpos = {it["id"]: i for i, it in enumerate(segs)}
    HAND = {}                                     # 人工對過的干支科：科號 → [(標題, 段落)]
    hp = ROOT / "tools" / "sijia_kepan.json"
    if hp.exists():
        def hw(ns):
            for c, tt, sid, kids in ns:
                if c: HAND.setdefault(c, []).append((tt, sid))
                hw(kids)
        hw(json.load(open(hp, encoding="utf-8"))["2"])
    for c, tt, sid in (("寅一", "白業", "11-33"), ("寅二", "果", "11-36")):
        HAND.setdefault(c, []).append((tt, sid))
    lo = [0]

    def seg_for(code, title, page):
        t = norm(title)
        # 段落起頁是估的，會差幾頁：標題比對放寬到前 10 頁～後 2 頁
        cand = [i for i in range(lo[0], len(segs)) if spg[i] <= page + 8 and (i + 1 == len(segs) or spg[i + 1] >= page - 10)]
        # 只比段落「開頭」的科文（前 40 字）：父科那段常先列出「分二：一、…；二、…」，比全文會誤配到父科
        best, sc = None, 0.0
        if len(t) >= 2:
            generic = GENERIC.fullmatch(t)
            ordinal = re.fullmatch(r"第[一二三四五六七八九十]+", t)
            for i in cand:
                head = heads[i]
                if generic and not ordinal:
                    break                           # 事、意樂、決疑…到處都有，不比標題
                if ordinal:                         # 第二、第三…：只認段落開頭「第二者」，而且只在附近幾頁
                    r = 1.0 if (head.startswith(t + "者") and spg[i] <= page + 2 and i <= lo[0] + 3) else 0.0
                elif len(t) <= 3:                  # 短標題（貪欲、邪見…）要在段落最開頭才算
                    r = 1.0 if head[:len(t) + 2].find(t) >= 0 else 0.0
                else:
                    m = difflib.SequenceMatcher(None, t, head, autojunk=False).find_longest_match(0, len(t), 0, len(head))
                    r = m.size / len(t)
                if r > sc + 1e-9:
                    best, sc = i, r
        if code in HAND and HAND[code]:           # 干支科：書上科名跟原文科文用字常不同，用人工對過的段落
            hit = next((sid for tt, sid in HAND[code] if difflib.SequenceMatcher(None, norm(tt), t).ratio() >= 0.5), None)
            if hit and idpos[hit] >= lo[0]:
                best, sc = idpos[hit], 1.0
        if (best is None or sc < (0.99 if len(t) <= 3 else 0.7)) and lo[0] + 1 < len(segs) and spg[lo[0]] <= page <= spg[lo[0] + 1]:
            best, sc = lo[0], 1.0                  # 標題比不到（初、事、意樂…），頁碼還在目前這段裡 → 留在這段
        if best is None or sc < (0.99 if len(t) <= 3 else 0.7):
            near = [i for i in range(lo[0], len(segs)) if spg[i] <= page + 1 and (i + 1 == len(segs) or spg[i + 1] >= page - 1)]
            within = [i for i in near if spg[i] <= page]
            best = within[-1] if within else (near[0] if near else lo[0])
        lo[0] = max(lo[0], best)
        if os.environ.get("SJDEBUG"):
            print(f"  {title[:16]} p{page} → {segs[best]['id']} ({sc:.2f})")
        return segs[best]["id"]

    def conv(n):
        sid = seg_for(n["c"], n["t"], n["p"])
        return [n["c"], n["t"], sid, [conv(k) for k in n.get("k", [])], n["p"]]

    def find(nodes, path):
        for n in nodes:
            if n["c"] == path[0]:
                return n if len(path) == 1 else find(n.get("k", []), path[1:])
            r = find(n.get("k", []), path)
            if r:
                return r
    out = []
    for path, name in TRUNKS:
        n = find(tree, list(path))
        if not n:
            continue
        node = conv(n)
        if name is None:              # 己三 併進前一個主幹
            out[-1][3].append(node)
            continue
        if path == ("己二",):
            out.append(["", name, node[2], [node], n["p"], ""])
        else:
            out.append(["", name, node[2], node[3], n["p"], f"{n['c']} {n['t']}"])
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = {"books": [], "ui": 3}   # ui：網頁需要的最低頁面版本（sijia/index.html 的 PAGE_UI）
    for b in BOOKS:
        loaded = [(v, *load_vol(v)) for v in b["vols"]]
        if YIYI.exists():
            attach_yiyi([it for _, _, items in loaded for it in items])
        else:
            for _, _, items in loaded:
                attach_baihua(items)
        vols = []
        for v, d, items in loaded:
            n = sum(len(it.get("bh", [])) for it in items)
            k = 0
            toc = []
            for it in items:
                if "t" in it:
                    k += 1
                    it["id"] = f"{v}-{k}"
                    lab = toc_label(it["t"])
                    if lab:
                        toc.append([it["id"], lab])
                else:
                    toc.append([None, it["h"]])
            byid = {it["id"]: it for it in items if "id" in it}
            move_parts(byid)
            for sid, it in byid.items():
                prev_p = it["bh"][0]["p"] if it.get("bh") else None
                if sid in ADD_DATA:                                              # OCR 沒抓到、人工補打的語譯
                    it["bh"] = [{"t": colorize(ADD_DATA[sid]), "p": prev_p, "ok": 1}]
                if sid in WEBFIX_DATA and WEBFIX_DATA[sid].strip():              # 網頁上人工校正過的白話
                    it["bh"] = [{"t": WEBFIX_DATA[sid].strip(), "p": prev_p, "ok": 1}]
            # 分段時顏色記號可能被切開：每份白話開頭接上前一份沒結束的顏色、結尾補上結束記號
            carry = None
            for it in items:
                for bpart in it.get("bh", []):
                    t = bpart["t"]
                    first = re.search("[-]", t)
                    if carry and first and first.group() == "":
                        t = carry + t
                    marks = re.findall("[-]", t)
                    carry = marks[-1] if marks and marks[-1] != "" else None
                    if carry:
                        t += ""
                    bpart["t"] = t
            n = sum(len(it.get("bh", [])) for it in items)
            meta = {"vol": v, "title": d["title"], "version": d.get("version"), "timestamp": d.get("timestamp")}
            json.dump({**meta, "items": items}, open(OUT / f"v{v:02d}.json", "w", encoding="utf-8"),
                      ensure_ascii=False, separators=(",", ":"))
            heads = [it["h"] for it in items if "h" in it]
            vols.append({**meta, "heads": heads, "segs": k, "bh": n, "toc": toc})
            print(f"✓ {d['title']}：{k} 段，白話 {n} 段")
        book = {**{x: b[x] for x in ("id", "title")}, "vols": vols}
        if KPBOOK.exists() and OCRDIR.exists():
            book["kepan"] = book_kepan([it for _, _, items in loaded for it in items if "id" in it])
        index["books"].append(book)
    json.dump(index, open(OUT / "index.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("→", OUT)


if __name__ == "__main__":
    main()
