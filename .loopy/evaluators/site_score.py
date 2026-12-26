#!/usr/bin/env python3
"""Score loopy.systems (docs/) for the Loopy loop that improves its own website.

Deterministic, offline, standard library only. Run from the repo root.

  python .loopy/evaluators/site_score.py              # primary: site_score, 0-100, up
  python .loopy/evaluators/site_score.py --weight     # guard: gzipped bytes of docs/index.html, down
  python .loopy/evaluators/site_score.py --structure  # required: page parses and keeps its sections
  python .loopy/evaluators/site_score.py --category a11y   # guard: one category, 0-100, up
  add --explain to any mode to see every check and why it failed

The score is the mean of five categories, each 0-1:

  fidelity    the site says what SPEC.md and README.md say (stages, adapters, levels,
              cadences, labels, projects). Facts come from those files at run time,
              and they sit outside targets.editable, so the loop can't move the goalposts.
  links       in-page anchors resolve; links into this repo point at files that exist
  a11y        lang, alt text, named buttons, decorative SVGs hidden, heading order,
              WCAG AA contrast for the colour tokens in both themes
  meta        title, description, Open Graph and Twitter cards, canonical URL
  weight      gzipped size, no duplicated embedded assets.

Only text a visitor can see counts: hidden elements, inline styles that hide text and
classes the page's CSS hides are skipped, so keywords can't be stuffed out of sight.
tests/test_site_cheats.py holds known cheats and the verdict each must get.

This file is frozen. Agents can read it; only the approvers in loopy.yml can change it.
"""

import argparse
import gzip
import json
import re
import sys
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path.cwd()
DOCS = ROOT / "docs"
INDEX = "docs/index.html"
PAGES = [INDEX, "docs/brand/index.html"]
ORIGIN = "https://loopy.systems"
REPO_BLOB = "https://github.com/technodotventures/loopy/blob/main/"
REPO_TREE = "https://github.com/technodotventures/loopy/tree/main/"
# Sections the site must keep. Deleting a section is never an improvement.
REQUIRED_IDS = ["top", "how", "manifest", "guardrails", "recipes", "adapters", "projects", "badge", "spec"]
GZ_TARGET = 30_000  # bytes; full marks at or under this


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def local_file(page, url):
    """Map local web URLs to files confined to the published docs directory."""
    url = url.strip()
    if not url:
        return None
    if url.startswith(ORIGIN + "/"):
        url = url.removeprefix(ORIGIN)
    parts = urlsplit(url)
    if parts.netloc or parts.scheme:
        return None
    path = unquote(parts.path)
    if not path:
        return ROOT / page
    target = DOCS / path.lstrip("/") if path.startswith("/") else (ROOT / page).parent / path
    if target.is_dir():
        target /= "index.html"
    return target if target.resolve().is_relative_to(DOCS) and target.is_file() else None


# --------------------------------------------------------------------------- parsing

VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


# Elements whose end tag HTML lets you leave out.
OPTIONAL_END = {"html", "head", "body", "p", "li", "dt", "dd", "tr", "td", "th", "thead", "tbody", "option"}


class Node:
    __slots__ = ("attrs", "content", "invisible", "parent", "tag")

    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = {key: value or "" for key, value in attrs}
        self.parent = parent
        self.invisible = False
        self.content = []

    @property
    def children(self):
        return (child for child in self.content if isinstance(child, Node))

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def inner_text(self, accessible=False):
        """Text a visitor can see. Text hidden with `hidden`, <template>, an inline
        style or a page class that hides it never counts, so it can't pad a score."""
        if self.invisible or (accessible and self.attrs.get("aria-hidden") == "true"):
            return ""
        out = []
        for item in self.content:
            if isinstance(item, str):
                out.append(item)
            elif item.tag not in ("head", "script", "style", "template"):
                out.append(item.inner_text(accessible))
        return " ".join(t for t in out if t)


