"""Check the ported web adapters and the fetch step on sample pages held here; nothing touches the network."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from novel_engine import adapters as new_adapters
from novel_engine import fetch as new_fetch
from novel_engine.adapters import get_adapter
from novel_engine.adapters.fanfiction_jina import FanfictionJinaAdapter
from novel_engine.adapters.novel543 import Novel543Adapter
from novel_engine.adapters.piaotia import PiaotiaAdapter
from novel_engine.adapters.roliascan import RoliascanAdapter
from novel_engine.adapters.toonnovel import ToonnovelAdapter, normalize_title
from novel_engine.adapters.wetriedtls import WetriedtlsAdapter
from novel_engine.adapters.wntl_markdown import WntlMarkdownAdapter
from novel_engine.adapters.xszj import XszjAdapter, strip_site_footer
from novel_engine.fetch import _derive_title_from_body_if_generic
from novel_engine.types import ChapterMeta, SourceConfig
from novel_pipeline import adapters as old_adapters
from novel_pipeline.stages import fetch as old_fetch
from novel_pipeline.types import ChapterMeta as OldChapterMeta


def _bubble(pid: int) -> str:
    return (
        f'<button type="button" class="pcom-bubble" data-pid="{pid}" '
        f'aria-label="Comments on paragraph {pid}"><svg width="14" height="14">'
        f'<path d="M21 6v10"></path></svg><span class="pcom-cnt" data-pid="{pid}">3</span></button>'
    )


def _paragraphs(*items: str) -> str:
    return "".join(f"<p>{item}</p>" for item in items)


def _payload(chapter: int, title: str, body: str = "Story body.") -> bytes:
    return (
        f"Title: Story Chapter {chapter}: {title}, a fanfic\n\n"
        f"URL Source: http://www.fanfiction.net/s/123/{chapter}/Story-Slug\n\n"
        "Markdown Content:\n"
        f"**Chapter {chapter}: {title}**\n\n* * *\n\n{body}\n"
    ).encode("utf-8")


def _gb18030_html(text: str) -> bytes:
    return text.encode("gb18030")


class ToonnovelAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = get_adapter(SourceConfig(
            adapter="toonnovel",
            toc_url="https://toonnovel.com/novel/demo-novel/",
            delay_seconds=0,
            encoding="utf-8",
        ))
        self.assertIsInstance(self.adapter, ToonnovelAdapter)

    def test_build_manifest_reads_catalog_links_and_titles(self) -> None:
        self.adapter.fetch_url = lambda url: (
            '<nav><a href="/novel/other/chapter/1/">Chapter 1: Other book</a></nav>'
            '<a href="/novel/demo-novel/chapter/2/">Chapter 2: Awakening!</a>'
            '<a href="/novel/demo-novel/chapter/1/">Chapter 1: Example One</a>'
        ).encode("utf-8")
        manifest = self.adapter.build_manifest()
        self.assertEqual([item.chapter_id for item in manifest], ["ch001", "ch002"])
        self.assertEqual(manifest[0].title, "Chapter 1 - Example One")
        self.assertEqual(manifest[0].url, "https://toonnovel.com/novel/demo-novel/chapter/1/")
        self.assertEqual(manifest[1].metadata["site_chapter"], 2)
        self.assertEqual(manifest[1].metadata["source_site"], "toonnovel")

    def test_build_manifest_fails_closed_without_chapter_links(self) -> None:
        self.adapter.fetch_url = lambda url: b"<html><body>No catalog here.</body></html>"
        with self.assertRaises(ValueError):
            self.adapter.build_manifest()

    def test_only_same_origin_exact_series_links_survive(self):
        self.adapter.fetch_url = lambda url: (
            '<a href="//other.example/novel/demo-novel/chapter/2/">Unrelated</a>'
            '<a href="/archive/novel/demo-novel/chapter/3/">Unrelated</a>'
            '<noscript><a href="/novel/demo-novel/chapter/4/">Chapter 4</a></noscript>'
        ).encode()
        self.assertEqual([entry.chapter_id for entry in self.adapter.build_manifest()], ['ch004'])

    def test_invalid_catalog_rejected_before_fetch(self):
        self.adapter.fetch_url = lambda url: self.fail('unexpected fetch')
        for url in ('https://toonnovel.com/', 'https://other.example/novel/demo-novel/'):
            self.adapter.config.toc_url = url
            with self.assertRaises(ValueError):
                self.adapter.build_manifest()

    def test_conflicting_chapter_number_is_not_relabelled(self):
        self.adapter.fetch_url = lambda url: b'<a href="/novel/demo-novel/chapter/2/">Chapter 3: Demo</a>'
        with self.assertRaises(ValueError):
            self.adapter.build_manifest()

    def test_extract_content_drops_comment_buttons_and_scripts(self) -> None:
        story = " ".join(["The wastrel woke up in a cold room."] * 20)
        raw = (
            '<div class="ch-end-card">Not story text</div>'
            f'<div id="content"><p data-pid="1">&quot;UGH!&quot;{_bubble(1)}</p>'
            f'<p data-pid="2">{story}{_bubble(2)}</p>'
            '<p data-pid="3"><em>Still</em> story.<script>track()</script></p></div>'
            '<div class="action-row">Report</div>'
        ).encode("utf-8")
        self.assertEqual(
            self.adapter.extract_content(raw),
            '"UGH!"\n' + story + "\nStill story.",
        )

    def test_extract_content_fails_closed_without_body(self) -> None:
        raw = b'<div class="action-row">Report</div>'
        with self.assertRaises(ValueError):
            self.adapter.extract_content(raw)

    def test_short_body_fails_closed(self) -> None:
        raw = b'<div id="content"><p data-pid="1">Too short.</p></div>'
        with self.assertRaises(ValueError):
            self.adapter.extract_content(raw)

    def test_normalize_title_keeps_generic_heading(self) -> None:
        self.assertEqual(normalize_title("Chapter 7", 7), "Chapter 7")
        self.assertEqual(normalize_title("", 7), "Chapter 7")
        self.assertEqual(
            normalize_title("Chapter 249: Farewell [4]", 249),
            "Chapter 249 - Farewell [4]",
        )


class WetriedtlsAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = WetriedtlsAdapter(SourceConfig(
            adapter="wetriedtls",
            toc_url="https://example.test/series/demo",
            delay_seconds=0,
            encoding="utf-8",
        ))

    def test_bare_chapter_marker_is_still_supported(self) -> None:
        story = "The wastrel woke up." * 40
        raw = (
            _paragraphs("Site navigation", "Chapter 1")
            + _paragraphs(story)
            + _paragraphs("All rights deserved. website coded by heaning.")
        ).encode("utf-8")
        self.assertEqual(self.adapter.extract_content(raw), "Chapter 1\n" + story)

    def test_chapter_marker_with_inline_title_is_supported(self) -> None:
        story = "The wastrel woke up." * 40
        raw = (
            _paragraphs("Site navigation", "Chapter 12: The Wastrel's Reward")
            + _paragraphs(story)
            + _paragraphs("Join our discord at https://example.test/discord")
        ).encode("utf-8")
        self.assertEqual(
            self.adapter.extract_content(raw),
            "Chapter 12: The Wastrel's Reward\n" + story,
        )

    def test_missing_chapter_marker_fails_closed(self) -> None:
        raw = _paragraphs("Only a navigation shell.", "Still no heading.").encode("utf-8")
        with self.assertRaises(ValueError):
            self.adapter.extract_content(raw)

    def test_short_body_fails_closed(self) -> None:
        raw = _paragraphs("Chapter 1", "Too short.").encode("utf-8")
        with self.assertRaises(ValueError):
            self.adapter.extract_content(raw)


class FetchTitleDerivationTests(unittest.TestCase):
    """A generic manifest title must not discard a real inline chapter title."""

    def test_inline_chapter_title_replaces_generic_title(self) -> None:
        body = "Chapter 12: The Wastrel's Reward\nFirst body paragraph.\nSecond one."
        self.assertEqual(
            _derive_title_from_body_if_generic("Chapter 12", body),
            "Chapter 12: The Wastrel's Reward",
        )

    def test_heading_without_subtitle_keeps_generic_title(self) -> None:
        body = "Chapter 12\nFirst body paragraph.\nSecond one."
        self.assertEqual(_derive_title_from_body_if_generic("Chapter 12", body), "Chapter 12")

    def test_neighbouring_chapter_number_is_not_used(self) -> None:
        body = "Chapter 120: Someone Else\nFirst body paragraph.\nSecond one."
        self.assertEqual(_derive_title_from_body_if_generic("Chapter 12", body), "Chapter 12")

    def test_real_manifest_title_is_left_alone(self) -> None:
        body = "Chapter 12: The Wastrel's Reward\nFirst body paragraph."
        self.assertEqual(
            _derive_title_from_body_if_generic("The Wastrel's Reward", body),
            "The Wastrel's Reward",
        )

    def test_separator_form_still_works(self) -> None:
        body = "Chapter 12\n-------\nThe Wastrel's Reward\nFirst body paragraph."
        self.assertEqual(
            _derive_title_from_body_if_generic("Chapter 12", body),
            "Chapter 12 - The Wastrel's Reward",
        )


class XszjAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = XszjAdapter(SourceConfig(
            adapter="xszj",
            toc_url="https://xszj.org/b/351379/cs/1",
            delay_seconds=0,
            encoding="utf-8",
            extra={"max_catalog_pages": 2},
        ))

    def test_extract_content_uses_content_paragraphs_only(self) -> None:
        raw = '<div id="content"><div id="booktxt"><p>第一段。</p><p>第二段。</p><script>ad()</script></div></div>'.encode("utf-8")
        self.assertEqual(self.adapter.extract_content(raw), "第一段。\n\n第二段。")

    def test_build_manifest_deduplicates_and_numbers_chapters(self) -> None:
        self.adapter.fetch_url = lambda url: (
            '<a rel="chapter" href="/b/351379/c/1" title="第1章 一"></a>'.encode("utf-8")
            + '<a rel="chapter" href="/b/351379/c/2" title="第2章 二"></a>'.encode("utf-8")
        )
        manifest = self.adapter.build_manifest()
        self.assertEqual([item.chapter_id for item in manifest], ["ch001", "ch002"])
        self.assertEqual(manifest[0].metadata["source_site"], "xszj")

    def test_trailing_site_promotion_is_removed_without_story_loss(self) -> None:
        story = "众人都已经死了。"
        footer = (
            "小说之家为广大书友们提供好看的网络小说全文免费在线阅读，如果您喜欢本站，请分享给更多的书友们！"
            "\n\n如果您觉得《十日终焉》小说很精彩的话，请粘贴以下网址分享给您的好友，谢谢支持！"
            "\n\n（ 本书网址：https://xszj.org/b/351379 ）"
        )
        self.assertEqual(strip_site_footer(story + "\n\n" + footer), story)
        raw = ('<div id="content"><p>' + story + '</p>' +
               ''.join('<p>' + p + '</p>' for p in footer.split("\n\n")) + '</div>')
        self.assertEqual(self.adapter.extract_content(raw.encode("utf-8")), story)
        self.assertEqual(strip_site_footer(story + "\n\n" + footer + "\n\n故事继续。"),
                         story + "\n\n" + footer + "\n\n故事继续。")
        self.assertEqual(strip_site_footer("他说：本书网址是一个线索。"), "他说：本书网址是一个线索。")

    def test_catalog_parser_follows_next_page_anchor(self) -> None:
        self.adapter.fetch_url = lambda url: (
            ('<a rel="chapter" href="/b/351379/c/1" title="第1章 一"></a>'
             if url.endswith("/cs/1")
             else '<a rel="chapter" href="/b/351379/c/201" title="第201章 二"></a>')
            + ('<a href="/b/351379/cs/2" class="index-container-btn">下一页</a>'
               if url.endswith("/cs/1") else '')
        ).encode("utf-8")
        manifest = self.adapter.build_manifest()
        self.assertEqual([item.chapter_id for item in manifest], ["ch001", "ch201"])

    def test_catalog_pagination_normalizes_relative_urls_before_loop_check(self) -> None:
        self.adapter.config.extra["max_catalog_pages"] = 3
        pages = {
            "https://xszj.org/b/351379/cs/1": (
                '<a rel="chapter" href="/b/351379/c/1" title="第1章 一"></a>'
                '<a href="/b/351379/cs/2" class="index-container-btn">下一页</a>'
            ),
            "https://xszj.org/b/351379/cs/2": (
                '<a rel="chapter" href="/b/351379/c/201" title="第201章 二"></a>'
                '<a href="/b/351379/cs/1" class="index-container-btn">上一页</a>'
                '<a href="/b/351379/cs/3" class="index-container-btn">下一页</a>'
            ),
            "https://xszj.org/b/351379/cs/3": (
                '<a rel="chapter" href="/b/351379/c/401" title="第401章 三"></a>'
            ),
        }
        self.adapter.fetch_url = lambda url: pages[url].encode("utf-8")
        manifest = self.adapter.build_manifest()
        self.assertEqual([item.chapter_id for item in manifest], ["ch001", "ch201", "ch401"])

    def test_chapter_continuation_uses_rel_prev_page_link(self) -> None:
        pages = {
            "https://xszj.org/b/351379/c/1": (
                '<div id="content"><div id="booktxt"><p>第一部分。</p></div></div>'
                '<a rel="prev" href="/b/351379/c/1?page=2">下一页</a>'
            ),
            "https://xszj.org/b/351379/c/1?page=2": (
                '<div id="content"><div id="booktxt"><p>第二部分。</p></div></div>'
            ),
        }
        self.adapter.fetch_url = lambda url: pages[url].encode("utf-8")
        meta = type("Meta", (), {"url": "https://xszj.org/b/351379/c/1", "chapter_id": "ch001"})()
        self.assertEqual(self.adapter.fetch_chapter_text(meta), "第一部分。\n\n第二部分。")


class FanfictionJinaAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = FanfictionJinaAdapter(
            SourceConfig(
                adapter="fanfiction_jina",
                toc_url="https://www.fanfiction.net/s/123/1/Story-Slug",
                delay_seconds=0,
                encoding="utf-8",
                extra={"max_chapter": 2},
            )
        )

    def test_build_manifest_reads_configured_range_and_titles(self) -> None:
        self.adapter.fetch_url = lambda url: _payload(
            int(url.split("/s/123/")[1].split("/", 1)[0]),
            "Arrival" if "/1/" in url else "Return",
        )

        manifest = self.adapter.build_manifest()

        self.assertEqual([item.chapter_id for item in manifest], ["ch001", "ch002"])
        self.assertEqual(manifest[0].title, "Chapter 1: Arrival")
        self.assertEqual(manifest[1].metadata["site_chapter"], 2)
        self.assertTrue(manifest[0].url.startswith("https://r.jina.ai/http://"))

    def test_extract_content_removes_jina_metadata_and_duplicate_title(self) -> None:
        content = self.adapter.extract_content(
            _payload(1, "Arrival", '"Hello," Subaru said.\n\n*Thought.*')
        )

        self.assertEqual(content, '* * *\n\n"Hello," Subaru said.\n\n*Thought.*')
        self.assertNotIn("URL Source", content)
        self.assertNotIn("Chapter 1: Arrival", content)

    def test_missing_chapter_fails_closed(self) -> None:
        payload = b"Markdown Content:\nFanFiction.Net Message Type 1\nChapter not found."

        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.adapter.extract_content(payload)


class SamplePageTests(unittest.TestCase):
    """The adapter checks from the old translation test file."""

    def test_wntl_markdown_adapter_extracts_and_validates_markdown(self):
        adapter = WntlMarkdownAdapter(SourceConfig(adapter="wntl_markdown", encoding="utf-8"))
        content = adapter.extract_content(b"A valid English chapter. " * 40)
        assert content.startswith("A valid English chapter.")

    def test_piaotia_extract_legacy_content_div(self):
        """Extract chapter text from legacy div id='content'."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<div id="content">第一段正文。<br>第二段正文。<script>广告</script></div><div class="bottomlink">上一章 下一章</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "第一段正文。\n第二段正文。"

    def test_piaotia_extract_h1_anonymous_wrapper(self):
        """Extract chapter text from anonymous wrapper div after h1."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<h1>第三章 边境迷航</h1><div>第一段正文。<br>第二段正文。</div><div class="bottomlink">上一章 下一章</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "第一段正文。\n第二段正文。"

    def test_piaotia_extract_content_class_variant(self):
        """Extract chapter text from variant content container class."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<article class="chapter-content"><p>第一段正文。</p><p>第二段正文。</p></article><div>广告内容不应进入正文。</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "第一段正文。\n第二段正文。"

    def test_piaotia_extract_stops_on_ad_comment_or_text(self):
        """Stop extraction at AD comment marker."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<h1>章</h1><div>正文第一段。<br>正文第二段。翻页下AD开始广告内容</div><div>广告内容</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "正文第一段。\n正文第二段。"

    def test_piaotia_extract_ignores_head_stop_marker(self):
        """AD markers in page head must not stop body extraction before h1."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<head><script>翻页下AD开始</script></head><h1>章</h1><div>正文第一段。<br>正文第二段。</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "正文第一段。\n正文第二段。"

    def test_piaotia_extract_does_not_treat_ad_content_class_as_body(self):
        """Content class matching should be token-based, not a broad substring match."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<div class="ad-content">广告内容。</div><h1>章</h1><div>正文第一段。<br>正文第二段。</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "正文第一段。\n正文第二段。"

    def test_piaotia_extract_closes_explicit_content_container(self):
        """Do not capture text after an explicit content container closes."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<section class="read-content"><p>第一段正文。</p><p>第二段正文。</p></section><section><p>广告内容不应进入正文。</p></section>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            extracted = adapter.extract_content(html)
            assert extracted == "第一段正文。\n第二段正文。"

    def test_piaotia_extract_raises_on_empty_body(self):
        """Raise ValueError when no usable chapter body extracted."""
        with patch('novel_engine.adapters.piaotia.validate_text_script'):
            html = _gb18030_html(
                '<h1>章节标题</h1><div class="bottomlink">上一章 下一章</div>'
            )
            config = SourceConfig(adapter="piaotia")
            adapter = PiaotiaAdapter(config)
            try:
                adapter.extract_content(html)
                assert False, "Expected ValueError"
            except ValueError as e:
                assert "PiaotiaAdapter could not extract chapter content" in str(e)

    def test_piaotia_toc_accepts_relative_absolute_and_dedupes(self):
        """TOC parser accepts relative/absolute numeric .html links and dedupes source ids."""
        toc_html = _gb18030_html('''
            <a href="10186846.html">第一章</a>
            <a href="./10186847.html">第二章</a>
            <a href="/html/15/15218/10186848.html">第三章</a>
            <a href="https://www.piaotia.com/html/15/15218/10186848.html">第三章 duplicate</a>
        ''')
        config = SourceConfig(adapter="piaotia", toc_url="http://example.com/toc.html", base_url="http://example.com/")
        adapter = PiaotiaAdapter(config)
        with patch.object(adapter, 'fetch_url', return_value=toc_html):
            with patch('novel_engine.adapters.piaotia.validate_text_script'):
                manifest = adapter.build_manifest()
        assert len(manifest) == 3
        assert manifest[0].chapter_id == "ch001"
        assert manifest[0].source_id == "10186846"
        assert manifest[0].url == "http://example.com/10186846.html"
        assert manifest[1].chapter_id == "ch002"
        assert manifest[1].source_id == "10186847"
        assert manifest[1].url == "http://example.com/10186847.html"
        assert manifest[2].chapter_id == "ch003"
        assert manifest[2].source_id == "10186848"
        assert manifest[2].url == "http://example.com/html/15/15218/10186848.html"

    def test_roliascan_extract_reader_text_preserves_basic_markers(self):
        html = b'''
            <div class="reader-text px-4">
              <p><i><strong>Click. Click.</strong></i></p>
              <p>The office was dark.</p>
              <p><strong>[Would you like to quit the game?]</strong></p>
              <script>ignore me</script>
            </div>
            <p>outside content</p>
        '''
        config = SourceConfig(adapter="roliascan")
        adapter = RoliascanAdapter(config)
        extracted = adapter.extract_content(html)
        assert extracted == "*Click. Click.*\nThe office was dark.\n[Would you like to quit the game?]"

    def test_roliascan_manifest_uses_endpoint_and_dedupes_chapter_numbers(self):
        config = SourceConfig(
            adapter="roliascan",
            toc_url="https://roliascan.com/manga/example/",
            extra={"manga_id": "116982"},
        )
        adapter = RoliascanAdapter(config)
        payload = {
            "success": True,
            "has_more": False,
            "chapters": [
                {"id": "1", "chapter": "1", "title": "Prologue", "url": "https:\\/\\/example.test\\/ch1", "language": "en"},
                {"id": "2", "chapter": "2", "title": "The Jester", "url": "https:\\/\\/example.test\\/ch2a", "language": "en"},
                {"id": "3", "chapter": "2", "title": "Duplicate", "url": "https:\\/\\/example.test\\/ch2b", "language": "en"},
            ],
        }
        with patch.object(adapter, "_fetch_json", return_value=payload):
            manifest = adapter.build_manifest()
        assert [entry.chapter_id for entry in manifest] == ["ch001", "ch002"]
        assert manifest[0].title == "Chapter 1 - Prologue"
        assert manifest[1].url == "https://example.test/ch2a"
        assert manifest[1].metadata["site_chapter"] == "2"

    def test_novel543_manifest_sorts_source_chapters_and_ignores_continuation_links(self):
        toc_html = """
            <a href="/0713488766/8096_2570.html">第2570章 最新</a>
            <a href="/0713488766/8096_1.html">第1章 首章</a>
            <a href="/0713488766/8096_1_2.html">第1章 首章續頁</a>
            <a href="https://other.example/0713488766/8096_2.html">第2章 第二章</a>
            <a href="/other-book/8096_3.html">第3章 其他書</a>
        """.encode("utf-8")
        config = SourceConfig(
            adapter="novel543",
            toc_url="https://www.novel543.com/0713488766/dir",
        )
        adapter = Novel543Adapter(config)
        with patch.object(adapter, "fetch_url", return_value=toc_html):
            with patch("novel_engine.adapters.novel543.validate_text_script"):
                manifest = adapter.build_manifest()
        assert [entry.chapter_id for entry in manifest] == ["ch001", "ch002", "ch2570"]
        assert manifest[0].title == "第1章 首章"
        assert manifest[0].source_id == "8096_1"
        assert manifest[0].metadata["site_chapter"] == 1
        assert manifest[-1].url.endswith("/0713488766/8096_2570.html")

    def test_novel543_extracts_body_removes_title_and_skips_site_noise(self):
        html = """
            <div class="chapter-content px-3">
              <h1>第1章 首章 (1/2)</h1>
              <div class="content py-5">
                <div class="gadBlock"><p>广告不要抓取</p><script>ignore</script></div>
                <p>第1章 首章“呸呸呸！”</p>
                <p>洁白的月光照在大地上。</p>
                <div data-ad="onead"><p>广告二</p></div>
                <p>陈长生走出棺材。</p>
                <div><p>温馨提示: 这是站点提示。</p></div>
              </div>
            </div>
            <div class="foot-nav"><p>上一章</p></div>
        """.encode("utf-8")
        config = SourceConfig(adapter="novel543", extra={"min_content_chars": 1})
        adapter = Novel543Adapter(config)
        with patch("novel_engine.adapters.novel543.validate_text_script"):
            extracted = adapter.extract_content(html)
        assert extracted == "“呸呸呸！”\n洁白的月光照在大地上。\n陈长生走出棺材。"

    def test_novel543_fetch_joins_continuation_pages(self):
        first = """
            <div class="chapter-content"><h1>第1章 首章 (1/2)</h1><div class="content">
            <p>第1章 首章第一段内容。</p>
            <p>第一面结束。</p></div></div>
            <div class="foot-nav"><a href="/0713488766/8096_1_2.html">下一章</a></div>
        """.encode("utf-8")
        second = """
            <div class="chapter-content"><h1>第1章 首章 (2/2)</h1><div class="content">
            <p>第二面继续内容。</p>
            <p>第二面结束。</p></div></div>
            <div class="foot-nav"><a href="/0713488766/8096_2.html">下一章</a></div>
        """.encode("utf-8")
        config = SourceConfig(adapter="novel543", extra={"min_content_chars": 1})
        adapter = Novel543Adapter(config)
        meta = ChapterMeta(
            index=1,
            chapter_id="ch001",
            title="第1章 首章",
            url="https://www.novel543.com/0713488766/8096_1.html",
            source_id="8096_1",
        )
        with patch.object(adapter, "fetch_url", side_effect=[first, second]) as fetch:
            with patch("novel_engine.adapters.novel543.validate_text_script"):
                extracted = adapter.fetch_chapter_text(meta)
        assert extracted == "第一段内容。\n第一面结束。\n\n第二面继续内容。\n第二面结束。"
        assert fetch.call_count == 2

    def test_fanfiction_jina_rejects_antibot_and_short_content(self):
        config = SourceConfig(
            adapter="fanfiction_jina",
            extra={"min_content_chars": 100},
        )
        adapter = FanfictionJinaAdapter(config)
        cases = (
            (
                b"Title: challenge\nMarkdown Content:\nEnable JavaScript and cookies to continue",
                "anti-bot challenge",
            ),
            (
                b"Title: short\nMarkdown Content:\nChapter 2: Test\nToo short",
                "suspiciously short",
            ),
        )
        for payload, expected in cases:
            try:
                adapter.extract_content(payload)
                assert False, f"Expected ValueError containing {expected!r}"
            except ValueError as exc:
                assert expected in str(exc)

    def test_fetch_derives_subtitle_when_adapter_title_is_generic_chapter(self):
        raw_text = "Chapter 1\n──────\nThe Partner Ⅰ\nInfinite Regression. There is a genre by that name."

        assert _derive_title_from_body_if_generic("Chapter 1", raw_text) == "Chapter 1 - The Partner Ⅰ"
        assert _derive_title_from_body_if_generic("Chapter 1 - Existing", raw_text) == "Chapter 1 - Existing"

    def test_piaotia_extract_rejects_mojibake(self):
        """Thai mojibake in raw HTML must be caught by validation."""
        html = _gb18030_html(
            '<div id="content">\n'
            'เธชเธฑเธเธเธฒ\n'  # Thai mojibake
            '</div>'
        )
        config = SourceConfig(adapter="piaotia")
        adapter = PiaotiaAdapter(config)
        try:
            adapter.extract_content(html)
            assert False, "Expected ValueError for Thai mojibake"
        except ValueError as e:
            # Ensure error mentions mojibake, validation, decode failure, or replacement characters
            error_msg = str(e)
            assert any(
                phrase in error_msg
                for phrase in [
                    "mojibake",
                    "unexpected characters",
                    "Could not decode raw bytes",
                    "replacement characters",
                ]
            ), f"Error message missing expected phrase: {error_msg}"


