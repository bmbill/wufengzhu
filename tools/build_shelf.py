"""書架（shelf/）：把「書\\藏文翻譯本」的譯作整理成 JSON，壓縮後用密碼加密，輸出 shelf/data.enc。

repo 是公開的，所以只放密文；密碼存在本機
  %USERPROFILE%\\.dengdeng-shelf\\password.txt
（第一次執行時自動產生；想換密碼就改這個檔再重跑）。

用法：python -I tools/build_shelf.py
"""
import base64, gzip, json, os, re, secrets, sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

sys.stdout.reconfigure(encoding='utf-8')
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(os.path.dirname(os.path.dirname(REPO)), '書', '藏文翻譯本')   # 廣論內容\書\藏文翻譯本
OUT = os.path.join(REPO, 'shelf', 'data.enc')
PWD_FILE = os.path.join(os.path.expanduser('~'), '.dengdeng-shelf', 'password.txt')
ITER = 250_000

def rd(p): return open(p, encoding='utf-8').read()

# ---------- 譯稿解析（text.txt 的 T/V/W/C/N/P/R 標記） ----------
REF = {'T': ['ཚུལ་འདི་བསམས་ཤིང་མདུན་མ་ལེགས་ནས་གདའ', 'བཀའ་དྲིན་ཆེའོ་རྗེ་བཙུན་མཁྱེན་པའི་གཏེར'],
       'V': ['思此勝妙願已成', '恩深至尊智慧藏'],
       'C': ['思惟這樣的歷程，我的勝妙願景已然成就！恩德深重啊，至尊智慧寶藏（文殊）！'], 'refrain': True}

def parse(text):
    secs = [{'h': '', 'b': []}]
    for blk in re.split(r'\n\s*\n', text.strip()):
        st = {k: [] for k in 'TVWCNP'}; refrain = False
        for ln in [l for l in blk.strip().split('\n') if l.strip()]:
            mh = re.match(r'(#{1,4}) ', ln)
            if mh:
                secs.append({'h': re.sub(r'\s*\{#\w+\}$', '', ln[mh.end():].strip()), 'lv': len(mh.group(1)), 'b': []}); continue
            if ln.strip() == 'R': refrain = True; continue
            k, sep, v = ln.partition(':')
            if sep and k.strip() in st: st[k.strip()].append(v.strip())
        if any(st[k] for k in 'TVWCP'):
            secs[-1]['b'].append({k: v for k, v in st.items() if v})
        if refrain:
            secs[-1]['b'].append(dict(REF))
    return [s for s in secs if s['h'] or s['b']]

# 書架上的「書」：依體裁分類。meta.json 若有 "shelf": "論義" 之類就照它。
SHELF_CATS = ['傳記', '讚頌祈請', '教誡', '書信', '願文迴向', '律學規約', '論義', '儀軌修法', '續部筆記', '其他']
def genre_key(g, v='顯', meta=None):
    s = (meta or {}).get('shelf')
    if s in SHELF_CATS: return s
    g = g or ''
    head = re.split(r'[（(・／/，,：:]', g)[0]          # 體裁欄的第一個詞最能代表主體
    if '律學' in g or head == '規約': return '律學規約'
    if '傳記' in head: return '傳記'
    if '書信' in head: return '書信'
    if head in ('讚頌', '祈請文', '祈請'): return '讚頌祈請'
    if head in ('教誡', '修心'): return '教誡'
    if head in ('願文', '吉祥偈', '迴向文'): return '願文迴向'
    if '儀軌' in head or head in ('修法', '引導文') and v == '密': return '儀軌修法'
    if head == '教授': return '論義' if ('見' in g or v == '顯') else '儀軌修法'
    if head == '引導文': return '教誡'
    if any(k in head for k in ('筆記', '講記', '釋論', '論典', '論疏', '論釋', '量論', '問答', '論義')):
        return '續部筆記' if v == '密' else '論義'
    return '其他'

def idx_key(idx): return [int(x) for x in idx.split('.')]

# 顯密分類。meta.json 若有 "vehicle": "顯" 或 "密" 就照它；否則照下面的規則。
MI = {'01.03', '01.04', '01.07', '02.1.028', '02.1.029', '02.1.030', '02.1.031', '02.1.032', '02.1.033',
      '02.1.034', '02.1.035', '02.1.036', '02.1.037', '02.1.038', '02.1.039', '02.1.040', '02.1.102',
      '02.1.103', '02.1.104', '02.1.105', '02.1.106', '02.1.107', '02.1.108', '02.1.109', '02.1.120',
      '02.3', '02.4', '02.5', '02.6', '02.7'}
XIAN = {'02.2', '11.10'}
XIAN_VOLS = {'01', '02', '13', '14', '15', '16', '17', '18'}
def vehicle(idx, meta=None):
    v = (meta or {}).get('vehicle')
    if v in ('顯', '密'): return v
    if idx in XIAN: return '顯'
    if idx in MI: return '密'
    if '密續' in ((meta or {}).get('genre') or ''): return '密'
    return '顯' if idx.split('.')[0] in XIAN_VOLS else '密'

HAN = re.compile(r'[㐀-鿿]')
def zh_chars(secs):
    """譯文字數：七言偈（V）＋文言譯文（W），不含語譯、註。"""
    return sum(len(HAN.findall(x)) for s in secs for b in s['b'] for k in ('V', 'W') for x in b.get(k, []))

