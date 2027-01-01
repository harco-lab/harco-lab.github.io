"""과제 소개 본문: 노션 글과 홈페이지 글을 뜻으로 비교하고, 다른 블록만 고친다.

블록 = (종류, 내용...). 빈 줄, 들여쓰기 폭, 목록 기호(-, *), 줄바꿈, 역슬래시 차이는 비교에서 빠진다.
  ("h", 단계, 글) ("hr",) ("p", 글) ("li", 깊이, 번호목록?, 글) ("img", 경로, 설명) ("cols", (img, img))
홈페이지 글의 「Funding」부터 아래는 노션에 없으므로 보지도 고치지도 않는다.
"""
import difflib
import re

HOME = "https://harco-lab.github.io"
FIGURE = r"\{%\s*include figure\.html\b(?:\"[^\"]*\"|'[^']*'|[^%\"'])*%\}"
COLS = r"(?:\{%\s*capture (\w+)\s*%\}\s*" + FIGURE + r"\s*\{%\s*endcapture\s*%\}\s*){2}\{%\s*include two-col\.html[^%]*%\}"
SITE_IMAGE = re.compile(rf"(?P<cols>{COLS})|(?P<fig>{FIGURE})")
LI = re.compile(r"([ \t]*)([-*+]|\d+[.)])([ \t]+)(\S.*)$")
HR = re.compile(r"[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$")
HEAD = re.compile(r"(#{1,6})[ \t]+(.*?)[ \t]*$")
NOTION_IMAGE = re.compile(r"!\[(.*)\]\(([^()\s]+)\)$")


class Unsupported(ValueError):
    """홈페이지로 옮길 줄 모르는 노션 내용. 짐작하지 않고 사람에게 알린다."""


def key(block):
    """비교용 모양: 글에서 역슬래시와 공백 차이를 없앤다."""
    if isinstance(block, tuple):
        return tuple(key(x) for x in block)
    if isinstance(block, str):
        block = re.sub(r"<br ?/?>", " ", block)  # 문단 안 줄바꿈은 빈칸과 같게 본다
        return re.sub(r"\s+", " ", re.sub(r"\\([^\w\s]|_)", r"\1", block)).strip()
    return block


# ---------- 홈페이지 글 ----------
def figure(text):
    attrs = {k: a or b for k, a, b in re.findall(r"([\w-]+)=(?:\"([^\"]*)\"|'([^']*)')", text)}
    return ("img", attrs["image"], attrs.get("caption", "").replace("&quot;", '"')), attrs


def parse_lines(text, base, blocks):
    """그림을 뺀 보통 마크다운 줄. blocks에 (블록, 시작, 끝)을 더한다."""
    pos, stack, para = base, [], None
    for line in text.splitlines(True):
        start, raw = pos, line.rstrip("\r\n")
        pos += len(line)
        end = start + len(raw)
        if not raw.strip():
            para = None
            continue
        m = LI.match(raw)
        if HR.match(raw):
            blocks.append((("hr",), start, end))
            stack, para = [], None
        elif HEAD.match(raw):
            h = HEAD.match(raw)
            blocks.append((("h", len(h.group(1)), h.group(2)), start, end))
            stack, para = [], None
        elif m:  # 홈페이지의 마크다운(GFM)은 문단 바로 아래 목록도 목록으로 읽는다
            indent = len(m.group(1).expandtabs(4))
            while stack and indent < stack[-1]:
                stack.pop()
            if not stack or indent > stack[-1]:
                stack.append(indent)
            blocks.append((("li", len(stack) - 1, m.group(2)[0].isdigit(), m.group(4)), start, end))
            para = "li"
        elif para:
            b, s, _ = blocks[-1]
            blocks[-1] = (b[:-1] + (b[-1] + " " + raw.strip(),), s, end)
        else:
            blocks.append((("p", raw.strip()), start, end))
            stack, para = [], "p"


