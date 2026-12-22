"""Convert the old Blogger feed into Quarto posts.

Usage: python3 -I tools/convert_blogger.py FEED_JSON BLOG_DIR IMAGE_CACHE_DIR

FEED_JSON is the saved Blogger feed:
https://shreyaskousik.blogspot.com/feeds/posts/default?alt=json&max-results=150
Rerunning replaces every migrated post folder (the ones with blogspot-url).
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime

feed_path, blog_dir, cache_dir = sys.argv[1:4]
entries = json.load(open(feed_path))["feed"]["entry"]
issues = []


def slugify(s):
    s = s.lower().replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def alt_url(e):
    return [l["href"] for l in e["link"] if l["rel"] == "alternate"][0]


def url_key(u):
    u = u.replace("http://", "https://").split("?")[0].split("#")[0]
    # The blog was once at blogpaneer.blogspot.com, with the same paths.
    u = u.replace("https://blogpaneer.blogspot.com", "https://shreyaskousik.blogspot.com")
    return u


# ---- Slugs from the book title (the part before " - ") ----
slugs = {}
# Folders that belong to the site itself, not to migrated posts.
used = {d for d in os.listdir(blog_dir)
        if not os.path.exists(os.path.join(blog_dir, d, "index.qmd"))
        or "blogspot-url:" not in open(os.path.join(blog_dir, d, "index.qmd")).read()}
for e in entries:
    title = e["title"]["$t"]
    book = re.split(r"\s+-{1,2}\s+", title)[0]
    slug = slugify(book)
    if slug in used:
        slug = slugify(title)
    assert slug not in used, slug
    used.add(slug)
    slugs[url_key(alt_url(e))] = slug


def full_size(src):
    # Blogger image URLs carry a size segment such as /s320/ or /w252-h320/.
    parts = src.split("/")
    if len(parts) > 2 and re.fullmatch(r"[swh]\d+(-[a-z0-9-]+)?", parts[-2]):
        parts[-2] = "s1600"
    return "/".join(parts)


def local_name(src, taken):
    name = urllib.parse.unquote(src.split("/")[-1].split("?")[0])
    base, ext = os.path.splitext(name)
    base = slugify(base) or "image"
    if len(base) > 40:
        base = "image"
    ext = ext.lower() if ext.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp") else ""
    name = base + ext
    i = 2
    while name in taken:
        name = f"{base}-{i}{ext}"
        i += 1
    taken.add(name)
    return name


def download(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        f.write(r.read())


def sniff_ext(path):
    head = open(path, "rb").read(12)
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head.startswith(b"\xff\xd8"):
        return ".jpg"
    if head[:4] == b"GIF8":
        return ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


ABBREV = {"prof", "dr", "mr", "mrs", "ms", "st", "vs", "e.g", "i.e", "etc", "u.s", "jr", "sr", "no", "vol", "ch"}


def split_sentences(line):
    """Split one markdown paragraph line into sentences, outside links."""
    m = re.match(r"^(\s*(?:[-*+]|\d+\.)\s+|(?:>\s?)+)", line)
    prefix = m.group(1) if m else ""
    if prefix.strip().startswith(">"):
        cont = prefix
    else:
        cont = " " * len(prefix)
    body = line[len(prefix):]
    out, start, depth, i = [], 0, 0, 0
    n = len(body)
    while i < n:
        c = body[i]
        if c == "[":
            depth += 1
        elif c == "]":
            depth = max(0, depth - 1)
            if i + 1 < n and body[i + 1] in "({":
                # Skip the link target or attribute block.
                close = ")" if body[i + 1] == "(" else "}"
                j = body.find(close, i + 1)
                if j > 0:
                    i = j
        elif c in ".!?" and depth == 0:
            j = i + 1
            while j < n and body[j] in "\"'”’)*_":
                j += 1
            if j < n and body[j] == " ":
                k = j
                while k < n and body[k] == " ":
                    k += 1
                nxt = body[k:k + 2]
                word = re.search(r"([\w.]+)$", body[start:i])
                w = word.group(1).lower() if word else ""
                ok_next = bool(re.match(r"[A-Z\"“(\[]", nxt[:1])) or (
                    nxt[:1] in "*_" and nxt[1:2].strip() != "")
                single_initial = bool(re.fullmatch(r"[A-Z]", word.group(1))) if word else False
                if c == "." and (w in ABBREV or single_initial):
                    ok_next = False
                if ok_next:
                    out.append(body[start:j].rstrip())
                    start = k
                    i = k
                    continue
        i += 1
    out.append(body[start:].rstrip())
    out = [s for s in out if s]
    if not out:
        return [line]
    return [prefix + out[0]] + [cont + s for s in out[1:]]


def to_markdown(raw):
    h = raw
    h = re.sub(r"(?is)<style.*?</style>", "", h)
    h = re.sub(r"(?is)<a\s+name=['\"]more['\"]\s*>\s*</a>", "", h)
    # Two or more line breaks in a row separate paragraphs.
    h = re.sub(r"(?i)(?:<br[^>]*>\s*){2,}", "</p><p>", h)
    # A single break right before a block end does nothing.
    h = re.sub(r"(?i)<br[^>]*>\s*((?:</(?:i|b|span|em|strong)>\s*)*)</(div|p|li)>", r"\1</\2>", h)
    h = h.replace("&nbsp;", " ").replace(" ", " ")
    p = subprocess.run(
        ["quarto", "pandoc", "-f", "html-native_divs-native_spans",
         "-t", "markdown-raw_html-native_divs-native_spans-smart-bracketed_spans-fenced_divs",
         "--wrap=none"],
        input=h, capture_output=True, text=True, check=True)
    md = p.stdout
    lines = []
    for line in md.split("\n"):
        line = line.replace(" ", " ")
        line = re.sub(r"(?<=\S)  +", " ", line).rstrip()
        if line in ("\\", "&nbsp;"):
            line = ""
        lines.append(line)
    md = "\n".join(lines)
    md = re.sub(r"\\\n(?=\n|$)", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md).strip() + "\n"
    return md


def plain_first_sentences(md, limit=220):
    text = md
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)(\{[^}]*\})?", r"\1", text)
    text = re.sub(r"[*_^~\\]", "", text)
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    para = " ".join(paras[0].split()) if paras else ""
    sents = split_sentences(para)
    out = ""
    for s in sents:
        if out and len(out) + len(s) > limit:
            break
        out = (out + " " + s).strip()
    if len(out) > limit + 60:
        out = out[:limit].rsplit(" ", 1)[0] + "..."
    return out


report = []
for e in entries:
    title = e["title"]["$t"].strip()
    url = alt_url(e)
    slug = slugs[url_key(url)]
    date = datetime.fromisoformat(e["published"]["$t"]).date()
    raw = e["content"]["$t"]
    post_dir = os.path.join(blog_dir, slug)
    cache = os.path.join(cache_dir, slug)
    os.makedirs(cache, exist_ok=True)

    # ---- Images: download full size, point the page at the local copy ----
    taken, images = set(), []

    # Caption tables become figures.
    def table_to_figure(m):
        block = m.group(0)
        img = re.search(r"(?is)<img[^>]*>", block)
        cap = re.search(r"(?is)<td[^>]*class=\"tr-caption\"[^>]*>(.*?)</td>", block)
        if not img:
            return block
        captext = cap.group(1).strip() if cap else ""
        return f"<figure>{img.group(0)}<figcaption>{captext}</figcaption></figure>"

    raw = re.sub(r"(?is)<table[^>]*tr-caption-container.*?</table>", table_to_figure, raw)

    def replace_img(m):
        tag = m.group(0)
        src = re.search(r'src="([^"]+)"', tag).group(1)
        if src.startswith("//"):
            src = "https:" + src
        width = re.search(r'(?<![-\w])width="(\d+)"', tag)
        name = local_name(src, taken)
        dest = os.path.join(cache, name)
        try:
            download(full_size(src), dest)
        except Exception as ex:
            try:
                download(src, dest)
                issues.append(f"{slug}: full-size image failed ({ex}); used the small copy of {name}")
            except Exception as ex2:
                issues.append(f"{slug}: image could not be downloaded: {src} ({ex2})")
                return tag
        ext = sniff_ext(dest)
        if ext is None:
            issues.append(f"{slug}: {name} is not a recognized image")
        elif not name.endswith(ext) and not (ext == ".jpg" and name.endswith(".jpeg")):
            new = os.path.splitext(name)[0] + ext
            os.replace(dest, os.path.join(cache, new))
            taken.add(new)
            name, dest = new, os.path.join(cache, new)
        # Large PNGs (photos of covers) become JPEGs for the web copy.
        if name.endswith(".png") and os.path.getsize(dest) > 400_000:
            jpg = os.path.splitext(name)[0] + ".jpg"
            if not os.path.exists(os.path.join(cache, jpg)):
                subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "85",
                                "-Z", "1200", dest, "--out", os.path.join(cache, jpg)],
                               capture_output=True, check=True)
            taken.add(jpg)
            name = jpg
        images.append(name)
        w = f' width="{width.group(1)}"' if width else ""
        return f'<img src="{name}" alt=""{w}>'

    # Unwrap a link around an image that only points to the image itself.
    raw = re.sub(
        r"(?is)<a\s[^>]*href=\"[^\"]*(?:googleusercontent|bp\.blogspot|blogger)[^\"]*\"[^>]*>\s*(<img[^>]*>)\s*</a>",
        r"\1", raw)
    raw = re.sub(r"(?is)<img[^>]*>", replace_img, raw)

    # ---- Links to other old posts point to their new pages ----
    def relink(m):
        key = url_key(html.unescape(m.group(2)))
        if key in slugs:
            return f'{m.group(1)}"../{slugs[key]}/"'
        if "shreyaskousik.blogspot.com" in key:
            issues.append(f"{slug}: link to the old blog left as is: {key}")
        return m.group(0)

    raw = re.sub(r"(?i)(href=)\"(https?://(?:shreyaskousik|blogpaneer)\.blogspot\.com[^\"]*)\"", relink, raw)

    md = to_markdown(raw)
    # Italic links become markdown italics; other link attributes are dropped.
    md = re.sub(r"(\[[^\]]*\]\([^)]*\))\{style=\"font-style: italic;\"[^}]*\}", r"*\1*", md)
    md = re.sub(r"(\]\([^)]*\))\{target=\"_blank\"\}", r"\1", md)
    # A link around a local image that points back to Blogger is dropped.
    md = re.sub(r"\[(!\[[^\]]*\]\([^)/]+\)(?:\{[^}]*\})?)\]\(https://[^)]*(?:googleusercontent|blogspot)[^)]*\)(?:\{[^}]*\})?", r"\1", md)

    # One sentence per source line.
    out_lines = []
    for line in md.split("\n"):
        if (not line.strip() or line.lstrip().startswith(("#", "|", ":::", "!["))
                or line.startswith("    ")):
            out_lines.append(line)
        else:
            out_lines.extend(split_sentences(line))
    md = "\n".join(out_lines)

    desc = plain_first_sentences(md)
    nice_date = f"{date:%B} {date.day}, {date.year}"

    fm = ["---",
          f"title: {json.dumps(title, ensure_ascii=False)}",
          f"description: {json.dumps(desc, ensure_ascii=False)}",
          'author: "Shreyas Kousik"',
          f"date: {date.isoformat()}",
          "categories: [book]"]
    if images:
        fm.append(f"image: {images[0]}")
    fm += [f"blogspot-url: {url}", "---", ""]
    note = ("\n::: {.blogspot-note}\n"
            f"This post first appeared on [Shreyas Reads Books]({url}) on {nice_date}.\n"
            ":::\n")
    text = "\n".join(fm) + "\n" + md.rstrip() + "\n" + note

    if os.path.exists(post_dir):
        shutil.rmtree(post_dir)
    os.makedirs(post_dir)
    for name in images:
        shutil.copy2(os.path.join(cache, name), os.path.join(post_dir, name))
        # Keep pages light: at most 1200 px on the long side (macOS sips).
        subprocess.run(["sips", "-Z", "1200", os.path.join(post_dir, name)],
                       capture_output=True, check=False)
    with open(os.path.join(post_dir, "index.qmd"), "w") as f:
        f.write(text)

    hard_breaks = len(re.findall(r"\\$", md, re.M))
    if hard_breaks:
        issues.append(f"{slug}: {hard_breaks} line break(s) kept inside paragraphs")
    if e.get("thr$total", {}).get("$t", "0") != "0":
        issues.append(f"{slug}: had comments, which were not migrated")
    report.append((date.isoformat(), slug, len(images)))

for r in report:
    print(*r)
print(f"\n{len(report)} posts, {sum(r[2] for r in report)} images")
print("\nIssues:")
for i in issues:
    print(" -", i)
