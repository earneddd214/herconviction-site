#!/usr/bin/env python3
"""Build the Her Conviction static site from Markdown in content/.

Page text is sanitized so the editor cannot inject markup that changes
the shared stylesheet. Styling lives only in assets/site.css.
"""

from __future__ import annotations

import html
import re
import shutil
import sys
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import markdown
import yaml

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
DIST = ROOT / "dist"
TEMPLATE = (ROOT / "templates" / "page.html").read_text(encoding="utf-8")

SITE = yaml.safe_load((ROOT / "site.yml").read_text(encoding="utf-8")) or {}
BASE_URL = str(SITE.get("base_url", "")).strip()
if not BASE_URL:
    raise SystemExit("build error: site.yml needs base_url")
if not BASE_URL.endswith("/"):
    BASE_URL += "/"
PARSED = urlparse(BASE_URL)
PUBLIC_URL = BASE_URL
PROJECT_PREFIX = PARSED.path.rstrip("/")

PILLARS = [
    {"slug": "faith-values", "file": "faith-values.md"},
    {"slug": "family-parenting", "file": "family-parenting.md"},
    {"slug": "health-wellness", "file": "health-wellness.md"},
    {"slug": "education", "file": "education.md"},
    {"slug": "career-leadership", "file": "career-leadership.md"},
    {"slug": "politics-civic-life", "file": "politics-civic-life.md"},
    {"slug": "culture-media", "file": "culture-media.md"},
]
PAGES = [
    {"file": "home.md", "path": ""},
    {"file": "about.md", "path": "about/"},
    {"file": "editorial-policy.md", "path": "editorial-policy/"},
    {"file": "privacy.md", "path": "privacy/"},
]
CONTENT_TYPES = {"Reporting", "Analysis", "Opinion", "Sponsored"}
FORMATS = {"Article", "Tips", "Story"}
FORMAT_HEADINGS = {
    "Article": "Articles",
    "Tips": "Practical tips",
    "Story": "Stories & history",
}
PILLAR_SLUGS = {item["slug"] for item in PILLARS}

ALLOWED_TAGS = {
    "p", "h2", "h3", "h4", "ul", "ol", "li", "a", "strong", "em",
    "blockquote", "hr", "br", "code", "pre", "table", "thead", "tbody",
    "tr", "th", "td", "sup", "sub",
}
VOID_TAGS = {"br", "hr", "img"}
SKIP_TAGS = {"script", "style", "iframe", "object", "embed", "link", "meta", "form"}


def fail(message: str) -> None:
    print(f"build error: {message}", file=sys.stderr)
    raise SystemExit(1)


def depth_of(site_path: str) -> int:
    if not site_path:
        return 0
    return site_path.strip("/").count("/") + 1


def site_href(site_path: str) -> str:
    prefix = PROJECT_PREFIX.rstrip("/")
    raw = site_path.strip()
    if raw in {"", "/"}:
        return f"{prefix}/" if prefix else "/"
    trailing = raw.endswith("/")
    cleaned = raw.strip("/")
    href = f"{prefix}/{cleaned}" if prefix else f"/{cleaned}"
    return f"{href}/" if trailing else href


def relativize(site_path: str, depth: int) -> str:
    return site_href(site_path)


def strip_project_prefix(path: str) -> str:
    if PROJECT_PREFIX and (path == PROJECT_PREFIX or path.startswith(PROJECT_PREFIX + "/")):
        rest = path[len(PROJECT_PREFIX) :]
        return rest if rest else "/"
    return path


def safe_href(href: str) -> bool:
    if any(ord(char) < 32 for char in href):
        return False
    if href.startswith("mailto:") and "@" in href and " " not in href:
        return True
    if href.startswith("/") and not href.startswith("//"):
        return "\\" not in href
    lowered = href.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return "\\" not in href and " " not in href
    if href.startswith("#") and " " not in href and "\\" not in href:
        return True
    return False


class Sanitizer(HTMLParser):
    def __init__(self, allow_images: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.allow_images = allow_images
        self.parts: list[str] = []
        self.stack: list[str | None] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag, attrs, void=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag, attrs, void=True)

    def _open(self, tag: str, attrs: list[tuple[str, str | None]], void: bool) -> None:
        tag = tag.lower()
        if self.skip_depth or tag in SKIP_TAGS:
            if tag in SKIP_TAGS:
                self.skip_depth += 1
            if not void and tag not in VOID_TAGS:
                self.stack.append(None)
            return
        if tag == "img":
            if self.allow_images:
                self._emit_image(attrs)
            return
        if tag == "h1":
            tag = "h2"
        if tag not in ALLOWED_TAGS:
            if not void:
                self.stack.append(None)
            return
        attr_html = ""
        if tag == "a":
            raw = ""
            for name, value in attrs:
                if name.lower() == "href" and value:
                    raw = value.strip()
            if not safe_href(raw):
                if not void:
                    self.stack.append(None)
                return
            attr_html = f' href="{html.escape(raw, quote=True)}"'
        if not void and tag not in VOID_TAGS:
            self.stack.append(tag)
            self.parts.append(f"<{tag}{attr_html}>")
        else:
            self.parts.append(f"<{tag}>")

    def _emit_image(self, attrs: list[tuple[str, str | None]]) -> None:
        src = ""
        alt = ""
        for name, value in attrs:
            if not value:
                continue
            key = name.lower()
            if key == "src":
                src = value.strip()
            elif key == "alt":
                alt = value
        if not safe_img_src(src):
            return
        self.parts.append(
            f'<img src="{html.escape(src, quote=True)}" alt="{html.escape(alt, quote=True)}">'
        )

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        if tag in VOID_TAGS:
            return
        opened = self.stack.pop() if self.stack else None
        if opened:
            self.parts.append(f"</{opened}>")

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        self.parts.append(html.escape(data))


def safe_img_src(src: str) -> bool:
    if not src or any(ord(char) < 32 for char in src):
        return False
    if any(char in src for char in '\\"<>'):
        return False
    lowered = src.lower()
    if lowered.startswith(("javascript:", "data:", "vbscript:")):
        return False
    if src.startswith("/") and not src.startswith("//"):
        return ".." not in src.split("/")
    if lowered.startswith(("https://", "http://")):
        return " " not in src
    return False


def sanitize(fragment: str, allow_images: bool = False) -> str:
    cleaner = Sanitizer(allow_images=allow_images)
    cleaner.feed(fragment)
    cleaner.close()
    return "".join(cleaner.parts)