class EngineComparisonTests(unittest.TestCase):
    def test_every_old_adapter_name_is_registered(self):
        self.assertEqual(sorted(new_adapters._ADAPTER_REGISTRY), sorted(old_adapters._ADAPTER_REGISTRY))

    def test_fetch_builds_the_same_manifest_and_source_as_the_old_engine(self):
        results = []
        for fetch, meta_type in ((old_fetch, OldChapterMeta), (new_fetch, ChapterMeta)):
            with tempfile.TemporaryDirectory() as temporary:
                raw = Path(temporary)
                manifest = [meta_type(index=index, chapter_id=f"ch{index:03}", title=f"Chapter {index}",
                                      url=f"https://example.invalid/{index}", source_id=str(index),
                                      metadata={"site_chapter": index + 1}) for index in (1, 2)]
                adapter = SimpleNamespace(build_manifest=lambda: manifest,
                                          fetch_chapter_text=lambda meta: "Chapter 1: Arrival\r\n\r\n\r\nStory.  ")
                config = SimpleNamespace(workspace=SimpleNamespace(raw=raw), novel_id="demo", source_language="en")
                fetch.load_or_build_manifest(config=config, adapter=adapter)
                cached = fetch.load_or_build_manifest(config=config, adapter=SimpleNamespace())
                self.assertEqual(cached, manifest)
                meta = fetch.resolve_chapter_meta(cached, "ch002")
                self.assertEqual(meta.chapter_id, "ch001")  # the site's own number wins over the list position
                with self.assertRaises(ValueError) as missing:
                    fetch.resolve_chapter_meta(cached, "ch009")
                fetch.run_fetch_stage(config=config, chapter_id="ch002", title="", adapter=adapter, chapter_meta=meta)
                written = {path.relative_to(raw).as_posix(): json.loads(path.read_text(encoding="utf-8"))
                           for path in raw.rglob("*.json")}
                results.append((written, str(missing.exception)))
        self.assertEqual(sorted(results[0][0]), ["ch002/source.json", "manifest.json"])
        self.assertEqual(results[0][0]["ch002/source.json"]["title"], "Chapter 1: Arrival")
        self.assertEqual(results[1], results[0])


if __name__ == "__main__":
    unittest.main()
