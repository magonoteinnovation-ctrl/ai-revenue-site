"""公開前にサイト内リンクとページ内の移動先を検証する。外部通信は行わない。"""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id'):
            self.ids.add(attrs['id'])
        key = 'href' if tag in ('a', 'link') else 'src' if tag in ('img', 'script') else None
        if key and attrs.get(key):
            self.refs.append(attrs[key])

# 掲載を承認済みのA8.net広告（a8mat の値）。新しい案件は提携承認を確認してからここに追加する。
APPROVED_A8 = {'4BEPPP+7WL8PM+4X26+TRVYQ',
               '4BERA4+2WSC0Q+4JGQ+BX3J6',  # マネーフォワード クラウド確定申告（2026-10-29提携）
               '45K6H2+8JT5AY+348+64Z8Y',  # ロリポップ！（くらしの手帖掲載用）
               '4BERA4+34IYVU+2PEO+6C1VM',  # ココナラ出品者募集（2026-10-29提携）
               # バナー素材（2026-10-29 A8管理画面「広告リンク作成」で掲載サイト＝くらしの手帖を選んで取得）
               '4BEPPP+7WL8PM+4X26+TSJ41',  # FireWorks 300x250
               '4BERA4+2WSC0Q+4JGQ+BYDTT',  # マネーフォワード クラウド確定申告 300x250
               '4BERA4+34IYVU+2PEO+64C3L',  # ココナラ 300x250
               '45K6H2+8JT5AY+348+6EMGX',  # ロリポップ！ 336x280
               '3HC21T+C6SIE2+2HOM+BWGDT',  # 楽天市場 商品リンク（A8楽天ツール・掲載サイト＝くらしの手帖、2026-10-29）
               '3HC21T+C6SIE2+2HOM+6B70I',  # 楽天市場トップ テキスト素材「楽天市場」（現在は未使用）
               '3HC21T+C6SIE2+2HOM+BW8O1',  # 楽天市場トップ 任意ページリンク（A8楽天ツール、表示テキストを生成時に指定、くらしの手帖、2026-10-29）
               '4BERA4+32QO2I+5988+5YRHE'}  # Notta テキスト素材002（くらしの手帖用、2026-11-06）


def seo_errors(name, text):
    """公開ページのSEO情報・広告表記が壊れていないかを確認する。"""
    errors = []
    if len(re.findall(r'<title>', text)) != 1:
        errors.append(f'{name}: titleが1つではありません')
    if len(re.findall(r'rel=["\']canonical["\']', text)) != 1:
        errors.append(f'{name}: canonicalが1つではありません')
    desc = re.search(r'<meta name="description" content="([^"]*)"', text)
    if not desc or not desc.group(1).strip():
        errors.append(f'{name}: meta descriptionがありません')
    elif len(desc.group(1)) > 160:
        errors.append(f'{name}: meta descriptionが長すぎます（{len(desc.group(1))}字）')
    if 'data-pending-confirmation' in text:
        errors.append(f'{name}: 確認中の項目（data-pending-confirmation）が残っているため公開できません')
    if text.count('googletagmanager.com/gtag/js?id=G-2LC670W2CG') != 1:
        errors.append(f'{name}: GA4タグが1つではありません')
    for m in re.finditer(r'<!-- 記事広告 開始 -->', text):
        before = text[:m.start()]
        if not re.search(r'</(?:section|p|ul|ol|table|div|aside)>\s*$', before):
            errors.append(f'{name}: 記事広告が説明の切れ目以外に置かれています')
        if re.search(r'</h[1-4]>\s*$', before):
            errors.append(f'{name}: 記事広告が見出しの直後にあります')
        for tag in ('table', 'ul', 'ol', 'li', 'p'):
            if len(re.findall(rf'<{tag}[\s>]', before)) > len(re.findall(rf'</{tag}>', before)):
                errors.append(f'{name}: 記事広告が{tag}の途中にあります')
    if len(re.findall(r'<!-- 記事広告 開始 -->', text)) > 2:
        errors.append(f'{name}: 記事広告が3つ以上あります')
    if len(re.findall(r'<h1[\s>]', text)) != 1:
        errors.append(f'{name}: h1が1つではありません')
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
        try:
            json.loads(block)
        except ValueError:
            errors.append(f'{name}: 構造化データのJSONが壊れています')
    for tag in re.findall(r'<a\b[^>]*href="https?://r?px\.a8\.net/[^"]*"[^>]*>', text):
        if 'sponsored' not in tag:
            errors.append(f'{name}: A8.netの広告リンクに rel="sponsored" がありません')
        mat = re.search(r'a8mat=([^"&]+)', tag)
        if not mat or mat.group(1) not in APPROVED_A8:
            errors.append(f'{name}: 承認済み一覧にないA8.net広告リンクがあります')
    if 'a8.net' in text and not re.search(r'広告|PR', text):
        errors.append(f'{name}: 広告リンクがあるのに「広告」「PR」の表示がありません')
    return errors



