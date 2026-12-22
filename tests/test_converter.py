from pathlib import Path

import pytest

from src.converter import to_markdown

FIXTURES = Path(__file__).parent / "fixtures"
URL = "https://support.example.com/hc/en-us/articles/1-Guide"
HEADER = f"# Guide\n\nArticle URL: {URL}\n\n"


def body(html):
    """Convert HTML and return only the Markdown that follows the title and URL."""
    markdown = to_markdown("Guide", URL, html)
    assert markdown.startswith(HEADER)
    return markdown.removeprefix(HEADER).strip()


def test_starts_with_title_and_url_and_ends_with_one_newline():
    assert to_markdown(" Guide\xa0", URL, "<p>Hello</p>\n\n") == HEADER + "Hello\n"


# Headings


def test_keeps_heading_levels():
    assert body("<h2>Two</h2><h3>Three</h3><h4>Four</h4>") == "## Two\n\n### Three\n\n#### Four"


def test_heading_loses_bold_and_line_breaks():
    assert body("<h2><strong>Set Up</strong><br> </h2>") == "## Set Up"


@pytest.mark.parametrize(
    "empty", ["<h2>&nbsp;</h2>", "<h3><strong><br></strong></h3>", "<h4></h4>"]
)
def test_drops_empty_headings(empty):
    assert body(f"<p>Before</p>{empty}<p>After</p>") == "Before\n\nAfter"


def test_heading_with_only_an_image_becomes_an_image():
    assert (
        body('<h3><img src="https://x.com/a.png" alt="Menu"></h3>')
        == "![Menu](https://x.com/a.png)"
    )


def test_image_inside_a_heading_moves_below_it():
    html = '<h4>Search for it<br><img src="https://x.com/a.png" alt="clip1.png"></h4><p>Next</p>'

    assert body(html) == "#### Search for it\n\n![clip1.png](https://x.com/a.png)\n\nNext"


# Callouts and tables


def test_note_table_becomes_blockquote():
    html = """<table><tbody>
        <tr><td><p class="wysiwyg-text-align-center"><strong>NOTE</strong></p></td></tr>
        <tr><td><p>Save first.</p><p>Then <a href="https://x.com">exit</a>.</p></td></tr>
        </tbody></table>"""

    assert body(html) == "> **NOTE**\n>\n> Save first.\n>\n> Then [exit](https://x.com)."


def test_callout_keeps_its_list():
    html = """<table><tr><td><strong>TIP</strong></td></tr>
        <tr><td><ul><li>A</li><li>B</li></ul></td></tr></table>"""

    assert body(html) == "> **TIP**\n>\n> - A\n> - B"


def test_real_table_stays_a_table():
    html = """<table><thead><tr><th>Plan</th><th>Price</th></tr></thead>
        <tbody><tr><td>Pro</td><td>$10</td></tr></tbody></table>"""

    assert body(html) == "| Plan | Price |\n| --- | --- |\n| Pro | $10 |"


def test_table_without_header_uses_its_first_row():
    html = """<table><tr><td><p><strong>Key</strong></p></td><td>Action</td></tr>
        <tr><td>Esc</td><td>Quit</td></tr></table>"""

    assert body(html) == "| **Key** | Action |\n| --- | --- |\n| Esc | Quit |"


def test_table_cells_keep_images_and_escape_pipes():
    html = """<table><tr><th>A</th><th>B</th></tr>
        <tr><td><img src="https://x.com/a.png" alt="Menu"></td><td>x | y</td></tr></table>"""

    assert body(html).splitlines()[-1] == r"| ![Menu](https://x.com/a.png) | x \| y |"


def test_table_cells_keep_images_inside_figures():
    html = """<table><tr><td>A</td><td>B</td></tr><tr>
        <td><figure class="wysiwyg-image"><img src="https://x.com/a.png"></figure></td>
        <td>Text</td></tr></table>"""

    assert body(html).splitlines()[-1] == "| ![](https://x.com/a.png) | Text |"


# Code


def test_code_block_keeps_line_breaks_and_indentation():
    html = (
        '<pre class="wysiwyg-code-block"><code class="language-auto">{\n  "a": 1\n}\n</code></pre>'
    )

    assert body(html) == '```\n{\n  "a": 1\n}\n```'


def test_highlighted_code_with_br_becomes_plain_code():
    html = (
        '<pre><code class="language-json">query<span class="token">{</span><br>'
        "&nbsp;&nbsp;devices *_id_*<br><span>}</span></code></pre>"
    )

    assert body(html) == "```json\nquery{\n  devices *_id_*\n}\n```"


def test_inline_code_is_kept():
    assert body("<p>Run <code>npm i</code> now</p>") == "Run `npm i` now"


# Links and anchors


