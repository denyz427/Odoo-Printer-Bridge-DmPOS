"""Rebuild the .html guides from their .md (pip install markdown), keeping the <head> of the existing .html.
Usage from the DmPOS folder: document_html.py [--check] [--out FOLDER] FILE.md ...; --check writes nothing, exits 1 on a diff.
A new guide needs an .html next to it first (copy one, change its <title>); ids and code blocks copy the old form."""
from __future__ import annotations

import argparse
import glob
import html as html_lib
import re
import sys
import unicodedata
from pathlib import Path

try:
    import markdown
    from markdown.extensions import Extension
    from markdown.preprocessors import Preprocessor
except ImportError:                                     # pragma: no cover
    sys.exit("The markdown library is not installed. Run: pip install markdown")

PATTERN_HEAD = re.compile(r"\A.*?</head>", re.S | re.I)
PATTERN_ID = re.compile(r'<h[1-6][^>]*\sid="([^"]+)"')
PATTERN_FENCE = re.compile(r"^(?P<ind>[ ]+)(?P<pagar>`{3,}|~{3,})[ ]*(?P<language>[\w+-]*)[ ]*$")
PATTERN_FENCE_UPPER = re.compile(r"^(`{3,}|~{3,})")
PATTERN_CHILD_3 = re.compile(r"^ {3}(?:[-*+]|\d+[.)]) ")


class _FenceNotched(Preprocessor):
    """Fix what python-markdown misses inside list items: indented ``` blocks (else inline code) are stored as
    finished HTML behind an indented placeholder; 3-space nested lists get one extra space (it needs 4)."""

    def run(self, lines: list[str]) -> list[str]:
        out: list[str] = []
        fence_upper: re.Pattern | None = None          # inside a ``` block without an indent
        i = 0
        while i < len(lines):
            line = lines[i]
            if fence_upper is not None:
                if fence_upper.match(line):
                    fence_upper = None
                out.append(line)
                i += 1
                continue
            if m := PATTERN_FENCE_UPPER.match(line):
                fence_upper = re.compile(rf"^{re.escape(m[1])}[ ]*$")
                out.append(line)
                i += 1
                continue
            m = PATTERN_FENCE.match(line)
            if m:
                ind, fence = m["ind"], m["pagar"]
                closing = re.compile(rf"^{ind}{re.escape(fence)}[ ]*$")
                j = next((k for k in range(i + 1, len(lines)) if closing.match(lines[k])), None)
                if j is not None:
                    code = "".join((b[len(ind):] if b.startswith(ind) else b.lstrip()) + "\n"
                                   for b in lines[i + 1:j])
                    code = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") \
                               .replace('"', "&quot;")                    # = fenced_code._escape
                    css_class = f' class="language-{m["language"]}"' if m["language"] else ""
                    out.append(ind + self.md.htmlStash.store(f"<pre><code{css_class}>{code}</code></pre>"))
                    i = j + 1
                    continue
            if PATTERN_CHILD_3.match(line):
                line = " " + line
            out.append(line)
            i += 1
        return out


class _ExtensionFence(Extension):
    def extendMarkdown(self, md: markdown.Markdown) -> None:
        md.preprocessors.register(_FenceNotched(md), "fence_notched", 26)   # fenced_code: 25


EXTENSIONS = ["tables", "fenced_code", "toc", "sane_lists"]