def app_errors(root):
    """アプリ版（app/）のマニフェスト・アイコン・内部リンクと、広告リンクを置いていないことを確認する。"""
    app = root / 'app'
    if not app.is_dir():
        return []
    errors = []
    page = app / 'index.html'
    if not page.is_file():
        return ['app: index.html がありません']
    text = page.read_text(encoding='utf-8')
    try:
        manifest = json.loads((app / 'manifest.webmanifest').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['app: manifest.webmanifest が読めません']
    for key in ('name', 'short_name', 'start_url', 'scope', 'display', 'icons'):
        if not manifest.get(key):
            errors.append(f'app: manifest に {key} がありません')
    sizes = {i.get('sizes') for i in manifest.get('icons', [])}
    if not {'192x192', '512x512'} <= sizes:
        errors.append('app: 192x192 と 512x512 のアイコンが必要です')
    for icon in manifest.get('icons', []):
        if not (app / icon.get('src', '')).is_file():
            errors.append(f"app: アイコンがありません {icon.get('src')}")
    if 'rel="manifest"' not in text:
        errors.append('app: index.html に manifest のリンクがありません')
    # アプリ版には広告（アフィリエイト）リンクを置かない（各提携先のアプリ利用条件を確認するまで）
    if re.search(r'a8\.net|amazon\.co\.jp|amzn\.|rakuten', text):
        errors.append('app: アプリ版の画面に広告・ショッピングサイトへのリンクがあります')
    for ref in re.findall(r'(?:href|src)="([^"]+)"', text):
        url = urlsplit(ref)
        if url.scheme or url.netloc or not url.path:
            continue
        target = (app / unquote(url.path)).resolve()
        if not target.is_relative_to(root):
            errors.append(f'app: 公開範囲外のリンク {ref}')
        elif not target.is_file():
            errors.append(f'app: リンク先がありません {ref}')
    return errors


def amazon_errors(name, text):
    """Amazonへのリンク（ヘルプページを除く）に正規のトラッキングIDと rel=sponsored があり、ページに開示文があるか。"""
    errors = []
    found = False
    for tag in re.findall(r'<a\b[^>]*href="https://www\.amazon\.co\.jp[^"]*"[^>]*>', text):
        if '/gp/help/' in tag:
            continue
        found = True
        if 'tag=magonoteinnov-22' not in tag or 'sponsored' not in tag:
            errors.append(f'{name}: Amazonリンクに正規のトラッキングID（magonoteinnov-22）または rel="sponsored" がありません')
    if found and '適格販売により収入を得ています' not in text:
        errors.append(f'{name}: Amazonリンクがあるのにアソシエイトの開示文がありません')
    return errors

# 公開対象（update-articles.yml の「公開用ファイルだけを準備」と同じ範囲）に、
# 秘密情報・認証データ・社内レポートが混ざっていないかを確かめる。値は表示せず、場所と種類だけを出す。
SENSITIVE_NAME = re.compile(
    r'(^\.env(\..*)?$|\.(pem|key|p12|pfx|jks|keystore)$|^id_(rsa|dsa|ecdsa|ed25519)|'
    r'^(credentials?|client_secret|service[-_]?account|token)[^/]*\.json$|社内|収益レポート|revenue[-_]?report)',
    re.I)
SENSITIVE_TEXT = (
    ('秘密鍵', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
    ('Google APIキーの形式', re.compile(r'AIza[0-9A-Za-z_\-]{35}')),
    ('GitHubトークンの形式', re.compile(r'\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})')),
    ('Slackトークンの形式', re.compile(r'\bxox[abpr]-[A-Za-z0-9-]{10,}')),
    ('AWSアクセスキーの形式', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('APIキーの代入', re.compile(r'\b[A-Z0-9_]*(API_KEY|SECRET|TOKEN)\s*=\s*["\']?[A-Za-z0-9_\-]{16,}')),
)
TEXT_SUFFIXES = {'.html', '.css', '.js', '.json', '.txt', '.xml', '.webmanifest', '.md', '.csv', '.svg', ''}


def public_files(root):
    root = Path(root)
    files = [p for pattern in ('*.html', '*.css', '*.png', 'articles.json', 'sitemap.xml', 'sitemap.txt',
                               'robots.txt', 'manifest.webmanifest') for p in root.glob(pattern)]
    for folder in ('articles', 'app'):
        if (root / folder).is_dir():
            files += [p for p in (root / folder).rglob('*') if p.is_file()]
    return sorted(set(files))


def secret_errors(root=ROOT):
    root = Path(root)
    errors = []
    for file in public_files(root):
        name = str(file.relative_to(root))
        if SENSITIVE_NAME.search(file.name):
            errors.append(f'{name}: 公開対象に秘密情報・社内資料と思われるファイル名があります')
            continue
        if file.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = file.read_text(encoding='utf-8', errors='ignore')
        for label, pattern in SENSITIVE_TEXT:
            if pattern.search(text):
                errors.append(f'{name}: 公開対象に{label}と思われる文字列があります（値は表示しません）')
    return errors


def check(root=ROOT):
    root = root.resolve()
    files = sorted(root.glob('*.html')) + sorted((root / 'articles').glob('*.html'))
    pages = {}
    for file in files:
        page = Page()
        page.feed(file.read_text(encoding='utf-8'))
        pages[file.resolve()] = page
    errors = []
    if not (root / 'index.html').is_file():
        errors.append('トップページがありません')
    for file, page in pages.items():
        for ref in page.refs:
            url = urlsplit(ref)
            if url.scheme or url.netloc:
                continue
            target = (root / unquote(url.path).lstrip('/')) if url.path.startswith('/') else (file.parent / unquote(url.path)) if url.path else file
            target = target.resolve()
            if not target.is_relative_to(root):
                errors.append(f'{file.relative_to(root)}: 公開範囲外のリンク {ref}')
            elif not target.is_file():
                errors.append(f'{file.relative_to(root)}: リンク先がありません {ref}')
            elif url.fragment and target in pages and unquote(url.fragment) not in pages[target].ids:
                errors.append(f'{file.relative_to(root)}: ページ内の移動先がありません {ref}')
    index_file = root / 'index.html'
    if root == ROOT.resolve() and index_file.is_file():
        # トップの「気になるテーマを選ぶ」直下の楽天市場（A8）導線が、自動更新などで消えていないか確認する
        top = index_file.read_text(encoding='utf-8')
        cta = re.search(r'<!-- 楽天市場トップ（A8）開始 -->(.*?)<!-- 楽天市場トップ（A8）終了 -->', top, flags=re.S)
        if not cta or 'a8mat=3HC21T+C6SIE2+2HOM+BW8O1' not in cta.group(1) or 'PR' not in cta.group(1):
            errors.append('index.html: 楽天市場トップ（A8）の導線がないか、計測コード・PR表記が欠けています')
        elif top.find('id="categories"') > top.find('<!-- 楽天市場トップ（A8）開始 -->'):
            errors.append('index.html: 楽天市場トップ（A8）の導線が「気になるテーマを選ぶ」より上にあります')
        # Amazonアソシエイトの導線（正規の特別リンク・トラッキングID・開示文言・PR表記）が残っているか確認する
        amz = re.search(r'<!-- Amazonトップ（アソシエイト）開始 -->(.*?)<!-- Amazonトップ（アソシエイト）終了 -->', top, flags=re.S)
        if not amz or 'tag=magonoteinnov-22' not in amz.group(1) or 'sponsored' not in amz.group(1) \
                or '適格販売により収入を得ています' not in amz.group(1) or 'PR' not in amz.group(1):
            errors.append('index.html: Amazonアソシエイトの導線がないか、トラッキングID・開示文言・PR表記が欠けています')
        elif top.find('id="categories"') > top.find('<!-- Amazonトップ（アソシエイト）開始 -->'):
            errors.append('index.html: Amazonの導線が「気になるテーマを選ぶ」より上にあります')
    for file in sorted(root.glob('*.html')) + sorted((root / 'articles').glob('*.html')):
        errors.extend(amazon_errors(str(file.relative_to(root)), file.read_text(encoding='utf-8')))
    errors.extend(app_errors(root))
    errors.extend(secret_errors(root))
    # Amazonアソシエイト規約（運営規約(g)・審査「紹介料の使用目的が寄付・支援」）対策：
    # 商品購入と地域支援・まごマートを結び付ける表現を公開ページに入れない
    support_pat = re.compile(r'(紹介料|広告収益|報酬)[^。]{0,40}(地域|まごマート|出店|寄付|支援|還元)'
                             r'|お買い物[^。]{0,20}(地域を救|地域の応援|地域の支え|地域支援|応援につなが|支援につなが)'
                             r'|出店費用に還元')
    for file in sorted(root.glob('*.html')) + sorted((root / 'articles').glob('*.html')) + sorted((root / 'app').glob('*.html')):
        if support_pat.search(file.read_text(encoding='utf-8')):
            errors.append(f'{file.relative_to(root)}: 商品購入と地域支援を結び付ける表現があります（Amazonアソシエイト規約）')
    # ひみつの数字検索で開くページ：サイト内に通常リンクがないため A8（楽天を含む）の広告は置かない。
    # 遊技・競馬の案内ページには広告・投票サービスへのリンクを置かない。
    for name in ('secret-wacchi.html', 'secret-isono.html', 'secret-slot.html', 'secret-pachinko.html', 'secret-keiba.html'):
        f = root / name
        if not f.is_file():
            continue
        t = f.read_text(encoding='utf-8')
        if re.search(r'a8\.net|rakuten', t):
            errors.append(f'{name}: ひみつのページにA8.net・楽天のリンクがあります（サイト内リンクのないページには掲載できません）')
        if 'noindex' not in t:
            errors.append(f'{name}: ひみつのページに noindex がありません')
        if name not in ('secret-wacchi.html', 'secret-isono.html') and re.search(r'amazon\.co\.jp|amzn\.|tag=|ipat|即PAT', t):
            errors.append(f'{name}: 遊技・競馬の案内ページに広告・投票サービスへのリンクがあります')
        if name in ('secret-wacchi.html', 'secret-isono.html'):
            for tag in re.findall(r'<a\b[^>]*amazon\.co\.jp[^>]*>', t):
                if 'sponsored' not in tag or 'tag=magonoteinnov-22' not in tag:
                    errors.append(f'{name}: Amazonリンクに sponsored または正規のトラッキングIDがありません')
            if 'amazon.co.jp' in t and '適格販売により収入を得ています' not in t:
                errors.append(f'{name}: Amazonの開示文がありません')
    # Android Chromeホーム画面ショートカット（アプリ化しない）
    mf = root / 'manifest.webmanifest'
    if root.resolve() != ROOT.resolve():
        pass  # テスト用の一時ディレクトリにはホーム画面用アイコンを要求しない
    elif not mf.is_file():
        errors.append('manifest.webmanifest: ファイルがありません')
    else:
        import json
        try:
            config = json.loads(mf.read_text(encoding='utf-8'))
        except ValueError:
            errors.append('manifest.webmanifest: JSON形式が無効です')
            config = {}
        if config.get('display') != 'browser':
            errors.append('manifest.webmanifest: display は browser を維持してください')
        if config.get('short_name') != '暮らしのまごの手':
            errors.append('manifest.webmanifest: short_name が一致しません')
        sizes = set()
        for icon in config.get('icons', []):
            source = icon.get('src', '')
            if '://' in source or not (root / source).is_file():
                errors.append(f'manifest.webmanifest: アイコンが見つかりません: {source}')
            else:
                sizes.add(icon.get('sizes'))
        if not {'192x192', '512x512'} <= sizes:
            errors.append('manifest.webmanifest: 192と512ピクセルのアイコンが必要です')
        home = (root / 'index.html').read_text(encoding='utf-8')
        for element in ('rel="manifest"', 'name="application-name" content="暮らしのまごの手"', 'href="favicon.png"', 'href="apple-touch-icon.png"'):
            if element not in home:
                errors.append(f'index.html: ホーム画面用指定がありません: {element}')
        if re.search(r'serviceWorker\\.register', home):
            errors.append('index.html: Service Workerは追加しないでください')
    for file in pages:
        errors.extend(seo_errors(str(file.relative_to(root)), file.read_text(encoding='utf-8')))
    if errors:
        for error in errors:
            print(error)
        return 1
    print(f'公開前リンク検査に成功しました（{len(pages)}ページ）。')
    return 0

if __name__ == '__main__':
    sys.exit(check())
