"""Turn help-center HTML into clean Markdown. Pure functions: no network or file access."""

import re
from html import unescape

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from markdownify import ATX, MarkdownConverter

HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
INVISIBLE_CHARACTERS = re.compile("[\u200b\u2060\ufeff\u00ad]")
YOUTUBE_EMBED = re.compile(r"^https://www\.youtube(?:-nocookie)?\.com/embed/([\w-]+)")


def to_markdown(title: str, url: str, html: str) -> str:
    """Return the article as Markdown, headed by its title and an 'Article URL:' line."""
    title = " ".join(title.split())
    soup = BeautifulSoup(html, "html.parser")
    _remove_noise(soup)
    _replace_embeds(soup)
    _flatten_code_blocks(soup)
    _merge_bold(soup)
    _convert_tables(soup)
    _clean_headings(soup)
    _resolve_anchors(soup, title)
    body = _Converter(
        heading_style=ATX,
        bullets="-",
        escape_underscores=False,
        table_infer_header=True,
        code_language_callback=_code_language,
    ).convert_soup(soup)
    return _tidy(f"# {title}\n\nArticle URL: {url}\n\n{body}")


class _Converter(MarkdownConverter):
    def convert_img(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        # By default, images inside table cells are reduced to their alt text.
        return super().convert_img(el, text, parent_tags - {"_inline"})

    def escape(self, text: str, parent_tags: set[str]) -> str:
        text = super().escape(text, parent_tags)
        # Without the backslash, Markdown viewers hide text such as <your-ip> as an HTML tag.
        text = re.sub(r"<(?=[A-Za-z/!?])", r"\\<", text)
        return text.replace("|", r"\|") if parent_tags & {"td", "th"} else text


def _remove_noise(soup: BeautifulSoup) -> None:
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        comment.extract()
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    for text in soup.find_all(string=True):
        cleaned = INVISIBLE_CHARACTERS.sub("", text).replace("\xa0", " ")
        if cleaned != text:
            text.replace_with(NavigableString(cleaned))


def _replace_embeds(soup: BeautifulSoup) -> None:
    for embed in soup.find_all(["iframe", "video"]):
        src = embed.get("src", "")
        if src.startswith("//"):
            src = "https:" + src
        youtube = YOUTUBE_EMBED.match(src)
        if youtube:
            src = f"https://www.youtube.com/watch?v={youtube[1]}"
        is_video = youtube or embed.name == "video"
        link = soup.new_tag("a", href=src)
        link.string = embed.get("title") or ("Embedded video" if is_video else "Embedded content")
        paragraph = soup.new_tag("p")
        paragraph.append(link)
        embed.replace_with(paragraph)


def _flatten_code_blocks(soup: BeautifulSoup) -> None:
    """Reduce highlighted code to plain text, turning <br> and block tags into line breaks."""
    for pre in soup.find_all("pre"):
        for line_break in pre.find_all("br"):
            line_break.replace_with("\n")
        for block in pre.find_all(["p", "div"]):
            block.append("\n")
        code = pre.find("code")
        pre["class"] = code.get("class", []) if code else []
        pre.string = pre.get_text().strip("\n")


def _code_language(pre: Tag) -> str:
    for name in pre.get("class", []):
        if name.startswith("language-") and name != "language-auto":
            return name.removeprefix("language-")
    return ""


def _merge_bold(soup: BeautifulSoup) -> None:
    """Join neighbouring bold tags, which would otherwise become '**a****b**'."""
    for wrapper in soup.find_all(["span", "u", "font"]):
        wrapper.unwrap()
    for bold in soup.find_all(["strong", "b"]):
        if bold.find_parent(["strong", "b"]):
            bold.unwrap()
            continue
        previous = bold.previous_sibling
        if isinstance(previous, Tag) and previous.name in ("strong", "b"):
            previous.extend(list(bold.contents))
            bold.decompose()


def _convert_tables(soup: BeautifulSoup) -> None:
    """Turn single-column tables (NOTE/TIP boxes) into blockquotes; keep real tables."""
    for table in soup.find_all("table"):
        rows = [row.find_all(["td", "th"], recursive=False) for row in table.find_all("tr")]
        if max(map(len, rows), default=0) > 1:
            for heading in table.find_all(HEADINGS):
                heading.name = "strong"
            continue
        quote = soup.new_tag("blockquote")
        for cell in table.find_all(["td", "th"]):
            cell.name = "div"
            quote.append(cell.extract())
        table.replace_with(quote)


def _clean_headings(soup: BeautifulSoup) -> None:
    for heading in soup.find_all(HEADINGS):
        if not heading.get_text(strip=True):
            # A paragraph keeps any image or anchor inside, and disappears if there is none.
            heading.name = "p"
            continue
        for line_break in heading.find_all("br"):
            line_break.replace_with(" ")
        for image in reversed(heading.find_all("img")):
            heading.insert_after(image.extract())
        for style in heading.find_all(["strong", "b", "em", "i", "u"]):
            style.unwrap()


def _resolve_anchors(soup: BeautifulSoup, title: str) -> None:
    """Point in-page links at headings, because Markdown drops the original anchor tags."""
    used: dict[str, int] = {}
    title_slug = _unique_slug(title, used)
    slugs = {id(h): _unique_slug(h.get_text(), used) for h in soup.find_all(HEADINGS)}

    targets: dict[str, Tag] = {}
    for tag in soup.find_all(True):
        for name in (tag.get("id"), tag.get("name")):
            if name:
                targets.setdefault(name, tag)

    for link in soup.find_all("a", href=re.compile("^#.")):
        target = targets.get(unescape(link["href"][1:]))
        if target is not None:
            link["href"] = "#" + slugs.get(id(_heading_for(target)), title_slug)


def _heading_for(target: Tag) -> Tag | None:
    """Return the heading an anchor belongs to: its own, the one right after it, or its section."""
    if target.name in HEADINGS:
        return target
    parent = target.find_parent(HEADINGS)
    if parent:
        return parent
    for element in target.next_elements:
        if isinstance(element, Tag):
            if element.name in HEADINGS:
                return element
            if element.name == "img":
                break
        elif element.strip():
            break
    return target.find_previous(HEADINGS)


def _unique_slug(heading: str, used: dict[str, int]) -> str:
    """Build a heading anchor the way GitHub does, numbering repeats."""
    slug = re.sub(r"[^\w\- ]", "", " ".join(heading.split()).lower()).replace(" ", "-")
    count = used.get(slug, 0)
    used[slug] = count + 1
    return f"{slug}-{count}" if count else slug


def _tidy(markdown: str) -> str:
    """Collapse blank lines outside code blocks and end with a single newline."""
    lines: list[str] = []
    in_code = False
    for line in markdown.splitlines():
        if line.lstrip("> -").startswith("```"):
            in_code = not in_code
        if not in_code and not line.strip():
            if lines and lines[-1]:
                lines.append("")
            continue
        lines.append(line)
    return "\n".join(lines).strip() + "\n"