def load_works():
    works = []
    for d in os.listdir(SRC):
        m = re.match(r'_(\d\d\.\d+(?:\.\d+)?)_(.+)_排版原始檔$', d)
        p = os.path.join(SRC, d)
        if not m or not os.path.exists(os.path.join(p, 'meta.json')): continue
        meta = json.load(open(os.path.join(p, 'meta.json'), encoding='utf-8'))
        if meta.get('hold'): continue   # 待使用者決定是否收錄（meta.json 的 hold 欄寫原因）
        secs = parse(rd(os.path.join(p, 'text.txt')))
        veh = vehicle(m.group(1), meta)
        works.append({
            'v': veh, 'n': zh_chars(secs),
            'id': m.group(1), 'title': meta.get('title_zh') or m.group(2),
            'full': meta.get('title_full_zh') or '', 'bo': meta.get('title_bo') or '',
            'genre': meta.get('genre') or '', 'g': genre_key(meta.get('genre'), veh, meta),
            'src': f"{meta.get('kumbum','')}　底本：{meta.get('source','')}",
            'about': meta.get('about') or '',
            'emend': [e[:4] for e in (meta.get('emend') or [])],
            'secs': secs,
        })
    works.sort(key=lambda w: idx_key(w['id']))
    return works

def load_zizhuan():
    p = os.path.join(SRC, '_宗喀巴略述自傳_排版原始檔')
    secs = parse(rd(os.path.join(p, 'text.txt')))
    return {
        'v': '顯', 'n': zh_chars(secs),
        'id': '02.1.045', 'title': '略說自傳・勝妙願景', 'full': '宗喀巴大師略說自傳・勝妙願景',
        'bo': 'རང་གི་རྟོགས་པ་བརྗོད་པ་མདོ་ཙམ་དུ་བཤད་པ་མདུན་ལེགས་མ།', 'genre': '傳記', 'g': '傳記',
        'src': '塔爾寺本第二函《零散文集》第 60b–64a 葉　底本：BDRC ACIP 電子文本 UT1ALS05275M58_0001',
        'about': '宗喀巴大師以第一人稱口述、弟子四難論師寶吉祥繕寫的偈頌。回顧最初廣求多聞、中間一切經論現為教授、最後晝夜實修並迴向聖教的一生，每偈以「思此勝妙願已成　恩深至尊智慧藏」作結。',
        'emend': [], 'secs': secs,
    }

def load_catalog():
    cat = os.path.join(SRC, '_宗喀巴大師文集目錄_排版原始檔')
    L = json.load(open(os.path.join(cat, 'outline.json'), encoding='utf-8'))
    zh = {}
    for ln in rd(os.path.join(cat, 'zh.tsv')).splitlines():
        p = ln.split('\t'); zh[p[0]] = p[1:]
    amec = {}
    for ln in rd(os.path.join(SRC, '_翻譯方法', '月光藏已譯對照.tsv')).splitlines()[1:]:
        p = ln.split('\t')
        if p[0] in ('—', '') or p[4] == '排除': continue
        amec.setdefault(p[0], []).append(f"月光藏《{p[3]}》（{p[4]}{'，部分' if p[5] == '部分' else ''}）")
    try:
        import pyewts; conv = pyewts.pyewts()
        tib = lambda w: conv.toUnicode(w.strip())
    except ImportError:
        tib = lambda w: w
    vols, cur = [], None
    for n in L:
        if n['type'] == 'PartTypeVolume':
            cur = {'n': int(n['idx']), 'items': []}; vols.append(cur); continue
        z = zh.get(n['idx'], [''])
        cur['items'].append({'id': n['idx'], 'v': vehicle(n['idx']), 'bo': tib(n['label']), 'zh': z[0],
                             'han': z[1] if len(z) > 1 else '', 'amec': amec.get(n['idx'], []),
                             'loc': n.get('loc') or '', 'bdrc': n['id'].split(':')[1]})
    return vols

def build():
    works = load_works()
    data = {
        'built': __import__('datetime').date.today().isoformat(),
        'books': [
            {'key': 'zz', 'title': '略說自傳', 'sub': '勝妙願景', 'kind': '藏漢對照・七言', 'color': '#8a2a22',
             'works': [load_zizhuan()]},
            {'key': 'dp', 'title': '短篇譯集', 'sub': f'{len(works)} 篇', 'kind': '藏漢對照・AI 初譯', 'color': '#2f4e73',
             'works': works},
            {'key': 'ml', 'title': '文集目錄', 'sub': '塔爾寺本十九函', 'kind': '藏文書名・中文意譯', 'color': '#8b6f45',
             'catalog': load_catalog()},
        ],
    }
    done = {w['id'] for w in works} | {'02.1.045'}
    for v in data['books'][2]['catalog']:
        for it in v['items']: it['done'] = it['id'] in done
    return data, len(works)

def password():
    if not os.path.exists(PWD_FILE):
        os.makedirs(os.path.dirname(PWD_FILE), exist_ok=True)
        alphabet = 'abcdefghjkmnpqrstuvwxyz23456789'
        pw = '-'.join(''.join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))
        open(PWD_FILE, 'w', encoding='utf-8').write(pw)
        print('已產生新密碼，存在', PWD_FILE)
    return open(PWD_FILE, encoding='utf-8').read().strip()

def encrypt(obj, pw):
    raw = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)
    salt, iv = secrets.token_bytes(16), secrets.token_bytes(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(pw.encode('utf-8'))
    ct = AESGCM(key).encrypt(iv, raw, None)
    b = lambda x: base64.b64encode(x).decode()
    return {'v': 1, 'kdf': 'PBKDF2-SHA256', 'iter': ITER, 'salt': b(salt), 'iv': b(iv), 'gz': True, 'ct': b(ct)}

if __name__ == '__main__':
    data, n = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    enc = encrypt(data, os.environ.get('SHELF_TEST_PW') or password())
    json.dump(enc, open(OUT, 'w', encoding='utf-8'))
    print(f'書架：{n} 篇短篇＋自傳＋目錄；密文 {os.path.getsize(OUT)//1024} KB →', OUT)