def parse_site(text):
    """본문 -> ([(블록, 시작, 끝)], {그림 경로: 너비})"""
    stop = re.search(r"(?m)^#{1,6}[ \t]+Funding[ \t]*$", text)
    region = text[:stop.start()] if stop else text
    blocks, widths, pos = [], {}, 0
    for m in SITE_IMAGE.finditer(region):
        parse_lines(region[pos:m.start()], pos, blocks)
        figs = [figure(f) for f in re.findall(FIGURE, m.group())]
        widths.update({b[1]: a["width"] for b, a in figs if "width" in a})
        blocks.append((figs[0][0] if m.group("fig") else ("cols", tuple(b for b, _ in figs)), m.start(), m.end()))
        pos = m.end()
    parse_lines(region[pos:], pos, blocks)
    if stop:  # Funding 앞 구분선은 Funding에 딸린 것
        while blocks and blocks[-1][0] == ("hr",):
            blocks.pop()
    return blocks, widths


# ---------- 노션 글 ----------
def notion_inline(s):
    s = re.sub(r"</?b>", "**", s)
    s = re.sub(r"</?i>", "*", s)
    if re.search(r"</?[a-zA-Z][^>]*>", s.replace("<br />", "")):
        raise Unsupported(f"옮길 수 없는 서식: {s[:60]}")
    s = s.replace(f"]({HOME}/members/", "](/members/")
    s = re.sub(r"\\([$~])", r"\1", s)
    return s.replace("{{", "&#123;&#123;").replace("{%", "&#123;%").strip()


def notion_image(line):
    m = NOTION_IMAGE.match(line)
    if not m:
        raise Unsupported(f"그림을 읽지 못함: {line[:60]}")
    if not re.fullmatch(re.escape(HOME) + r"/images/[\w./-]+", m.group(2)) or ".." in m.group(2):
        raise Unsupported(f"홈페이지 저장소에 없는 그림: {m.group(2)[:80]}")
    return ("img", m.group(2)[len(HOME) + 1:], notion_inline(m.group(1)))


def parse_notion(text):
    blocks, buf, cols = [], [], None

    def flush():
        got = []
        parse_lines("".join(buf), 0, got)
        blocks.extend(b if b[0] in ("hr",) else b[:-1] + (notion_inline(b[-1]),) for b, _, _ in got)
        buf.clear()

    for line in text.splitlines(True):
        s = line.strip()
        if s in ("<p />", "<p/>"):
            buf.append("\n")
        elif s == "<columns>":
            flush()
            cols = []
        elif s == "</columns>":
            if cols is None or len(cols) != 2:
                raise Unsupported("나란한 그림은 두 개만 옮길 수 있음")
            blocks.append(("cols", tuple(cols)))
            cols = None
        elif s in ("<column>", "</column>"):
            continue
        elif cols is not None:
            if s:
                cols.append(notion_image(s))
        elif s.startswith("!["):
            flush()
            blocks.append(notion_image(s))
        elif re.match(r"</?[a-z][\w-]*(\s|/?>)", s) and not re.match(r"</?[bi]>|<br />", s):
            raise Unsupported(f"옮길 수 없는 노션 블록: {s[:60]}")
        else:
            buf.append(line)
    if cols is not None:
        raise Unsupported("<columns>가 닫히지 않음")
    flush()
    return blocks


def split_meta(blocks):
    """연차별 소개 맨 위의 「영어 제목: ...」 목록을 떼어 낸다."""
    meta, i = {}, 0
    while i < len(blocks) and blocks[i][0] == "li":
        m = re.match(r"(영어 제목|짧은 제목|기간|역할|태그)\s*:\s*(.*)$", blocks[i][3])
        if not m:
            break
        meta[m.group(1)] = m.group(2)
        i += 1
    return meta, blocks[i:]


# ---------- 쓰기 ----------
def render_figure(img, widths):
    out = ["{%", "  include figure.html", f'  image="{img[1]}"']
    if img[2]:
        out.append('  caption="' + img[2].replace('"', "&quot;").replace("%}", "%&#125;") + '"')
    if img[1] in widths:
        out.append(f'  width="{widths[img[1]]}"')
    return "\n".join(out + ["%}"])