def rewrite_root_links(fragment: str, depth: int) -> str:
    def replace_attr(match: re.Match[str]) -> str:
        attr = match.group(1)
        raw = match.group(2)
        path = strip_project_prefix(raw)
        if path.startswith("/") and not path.startswith("//"):
            return f'{attr}="{html.escape(site_href(path), quote=True)}"'
        return match.group(0)

    return re.sub(r'\b(href|src)="([^"]*)"', replace_attr, fragment)


def split_front_matter(path: Path) -> tuple[dict[str, object], str]:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---\n"):
        fail(f"{path.name} is missing front matter")
    end = text.find("\n---\n", 4)
    if end == -1:
        fail(f"{path.name} front matter does not close")
    try:
        data = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError as exc:
        fail(f"{path.name} front matter is not valid YAML: {exc}")
    if not isinstance(data, dict):
        fail(f"{path.name} front matter must be a mapping")
    return data, text[end + 5 :].strip()


def require_text(data: dict[str, object], key: str, filename: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        fail(f"{filename} needs a non-empty {key}")
    return " ".join(value.split())


def parse_page(path: Path) -> tuple[dict[str, str], str]:
    data, body = split_front_matter(path)
    cleaned = {
        "title": require_text(data, "title", path.name),
        "nav": require_text(data, "nav", path.name),
        "summary": require_text(data, "summary", path.name),
    }
    return cleaned, body


def render_markdown(body: str, depth: int, allow_images: bool = False) -> str:
    rendered = markdown.markdown(body, extensions=["extra", "sane_lists"], output_format="html")
    return rewrite_root_links(sanitize(rendered, allow_images=allow_images), depth)


def parse_date_text(value: str) -> date | None:
    raw = value.strip()
    iso = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        if len(iso) == 10:
            return date.fromisoformat(iso)
        return datetime.fromisoformat(iso).date()
    except ValueError:
        pass
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def coerce_date(value: object, filename: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        parsed = parse_date_text(value)
        if parsed is not None:
            return parsed
    fail(f"{filename} needs a date, such as 2026-12-19")
    raise AssertionError("unreachable")


def coerce_bool(value: object, filename: str, field: str) -> bool:
    if value is None or value is False:
        return False
    if value is True:
        return True
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes"}:
            return True
        if lowered in {"false", "no", ""}:
            return False
    fail(f"{filename} has a {field} value that is not yes or no")
    raise AssertionError("unreachable")


def coerce_sources(value: object, filename: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        fail(f"{filename} sources must be a list")
        raise AssertionError("unreachable")
    sources = []
    for item in items:
        if isinstance(item, dict):
            text = item.get("source", item.get("citation", item.get("name")))
        else:
            text = item
        if not isinstance(text, str) or not text.strip():
            fail(f"{filename} has a source that is not text")
        sources.append(" ".join(text.split()))
    return sources


def cover_path(value: object, filename: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        fail(f"{filename} cover image must be a file path or empty")
    raw = value.strip()
    if not raw:
        return None
    raw = strip_project_prefix(raw)
    if raw.startswith("uploads/"):
        raw = "/" + raw
    parts = raw.split("/")
    if (
        not raw.startswith("/uploads/")
        or raw.startswith("//")
        or ".." in parts
        or any(ord(char) < 32 or char in '"<>' for char in raw)
    ):
        fail(f"{filename} cover image must be a file in uploads/")
    return raw


def ensure_cover_file(path: str, filename: str) -> None:
    uploads = (ROOT / "uploads").resolve()
    file_path = (ROOT / path.lstrip("/")).resolve()
    try:
        file_path.relative_to(uploads)
    except ValueError:
        fail(f"{filename} cover image must be a file in uploads/")
    if not file_path.is_file():
        fail(f"{filename} cover image was not found at {path}")


def format_date(value: date) -> str:
    return f"{value.strftime('%B')} {value.day}, {value.year}"


def parse_article(path: Path) -> dict[str, object]:
    data, body = split_front_matter(path)
    slug = path.stem
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        fail(f"{path.name} must use a lowercase hyphenated file name")
    pillar = require_text(data, "pillar", path.name)
    if pillar not in PILLAR_SLUGS:
        fail(f"{path.name} pillar must be one of the seven pillars")
    content_type = require_text(data, "content_type", path.name)
    if content_type not in CONTENT_TYPES:
        fail(f"{path.name} content_type must be Reporting, Analysis, Opinion, or Sponsored")
    piece_format = data.get("format", "Article")
    if not isinstance(piece_format, str) or piece_format.strip() not in FORMATS:
        fail(f"{path.name} format must be Article, Tips, or Story")
    piece_format = piece_format.strip()
    cover = cover_path(data.get("cover"), path.name)
    if cover:
        ensure_cover_file(cover, path.name)
    subtitle = data.get("subtitle")
    if subtitle is None:
        subtitle_text = ""
    elif isinstance(subtitle, str):
        subtitle_text = " ".join(subtitle.split())
    else:
        fail(f"{path.name} subtitle must be text")
        raise AssertionError("unreachable")
    return {
        "title": require_text(data, "title", path.name),
        "subtitle": subtitle_text,
        "summary": require_text(data, "summary", path.name),
        "date": coerce_date(data.get("date"), path.name),
        "pillar": pillar,
        "content_type": content_type,
        "format": piece_format,
        "draft": coerce_bool(data.get("draft"), path.name, "draft"),
        "sample_preview": coerce_bool(data.get("sample_preview"), path.name, "sample_preview"),
        "cover": cover,
        "sources": coerce_sources(data.get("sources"), path.name),
        "slug": slug,
        "body": body,
        "href": f"/articles/{slug}/",
        "source": path.name,
    }


def read_articles() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    folder = CONTENT / "articles"
    published: list[dict[str, object]] = []
    drafts: list[dict[str, object]] = []
    if not folder.is_dir():
        return published, drafts
    for path in sorted(folder.glob("*.md")):
        article = parse_article(path)
        if article["draft"]:
            drafts.append(article)
        else:
            published.append(article)
    published.sort(
        key=lambda article: (
            -article["date"].toordinal(),
            str(article["title"]).lower(),
            str(article["slug"]),
        )
    )
    return published, drafts


def parse_quote(path: Path) -> dict[str, object]:
    data, body = split_front_matter(path)
    slug = path.stem
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        fail(f"{path.name} must use a lowercase hyphenated file name")
    pillar = data.get("pillar")
    pillar_slug = ""
    if pillar is not None:
        if not isinstance(pillar, str) or not pillar.strip():
            fail(f"{path.name} pillar must be text or empty")
        pillar_slug = pillar.strip()
        if pillar_slug not in PILLAR_SLUGS:
            fail(f"{path.name} pillar must be one of the seven pillars")
    if body:
        fail(f"{path.name} quote files should keep the quotation in front matter")
    return {
        "quote": require_text(data, "quote", path.name),
        "attribution": require_text(data, "attribution", path.name),
        "source": require_text(data, "source", path.name),
        "pillar": pillar_slug,
        "featured": coerce_bool(data.get("featured"), path.name, "featured"),
        "draft": coerce_bool(data.get("draft"), path.name, "draft"),
        "slug": slug,
        "file": path.name,
    }


def read_quotes() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    folder = CONTENT / "quotes"
    published: list[dict[str, object]] = []
    drafts: list[dict[str, object]] = []
    if not folder.is_dir():
        return published, drafts
    for path in sorted(folder.glob("*.md")):
        quote = parse_quote(path)
        if quote["draft"]:
            drafts.append(quote)
        else:
            published.append(quote)
    published.sort(key=lambda quote: (not quote["featured"], str(quote["attribution"]).lower(), str(quote["slug"])))
    return published, drafts


def pillar_title(pillars: list[dict[str, str]], slug: str) -> str:
    for pillar in pillars:
        if pillar["slug"] == slug:
            return pillar["title"]
    fail(f"unknown pillar {slug}")
    raise AssertionError("unreachable")


def badges(article: dict[str, object], pillars: list[dict[str, str]], depth: int) -> str:
    pillar = str(article["pillar"])
    href = html.escape(relativize(f"{pillar}/", depth), quote=True)
    label = html.escape(pillar_title(pillars, pillar))
    kind = html.escape(str(article["content_type"]))
    piece_format = html.escape(str(article["format"]))
    sample = (
        ' <span class="sample-flag">Sample preview</span>'
        if article["sample_preview"]
        else ""
    )
    return (
        f'<a class="badge" href="{href}">{label}</a> '
        f'<span class="format-label">{piece_format}</span> '
        f'<span class="type-label">{kind}</span>{sample}'
    )


def quote_card(quote: dict[str, object], pillars: list[dict[str, str]], depth: int) -> str:
    text = html.escape(str(quote["quote"]))
    attribution = html.escape(str(quote["attribution"]))
    source = html.escape(str(quote["source"]))
    pillar_html = ""
    if quote["pillar"]:
        href = html.escape(relativize(f"{quote['pillar']}/", depth), quote=True)
        pillar_html = (
            f' <a class="quote-pillar" href="{href}">'
            f"{html.escape(pillar_title(pillars, str(quote['pillar'])))}</a>"
        )
    return (
        '        <figure class="quote-card">\n'
        f"          <blockquote><p>{text}</p></blockquote>\n"
        f'          <figcaption><cite>{attribution}</cite>'
        f'<span class="quote-source">{source}</span>{pillar_html}</figcaption>\n'
        "        </figure>"
    )


def article_card(
    article: dict[str, object],
    pillars: list[dict[str, str]],
    depth: int,
    heading: str,
) -> str:
    href = html.escape(relativize(str(article["href"]).lstrip("/"), depth), quote=True)
    title = html.escape(str(article["title"]))
    summary = html.escape(str(article["summary"]))
    published = article["date"]
    if not isinstance(published, date):
        fail(f"{article['source']} is missing a date")
    return (
        '        <li class="article-card">\n'
        f'          <p class="meta-row">{badges(article, pillars, depth)}'
        f' <time datetime="{published.isoformat()}">{html.escape(format_date(published))}</time></p>\n'
        f'          <{heading}><a href="{href}">{title}</a></{heading}>\n'
        f"          <p>{summary}</p>\n"
        "        </li>"
    )


def nav_html(pillars: list[dict[str, str]], current: str | None, href_for) -> str:
    items = []
    entries = [
        {"path": f"{pillar['slug']}/", "nav": pillar["nav"]} for pillar in pillars
    ] + [
        {"path": "about/", "nav": "About"},
        {"path": "editorial-policy/", "nav": "Editorial Policy"},
    ]
    for entry in entries:
        href = href_for(entry["path"])
        current_attr = ' aria-current="page"' if entry["path"] == current else ""
        items.append(
            f'          <li><a href="{html.escape(href, quote=True)}"{current_attr}>'
            f"{html.escape(entry['nav'])}</a></li>"
        )
    return "\n".join(items)


def footer_pillars(pillars: list[dict[str, str]], href_for) -> str:
    items = []
    for pillar in pillars:
        href = href_for(f"{pillar['slug']}/")
        items.append(
            f'            <li><a href="{html.escape(href, quote=True)}">{html.escape(pillar["nav"])}</a></li>'
        )
    return "\n".join(items)


def page_html(
    *,
    summary: str,
    document_title: str,
    canonical: str,
    depth: int,
    current: str | None,
    pillars: list[dict[str, str]],
    main: str,
    absolute: bool = False,
) -> str:
    def href_for(path: str) -> str:
        return site_href(path)

    values = {
        "SUMMARY": html.escape(summary),
        "DOCUMENT_TITLE": html.escape(document_title),
        "CANONICAL": html.escape(canonical, quote=True),
        "FAVICON_PNG_HREF": html.escape(href_for("assets/favicon.png"), quote=True),
        "FAVICON_32_HREF": html.escape(href_for("assets/favicon-32.png"), quote=True),
        "APPLE_ICON_HREF": html.escape(href_for("assets/apple-touch-icon.png"), quote=True),
        "CSS_HREF": html.escape(href_for("assets/site.css"), quote=True),
        "JS_HREF": html.escape(href_for("assets/site.js"), quote=True),
        "LOGO_HREF": html.escape(href_for("assets/images/her-conviction-monogram.png"), quote=True),
        "LOGO_LIGHT_HREF": html.escape(href_for("assets/images/her-conviction-monogram-ivory.png"), quote=True),
        "HOME_HREF": html.escape(href_for(""), quote=True),
        "ABOUT_HREF": html.escape(href_for("about/"), quote=True),
        "POLICY_HREF": html.escape(href_for("editorial-policy/"), quote=True),
        "PRIVACY_HREF": html.escape(href_for("privacy/"), quote=True),
        "NAV": nav_html(pillars, current, href_for),
        "FOOTER_PILLARS": footer_pillars(pillars, href_for),
        "MAIN": main,
    }
    output = TEMPLATE
    for key, value in values.items():
        output = output.replace("{{" + key + "}}", value)
    if "{{" in output:
        fail("page template has an unfilled placeholder")
    return output


def heading_block(title: str, summary: str, home_href: str) -> str:
    return (
        '    <section class="page-banner">\n'
        '      <div class="wrap">\n'
        '        <nav class="crumbs" aria-label="Breadcrumb">\n'
        f'          <span class="crumb"><a href="{html.escape(home_href, quote=True)}">Home</a> / </span>\n'
        f'          <span class="crumb" aria-current="page">{html.escape(title)}</span>\n'
        "        </nav>\n"
        f"        <h1>{html.escape(title)}</h1>\n"
        f'        <p class="summary">{html.escape(summary)}</p>\n'
        "      </div>\n"
        "    </section>"
    )


def pieces_of(articles: list[dict[str, object]], piece_format: str) -> list[dict[str, object]]:
    return [item for item in articles if item["format"] == piece_format]


def flavor_section(
    heading_id: str,
    kicker: str,
    heading: str,
    intro: str,
    items: list[dict[str, object]],
    pillars: list[dict[str, str]],
    depth: int,
) -> str:
    if not items:
        listing = '        <p class="empty-note">Pieces in this form will appear here.</p>'
    else:
        listing = (
            '        <ul class="article-list">\n'
            + "\n".join(article_card(item, pillars, depth, "h3") for item in items)
            + "\n        </ul>"
        )
    return (
        f'    <section class="section flavor-section" aria-labelledby="{heading_id}">\n'
        '      <div class="wrap">\n'
        f'        <p class="kicker">{html.escape(kicker)}</p>\n'
        f'        <h2 id="{heading_id}">{html.escape(heading)}</h2>\n'
        f'        <p class="section-intro">{html.escape(intro)}</p>\n'
        f"{listing}\n"
        "      </div>\n"
        "    </section>"
    )


def quotes_section(
    quotes: list[dict[str, object]],
    pillars: list[dict[str, str]],
    depth: int,
    heading_id: str,
    heading: str,
) -> str:
    if not quotes:
        return ""
    cards = "\n".join(quote_card(item, pillars, depth) for item in quotes)
    return (
        f'    <section class="section quotes-band" aria-labelledby="{heading_id}">\n'
        '      <div class="wrap">\n'
        '        <p class="kicker">Strong quotes</p>\n'
        f'        <h2 id="{heading_id}">{html.escape(heading)}</h2>\n'
        '        <div class="quote-grid">\n'
        f"{cards}\n"
        "        </div>\n"
        "      </div>\n"
        "    </section>"
    )


def home_main(
    home: dict[str, str],
    body_html: str,
    articles: list[dict[str, object]],
    quotes: list[dict[str, object]],
    pillars: list[dict[str, str]],
) -> str:
    featured = ""
    featured_pool = pieces_of(articles, "Article") or articles
    if featured_pool:
        article = featured_pool[0]
        href = html.escape(relativize(str(article["href"]).lstrip("/"), 0), quote=True)
        published = article["date"]
        if not isinstance(published, date):
            fail("featured article is missing a date")
        latest = [item for item in articles if item["slug"] != article["slug"]][:3]
        featured = (
            '    <section class="wrap featured" aria-labelledby="featured-heading">\n'
            '      <div class="featured-copy">\n'
            '        <p class="kicker">Featured article</p>\n'
            f'        <p class="meta-row">{badges(article, pillars, 0)}'
            f' <time datetime="{published.isoformat()}">{html.escape(format_date(published))}</time></p>\n'
            f'        <h2 id="featured-heading"><a href="{href}">{html.escape(str(article["title"]))}</a></h2>\n'
            f'        <p class="dek">{html.escape(str(article["subtitle"] or article["summary"]))}</p>\n'
            f'        <p>{html.escape(str(article["summary"]))}</p>\n'
            f'        <a class="button" href="{href}">Read the article</a>\n'
            "      </div>\n"
            "      <aside>\n"
            "        <h2>Latest from the pillars</h2>\n"
            '        <ul class="article-list">\n'
            + "\n".join(article_card(item, pillars, 0, "h3") for item in latest)
            + "\n        </ul>\n"
            "      </aside>\n"
            "    </section>"
        )
    featured_quotes = [item for item in quotes if item["featured"]][:4] or quotes[:4]
    flavors = (
        flavor_section(
            "articles-heading",
            "Articles",
            "Reporting and analysis",
            "Source-led pieces that separate what is known, what is disputed, and what remains open.",
            pieces_of(articles, "Article")[:6],
            pillars,
            0,
        )
        + "\n"
        + flavor_section(
            "tips-heading",
            "Practical tips",
            "Guides you can use",
            "Checklists and questions for health visits, family conversations, school choices, work, civic life, and media.",
            pieces_of(articles, "Tips")[:6],
            pillars,
            0,
        )
        + "\n"
        + flavor_section(
            "stories-heading",
            "Stories & history",
            "Women who kept their judgment",
            "Verified historical profiles of women who examined evidence, held to conscience, and acted.",
            pieces_of(articles, "Story")[:7],
            pillars,
            0,
        )
    )
    pillar_blocks = []
    for pillar in pillars:
        related = [item for item in articles if item["pillar"] == pillar["slug"]][:3]
        href = html.escape(relativize(f"{pillar['slug']}/", 0), quote=True)
        if related:
            items = []
            for item in related:
                item_href = html.escape(relativize(str(item["href"]).lstrip("/"), 0), quote=True)
                items.append(
                    f'            <li><span class="format-label">{html.escape(str(item["format"]))}</span> '
                    f'<a href="{item_href}">{html.escape(str(item["title"]))}</a></li>'
                )
            listing = '<ul class="pillar-articles">\n' + "\n".join(items) + "\n          </ul>"
        else:
            listing = '<p class="empty-note">Pieces for this pillar will appear here.</p>'
        pillar_blocks.append(
            '        <article class="pillar-block">\n'
            f'          <h2><a href="{href}">{html.escape(pillar["title"])}</a></h2>\n'
            f'          <p>{html.escape(pillar["summary"])}</p>\n'
            f"          {listing}\n"
            "        </article>"
        )
    intro = f'    <div class="wrap home-intro"><div class="prose">{body_html}</div></div>\n' if body_html else ""
    compass = (
        '<svg class="statement-compass" viewBox="0 0 72 72" width="56" height="56" '
        'aria-hidden="true" focusable="false">'
        '<circle cx="36" cy="36" r="33.1" fill="none" stroke="currentColor" stroke-width="1.35"/>'
        '<circle cx="36" cy="36" r="29.2" fill="none" stroke="currentColor" stroke-width="0.55" opacity="0.7"/>'
        '<polygon fill="currentColor" points="36.00,9.80 37.97,31.24 46.32,25.68 40.76,34.03 '
        '62.20,36.00 40.76,37.97 46.32,46.32 37.97,40.76 36.00,62.20 34.03,40.76 25.68,46.32 '
        '31.24,37.97 9.80,36.00 31.24,34.03 25.68,25.68 34.03,31.24"/>'
        '<circle cx="36" cy="36" r="2.15" fill="currentColor"/>'
        "</svg>"
    )
    statement = (
        '    <section class="statement" aria-labelledby="statement-heading">\n'
        '      <div class="wrap">\n'
        '        <div class="statement-card">\n'
        '          <span class="statement-tick statement-tick-tl" aria-hidden="true"></span>\n'
        '          <span class="statement-tick statement-tick-tr" aria-hidden="true"></span>\n'
        '          <span class="statement-tick statement-tick-bl" aria-hidden="true"></span>\n'
        '          <span class="statement-tick statement-tick-br" aria-hidden="true"></span>\n'
        '          <p class="statement-eyebrow">Her Conviction</p>\n'
        '          <h2 id="statement-heading">So many voices.</h2>\n'
        '          <p class="statement-question">What do your convictions tell you?</p>\n'
        f'          <div class="statement-emblem">{compass}</div>\n'
        "          <p class=\"statement-copy\">In a world constantly telling women what to believe, how to live, and who to become, Her Conviction is a space to question, discover, and think independently.</p>\n"
        "          <p class=\"statement-copy\">Through reliable information and meaningful conversations, we empower women to make informed decisions for themselves, their families, their communities, and their country.</p>\n"
        '          <p class="statement-action"><a class="statement-cta" href="#pillars">Discover Her Conviction</a></p>\n'
        '          <p class="statement-tagline">Think independently. Live with conviction.</p>\n'
        "        </div>\n"
        "      </div>\n"
        "    </section>\n"
    )
    return (
        '    <section class="masthead hero-showcase">\n'
        '      <div class="wrap">\n'
        f'        <h1 class="visually-hidden">{html.escape(home["title"])}</h1>\n'
        '        <div class="logo-stage">\n'
        '          <div class="logo-frame">\n'
        '            <span class="logo-tick logo-tick-tl" aria-hidden="true"></span>\n'
        '            <span class="logo-tick logo-tick-tr" aria-hidden="true"></span>\n'
        '            <span class="logo-tick logo-tick-bl" aria-hidden="true"></span>\n'
        '            <span class="logo-tick logo-tick-br" aria-hidden="true"></span>\n'
        '            <img class="hero-logo" src="/assets/images/her-conviction-logo.png" width="2172" height="724" alt="Her Conviction. Think independently. Live with conviction.">\n'
        '            <span class="logo-shimmer" aria-hidden="true"></span>\n'
        "          </div>\n"
        "        </div>\n"
        '        <p class="promise">We don\'t tell women what to think. We give them the information to think for themselves.</p>\n'
        "      </div>\n"
        "    </section>\n"
        f"{statement}"
        f"{intro}"
        f"{featured}\n"
        f"{quotes_section(featured_quotes, pillars, 0, 'quotes-heading', 'Words that still ask something of us')}\n"
        f"{flavors}\n"
        '    <section class="promise-band">\n'
        '      <div class="wrap">\n'
        "        <blockquote>We don't tell women what to think. We give them the information to think for themselves.</blockquote>\n"
        "        <p>Equip women with reliable information, thoughtful perspectives and a supportive community so they can question assumptions, evaluate evidence and make informed decisions in line with their values.</p>\n"
        "      </div>\n"
        "    </section>\n"
        '    <section class="section" id="pillars">\n'
        '      <div class="wrap">\n'
        "        <h2>Seven pillars</h2>\n"
        '        <p class="section-intro">Faith, family, health, education, career, civic life, and culture — each with articles, practical tips, and historical stories.</p>\n'
        '        <div class="pillar-grid">\n'
        + "\n".join(pillar_blocks)
        + "\n        </div>\n"
        "      </div>\n"
        "    </section>"
    )


def pillar_main(
    pillar: dict[str, str],
    body_html: str,
    articles: list[dict[str, object]],
    quotes: list[dict[str, object]],
    all_pillars: list[dict[str, str]],
) -> str:
    related = [item for item in articles if item["pillar"] == pillar["slug"]]
    pillar_quotes = [item for item in quotes if item["pillar"] == pillar["slug"]][:1]
    quote_html = ""
    if pillar_quotes:
        quote_html = (
            '      <div class="pillar-quote">\n'
            + quote_card(pillar_quotes[0], all_pillars, 1)
            + "\n      </div>\n"
        )
    sections = []
    for piece_format in ("Article", "Tips", "Story"):
        group = [item for item in related if item["format"] == piece_format]
        heading = FORMAT_HEADINGS[piece_format]
        if group:
            listing = (
                '      <ul class="article-list">\n'
                + "\n".join(article_card(item, all_pillars, 1, "h3") for item in group)
                + "\n      </ul>"
            )
        else:
            listing = f'      <p class="empty-note">No {heading.lower()} are filed under this pillar yet.</p>'
        sections.append(f"      <h2>{html.escape(heading)}</h2>\n{listing}")
    if not related:
        sections = ['      <p class="empty-note">No pieces are filed under this pillar yet.</p>']
    return (
        heading_block(pillar["title"], pillar["summary"], relativize("", 1))
        + '\n    <div class="wrap main-copy">\n'
        + f'      <div class="prose">{body_html}</div>\n'
        + quote_html
        + "\n".join(sections)
        + "\n    </div>"
    )


def article_main(
    article: dict[str, object],
    pillars: list[dict[str, str]],
    articles: list[dict[str, object]],
    depth: int,
) -> str:
    published = article["date"]
    if not isinstance(published, date):
        fail(f"{article['source']} is missing a date")
    home_href = relativize("", depth)
    pillar_href = relativize(f"{article['pillar']}/", depth)
    subtitle = (
        f'        <p class="dek">{html.escape(str(article["subtitle"]))}</p>\n'
        if article["subtitle"]
        else ""
    )
    sample_note = ""
    if article["sample_preview"]:
        sample_note = (
            '        <p class="sample-flag">Sample preview layout. This page is not a news report.</p>\n'
        )
    cover = ""
    if isinstance(article["cover"], str) and article["cover"]:
        src = html.escape(relativize(str(article["cover"]).lstrip("/"), depth), quote=True)
        cover = f'        <figure class="article-cover"><img src="{src}" alt=""></figure>\n'
    body = render_markdown(str(article["body"]), depth, allow_images=True)
    sources = article["sources"]
    if isinstance(sources, list) and sources:
        items = "\n".join(f"          <li>{html.escape(str(item))}</li>" for item in sources)
        source_html = (
            '        <section class="sources" aria-labelledby="sources-heading">\n'
            '          <h2 id="sources-heading">Sources</h2>\n'
            f"          <ol>\n{items}\n          </ol>\n"
            "        </section>\n"
        )
    else:
        source_html = (
            '        <section class="sources" aria-labelledby="sources-heading">\n'
            '          <h2 id="sources-heading">Sources</h2>\n'
            "          <p>No sources are listed for this piece.</p>\n"
            "        </section>\n"
        )
    related = [
        item
        for item in articles
        if item["pillar"] == article["pillar"] and item["slug"] != article["slug"]
    ]
    if related:
        related_html = (
            '        <ul class="related-list">\n'
            + "\n".join(article_card(item, pillars, depth, "h3") for item in related)
            + "\n        </ul>\n"
        )
    else:
        related_html = '        <p class="empty-note">No other pieces are filed under this pillar yet.</p>\n'
    return (
        '    <section class="article-header">\n'
        '      <div class="wrap">\n'
        '        <nav class="crumbs" aria-label="Breadcrumb">\n'
        f'          <span class="crumb"><a href="{html.escape(home_href, quote=True)}">Home</a> / </span>\n'
        f'          <span class="crumb"><a href="{html.escape(pillar_href, quote=True)}">{html.escape(pillar_title(pillars, str(article["pillar"])))}</a> / </span>\n'
        f'          <span class="crumb" aria-current="page">{html.escape(str(article["title"]))}</span>\n'
        "        </nav>\n"
        f"{sample_note}"
        f'        <p class="article-meta">{badges(article, pillars, depth)}'
        f' <time datetime="{published.isoformat()}">{html.escape(format_date(published))}</time></p>\n'
        f'        <h1>{html.escape(str(article["title"]))}</h1>\n'
        f"{subtitle}"
        "      </div>\n"
        "    </section>\n"
        '    <div class="wrap article-layout">\n'
        '      <article class="prose">\n'
        f"{cover}"
        f"        {body}\n"
        f"{source_html}"
        "      </article>\n"
        '      <aside class="related" aria-labelledby="related-heading">\n'
        '        <h2 id="related-heading">More from this pillar</h2>\n'
        f"{related_html}"
        "      </aside>\n"
        "    </div>"
    )


def output_file(site_path: str) -> Path:
    if site_path == "":
        return DIST / "index.html"
    return DIST / site_path / "index.html"


def check_links(page_file: Path, text: str) -> None:
    prefix = PROJECT_PREFIX.rstrip("/")
    for attr in ("href", "src"):
        for raw in re.findall(rf'{attr}="([^"]*)"', text):
            value = raw.split("#", 1)[0]
            if value == "" or value.startswith(("http://", "https://", "mailto:")):
                continue
            if value.startswith("/"):
                if prefix and not (value == prefix or value.startswith(prefix + "/")):
                    fail(f"{page_file.relative_to(DIST)} links outside the site: {value}")
                rest = value[len(prefix) :] if prefix else value
                target = DIST / rest.lstrip("/")
            else:
                target = (page_file.parent / value).resolve()
                try:
                    target.relative_to(DIST.resolve())
                except ValueError:
                    fail(f"{page_file.relative_to(DIST)} escapes the site: {value}")
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                fail(f"{page_file.relative_to(DIST)} links to missing {value}")


def check_colors() -> None:
    def channel(value: float) -> float:
        value = value / 255
        if value <= 0.04045:
            return value / 12.92
        return ((value + 0.055) / 1.055) ** 2.4

    def contrast(foreground: str, background: str) -> float:
        def lum(color: str) -> float:
            red = int(color[1:3], 16)
            green = int(color[3:5], 16)
            blue = int(color[5:7], 16)
            return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)

        lighter = max(lum(foreground), lum(background))
        darker = min(lum(foreground), lum(background))
        return (lighter + 0.05) / (darker + 0.05)

    pairs = [
        ("#F7F1EA", "#362333"),
        ("#F7F1EA", "#2A1A28"),
        ("#F7F1EA", "#422B3F"),
        ("#D9CDD3", "#362333"),
        ("#D9CDD3", "#422B3F"),
        ("#D4B483", "#362333"),
        ("#B49A66", "#362333"),
        ("#B49A66", "#2A1A28"),
        ("#B68391", "#2A1A28"),
        ("#F7F1EA", "#873D57"),
        ("#362333", "#FCF9F4"),
    ]
    for foreground, background in pairs:
        ratio = contrast(foreground, background)
        if ratio < 4.5:
            fail(f"contrast {foreground} on {background} is {ratio:.2f}, below 4.5")


def validate_cms_config() -> None:
    path = ROOT / "admin" / "config.yml"
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        fail(f"editor config is not valid YAML: {exc}")
    if not isinstance(config, dict):
        fail("editor config must be a mapping")
    backend = config.get("backend")
    if not isinstance(backend, dict):
        fail("editor backend is missing")
    if backend.get("name") != "github" or backend.get("repo") != "earneddd214/herconviction-site":
        fail("editor backend must point at earneddd214/herconviction-site")
    if backend.get("branch") != "main":
        fail("editor branch must be main")
    if config.get("publish_mode") != "editorial_workflow":
        fail("editor publish mode must be editorial_workflow")
    collections = config.get("collections")
    names = [
        item.get("name") if isinstance(item, dict) else None
        for item in collections
    ] if isinstance(collections, list) else []
    if names != ["articles", "quotes", "pillars", "pages"]:
        fail("editor collections must be Articles, Quotes, Pillars, then Static Pages")
    allowed_buttons = {
        "bold",
        "italic",
        "strikethrough",
        "code",
        "link",
        "heading-one",
        "heading-two",
        "heading-three",
        "heading-four",
        "heading-five",
        "heading-six",
        "quote",
        "bulleted-list",
        "numbered-list",
    }

    def check_buttons(node: object) -> None:
        if isinstance(node, dict):
            buttons = node.get("buttons")
            if isinstance(buttons, list):
                unknown = [item for item in buttons if item not in allowed_buttons]
                if unknown:
                    fail(f"editor markdown buttons are not allowed: {unknown}")
            for value in node.values():
                check_buttons(value)
        elif isinstance(node, list):
            for item in node:
                check_buttons(item)

    check_buttons(config)


def patch_admin_config(text: str) -> str:
    public = PUBLIC_URL.rstrip("/")
    folder = f"{PROJECT_PREFIX}/uploads" if PROJECT_PREFIX else "/uploads"
    text = re.sub(r"^site_url:.*$", f"site_url: {public}", text, flags=re.M)
    text = re.sub(r"^display_url:.*$", f"display_url: {public}", text, flags=re.M)
    text = re.sub(r"^public_folder:.*$", f"public_folder: {folder}", text, flags=re.M)
    return text


def self_check() -> None:
    sample = (
        '<p style="color:red" onclick="alert(1)">Hi</p>'
        "<script>alert(1)</script>"
        '<a href="javascript:alert(1)">bad</a>'
        '<a href="https://example.com/">ok</a>'
        "<h1>Title</h1>"
    )
    clean = sanitize(sample)
    if any(token in clean.lower() for token in ("script", "style", "onclick", "javascript:")):
        fail(f"sanitizer kept unsafe markup: {clean}")
    if 'href="https://example.com/"' not in clean or "<h2>Title</h2>" not in clean:
        fail(f"sanitizer dropped safe markup: {clean}")
    rewritten = rewrite_root_links('<a href="/about/">About</a>', 1)
    if 'href="/about/"' not in rewritten:
        fail("root links were not kept as root-relative paths")
    check_colors()
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    if "User-agent: *" not in robots or "Allow: /" not in robots:
        fail("robots.txt must allow indexing")
    if "Sitemap: https://herconviction.com/sitemap.xml" not in robots:
        fail("robots.txt must point at the public sitemap")
    if "Disallow: /" in robots:
        fail("robots.txt must not disallow the public site")
    validate_cms_config()
    if PUBLIC_URL != "https://herconviction.com/":
        fail("base_url must be https://herconviction.com/")
    if PROJECT_PREFIX:
        fail("the public site must be served from the domain root")


def write_page(path: str, text: str) -> Path:
    dest = output_file(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return dest


def canonical_for(page_file: Path) -> str | None:
    if page_file.name == "404.html":
        return None
    relative = page_file.relative_to(DIST).as_posix()
    if relative == "index.html":
        return PUBLIC_URL
    if relative.endswith("/index.html"):
        return PUBLIC_URL + relative[: -len("index.html")]
    return None


def write_sitemap(pages: list[Path]) -> None:
    urls = []
    for page_file in pages:
        canonical = canonical_for(page_file)
        if canonical:
            urls.append(canonical)
    if not urls:
        fail("sitemap needs at least one public page")
    body = "\n".join(
        f"  <url>\n    <loc>{html.escape(url)}</loc>\n  </url>" for url in urls
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{body}\n"
        "</urlset>\n"
    )
    (DIST / "sitemap.xml").write_text(xml, encoding="utf-8")


def build() -> None:
    self_check()
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    loaded_pages = []
    for spec in PAGES:
        meta, body = parse_page(CONTENT / spec["file"])
        loaded_pages.append({**spec, **meta, "body": body})

    pillars = []
    for spec in PILLARS:
        meta, body = parse_page(CONTENT / "pillars" / spec["file"])
        pillars.append({**spec, **meta, "body": body, "path": f"{spec['slug']}/"})

    articles, drafts = read_articles()
    quotes, quote_drafts = read_quotes()
    built: list[Path] = []

    home = next(page for page in loaded_pages if page["path"] == "")
    home_body = render_markdown(home["body"], 0)
    built.append(
        write_page(
            "",
            page_html(
                summary=home["summary"],
                document_title="Her Conviction",
                canonical=PUBLIC_URL,
                depth=0,
                current=None,
                pillars=pillars,
                main=home_main(home, home_body, articles, quotes, pillars),
            ),
        )
    )

    for page in loaded_pages:
        if page["path"] == "":
            continue
        depth = depth_of(page["path"])
        body = render_markdown(page["body"], depth)
        main = (
            heading_block(page["title"], page["summary"], relativize("", depth))
            + '\n    <div class="wrap main-copy"><div class="prose">\n'
            + body
            + "\n      </div>\n    </div>"
        )
        built.append(
            write_page(
                page["path"],
                page_html(
                    summary=page["summary"],
                    document_title=f"{page['title']} — Her Conviction",
                    canonical=PUBLIC_URL + page["path"],
                    depth=depth,
                    current=page["path"] if page["path"] in {"about/", "editorial-policy/"} else None,
                    pillars=pillars,
                    main=main,
                ),
            )
        )

    for pillar in pillars:
        depth = 1
        body = render_markdown(pillar["body"], depth)
        built.append(
            write_page(
                pillar["path"],
                page_html(
                    summary=pillar["summary"],
                    document_title=f"{pillar['title']} — Her Conviction",
                    canonical=PUBLIC_URL + pillar["path"],
                    depth=depth,
                    current=pillar["path"],
                    pillars=pillars,
                    main=pillar_main(pillar, body, articles, quotes, pillars),
                ),
            )
        )

    for article in articles:
        site_path = f"articles/{article['slug']}/"
        depth = depth_of(site_path)
        built.append(
            write_page(
                site_path,
                page_html(
                    summary=str(article["summary"]),
                    document_title=f"{article['title']} — Her Conviction",
                    canonical=PUBLIC_URL + site_path,
                    depth=depth,
                    current=f"{article['pillar']}/",
                    pillars=pillars,
                    main=article_main(article, pillars, articles, depth),
                ),
            )
        )

    missing = page_html(
        summary="That address is not a page on this site.",
        document_title="Page not found — Her Conviction",
        canonical=PUBLIC_URL,
        depth=0,
        current=None,
        pillars=pillars,
        main=(
            heading_block("Page not found", "That address is not a page on this site.", site_href(""))
            + '\n    <div class="wrap main-copy"><p><a href="'
            + html.escape(site_href(""), quote=True)
            + '">Go to the home page</a></p></div>'
        ),
        absolute=True,
    )
    (DIST / "404.html").write_text(missing, encoding="utf-8")
    built.append(DIST / "404.html")

    shutil.copytree(ROOT / "assets", DIST / "assets")
    shutil.copytree(ROOT / "admin", DIST / "admin")
    patched = patch_admin_config((DIST / "admin" / "config.yml").read_text(encoding="utf-8"))
    (DIST / "admin" / "config.yml").write_text(patched, encoding="utf-8")
    uploads = ROOT / "uploads"
    if uploads.exists():
        shutil.copytree(uploads, DIST / "uploads")
    shutil.copyfile(ROOT / "robots.txt", DIST / "robots.txt")
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    (DIST / "CNAME").write_text("herconviction.com\n", encoding="utf-8")
    write_sitemap(built)

    if (DIST / "cms-auth").exists():
        fail("dist contains the OAuth proxy, which must not be published")

    cname = (DIST / "CNAME").read_text(encoding="utf-8")
    if cname != "herconviction.com\n":
        fail("published CNAME must be the single line herconviction.com")

    robots = (DIST / "robots.txt").read_text(encoding="utf-8")
    if "User-agent: *" not in robots or "Allow: /" not in robots:
        fail("published robots.txt must allow indexing")
    if "Sitemap: https://herconviction.com/sitemap.xml" not in robots:
        fail("published robots.txt must list the public sitemap")
    if "Disallow: /" in robots:
        fail("published robots.txt must not disallow the public site")

    sitemap = (DIST / "sitemap.xml").read_text(encoding="utf-8")
    if "<urlset" not in sitemap or "https://herconviction.com/" not in sitemap:
        fail("published sitemap.xml is missing public URLs")
    if "/admin/" in sitemap:
        fail("sitemap.xml must not list the editorial desk")

    admin_page = DIST / "admin" / "index.html"
    check_links(admin_page, admin_page.read_text(encoding="utf-8"))

    for page_file in [*built, admin_page]:
        text = page_file.read_text(encoding="utf-8")
        if page_file != admin_page:
            check_links(page_file, text)
        lowered = text.lower()
        if "noindex" in lowered or "nofollow" in lowered:
            fail(f"{page_file.relative_to(DIST)} still blocks search indexing")
        if "private preview" in lowered or "not yet public" in lowered:
            fail(f"{page_file.relative_to(DIST)} still has a private-preview notice")
        if "earneddd214.github.io" in lowered:
            fail(f"{page_file.relative_to(DIST)} still uses the GitHub Pages preview URL")
        if page_file == admin_page:
            continue
        if "contact@herconviction.com" not in text:
            fail(f"{page_file.relative_to(DIST)} is missing the editorial contact email")
        if "Think independently. Live with conviction." not in text:
            fail(f"{page_file.relative_to(DIST)} is missing the tagline")
        if "cname" in lowered:
            fail(f"{page_file.relative_to(DIST)} mentions CNAME")
        if 'href="/assets/site.css"' not in text or 'src="/assets/site.js"' not in text:
            fail(f"{page_file.relative_to(DIST)} is missing root-relative assets")

    home_html = (DIST / "index.html").read_text(encoding="utf-8")
    for pillar in pillars:
        if html.escape(pillar["title"]) not in home_html:
            fail(f"home page is missing pillar {pillar['title']}")
    if "We don't tell women what to think." not in home_html:
        fail("home page is missing the editorial promise")
    for line in (
        "So many voices.",
        "What do your convictions tell you?",
        "In a world constantly telling women what to believe, how to live, and who to become, Her Conviction is a space to question, discover, and think independently.",
        "Through reliable information and meaningful conversations, we empower women to make informed decisions for themselves, their families, their communities, and their country.",
        "Discover Her Conviction",
        'href="#pillars"',
        'id="pillars"',
    ):
        if line not in home_html:
            fail(f"home page is missing the statement section text: {line}")
    if len(articles) < 18:
        fail("the site needs at least 18 published pieces across the seven pillars")
    for pillar in pillars:
        related = [item for item in articles if item["pillar"] == pillar["slug"]]
        if len(related) < 2:
            fail(f"{pillar['title']} needs at least two published pieces")
        formats = {str(item["format"]) for item in related}
        if "Story" not in formats:
            fail(f"{pillar['title']} needs a Stories & history piece")
        pillar_html = (DIST / pillar["slug"] / "index.html").read_text(encoding="utf-8")
        for heading in ("Articles", "Practical tips", "Stories &amp; history"):
            if heading not in pillar_html:
                fail(f"{pillar['title']} page is missing the {heading} section")
    for needed in FORMATS:
        if not any(item["format"] == needed for item in articles):
            fail(f"the site is missing {needed} pieces")
        if needed not in home_html and FORMAT_HEADINGS[needed] not in home_html:
            fail(f"home page is missing {needed} coverage")
    if "Strong quotes" not in home_html:
        fail("home page is missing the strong quotes section")
    if not quotes:
        fail("the site needs published quotes")
    for article in articles:
        if article["sample_preview"]:
            fail(f"{article['source']} is still marked as a sample preview")
        page_text = (DIST / "articles" / str(article["slug"]) / "index.html").read_text(encoding="utf-8")
        if str(article["content_type"]) not in page_text:
            fail(f"{article['source']} page is missing its content type")
        if str(article["format"]) not in page_text:
            fail(f"{article['source']} page is missing its format label")
        if "Sources" not in page_text:
            fail(f"{article['source']} page is missing the sources section")
        if not article["sources"]:
            fail(f"{article['source']} needs real sources")
    for draft in drafts:
        if (DIST / "articles" / str(draft["slug"]) / "index.html").exists():
            fail(f"draft {draft['source']} was published")
    for draft in quote_drafts:
        if draft["quote"] in home_html:
            fail(f"draft quote {draft['file']} was published")

    print(f"Built {len(built)} pages into {DIST}")
    print(f"Base URL: {PUBLIC_URL}")


if __name__ == "__main__":
    build()
