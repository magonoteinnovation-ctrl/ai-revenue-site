import json
from pathlib import Path
import tempfile
import unittest
from check_publication import amazon_errors, check, secret_errors, seo_errors

GOOD = ('<html><head><title>記事｜暮らしのまごの手</title><meta name="description" content="説明">'
        '<link rel="canonical" href="https://example.com/a.html">'
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-2LC670W2CG"></script></head><body><h1>見出し</h1>{body}</body></html>')


class CheckTests(unittest.TestCase):
    def test_article_ad_must_be_between_sections(self):
        ad = '<!-- 記事広告 開始 --><div class="article-ad"></div><!-- 記事広告 終了 -->'
        good = GOOD.format(body='<section><p>a</p></section>' + ad)
        self.assertEqual([e for e in seo_errors('a.html', good) if '記事広告' in e], [])
        bad = GOOD.format(body='<section><ul><li>a' + ad + '</li></ul></section>')
        self.assertTrue(any('記事広告' in e for e in seo_errors('a.html', bad)))

    def test_pending_confirmation_blocks_publication(self):
        page = GOOD.format(body='<p data-pending-confirmation="tax">確認中</p>')
        self.assertTrue(any('確認中の項目' in e for e in seo_errors('a.html', page)))

    def test_ga4_tag_must_appear_once(self):
        page = GOOD.format(body='')
        missing = page.replace('<script async src="https://www.googletagmanager.com/gtag/js?id=G-2LC670W2CG"></script>', '')
        self.assertIn('a.html: GA4タグが1つではありません', seo_errors('a.html', missing))
        doubled = page.replace('</head>', '<script async src="https://www.googletagmanager.com/gtag/js?id=G-2LC670W2CG"></script></head>')
        self.assertIn('a.html: GA4タグが1つではありません', seo_errors('a.html', doubled))

    def test_amazon_links_need_tag_sponsored_and_disclosure(self):
        ok = '<a href="https://www.amazon.co.jp/s?k=a&amp;tag=magonoteinnov-22" rel="nofollow sponsored noopener">A</a>適格販売により収入を得ています'
        self.assertEqual(amazon_errors('a.html', ok), [])
        self.assertTrue(amazon_errors('a.html', ok.replace('magonoteinnov-22', 'other-22')))
        self.assertTrue(amazon_errors('a.html', ok.replace('sponsored ', '')))
        self.assertTrue(amazon_errors('a.html', ok.replace('適格販売により収入を得ています', '')))
        self.assertEqual(amazon_errors('a.html', '<a href="https://www.amazon.co.jp/gp/help/x">help</a>'), [])

    def test_secret_files_and_values_are_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'articles').mkdir()
            (root / 'index.html').write_text('<p>ok</p>', encoding='utf-8')
            self.assertEqual(secret_errors(root), [])
            (root / 'articles' / '.env').write_text('X=1', encoding='utf-8')
            (root / 'articles' / 'a.html').write_text('-----BEGIN RSA PRIVATE KEY-----', encoding='utf-8')
            errors = secret_errors(root)
            self.assertTrue(any('.env' in e for e in errors))
            self.assertTrue(any('秘密鍵' in e for e in errors))
            self.assertFalse(any('BEGIN' in e for e in errors))

    def test_public_ids_are_not_treated_as_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'index.html').write_text('G-2LC670W2CG ca-pub-0000000000000000 tag=magonoteinnov-22', encoding='utf-8')
            self.assertEqual(secret_errors(root), [])

    def test_good_page_passes(self):
        self.assertEqual(seo_errors('a.html', GOOD.format(body='')), [])

    def test_missing_seo_items_are_reported(self):
        broken = GOOD.replace('<link rel="canonical" href="https://example.com/a.html">', '').replace('<h1>見出し</h1>', '')
        errors = seo_errors('a.html', broken)
        self.assertTrue(any('canonical' in e for e in errors))
        self.assertTrue(any('h1' in e for e in errors))

    def test_broken_json_ld_is_reported(self):
        page = GOOD.format(body='<script type="application/ld+json">{壊れた</script>')
        self.assertTrue(any('構造化データ' in e for e in seo_errors('a.html', page)))

    def test_a8_links_need_sponsored_label_and_approval(self):
        approved = '<p>PR・広告</p><a href="https://px.a8.net/svt/ejp?a8mat=4BEPPP+7WL8PM+4X26+TRVYQ" rel="nofollow sponsored">詳細（広告）</a>'
        self.assertEqual(seo_errors('a.html', GOOD.format(body=approved)), [])
        unknown = approved.replace('4BEPPP+7WL8PM+4X26+TRVYQ', 'UNKNOWN')
        self.assertTrue(any('承認済み' in e for e in seo_errors('a.html', GOOD.format(body=unknown))))
        no_rel = approved.replace(' rel="nofollow sponsored"', '')
        self.assertTrue(any('sponsored' in e for e in seo_errors('a.html', GOOD.format(body=no_rel))))

    def test_check_reports_missing_link_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'articles').mkdir()
            (root / 'index.html').write_text(GOOD.format(body='<a href="missing.html">x</a>'))
            self.assertEqual(check(root), 1)
            (root / 'missing.html').write_text(GOOD.format(body=''))
            self.assertEqual(check(root), 0)


if __name__ == '__main__':
    unittest.main()
