"""노션 API 조회 전용. 키는 실행할 때마다 환경 변수나 맥 키체인에서 읽고 어디에도 출력하거나 저장하지 않는다."""
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api.notion.com/v1/"
VERSION = "2025-09-03"
SERVICE, ACCOUNT = "harco-homepage-notion", "harco"
TOKEN = "NOTION_TOKEN"  # GitHub Actions에서 쓰는 환경 변수. GitHub Secret의 키를 여기에 넣는다


class NotionError(RuntimeError):
    pass


def read_key(token=TOKEN, service=SERVICE, name="노션 키"):
    """환경 변수(token)가 있으면 그것을, 없으면 맥 키체인(service)의 값을 쓴다."""
    key = os.environ.get(token, "").strip()
    if key:
        return key
    try:
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", service, "-a", ACCOUNT, "-w"],
                           capture_output=True, text=True, timeout=120)
    except FileNotFoundError:  # 맥이 아니면 키체인이 없다
        raise NotionError(f"{name}가 없음. 환경 변수 {token}에 넣어야 함") from None
    if r.returncode or not r.stdout.strip():
        raise NotionError(f"키체인에서 {name}를 읽지 못함 (항목 {service}, 코드 {r.returncode})")
    return r.stdout.strip()


class Notion:
    def __init__(self):
        self._key = read_key()

    def __repr__(self):
        return "<Notion>"

    def call(self, path, post=None, params=()):
        """조회만 한다. POST는 조회용인 query와 search에만 쓴다."""
        if post is not None and not (path == "search" or path.endswith("/query")):
            raise NotionError("쓰기 요청은 하지 않음")
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        for attempt in range(5):
            req = urllib.request.Request(url, data=None if post is None else json.dumps(post).encode(),
                                         method="GET" if post is None else "POST",
                                         headers={"Authorization": f"Bearer {self._key}", "Notion-Version": VERSION,
                                                  "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as f:
                    return json.load(f)
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                    time.sleep(float(e.headers.get("Retry-After") or 2 ** attempt))
                    continue
                try:
                    detail = json.load(e).get("code", "")
                except ValueError:
                    detail = ""
                raise NotionError(f"노션 응답 {e.code} {detail}: {path.split('?')[0]}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 4:
                    time.sleep(2 ** attempt)
                    continue
                raise NotionError(f"노션에 연결하지 못함: {type(e).__name__}") from None

    def pages(self, path, post=None, params=()):
        cursor = None
        while True:
            if post is None:
                r = self.call(path, params=[*params, ("page_size", 100), *([("start_cursor", cursor)] if cursor else [])])
            else:
                r = self.call(path, {**post, "page_size": 100, **({"start_cursor": cursor} if cursor else {})}, params)
            yield from r["results"]
            cursor = r.get("next_cursor")
            if not r.get("has_more"):
                return


# ---------- 표와 「홈페이지 소개」를 read_notion.py가 쓰는 모양으로 바꾸기 ----------
PROJECT = "2fda9ad5-18ce-8074-b832-000b67e3cd30"
MEMBERS = "ef3bf15f-244d-49e1-8c9c-2da82ea5662a"
# 요청하는 칸은 이것뿐이다. 생일, 국가연구자번호, 슬랙 이메일은 요청하지 않는다.
MEMBER_COLUMNS = ["Name", "영문명", "홈페이지 직위", "Position", "Status",
                  "현재 소속", "소속 링크", "홈페이지 사진"]
PROJECT_COLUMNS = ["Project name", "영어 제목", "짧은 제목", "역할", "지원기관", "태그", "대표 사진",
                   "Dates", "Status", "Participants"]
INTRO = re.compile(r"홈페이지 소개(\s+\d{4})?")
HOME = "https://harco-lab.github.io"


def plain(rich):
    return "".join(t["plain_text"] for t in rich)


def rich_text(rich):
    """노션 글 -> 마크다운. 옮길 수 없는 것은 body.py가 거절하는 꺾쇠 표시로 남긴다."""
    runs = []
    for t in rich:
        a, href = t["annotations"], t.get("href")
        if t["type"] == "equation" or (t["type"] == "mention" and t["mention"]["type"] != "date"):
            return "<notion-" + t["type"] + ">"
        if a["strikethrough"] or a["underline"]:
            return "<notion-" + ("strikethrough>" if a["strikethrough"] else "underline>")
        if href and not re.match(r"(https?://|mailto:)[^\s()<>]+$", href):
            return "<notion-link>"
        style = (a["bold"], a["italic"], a["code"], href)
        if runs and runs[-1][0] == style:
            runs[-1][1] += t["plain_text"]
        else:
            runs.append([style, t["plain_text"]])
    out = ""
    for (bold, italic, code, href), s in runs:
        core = s.strip()
        if not core:
            out += s
            continue
        left, right = s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]
        if code:
            if "`" in core:
                return "<notion-code>"
            core = f"`{core}`"
        else:
            core = re.sub(r"([\\`*_\[\]<>|]|\{(?=:))", r"\\\1", core)
        if href:
            core = f"[{core}]({href})"
        core = ("**" if bold else "") + ("*" if italic else "") + core + ("*" if italic else "") + ("**" if bold else "")
        out += left + core + right
    # 줄 첫머리의 글자가 제목이나 목록 기호로 읽히지 않게 한다.
    out = re.sub(r"\s*\n\s*", "<br />", out.strip())
    out = re.sub(r"^([#+-])", r"\\\1", out)
    return re.sub(r"^(\d+)([.)])", r"\1\\\2", out)


def image(b):
    f = b["image"]
    url = f["external"]["url"] if f["type"] == "external" else "노션에_직접_올린_그림"
    return f"![{rich_text(f['caption'])}]({url})"


def markdown(notion, parent, depth=0):
    """블록들 -> 줄 목록."""
    out = []
    for b in notion.pages(f"blocks/{parent}/children"):
        kind, inner = b["type"], b[b["type"]]
        head = re.fullmatch(r"heading_(\d)", kind)
        if kind in ("bulleted_list_item", "numbered_list_item"):
            text = rich_text(inner["rich_text"])
            out.append("    " * depth + ("- " if kind[0] == "b" else "1. ") + text)
            if b["has_children"]:
                out += markdown(notion, b["id"], depth + 1)
        elif depth:
            out.append(f"<{kind.replace('_', '-')}>")  # 목록 안에는 목록만 옮길 수 있다
        elif kind == "divider":
            out += ["", "---", ""]
        elif kind == "image":
            out += ["", image(b), ""]
        elif kind == "column_list":
            out += ["", "<columns>"]
            for c in notion.pages(f"blocks/{b['id']}/children"):
                out.append("<column>")
                for x in notion.pages(f"blocks/{c['id']}/children"):
                    if x["type"] == "image":
                        out.append(image(x))
                    elif x["type"] != "paragraph" or plain(x["paragraph"]["rich_text"]).strip():
                        out.append(f"<{x['type'].replace('_', '-')}>")
                out.append("</column>")
            out += ["</columns>", ""]
        elif (head or kind == "paragraph") and not b["has_children"]:
            out += ["", ("#" * int(head.group(1)) + " " if head else "") + rich_text(inner["rich_text"]), ""]
        else:
            out += ["", f"<{kind.replace('_', '-')}>", ""]
    return out


def rows(notion, source, columns, where=None):
    found = notion.call("data_sources/" + source)["properties"]
    missing = [c for c in columns if c not in found]
    if missing:
        raise NotionError(f"노션 표에서 칸을 찾지 못함: {', '.join(missing)}")
    params = [("filter_properties[]", found[c]["id"]) for c in columns]
    got = [r for r in notion.pages(f"data_sources/{source}/query", {"filter": where} if where else {}, params)
           if not (r.get("in_trash") or r.get("archived"))]
    if not got:
        raise NotionError("노션 표에서 읽은 줄이 없음. 키의 접근 권한을 확인")
    return got


def intros_of(notion, page_id):
    """페이지의 「홈페이지 소개」 토글들. 하위 페이지와 다른 토글은 열지 않는다."""
    intros = []
    for b in notion.pages(f"blocks/{page_id}/children"):
        if b["type"].startswith("heading_") or b["type"] == "toggle":
            label = plain(b[b["type"]]["rich_text"]).strip()
            if INTRO.fullmatch(label):  # 이 토글 안만 읽고 나머지 페이지 내용은 쓰지 않는다
                intros.append({"label": label, "text": "\n".join(markdown(notion, b["id"])) if b["has_children"] else ""})
    return intros


def photos_of(files):
    # key는 서명을 뺀 주소다. 노션에서 사진을 갈아 끼우면 달라진다.
    return [{"name": f["name"], "url": f["file"]["url"], "key": urllib.parse.urlparse(f["file"]["url"]).path}
            if f["type"] == "file" else {"name": f["name"], "url": None, "key": None} for f in files]


def member(notion, page):
    q = page["properties"]
    position = (q["홈페이지 직위"]["select"] or {}).get("name")
    return {"id": page["id"], "name_ko": plain(q["Name"]["title"]), "name_en": plain(q["영문명"]["rich_text"]),
            "position": position, "lab_position": (q["Position"]["select"] or {}).get("name"),
            "status": (q["Status"]["status"] or {}).get("name"),
            "affiliation": plain(q["현재 소속"]["rich_text"]), "affiliation_url": q["소속 링크"]["url"],
            "photos": photos_of(q["홈페이지 사진"]["files"]),
            "intros": [] if position == "표시 안 함" else intros_of(notion, page["id"])}


def project(notion, page):
    q = page["properties"]
    people = q["Participants"]["relation"]
    if q["Participants"].get("has_more"):
        people = [x["relation"] for x in notion.pages(f"pages/{page['id']}/properties/{q['Participants']['id']}")]
    dates = q["Dates"]["date"] or {}
    return {"id": page["id"], "title_ko": plain(q["Project name"]["title"]), "status": (q["Status"]["status"] or {}).get("name"),
            "start": (dates.get("start") or "")[:10], "end": (dates.get("end") or "")[:10],
            "title_en": plain(q["영어 제목"]["rich_text"]), "mintitle": plain(q["짧은 제목"]["rich_text"]),
            "role": (q["역할"]["select"] or {}).get("name"), "funder": plain(q["지원기관"]["rich_text"]),
            "tags": plain(q["태그"]["rich_text"]), "participants": [p["id"] for p in people],
            "intros": intros_of(notion, page["id"]), "photos": photos_of(q["대표 사진"]["files"])}


def switched_off(notion):
    """「홈페이지 공개」가 꺼진 과제의 id. 다른 칸은 요청하지 않는다. 지운 줄은 들어가지 않는다."""
    column = notion.call("data_sources/" + PROJECT)["properties"]["홈페이지 공개"]["id"]
    return [r["id"] for r in notion.pages(f"data_sources/{PROJECT}/query", {"filter": {"property": "홈페이지 공개", "checkbox": {"equals": False}}},
                                          [("filter_properties[]", column)]) if not (r.get("in_trash") or r.get("archived"))]


def fetch_all():
    notion = Notion()
    people = rows(notion, MEMBERS, MEMBER_COLUMNS)
    pages = rows(notion, PROJECT, PROJECT_COLUMNS, {"property": "홈페이지 공개", "checkbox": {"equals": True}})
    off = switched_off(notion)
    with ThreadPoolExecutor(4) as pool:
        members = list(pool.map(lambda p: member(notion, p), people))
        projects = list(pool.map(lambda p: project(notion, p), pages))
    return {"members": members, "projects": projects, "off": off}


def download(url):
    """대표 사진 내려받기. 노션이 준 임시 주소라 키를 붙이지 않는다."""
    try:
        with urllib.request.urlopen(url, timeout=60) as f:
            return f.read()
    except (urllib.error.URLError, TimeoutError) as e:
        raise NotionError(f"대표 사진을 내려받지 못함: {type(e).__name__}") from None