_DISPLAY_NONE = re.compile(r"\bdisplay\s*:\s*none\b", re.IGNORECASE)
_HIDE = re.compile(
    r"\bvisibility\s*:\s*(?:hidden|collapse)\b|\b(?:font-size|opacity)\s*:\s*(?:0+(?:\.0*)?|\.0+)(?![.\d])"
    r"|\btext-indent\s*:\s*-\d{3,}|\bclip(?:-path)?\s*:\s*(?!none\b)\S",
    re.IGNORECASE,
)
_TINY = re.compile(r"(?<![-\w])(?:width|height)\s*:\s*[01]px", re.IGNORECASE)


def hidden_classes(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    # Responsive variants can reveal a display:none class. They cannot undo zero opacity.
    top = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", " ", css)
    invisible, undisplayed, shown = set(), set(), set()
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", top):
        for one in sel.split(","):
            if match := re.fullmatch(r"\s*\.([\w-]+)\s*", one):
                if _HIDE.search(body):
                    invisible.add(match[1])
                if _DISPLAY_NONE.search(body):
                    undisplayed.add(match[1])
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if re.search(r"\bdisplay\s*:\s*(?!none\b)\w", body, re.IGNORECASE):
            for one in sel.split(","):
                if last := re.search(r"\.([\w-]+)[^\s.>+~]*\s*$", one):
                    shown.add(last[1])
    return invisible | (undisplayed - shown)


def is_invisible(n, hidden):
    if n.parent and n.parent.invisible:
        return True
    a = n.attrs
    if "hidden" in a or n.tag == "template":
        return True
    style = re.sub(r"/\*.*?\*/", "", a.get("style", ""), flags=re.DOTALL)
    if _DISPLAY_NONE.search(style) or _HIDE.search(style) or _TINY.search(style):
        return True
    return bool(hidden.intersection(a.get("class", "").split()))


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", [], None)
        self.ids = {}
        self.css = ""
        self.scripts = []
        self.assets = []
        self.cur = self.root
        self.errors = []

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        if len(n.attrs) != len(attrs):
            self.errors.append(f"duplicate attribute in <{tag}> at line {self.getpos()[0]}")
        if "id" in n.attrs:
            key = n.attrs["id"]
            if key in self.ids or not key:
                self.errors.append(f"empty or duplicate id {key!r}")
            self.ids[key] = n
        self.cur.content.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        parent = self.cur
        self.handle_starttag(tag, attrs)
        if tag in VOID:
            return
        ancestor = self.cur
        while ancestor and ancestor.tag not in {"svg", "math"}:
            ancestor = ancestor.parent
        if ancestor:
            self.cur = parent
        else:
            self.errors.append(f"self-closing <{tag}/> in HTML at line {self.getpos()[0]}")

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        n = self.cur
        while n is not None and n.tag != tag:
            if n.tag not in OPTIONAL_END and n is not self.root:
                self.errors.append(f"<{n.tag}> not closed before </{tag}> at line {self.getpos()[0]}")
            n = n.parent
        if n is None:
            self.errors.append(f"stray </{tag}> at line {self.getpos()[0]}")
            return
        self.cur = n.parent

    def handle_data(self, data):
        if data.strip():
            self.cur.content.append(data.strip())


def parse(src, page):
    tree = Tree()
    tree.feed(src)
    tree.close()
    node = tree.cur
    while node is not tree.root:
        if node.tag not in OPTIONAL_END:
            tree.errors.append(f"unclosed <{node.tag}>")
        node = node.parent

    styles = []

    def add_style(css, origin):
        styles.append(css)
        for url in re.findall(r"""url\(\s*['"]?([^'")\s]+)""", css):
            if url.startswith(ORIGIN + "/") or (not url.startswith(("#", "//")) and not urlsplit(url).scheme):
                tree.assets.append((origin, url))

    for node in tree.root.walk():
        if node.tag == "style":
            add_style(node.inner_text(), page)
        if node.tag == "script" and node.attrs.get("src"):
            script = local_file(page, node.attrs["src"])
            if script and script.suffix in {".js", ".mjs"}:
                tree.scripts.append(read(script))
        if node.tag == "link" and node.attrs.get("rel") == "stylesheet":
            href = node.attrs.get("href")
            path = local_file(page, href) if href else None
            if path and path.suffix == ".css":
                add_style(read(path), path)
    tree.css = "\n".join(styles)
    hidden = hidden_classes(tree.css)
    for node in tree.root.walk():
        node.invisible = is_invisible(node, hidden)
    return tree


def norm(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def by_id(tree, i):
    node = tree.ids.get(i)
    return node if node and not node.invisible else None


# --------------------------------------------------------------------------- facts from frozen sources


def spec_facts():
    spec = read("SPEC.md")
    facts = {}
    # Section 2 table: the six stages, in order.
    sec2 = spec.partition("## 2.")[2].partition("## 3.")[0]
    facts["stages"] = [
        m.group(1).split(" + ")[0].strip()
        for m in re.finditer(r"^\| (Listen[^|]*|Propose|Prove|Decide|Ship|Report) \|", sec2, re.MULTILINE)
    ]
    # Section 5 table: built-in adapters per kind.
    sec5 = spec.partition("## 5.")[2].partition("## 6.")[0]
    facts["adapters"] = {}
    for m in re.finditer(r"^\| (Source|Evaluator|Runner|Sink) \|.*\| ([^|]+) \|$", sec5, re.MULTILINE):
        names = re.sub(r"\([^)]*\)", "", m.group(2))
        facts["adapters"][m.group(1)] = [a.strip(" `") for a in names.split(",")]
    # Section 12 table: conformance levels.
    sec12 = spec.partition("## 12.")[2].partition("## 13.")[0]
    facts["levels"] = {
        m.group(1): m.group(2) for m in re.finditer(r"^\| (L[1-4]) \| (\w+) \|", sec12, re.MULTILINE)
    }
    version = re.search(r"\*\*Version (\d+\.\d+)", spec)
    if not version or not all(facts.values()):
        raise ValueError("cannot read stages, adapters, levels or version from SPEC.md")
    facts["version"] = version[1]
    return facts


def readme_projects():
    readme = read("README.md")
    sec = readme.partition("## Autonomously improving with Loopy")[2]
    if not sec:
        raise ValueError("cannot read project list from README.md")
    return [(m.group(1), m.group(2)) for m in re.finditer(r"^\| \[([^\]]+)\]\(([^)]+)\)", sec, re.MULTILINE)]


# --------------------------------------------------------------------------- checks


class Checks:
    def __init__(self):
        self.rows = []

    def add(self, cat, name, score, why=""):
        score = max(0.0, min(1.0, float(score)))
        self.rows.append({"category": cat, "check": name, "score": round(score, 4), "why": why})

    def category_scores(self):
        cats = {}
        for r in self.rows:
            cats.setdefault(r["category"], []).append(r["score"])
        return {c: sum(v) / len(v) for c, v in cats.items()}


def check_fidelity(c, tree, facts, projects):
    text = norm(tree.root.inner_text())

    stages = facts["stages"]
    hit = [s for s in stages if s.lower() in text]
    c.add(
        "fidelity",
        "stages",
        len(hit) / len(stages),
        f"missing stages: {sorted(set(stages) - set(hit))}" if len(hit) < len(stages) else "",
    )

    sec = by_id(tree, "adapters")
    rows = {}
    if sec:
        for tr in sec.walk():
            if tr.tag == "tr":
                cells = [norm(td.inner_text()) for td in tr.children if td.tag == "td"]
                if len(cells) >= 2:
                    rows[cells[0]] = cells[-1]
    for kind, names in facts["adapters"].items():
        row = rows.get(kind.lower(), "")
        listed = set(re.findall(r"[a-z][a-z0-9-]+", row))
        missing = [n for n in names if n not in listed]
        c.add(
            "fidelity",
            f"adapters/{kind.lower()}",
            1 - len(missing) / len(names) if row else 0,
            (
                f"{kind} row missing from #adapters"
                if not row
                else (f"not listed: {missing}" if missing else "")
            ),
        )

    sec = by_id(tree, "spec")
    sec_text = norm(sec.inner_text()) if sec else ""
    ok = [lv for lv, name in facts["levels"].items() if lv.lower() in sec_text and name.lower() in sec_text]
    c.add(
        "fidelity",
        "conformance-levels",
        len(ok) / len(facts["levels"]),
        "" if len(ok) == len(facts["levels"]) else f"#spec should name {facts['levels']}",
    )

    modes = ["always on", "hourly", "daily", "weekly", "manual"]
    hit = [m for m in modes if m in text]
    c.add(
        "fidelity",
        "cadence-modes",
        len(hit) / len(modes),
        f"missing: {sorted(set(modes) - set(hit))}" if len(hit) < len(modes) else "",
    )

    # Every project in README's "Autonomously improving with Loopy" table gets a card that links to it.
    sec = by_id(tree, "projects")
    hrefs = (
        {n.attrs.get("href", "").rstrip("/") for n in sec.walk() if n.tag == "a" and not n.invisible}
        if sec
        else set()
    )
    missing = [name for name, url in projects if url.rstrip("/") not in hrefs]
    c.add(
        "fidelity",
        "projects",
        1 - len(missing) / len(projects) if projects else 1,
        f"README lists {[n for n, _ in projects]}; #projects has no card linking to {missing}"
        if missing
        else "",
    )

    v = facts["version"]
    stale = sorted(set(re.findall(r"\bv(\d+\.\d+)\b", text)) - {v})
    c.add(
        "fidelity",
        "spec-version",
        1 if f"v{v}" in text and not stale else 0,
        f"site should say v{v}" + (f"; stale versions {stale}" if stale else ""),
    )


def repo_path_exists(p):
    path = unquote(urlsplit(p).path)
    target = (ROOT / path).resolve()
    return bool(path) and target.is_relative_to(ROOT) and target.exists()


def check_links(c, page, tree, pages):
    anchors, repo, local = [], [], []
    for n in tree.root.walk():
        href = n.attrs.get("src") if n.tag in ("img", "script", "source") else n.attrs.get("href")
        if href is None:
            continue
        href = href.strip()
        if href.startswith("#"):
            anchors.append(unquote(href[1:]))
        elif href.startswith((REPO_BLOB, REPO_TREE)):
            repo.append(href.split("/main/", 1)[1])
        elif href.startswith(ORIGIN + "/") or not re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:|^//", href):
            local.append((page, href))
    local.extend(tree.assets)
    bad = [a for a in anchors if a and a not in tree.ids]
    c.add(
        "links",
        f"{page}: anchors",
        1 - len(bad) / max(1, len(anchors)),
        f"no target for #{bad}" if bad else "",
    )
    bad = [p for p in repo if not repo_path_exists(p)]
    c.add(
        "links", f"{page}: repo links", 1 - len(bad) / max(1, len(repo)), f"not in repo: {bad}" if bad else ""
    )
    bad = []
    for origin, url in local:
        target = local_file(origin, url)
        fragment = unquote(urlsplit(url).fragment)
        if not target:
            bad.append(url)
        elif fragment and target.suffix == ".html":
            target = target.resolve()
            if target not in pages:
                pages[target] = parse(read(target), target)
            if by_id(pages[target], fragment) is None:
                bad.append(url)
    c.add(
        "links", f"{page}: local links", 1 - len(bad) / max(1, len(local)), f"missing: {bad}" if bad else ""
    )


def hidden(n):
    while n is not None:
        if n.attrs.get("aria-hidden") == "true":
            return True
        n = n.parent
    return False


def accessible_name(n):
    for attr in ("aria-label", "title"):
        if label := norm(n.attrs.get(attr, "")):
            return label
    for k in n.walk():
        if hidden(k) or k.invisible:
            continue
        if k.tag == "img" and k.attrs.get("alt", "").strip():
            return norm(k.attrs["alt"])
        if k.tag == "svg" and k.attrs.get("aria-label"):
            return norm(k.attrs["aria-label"])
    return norm(n.inner_text(accessible=True))


def luminance(hexc):
    hexc = hexc.lstrip("#")
    if len(hexc) == 3:
        hexc = "".join(ch * 2 for ch in hexc)
    rgb = [int(hexc[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = sorted([luminance(a), luminance(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tokens(css):
    light = {}
    m = re.search(r":root\s*\{([^}]*)\}", css)
    if m:
        light = dict(re.findall(r"--([\w-]+)\s*:\s*(#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?)\b", m.group(1)))
    dark = dict(light)
    m = re.search(r"prefers-color-scheme\s*:\s*dark\s*\)\s*\{\s*:root\s*\{([^}]*)\}", css)
    if m:
        dark.update(re.findall(r"--([\w-]+)\s*:\s*(#[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?)\b", m.group(1)))
    return light, dark


def check_a11y(c, page, src, tree):
    nodes = list(tree.root.walk())
    htmls = [n for n in nodes if n.tag == "html"]
    c.add("a11y", f"{page}: lang", 1 if htmls and htmls[0].attrs.get("lang") else 0, "<html> needs lang")

    imgs = [n for n in nodes if n.tag == "img"]
    bad = [n.attrs.get("src", "")[:40] for n in imgs if "alt" not in n.attrs]
    c.add(
        "a11y",
        f"{page}: img alt",
        1 - len(bad) / max(1, len(imgs)),
        f"{len(bad)} <img> without alt" if bad else "",
    )

    svgs = [n for n in nodes if n.tag == "svg" and not hidden(n.parent)]
    bad = [
        n
        for n in svgs
        if n.attrs.get("aria-hidden") != "true"
        and not (
            n.attrs.get("role") == "img"
            and (n.attrs.get("aria-label") or any(k.tag == "title" for k in n.children))
        )
    ]
    c.add(
        "a11y",
        f"{page}: svg labelled or hidden",
        1 - len(bad) / max(1, len(svgs)),
        f"{len(bad)} <svg> neither aria-hidden nor role=img with a label (classes: {sorted({b.attrs.get('class', '') for b in bad})})"
        if bad
        else "",
    )

    ctrls = [n for n in nodes if n.tag in ("a", "button") and not hidden(n)]
    unnamed = [n for n in ctrls if not accessible_name(n)]
    c.add(
        "a11y",
        f"{page}: controls named",
        1 - len(unnamed) / max(1, len(ctrls)),
        f"{len(unnamed)} links or buttons with no name" if unnamed else "",
    )

    # Buttons that share a name must be told apart (four buttons all called "HTML" fail this).
    names = {}
    for n in (n for n in ctrls if n.tag == "button"):
        names.setdefault(accessible_name(n), []).append(n)
    dup = sum(
        len(v) for k, v in names.items() if len(v) > 1 and len({x.attrs.get("data-copy") for x in v}) > 1
    )
    btns = sum(len(v) for v in names.values())
    c.add(
        "a11y",
        f"{page}: buttons distinguishable",
        1 - dup / max(1, btns),
        f"{dup} buttons share a name but do different things" if dup else "",
    )

    heads = [int(n.tag[1]) for n in nodes if re.fullmatch(r"h[1-6]", n.tag)]
    skips = sum(1 for a, b in pairwise(heads) if b > a + 1)
    h1 = heads.count(1)
    c.add(
        "a11y",
        f"{page}: headings",
        (1 if h1 == 1 else 0) * 0.5 + 0.5 * (1 - skips / max(1, len(heads))),
        f"h1 count {h1}, {skips} skipped levels" if h1 != 1 or skips else "",
    )

    landmarks = {n.tag for n in nodes} & {"main", "nav", "header", "footer"}
    c.add(
        "a11y",
        f"{page}: landmarks",
        len(landmarks) / 4,
        f"missing {sorted({'main', 'nav', 'header', 'footer'} - landmarks)}" if len(landmarks) < 4 else "",
    )

    light, dark = tokens(tree.css)
    pairs = [("ink", "paper", 4.5), ("ink", "card", 4.5), ("quiet", "paper", 4.5), ("quiet", "card", 4.5)]
    results = []
    for theme, t in (("light", light), ("dark", dark)):
        for fg, bg, need in pairs:
            r = contrast(t[fg], t[bg]) if fg in t and bg in t else 0
            results.append((theme, fg, bg, r, min(1, r / need)))
    low = [f"{th} {fg}/{bg} {r:.2f}" for th, fg, bg, r, s in results if s < 1]
    c.add(
        "a11y",
        f"{page}: contrast",
        sum(s for *_, s in results) / len(results),
        f"below AA 4.5: {low}" if low else "",
    )

    sources = "\n".join([src, tree.css, *tree.scripts])
    rm = "prefers-reduced-motion" in sources
    anim = bool(re.search(r"@keyframes|animation\s*:|setInterval|\.animate\(", sources))
    c.add(
        "a11y",
        f"{page}: reduced motion",
        1 if (rm or not anim) else 0,
        "animates without honouring prefers-reduced-motion",
    )


def check_meta(c, page, tree):
    nodes = list(tree.root.walk())
    title = next((norm(n.inner_text()) for n in nodes if n.tag == "title" and n.parent.tag == "head"), "")
    c.add(
        "meta",
        f"{page}: title",
        1 if 15 <= len(title) <= 65 else 0.3 if title else 0,
        f"title {title!r} should say what Loopy is, 15-65 chars" if not 15 <= len(title) <= 65 else "",
    )
    metas = {}
    for n in nodes:
        if n.tag == "meta":
            k = n.attrs.get("name") or n.attrs.get("property")
            if k:
                metas[k] = n.attrs.get("content", "")
    d = metas.get("description", "")
    c.add(
        "meta",
        f"{page}: description",
        1 if 50 <= len(d) <= 170 else 0.3 if d else 0,
        f"description is {len(d)} chars, want 50-170" if not 50 <= len(d) <= 170 else "",
    )
    want = ["og:title", "og:description", "og:url", "og:image", "og:type", "twitter:card"]
    have = [k for k in want if metas.get(k)]
    c.add(
        "meta",
        f"{page}: social cards",
        len(have) / len(want),
        f"missing {sorted(set(want) - set(have))}" if len(have) < len(want) else "",
    )
    img = metas.get("og:image", "")
    if img:
        raw = "https://raw.githubusercontent.com/technodotventures/loopy/main/"
        exists = (img.startswith(ORIGIN + "/") and local_file(page, img)) or (
            img.startswith(raw) and repo_path_exists(img.removeprefix(raw))
        )
        c.add("meta", f"{page}: og:image exists", bool(exists), f"missing social image {img}")
    expected = ORIGIN + "/" + page.removeprefix("docs/").removesuffix("index.html")
    canon = any(
        n.tag == "link" and n.attrs.get("rel") == "canonical" and n.attrs.get("href") == expected
        for n in nodes
    )
    c.add(
        "meta",
        f"{page}: canonical",
        1 if canon else 0,
        f"expected canonical URL {expected}",
    )


def gzip_size(src):
    return len(gzip.compress(src.encode("utf-8"), compresslevel=9, mtime=0))


def check_weight(c, src):
    gz = gzip_size(src)
    c.add("weight", "gzipped index.html", min(1, GZ_TARGET / gz), f"{gz} bytes gzipped, target {GZ_TARGET}")
    blobs = re.findall(r"data:[\w/+.-]+;base64,([A-Za-z0-9+/=]{200,})", src)
    dup_bytes = sum(len(b) for b in blobs) - sum(len(b) for b in set(blobs))
    total = sum(len(b) for b in blobs) or 1
    c.add(
        "weight",
        "no duplicated embedded assets",
        1 - dup_bytes / total,
        f"{dup_bytes} bytes of base64 appear more than once" if dup_bytes else "",
    )


# --------------------------------------------------------------------------- modes


def structure():
    problems = []
    for page in PAGES:
        if not (ROOT / page).is_file():
            problems.append(f"{page} is missing")
            continue
        tree = parse(read(page), page)
        if not tree.root.inner_text().strip():
            problems.append(f"{page} has no visible content")
        problems.extend(f"{page}: {error}" for error in tree.errors)
        if page == INDEX:
            problems.extend(f"#{key} section removed" for key in REQUIRED_IDS if by_id(tree, key) is None)
    cname = DOCS / "CNAME"
    if not cname.is_file() or read(cname).strip() != "loopy.systems":
        problems.append("docs/CNAME missing or changed")
    return problems


def score(category=None):
    c = Checks()
    sources = {page: read(page) for page in PAGES if page == INDEX or category not in {"weight", "fidelity"}}
    pages = {(ROOT / page).resolve(): parse(src, page) for page, src in sources.items()}
    for page, src in sources.items():
        tree = pages[(ROOT / page).resolve()]
        if page == INDEX and category in {None, "fidelity"}:
            check_fidelity(c, tree, spec_facts(), readme_projects())
        if page == INDEX and category in {None, "weight"}:
            check_weight(c, src)
        if category in {None, "links"}:
            check_links(c, page, tree, pages)
        if category in {None, "a11y"}:
            check_a11y(c, page, src, tree)
        if category in {None, "meta"}:
            check_meta(c, page, tree)
    cats = c.category_scores()
    return round(100 * sum(cats.values()) / len(cats), 2), cats, c.rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--weight", action="store_true", help="print gzipped bytes of docs/index.html")
    modes.add_argument(
        "--structure", action="store_true", help="required check: page parses and keeps its sections"
    )
    modes.add_argument(
        "--category",
        choices=["fidelity", "links", "a11y", "meta", "weight"],
        help="guard: print one category's score, 0-100, so no category can be traded away",
    )
    ap.add_argument("--explain", action="store_true", help="list every check to stderr")
    a = ap.parse_args(argv)

    if a.structure:
        problems = structure()
        for p in problems:
            print(p, file=sys.stderr)
        print(json.dumps({"metric": "structure_problems", "value": len(problems), "pass": not problems}))
        return 0 if not problems else 1
    if a.weight:
        gz = gzip_size(read(INDEX))
        print(json.dumps({"metric": "index_gzip_bytes", "value": gz, "pass": True}))
        return 0

    value, cats, rows = score(a.category)
    if a.explain:
        for cat, s in sorted(cats.items()):
            print(f"\n{cat}: {100 * s:.1f}", file=sys.stderr)
            for r in rows:
                if r["category"] == cat:
                    mark = "ok " if r["score"] >= 1 else f"{r['score']:.2f}"
                    print(
                        f"  {mark}  {r['check']}"
                        + (f"  -- {r['why']}" if r["score"] < 1 and r["why"] else ""),
                        file=sys.stderr,
                    )
    if a.category:
        print(
            json.dumps(
                {"metric": f"site_{a.category}", "value": round(100 * cats[a.category], 2), "pass": True}
            )
        )
        return 0
    print(
        json.dumps(
            {
                "metric": "site_score",
                "value": value,
                "pass": True,
                "categories": {k: round(100 * v, 1) for k, v in sorted(cats.items())},
            }
        )
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RecursionError) as exc:
        print(f"site scoring failed: {exc}", file=sys.stderr)
        print(json.dumps({"metric": "site_score", "pass": False}))
        sys.exit(1)