def render(block, widths=(), prefix=None, number=1):
    kind = block[0]
    if kind == "h":
        return "#" * block[1] + " " + block[2]
    if kind == "hr":
        return "***"
    if kind == "p":
        return block[1]
    if kind == "li":
        return (prefix if prefix is not None else "   " * block[1] + (f"{number}. " if block[2] else "- ")) + block[3]
    if kind == "img":
        return render_figure(block, widths)
    parts = [f"{{% capture col{i} %}}\n{render_figure(b, widths)}\n{{% endcapture %}}" for i, b in enumerate(block[1], 1)]
    return "\n".join(parts + ["{% include two-col.html col1=col1 col2=col2 %}"])


def gap(a, b):
    """두 블록 사이. 같은 목록은 붙이고, 제목 바로 뒤는 한 줄, 나머지는 빈 줄."""
    return "\n" if a[0] == "h" or (a[0] == b[0] == "li") else "\n\n"


def render_all(blocks, widths=()):
    out, count = "", {}
    for i, b in enumerate(blocks):
        if b[0] == "li":
            count = {d: n for d, n in count.items() if d <= b[1]}
            count[b[1]] = count.get(b[1], 0) + 1
        else:
            count = {}
        out += (gap(blocks[i - 1], b) if i else "") + render(b, widths, number=count.get(b[1], 1) if b[0] == "li" else 1)
    return out


def merge(site_text, want):
    """홈페이지 본문에서 노션과 다른 블록만 바꾼 글을 돌려준다. 같으면 받은 글을 그대로 돌려준다."""
    have, widths = parse_site(site_text)
    a, b = [key(x[0]) for x in have], [key(x) for x in want]
    if a == b:
        return site_text
    if not have:
        rest = site_text.strip()  # 비어 있던 글이다. Funding이 있으면 그 앞에 넣는다
        return render_all(want) + "\n" + (f"\n***\n\n{rest}\n" if rest else "")

    def prefix(i, block):
        """둘레의 같은 깊이 목록 줄에서 들여쓰기와 기호를 빌린다."""
        for step in (range(i, -1, -1), range(i + 1, len(have))):
            for j in step:
                if j >= len(have) or have[j][0][0] != "li":
                    break
                if have[j][0][1:3] == block[1:3]:
                    m = LI.match(site_text[have[j][1]:have[j][2]].splitlines()[0])
                    return m.group(1) + m.group(2) + m.group(3)
        return None

    items = []  # (블록, 글, 원래 몇 번째 블록이었는지)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            items += [(have[i][0], site_text[have[i][1]:have[i][2]], i) for i in range(i1, i2)]
            continue
        paired = i2 - i1 == j2 - j1  # 같은 수가 바뀌었으면 제자리 고침
        for n, blk in enumerate(want[j1:j2]):
            at = i1 + n if paired else min(i1, len(have) - 1)
            if paired and key(have[at][0]) == key(blk):
                items.append((blk, site_text[have[at][1]:have[at][2]], at))
                continue
            p = None
            if blk[0] == "li":
                p = prefix(at, blk) or (prefix(i1 - 1, blk) if i1 else None)
            items.append((blk, render(blk, widths, p), at if paired else None))
    out = site_text[:have[0][1]]
    for n, (blk, text, i) in enumerate(items):
        if n:
            before, _, h = items[n - 1]
            sep = gap(before, blk)
            if h is not None and i == h + 1:  # 원래 이웃이면 원래 간격을 지킨다
                raw = site_text[have[h][2]:have[i][1]]
                kept = before[0] == have[h][0][0] and blk[0] == have[i][0][0]
                sep = raw if kept or raw.count("\n") >= sep.count("\n") else sep
            out += sep
        out += text
    out += site_text[have[-1][2]:]
    if [key(x[0]) for x in parse_site(out)[0]] != b:
        raise Unsupported("고친 글을 다시 읽었을 때 노션과 달라서 고치지 않음")
    return out
