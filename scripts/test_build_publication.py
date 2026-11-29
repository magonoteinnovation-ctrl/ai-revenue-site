import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from build_publication import build, BASE, NS, OFFICIAL_URL, SNS_LINKS, page_date, set_ga, GA_ID, set_article_ads, ARTICLE_AD_SLOTS


class PublicationTests(unittest.TestCase):
    def test_article_ads_before_headings_not_after(self):
        para = '<p>' + '説明文です。' * 40 + '</p>'
        page = ('<html><head></head><body><main><h1>記事</h1>' + para +
                ''.join(f'<h2>{n}．見出し</h2>{para}<ul><li>項目</li></ul>' for n in range(1, 7)) +
                '<aside>出典</aside><section class="related"><h2>関連</h2></section></main></body></html>')
        out = set_article_ads(page)
        self.assertEqual(out.count('<!-- 記事広告 開始 -->'), 2)
        for i in [j for j in range(len(out)) if out.startswith('<!-- 記事広告 開始 -->', j)]:
            self.assertNotRegex(out[:i], r'</h[1-4]>\s*$')
            self.assertEqual(out[:i].count('<ul'), out[:i].count('</ul>'))
            self.assertRegex(out[i:i + 2000], r'<!-- 記事広告 終了 -->(<h2>|<aside>)')

    def test_article_ads_only_between_sections(self):
        sec = lambda n, body='<p>説明</p>': f'<section><h2>{n}</h2>{body}</section>\n'
        page = ('<html><head></head><body><main><h1>記事</h1>' + sec('1．') +
                sec('2．', '<table><tr><td>料金</td></tr></table><ul><li>項目</li></ul>') + sec('3．') +
                sec('4．', '<p>説明</p><section aria-label="道具を探す"><a rel="nofollow sponsored" href="#">PR</a></section>') +
                '<section class="card" aria-label="運営会社への作業相談"><h2>相談</h2></section><aside>出典</aside></main></body></html>')
        out = set_article_ads(set_article_ads(page))
        self.assertEqual(out.count('<!-- 記事広告 開始 -->'), out.count('<!-- 記事広告 終了 -->'))
        self.assertLessEqual(out.count('<!-- 記事広告 開始 -->'), 2)
        for part in out.split('<!-- 記事広告 開始 -->')[1:]:
            pass
        for i in [j for j in range(len(out)) if out.startswith('<!-- 記事広告 開始 -->', j)]:
            before = out[:i]
            self.assertTrue(before.rstrip().endswith('</section>'))
            self.assertEqual(before.count('<table'), before.count('</table>'))
            self.assertEqual(before.count('<ul'), before.count('</ul>'))
            self.assertNotIn('sponsored', before[-300:])
        # アフィリエイトで終わる4．の直後と、相談カードの直後には置かない
        self.assertNotIn('</section></section>' + '<!-- 記事広告 開始 -->', out)
        self.assertNotIn('相談</h2></section><!-- 記事広告 開始 -->', out)

    def test_ga4_tag_once_and_strips_query(self):
        page = set_ga(set_ga('<html><head></head><body></body></html>'))
        self.assertEqual(page.count('gtag/js?id=' + GA_ID), 1)
        self.assertIn('page_location:location.origin+location.pathname', page)
        self.assertIn("c.traffic_type='internal'", page)
        self.assertNotIn('location.href', page)
        self.assertIn("gtag('set',c);gtag('config'", page)

    def test_build_links_escape_and_sitemap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'articles').mkdir()
            (root / 'articles/example.html').write_text('<html><head></head><body>記事</body></html>')
            (root / 'pest-control-guide.html').write_text('<html><head></head></html>')
            (root / 'index.html').write_text('<html><head></head><body><div id="automaticArticles" class="articles" aria-live="polite"></div><div class="footerlinks"></div><footer></footer></body></html>')
            (root / 'articles.json').write_text(json.dumps([{'path': 'articles/example.html', 'title': '<危険>', 'description': '掃除 & 住まい', 'checked_at': '2026-10-26'}]))
            build(root)
            before = (root / 'index.html').read_text()
            build(root)
            self.assertEqual(before, (root / 'index.html').read_text())
            self.assertIn('&lt;危険&gt;', before)
            self.assertIn('href="articles/example.html"', before)
            self.assertEqual(before.count('rel="canonical"'), 1)
            script = 'pagead/js/adsbygoogle.js?client=ca-pub-8158546915072061'
            for name in ('index.html', 'article-list.html', 'articles/example.html'):
                page = (root / name).read_text()
                self.assertEqual(page.count(script), 1, name)
                self.assertLess(page.index(script), page.index('</head>'), name)
            self.assertEqual(before.count(OFFICIAL_URL), 1)
            self.assertNotIn(BASE + 'unwanted-items-guide.html', (root / 'sitemap.xml').read_text())
            urls = ET.parse(root / 'sitemap.xml').findall('{' + NS + '}url')
            locs = [x.find('{' + NS + '}loc').text for x in urls]
            self.assertEqual(len(locs), len(set(locs)))
            self.assertIn(BASE + 'articles/example.html', locs)
            self.assertNotIn(BASE + 'index.html', locs)
            # テキスト形式のサイトマップは sitemap.xml と同じURLを同じ順番で持つ
            self.assertEqual((root / 'sitemap.txt').read_text().splitlines(), locs)

    def test_invalid_path_and_missing_file_abort(self):
        for path in ('../secret.html', 'articles/not-found.html'):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'articles.json').write_text(json.dumps([{'path': path, 'title': '確認', 'description': '記事', 'checked_at': '2026-10-26'}]))
                with self.assertRaises(ValueError):
                    build(root)
                self.assertFalse((root / 'sitemap.xml').exists())
                self.assertFalse((root / 'sitemap.txt').exists())


    def test_seo_meta_is_regenerated_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'articles').mkdir()
            (root / 'articles/example.html').write_text('<html><head><title>見出し&lt;A&gt;｜暮らしのまごの手</title><meta name="description" content="説明"></head><body><footer>f</footer></body></html>')
            (root / 'index.html').write_text('<html><head><title>トップ</title></head><body><div id="automaticArticles" class="articles" aria-live="polite"></div><footer><div class="footerlinks"></div></footer></body></html>')
            (root / 'articles.json').write_text(json.dumps([{'path': 'articles/example.html', 'title': 't', 'description': 'd', 'checked_at': '2026-10-26'}]))
            build(root)
            build(root)
            article = (root / 'articles/example.html').read_text()
            self.assertEqual(article.count('property="og:title"'), 1)
            self.assertEqual(article.count('application/ld+json'), 1)
            self.assertIn('"dateModified": "2026-10-26"', article)
            self.assertNotIn('<A>', article)
            index = (root / 'index.html').read_text()
            self.assertIn('content="website"', index)
            self.assertNotIn('application/ld+json', index)


    def test_readability_css_once_and_no_layout_css_on_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'articles').mkdir()
            (root / 'articles/example.html').write_text('<html><head></head><body><footer>f</footer></body></html>')
            (root / 'index.html').write_text('<html><head><style>header{background:#fff}</style></head><body><div id="automaticArticles" class="articles" aria-live="polite"></div><footer><div class="footerlinks"></div></footer></body></html>')
            (root / 'articles.json').write_text(json.dumps([{'path': 'articles/example.html', 'title': 't', 'description': 'd', 'checked_at': '2026-10-26'}]))
            build(root)
            build(root)
            index = (root / 'index.html').read_text()
            self.assertEqual(index.count('href="readability.css"'), 1)
            self.assertNotIn('site-support.css', index)
            self.assertEqual((root / 'articles/example.html').read_text().count('href="../readability.css"'), 1)

    def _site(self, root):
        (root / 'articles').mkdir()
        page = '<html><head><title>{t}｜暮らしのまごの手</title><meta name="description" content="説明"></head><body><main>{b}</main><footer>f</footer></body></html>'
        (root / 'articles/a.html').write_text(page.format(t='記事A', b='本文'))
        (root / 'articles/b.html').write_text(page.format(t='記事B', b='本文'))
        (root / 'unwanted-items-guide.html').write_text(page.format(t='不用品', b='資料確認日：2026年10月27日'))
        (root / 'pest-control-guide.html').write_text(page.format(t='害虫', b='2026年10月26日公開'))
        (root / 'index.html').write_text('<html><head><title>トップ</title></head><body><div id="automaticArticles" class="articles" aria-live="polite"></div><footer><div class="footerlinks"></div></footer></body></html>')
        (root / 'articles.json').write_text(json.dumps([
            {'path': 'articles/a.html', 'title': '記事A', 'description': 'd', 'checked_at': '2026-10-20', 'category': '掃除・お手入れ'},
            {'path': 'articles/b.html', 'title': '記事B', 'description': 'd', 'checked_at': '2026-10-21', 'category': '片付け・整理'}]))

    def test_related_links_categories_and_breadcrumbs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._site(root)
            build(root)
            build(root)
            b = (root / 'articles/b.html').read_text()
            # 関連記事は1回だけ、同じカテゴリー（片付け・整理）の不用品ガイドが先頭
            self.assertEqual(b.count('<!-- 関連記事 開始 -->'), 1)
            related = b.split('<!-- 関連記事 開始 -->')[1]
            self.assertLess(related.index('../unwanted-items-guide.html'), related.index('../articles/a.html'))
            self.assertNotIn('href="../articles/b.html"', related)
            self.assertIn('"BreadcrumbList"', b)
            listing = (root / 'article-list.html').read_text()
            self.assertIn('id="cat-katazuke"', listing)
            self.assertIn('<h2>掃除・お手入れ</h2>', listing)
            self.assertNotIn('<h3>', listing.split('<h1>')[0])
            # 手書きガイドの日付がサイトマップと構造化データに入る
            sitemap = (root / 'sitemap.xml').read_text()
            self.assertIn('unwanted-items-guide.html</loc><lastmod>2026-10-27', sitemap)
            self.assertIn('pest-control-guide.html</loc><lastmod>2026-10-26', sitemap)

    def test_og_image_only_when_file_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._site(root)
            build(root)
            self.assertNotIn('og:image', (root / 'articles/a.html').read_text())
            (root / 'og-image.png').write_bytes(b'png')
            build(root)
            a = (root / 'articles/a.html').read_text()
            self.assertEqual(a.count('property="og:image"'), 1)
            self.assertIn('summary_large_image', a)

    def test_invalid_category_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._site(root)
            items = json.loads((root / 'articles.json').read_text())
            items[0]['category'] = '存在しない分類'
            (root / 'articles.json').write_text(json.dumps(items))
            with self.assertRaises(ValueError):
                build(root)

    def test_pr_note_only_on_pages_with_ads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._site(root)
            guide = (root / 'pest-control-guide.html').read_text()
            guide = guide.replace('<main>', '<main><h1>害虫</h1><a href="https://px.a8.net/svt/ejp?a8mat=X" rel="nofollow sponsored">広告</a>')
            (root / 'pest-control-guide.html').write_text(guide)
            build(root)
            build(root)
            self.assertEqual((root / 'pest-control-guide.html').read_text().count('class="pr-note"'), 1)
            self.assertNotIn('pr-note', (root / 'articles/a.html').read_text())

    def test_footer_has_official_sns_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._site(root)
            build(root)
            build(root)
            for name in ('index.html', 'article-list.html', 'articles/a.html'):
                text = (root / name).read_text()
                for _, url in SNS_LINKS:
                    self.assertEqual(text.count(url), 1, name)

    def test_page_date(self):
        self.assertEqual(page_date('資料確認日：2026年10月27日。掲載日：2026年10月20日'), '2026-10-27')
        self.assertEqual(page_date('2026年10月26日公開'), '2026-10-26')
        self.assertIsNone(page_date('日付なし'))


if __name__ == '__main__':
    unittest.main()
