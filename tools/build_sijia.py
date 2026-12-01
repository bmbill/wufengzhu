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
    for y in yy:
        tail = norm(y["zone"])[-60:]
        if len(tail) < 12:      # 前面沒有合註（語譯被校勘或換頁切成兩條）→ 跟著前一條
            if hit:
                segs[lo].setdefault("bh", []).append({"t": y["白話"], "p": y["起頁"] - 13})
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
        segs[best].setdefault("bh", []).append({"t": y["白話"], "p": y["起頁"] - 13})
        lo, hit = best, hit + 1
    print(f"語譯 {len(yy)} 條，配上 {hit} 條；沒配上（起頁, 分數）：{miss[:40]}")
    return hit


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


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = {"books": []}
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
            meta = {"vol": v, "title": d["title"], "version": d.get("version"), "timestamp": d.get("timestamp")}
            json.dump({**meta, "items": items}, open(OUT / f"v{v:02d}.json", "w", encoding="utf-8"),
                      ensure_ascii=False, separators=(",", ":"))
            heads = [it["h"] for it in items if "h" in it]
            vols.append({**meta, "heads": heads, "segs": k, "bh": n, "toc": toc})
            print(f"✓ {d['title']}：{k} 段，白話 {n} 段")
        book = {**{x: b[x] for x in ("id", "title")}, "vols": vols}
        kp = json.load(open(ROOT / "tools" / "sijia_kepan.json", encoding="utf-8")).get(str(b["id"]))
        if kp:
            ids = {it["id"] for _, _, items in loaded for it in items if "id" in it}
            key = lambda s: tuple(int(x) for x in s.split("-"))
            prev = (0, 0)
            def check(nodes):
                nonlocal prev
                for code, title, seg, kids in nodes:
                    assert seg in ids, f"科判「{title}」的段落 {seg} 不存在"
                    assert key(seg) >= prev, f"科判「{title}」的段落 {seg} 比前一個科早"
                    prev = key(seg)
                    check(kids)
            check(kp)
            book["kepan"] = kp
        index["books"].append(book)
    json.dump(index, open(OUT / "index.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("→", OUT)


if __name__ == "__main__":
    main()