def slug_default(value: str, separator: str) -> str:
    """The same as markdown.extensions.toc.slugify (ASCII, hyphens/spaces merged)."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value).strip().lower()
    return re.sub(rf"[{separator}\s]+", separator, value)


def slug_gfm(value: str, separator: str) -> str:
    """Like GitHub heading ids: punctuation removed, EVERY space becomes a hyphen."""
    value = re.sub(r"[^\w\- ]", "", value.strip().lower())
    return value.replace(" ", separator)


SLUG = {"default": slug_default, "gfm": slug_gfm}


def _block_code(body: str, style: str) -> str:
    """<pre><code ...> from fenced_code -> the code block form of the old .html."""
    def replace_block(m: re.Match) -> str:
        language, code = m.group(1), m.group(2)
        if style == "plain":
            code = code.replace("&quot;", '"').rstrip("\n")
            css_class = f' class="language-{language}"' if language else ""
            return f'<pre class="highlight"><code{css_class}>{code}</code></pre>'
        code = code.replace("'", "&#39;")               # Pygments also escapes single quotes
        return f'<div class="highlight"><pre><span></span><code>{code}</code></pre></div>'
    return re.sub(r'<pre><code(?: class="language-([\w+-]+)")?>(.*?)</code></pre>', replace_block, body, flags=re.S)


def _listing_check(body: str) -> str:
    body = re.sub(r"<li>\[ \] ", "<li>☐ ", body)
    body = re.sub(r"<li>\[[xX]\] ", "<li>☑ ", body)
    return re.sub(r"<ul>(\s*<li>[☐☑])", r'<ul class="check">\1', body)


def render(text_md: str, slug: str = "default", code: str = "pygments") -> str:
    md = markdown.Markdown(extensions=[*EXTENSIONS, _ExtensionFence()], output_format="xhtml",
                           extension_configs={"toc": {"slugify": SLUG[slug]}})
    body = md.convert(text_md)
    body = body.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    body = _block_code(body, code)
    return _listing_check(body)


def style_since_html(old: str, text_md: str) -> tuple[str, str]:
    """(heading id method, code block form) used by the old .html."""
    if '<pre class="highlight">' in old and '<div class="highlight">' not in old:
        code = "plain"
    else:
        code = "pygments"
    id_old = set(PATTERN_ID.findall(old))
    score = {name: len(id_old & set(PATTERN_ID.findall(render(text_md, name, code)))) for name in SLUG}
    slug = "gfm" if score["gfm"] > score["default"] else "default"
    return slug, code


def compose(md_path: Path) -> tuple[str, str, str, str]:
    """(new html, old html, id method, code form) for one .md."""
    html_path = md_path.with_suffix(".html")
    if not html_path.is_file():
        raise SystemExit(f"{html_path} does not exist yet: first copy one of the guide .html files as the <head> base.")
    old = html_path.read_text(encoding="utf-8")
    head = PATTERN_HEAD.match(old)
    if not head:
        raise SystemExit(f"{html_path}: no </head>")
    text_md = md_path.read_text(encoding="utf-8")
    slug, code = style_since_html(old, text_md)
    body = render(text_md, slug, code)
    new = f'{head.group(0)}\n<body><div class="wrap">\n{body}\n</div></body></html>\n'
    return new, old, slug, code


def link_broken(content_html: str) -> list[str]:
    known = set(PATTERN_ID.findall(content_html))
    return sorted({html_lib.unescape(t) for t in re.findall(r'href="#([^"]+)"', content_html)} - known)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rebuild the .html guides from .md (the old .html head is kept).")
    ap.add_argument("md", nargs="+", type=Path, help=".md file (its html next to it, same name)")
    ap.add_argument("--check", action="store_true", help="only check whether the .html matches the .md")
    ap.add_argument("--out", type=Path, help="write the result to this folder instead of overwriting the .html")
    args = ap.parse_args(argv)

    files: list[Path] = []
    for p in args.md:                                   # Windows cmd does not expand *.md by itself
        matched = sorted(glob.glob(str(p))) if any(c in str(p) for c in "*?[") else []
        files += [Path(c) for c in matched] or [p]
    diff = 0
    for md_path in files:
        new, old, slug, code = compose(md_path)
        name = md_path.with_suffix(".html")
        for t in link_broken(new):
            print(f"  WARNING {md_path.name}: link #{t} has no target heading")
        if args.check:
            same = new == old
            diff += not same
            print(f"{'same ' if same else 'DIFF '} {name}  (id: {slug}, code: {code})")
            continue
        target = (args.out / name.name) if args.out else name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new, encoding="utf-8", newline="\n")
        print(f"written {target}  (id: {slug}, code: {code})")
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