def test_keeps_links_exactly_as_written():
    html = '<p><a href="/hc/en-us/articles/9">Relative</a> <a href="https://x.com/a_b?c=1&amp;d=2">Full</a></p>'

    assert body(html) == "[Relative](/hc/en-us/articles/9) [Full](https://x.com/a_b?c=1&d=2)"


def test_anchor_points_to_the_heading_after_its_target():
    html = """<p><a href="#WhatYoullNeed">Go</a></p>
        <p><a name="WhatYoullNeed"></a></p><h2>What You'll Need</h2>"""

    assert body(html) == "[Go](#what-youll-need)\n\n## What You'll Need"


def test_anchor_to_a_heading_id():
    html = '<p><a href="#h_01">Go</a></p><h2 id="h_01">Set Up &amp; Run</h2>'

    assert body(html) == "[Go](#set-up--run)\n\n## Set Up & Run"


def test_anchor_inside_a_heading_points_to_that_heading():
    html = '<p><a href="#x">Go</a></p><h2>One</h2><h2><a name="x"></a>Two</h2>'

    assert body(html).startswith("[Go](#two)")


def test_anchor_in_the_middle_of_a_section_points_to_that_section():
    html = (
        '<p><a href="#x">Go</a></p><h2>One</h2><p>Text</p><p><a name="x"></a>Here</p><h2>Two</h2>'
    )

    assert body(html).startswith("[Go](#one)")


def test_repeated_headings_get_distinct_anchors():
    html = (
        '<p><a href="#b">Go</a></p><p><a name="a"></a></p><h2>Guide</h2>'
        '<p><a name="b"></a></p><h2>Guide</h2>'
    )

    assert body(html).startswith("[Go](#guide-2)"), "the title is also a 'Guide' heading"


def test_anchor_broken_at_the_source_is_left_alone():
    assert body('<p><a href="#gone">Go</a></p>') == "[Go](#gone)"


def test_anchor_encoded_twice_still_resolves():
    html = """<p><a href="#Setup&amp;amp;WiFi">Go</a></p>
        <p><a name="Setup&amp;WiFi"></a></p><h2>Setup</h2>"""

    assert body(html).startswith("[Go](#setup)")


# Embeds


@pytest.mark.parametrize(
    "src",
    [
        "//www.youtube-nocookie.com/embed/GyWZd10ure0",
        "https://www.youtube.com/embed/GyWZd10ure0?si=3UiJJsb2",
    ],
)
def test_youtube_embed_becomes_a_watch_link(src):
    expected = "[Embedded video](https://www.youtube.com/watch?v=GyWZd10ure0)"

    assert body(f'<p>See:</p><iframe src="{src}"></iframe>') == f"See:\n\n{expected}"


def test_other_embed_becomes_a_link_with_its_title():
    html = (
        '<div><iframe title="Kiosk demo" src="//www.canva.com/design/D/view?embed"></iframe></div>'
    )

    assert body(html) == "[Kiosk demo](https://www.canva.com/design/D/view?embed)"


def test_video_becomes_a_link():
    html = '<figure><video title="Change Your Plan" src="https://x.com/v/1"></video></figure>'

    assert body(html) == "[Change Your Plan](https://x.com/v/1)"


# Text clean-up


def test_removes_invisible_characters_and_extra_blank_lines():
    html = "<p>One&nbsp;two\u200b</p><p>&nbsp;</p><div><br><br></div><p>Three</p>"

    assert body(html) == "One two\n\nThree"


def test_drops_layout_markup_and_comments():
    html = """<!-- x --><style>p{}</style><script>alert(1)</script>
        <p><span style="color:red">Red</span></p>"""

    assert body(html) == "Red"


def test_literal_angle_brackets_stay_visible():
    assert body("<p>Open &lt;your-ip&gt; now, if 1 &lt; 2</p>") == r"Open \<your-ip> now, if 1 < 2"


def test_nested_lists_use_dashes():
    html = "<ul><li>A<ul><li>B</li></ul></li><li>C</li></ul>"

    assert body(html) == "- A\n  - B\n- C"


def test_neighbouring_bold_tags_are_merged():
    assert body("<p><strong>Files</strong><strong>/Assets</strong></p>") == "**Files/Assets**"


def test_bold_tags_split_by_a_span_are_merged():
    html = "<p><span><strong>Instruction 2</strong></span><strong>:</strong> Text</p>"

    assert body(html) == "**Instruction 2:** Text"


def test_empty_bold_tag_disappears():
    assert body("<p>Type <strong><span></span></strong>now</p>") == "Type now"


# A complete real article


def test_real_article():
    markdown = to_markdown(
        "How to Use YouTube with OptiSigns", URL, (FIXTURES / "youtube.html").read_text()
    )

    assert "## Creating a YouTube App" in markdown
    assert "[Display Options](#display-options)" in markdown
    assert "> **NOTE**" in markdown
    assert "&nbsp;" not in markdown and "\xa0" not in markdown
    assert "<table" not in markdown and "<a " not in markdown
