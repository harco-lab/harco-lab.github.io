"""노션 -> 연구실 홈페이지 파일 맞추기. 노션은 읽기만 하고, git과 슬랙은 쓰지 않는다.

  python3 sync.py pair          첫 짝을 이름으로 찾아 보여 준다
  python3 sync.py pair --write  그 짝을 mapping.json에 저장한다(이미 있으면 멈춘다)
  (평소에는 run.py를 쓴다. --input 사본.json을 주면 노션 대신 사본을 읽는다)
  python3 sync.py sync          바꿀 내용만 보여 준다
  python3 sync.py sync --apply  파일과 mapping.json을 실제로 고친다

파일은 지우거나 이름을 바꾸지 않는다. 짝은 mapping.json만 보고 정한다.
과제 본문은 노션 「홈페이지 소개」와 뜻으로 비교해 다른 블록만 고친다(body.py).
지난 동기화 뒤에 홈페이지 파일을 직접 고쳤으면 덮어쓰지 않고 알린다.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
from pathlib import Path

import yaml

import body
import notion_api
import photo
import read_notion

HERE = Path(__file__).resolve().parent
TIERS = {"교수": "pi", "연구교수": "research_professor", "박사후연구원": "postdoc",
         "박사과정": "phd", "석사과정": "master", "학부연구생": "undergrad", "졸업생": "alumni"}
HIDDEN = "표시 안 함"
LEFT = "Ex-employee"  # Members의 Status가 이 값이면 「홈페이지 직위」와 상관없이 졸업생
# 「홈페이지 직위」가 빈칸일 때 쓰는 Position. 여기 없는 값(석박사통합과정, 연구지원 등)은 짐작하지 않고 알린다.
NEWCOMER = "To onboard"  # 아직 합류 전이라 새 파일을 만들지 않는 Status
POSITIONS = {**{p: p for p in ("교수", "연구교수", "박사후연구원", "박사과정", "석사과정")}, "학부연구원": "학부연구생"}
GROUPS = {"수행중": "ongoing", "과제종료": "past"}
# 사진 아래에 보이는 직위 문구. 졸업생은 재학 때 문구를 그대로 두는 것이 지금 홈페이지의 방식이다.
DESCRIPTIONS = {"postdoc": "Post-doc Researcher", "phd": "Ph.D. Researcher",
                "master": "M.S. Researcher", "undergrad": "B.S. Researcher"}
# 노션 「지원기관」 -> (fund 칸, 로고 파일, 링크). 지금 있는 과제 글에서 옮긴 값이다.
FUNDERS = {
    "한국연구재단": ("NRF", "nrf.png", "https://www.nrf.re.kr/index"),
    "산림청": ("Korea Forest Service", "korea_forest_service.png", "https://www.forest.go.kr"),
    "국립재활원": ("National Rehabilitation Center", "national_rehabilitation_center.png", "https://www.nrc.go.kr/nrc/main.do"),
    "현대모비스": ("Hyundai Mobis", "hyundai_mobis.png", "https://www.mobis.co.kr/kr/index.do"),
    "ETRI": ("Electronics and Telecommunications Research Institute (ETRI)", "etri.png", "https://www.etri.re.kr/intro.html"),
    "한국보건산업진흥원": ("KHIDI", "khidi.png", "https://www.khidi.or.kr/kps"),
    "정보통신기획평가원": ("IITP", "iitp.png", "https://www.iitp.kr/main.it"),
    "대구경북과학기술원": ("DGIST", "dgist.png", "https://www.dgist.ac.kr/kr/"),
    "콜리테크놀로지": ("Collie Technologies Inc.", "collie_technologies.jpg", "https://www.colliegolf.com/"),
    "한국산업기술기획평가원": ("KEIT", "keit.png", "https://www.keit.re.kr"),
    "한국산업단지공단": ("KICOX", "kicox.png", "https://www.kicox.or.kr"),
}
UNIVERSITY_LOGO = "hanyang_erica_iucf.png"  # 일부 과제의 Funding에 지원기관 로고와 나란히 있다
# 구성원 「홈페이지 소개」 맨 위 링크 목록의 이름 -> links 칸
LINKS = {"이메일": "email", "Google Scholar": "google-scholar", "GitHub": "github", "홈페이지": "home-page",
         "LinkedIn": "linkedin", "CV": "cv", "블로그": "blog"}
UNFINISHED = re.compile(r"\[\s*작성\s*\]")  # 노션 새 과제 템플릿에서 아직 안 채운 줄의 첫머리
GUIDE = "# 노션에서 빈칸을 다 채우면 published: false 줄이 빠지고 공개된다."
AFFILIATION = re.compile(r"(?m)^#{1,6}[ \t].*Current Affiliation[ \t]*:.*$")
FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?\r?\n)---[ \t]*(?:\r?\n|\Z)", re.S)


# ---------- 파일 읽기와 고치기 ----------
def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode("utf-8"))
    if path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)  # 원래 파일 권한을 지킨다
    os.replace(tmp, path)


def front(text):
    m = FRONT.match(text)
    return (yaml.safe_load(m.group(1)) or {}) if m else None


def scalar(value):
    try:
        if yaml.safe_load(f"k: {value}") == {"k": value}:
            return value
    except yaml.YAMLError:
        pass
    return json.dumps(value, ensure_ascii=False)


def set_field(text, key, value):
    """앞머리의 한 줄만 바꾼다. 나머지 글자는 그대로 둔다."""
    m = FRONT.match(text)
    new, n = re.subn(rf"(?m)^{key}[ \t]*:[^\r\n]*", lambda _: f"{key}: {scalar(value)}", m.group(1))
    if n > 1:
        raise ValueError(f"{key} 줄이 {n}개입니다")
    if n == 0:
        new += f"{key}: {scalar(value)}\n"
    text = text[:m.start(1)] + new + text[m.end(1):]
    return filled(text, key) if value else text


def filled(text, item):
    """머리말의 「# 비어 있음: ...」 목록에서 채운 칸을 뺀다."""
    m = FRONT.match(text)

    def drop(x):
        left = [i for i in x.group(1).split(", ") if i.split("(")[0] != item]
        return f"# 비어 있음: {', '.join(left)}\n" if left else ""

    return text[:m.start(1)] + re.sub(r"(?m)^# 비어 있음: (.*)\n", drop, m.group(1)) + text[m.end(1):]


def is_public(text):
    return (front(text) or {}).get("published") is not False


def set_public(text, public):
    """published 줄만 넣거나 뺀다. 공개할 때는 초안에 적어 둔 안내 줄도 뺀다."""
    m = FRONT.match(text)
    head = re.sub(r"(?m)^published[ \t]*:[^\n]*\n", "", m.group(1))
    if public:
        head = re.sub(r"(?m)^# (?:노션 과제: |비어 있음: |빈칸을 다 채운 뒤 published|노션에서 빈칸을 다 채우면 published)[^\n]*\n", "", head)
    else:
        head = "published: false\n" + head
    return text[:m.start(1)] + head + text[m.end(1):]


def hollow(blocks):
    """내용 없이 제목만 있는 부분의 제목들."""
    return [b[2] for b, n in zip(blocks, [*blocks[1:], ("hr",)]) if b[0] == "h" and (n[0] == "hr" or (n[0] == "h" and n[1] <= b[1]))]


def set_links(text, put, drop=()):
    """links 아래 줄만 더하고 고치고 뺀다."""
    m = FRONT.match(text)
    b = re.search(r"(?m)^links[ \t]*:[^\n]*\n(?:(?:[ \t]+[^\n]*|#[^\n]*|)\n)*?(?=[^\s#]|\Z)", m.group(1))
    if not b:
        raise ValueError("links 칸을 찾지 못함")
    lines = b.group().split("\n")[:-1]
    for key in drop:
        lines = [x for x in lines if not re.match(rf"[ \t]+{key}[ \t]*:", x)]
    for key, value in put.items():
        line = f"  {key}: {scalar(value)}"
        at = [i for i, x in enumerate(lines) if re.match(rf"[ \t]+{key}[ \t]*:", x)]
        if at:
            lines[at[0]] = line
        else:
            last = max(i for i, x in enumerate(lines) if i == 0 or re.match(r"[ \t]+[\w-]+[ \t]*:", x))
            lines.insert(last + 1, line)
    front_text = m.group(1)[:b.start()] + "\n".join(lines) + "\n" + m.group(1)[b.end():]
    text = text[:m.start(1)] + front_text + text[m.end(1):]
    return filled(text, "links") if put else text


def member_intro(text):
    """구성원 「홈페이지 소개」 -> (링크, 본문 블록)."""
    blocks, links = body.parse_notion(text), {}
    names = {k.lower(): v for k, v in LINKS.items()}
    while blocks and blocks[0][0] == "li":
        m = re.match(r"([^:\[]+?)\s*:\s*(.*)$", blocks[0][3])
        if not m or m.group(1).lower() not in names:
            break
        value = m.group(2).strip()
        a = re.fullmatch(r"\[(.*)\]\((.*)\)", value)
        if a:  # 글자가 주소나 이메일이면 글자를, 아니면 걸린 주소를 쓴다
            shown = body.key(a.group(1))
            value = shown if re.match(r"https?://|[^\s@]+@[^\s@]+$", shown) else a.group(2).removeprefix("mailto:")
        if value:
            links[names[m.group(1).lower()]] = body.key(value)
        blocks.pop(0)
    return links, blocks


def affiliation_line(r):
    name = re.sub(r"([\[\]*_<>|])", r"\\\1", words(r["affiliation"]))
    url = words(r["affiliation_url"]).replace(" ", "%20").replace("(", "%28").replace(")", "%29")
    return ('#### **<i class="fas fa-paper-plane"></i> Current Affiliation : ' + (f"[{name}]({url})" if url else name) + "**")


def set_affiliation(text, r):
    start = FRONT.match(text).end()
    head, content = text[:start], text[start:]
    if AFFILIATION.search(content):
        return head + AFFILIATION.sub(lambda _: affiliation_line(r), content, count=1)
    return head + affiliation_line(r) + "\n\n" + content.lstrip("\n")


def short_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def set_tags(text, tags):
    m = FRONT.match(text)
    block = "tags:\n" + "".join(f"  - {scalar(t)}\n" for t in tags)
    new, n = re.subn(r"(?m)^tags[ \t]*:[^\r\n]*\r?\n(?:[ \t]+-[^\r\n]*\r?\n)*", lambda _: block, m.group(1))
    if n != 1:
        raise ValueError(f"tags 줄이 {n}개입니다")
    return text[:m.start(1)] + new + text[m.end(1):]


def words(value):
    return " ".join(str(value or "").split())


def split_tags(value):
    return [t.strip() for t in (value or "").split(",") if t.strip()]


def unfinished(r):
    """「홈페이지 소개」에 「[작성]」이 남아 있는지. 노션 글에서는 대괄호 앞에 역슬래시가, 둘레에 굵게 표시가 붙을 수 있다."""
    return any(UNFINISHED.search(re.sub(r"[\\*]", "", i["text"])) for i in r["intros"])


def funders(value):
    """노션 「지원기관」(쉼표로 여럿 가능) -> [(fund 칸, 로고, 링크)]. 모르는 기관은 적힌 이름만 쓴다."""
    known = {}
    for name, info in FUNDERS.items():
        for alias in (name, info[0]):
            known[alias.casefold()] = info
    return [known.get(v.casefold(), (v, "", "")) for v in split_tags(value)]


def feature(logo, link):
    return f"{{%\n  include feature.html\n  image=\"images/project/funders/{logo}\"\n  link='{link}'\n%}}"


def no_logo(found, site):
    return [f[0] for f in found if not f[1] or not (site / "images/project/funders" / f[1]).is_file()]


def funding_state(notion, now, lost):
    """짝 표에 적을 지원기관 기준값. waiting은 로고 파일이 없어 로고 없이 둔 기관이다."""
    return {"notion": notion, "site": now, **({"waiting": lost} if lost else {})}


def set_funding(text, found, site, arrived=False):
    """fund 칸과 Funding 로고를 바꾼다. arrived는 없던 로고 파일이 생긴 때. (새 글, 로고를 못 바꾼 이유)"""
    text = set_field(text, "fund", ", ".join(f[0] for f in found))
    lost = no_logo(found, site)
    if set(lost) - {info[0] for info in FUNDERS.values()}:
        return text, f"{', '.join(lost)}에 맞는 로고 파일이 없어 로고는 그대로 둠"
    m = re.search(r"(?m)^#{1,6}[ \t]+Funding[ \t]*$", text)
    logos = [feature(f[1], f[2]) for f in found if f[0] not in lost]
    why = f"{', '.join(lost)} 로고 파일이 없어 로고 없이 둠" if lost else None
    if not m and not logos:
        return text, why
    if not m:
        content = text[FRONT.match(text).end():].strip()
        return text.rstrip("\n") + ("\n\n***\n\n" if content else "\n") + "#### Funding\n" + "\n".join(logos) + "\n", why
    old = [x for x in re.finditer(r"\{%\s*include feature\.html[^%]*%\}", text[m.end():]) if UNIVERSITY_LOGO not in x.group()]
    if old and (lost or arrived):  # 다른 기관의 로고를 남기지 않는다. 남는 것이 없으면 Funding 제목도 뺀다
        tail = text[m.end():]
        for n, x in reversed(list(enumerate(old))):
            tail = tail[:x.start()] + ("\n".join(logos) if n == 0 else "") + tail[x.end():]
        if not tail.strip() and not logos:
            return re.sub(r"\n+\*\*\*[ \t]*\Z", "", text[:m.start()].rstrip()) + "\n", why
        return text[:m.end()] + tail, why
    if len(old) != len(logos):
        return text, f"지금 로고는 {len(old)}개, 노션 지원기관은 {len(logos)}개라 로고는 그대로 둠"
    tail = text[m.end():]
    for x, logo in reversed(list(zip(old, logos))):
        tail = tail[:x.start()] + logo + tail[x.end():]
    return text[:m.end()] + tail, None


def position_of(r):
    """홈페이지에 보일 직위: 표시 안 함 > Ex-employee는 졸업생 > 「홈페이지 직위」 > Position. 정할 수 없으면 None."""
    if r["position"] == HIDDEN:
        return HIDDEN
    if r["status"] == LEFT:
        return "졸업생"
    return r["position"] or POSITIONS.get(r["lab_position"])


def fingerprint(text):
    """노션이 관리하는 내용의 지문. 이메일, 사진, 그림 너비, Funding을 고쳐도 바뀌지 않는다."""
    m = FRONT.match(text)
    if not m:
        return None
    meta = front(text)
    managed = [words(meta.get(k)) for k in ("name", "tier", "description", "title", "mintitle", "role", "group")]
    managed.append([str(t) for t in meta.get("tags") or []])
    if "group" in meta:
        managed.append([body.key(b[0]) for b in body.parse_site(text[m.end():])[0]])
    return hashlib.sha256(json.dumps(managed, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------- 짝 ----------
def site_files(site):
    members = {p.stem: p for p in sorted((site / "_members").glob("*.md"))}
    projects = {}
    for p in sorted((site / "_posts/project").glob("*.md")):
        projects[re.sub(r"^\d{4}-\d\d-\d\d-", "", p.stem)] = p
    return {"members": members, "projects": projects}


def letters(name):
    return re.sub(r"[^a-z]", "", (name or "").lower())


def pair(data, site):
    files = site_files(site)
    names = {}
    for slug, path in files["members"].items():
        meta = front(read(path))
        if meta:
            names.setdefault(letters(meta.get("name")), []).append(slug)
    mapping, lines, used = {"members": {}, "projects": {}}, [], set()
    for r in data["members"]:
        if r["position"] == HIDDEN:
            lines.append(f"  건너뜀  {r['name_ko']}: 표시 안 함")
            continue
        if r["homepage_file"]:
            found, how = [r["homepage_file"]], "적어 준 파일 이름"
        else:
            found = names.get(letters(r["name_en"]), []) if r["name_en"] else []
            how = "영문 이름"
        found = [s for s in found if s in files["members"] and s not in used]
        if len(found) != 1:
            lines.append(f"  짝 없음 {r['name_ko']} ({r['name_en'] or '영문명 빈칸'})")
            continue
        used.add(found[0])
        mapping["members"][r["id"]] = {"name_ko": r["name_ko"], "name_en": r["name_en"], "file": found[0]}
        lines.append(f"  짝      {r['name_ko']} ({r['name_en'] or '영문명 빈칸'}) -> {found[0]}  [{how}]")
    for r in data["projects"]:
        good = [s for s in r["homepage_files"] if s in files["projects"]]
        if not good or len(good) != len(r["homepage_files"]):
            lines.append(f"  짝 없음 {r['title_ko']}" + (f" (없는 파일: {set(r['homepage_files']) - set(good)})" if r["homepage_files"] else ""))
            continue
        mapping["projects"][r["id"]] = {"title_ko": r["title_ko"], "files": good}
        lines.append(f"  짝      {r['title_ko']} -> {', '.join(good)}")
    return mapping, lines


# ---------- 계획 ----------
def member_slug(name_en):
    """Gil Dong Hong -> gildong_hong (CONVENTIONS.md: firstname_lastname)"""
    if not name_en or not name_en.isascii():
        return None
    words = [w for w in (re.sub(r"[^a-z]", "", w) for w in name_en.lower().split()) if w]
    return "".join(words[:-1]) + "_" + words[-1] if len(words) >= 2 else None


def description_for(r, tier):
    """표준 직위 문구. 졸업생은 Position(마지막 과정이나 직책)이 정한다."""
    return DESCRIPTIONS.get(TIERS.get(POSITIONS.get(r["lab_position"])) if tier == "alumni" else tier, "")


def new_member(r, tier):
    empty = ["image(사진)", "links(이메일 등)", "본문"] + ([] if description_for(r, tier) else ["description(직위 문구)"])
    return (f"---\n# 비어 있음: {', '.join(empty)}\nname: {scalar(r['name_en'])}\nimage:\n"
            f"description: {description_for(r, tier)}".rstrip() + f"\naliases:\nlinks:\ntier: {tier}\n---\n"), empty


def new_draft(r, group, image=""):
    empty = ["title(영어 제목)", *([] if r["mintitle"] else ["mintitle(짧은 영어 제목)"]), *([] if image else ["image(사진)"]), "tags", "fund(지원 기관)", "role(역할)", "본문"]
    empty += [f"date_{k}" for k in ("start", "end") if not r[k]]
    title = " ".join(r["title_ko"].split())
    return (f"---\n# 노션 과제: {title}\n# 비어 있음: {', '.join(empty)}\n"
            f"{GUIDE}\npublished: false\n"
            f"title:\nmintitle: {scalar(words(r['mintitle'])) if r['mintitle'] else ''}".rstrip() + f"\nimage: {image}".rstrip() + f"\ngroup: {group}\ntags:\nfund:\n"
            f"date_start: {r['start'] or ''}".rstrip() + f"\ndate_end: {r['end'] or ''}".rstrip() + "\nrole:\n---\n"), empty


def missing_images(want, site):
    images = [b[1] for x in want for b in (x[1] if x[0] == "cols" else [x]) if b[0] == "img"]
    return [i for i in images if not (site / i).is_file()]


def with_people(want, r, mapping, files):
    """소개에 참여 연구원 부분이 없으면 노션 Participants로 만든다. (블록, 빈칸 목록)"""
    if any(b[0] == "h" and b[2] == "Participating Researchers" for b in want):
        return want, []
    slugs = [mapping["members"][i]["file"] for i in r["participants"] if i in mapping["members"]]
    slugs = [s for s in slugs if s in files["members"]]
    people = [("li", 0, False, f"[{words(front(read(files['members'][s])).get('name'))}](/members/{s})") for s in slugs]
    empty = [] if people and len(people) == len(r["participants"]) else ["참여 연구원(일부 또는 전부)"]
    return want + ([("hr",)] if want and want[-1][0] != "hr" else []) + [("h", 4, "Participating Researchers")] + people, empty


def new_project(r, group, slug, site, mapping, files, image=""):
    """「홈페이지 소개」가 있는 새 과제: 다른 과제 글과 같은 틀로 만든다."""
    if len(r["intros"]) != 1:
        raise body.Unsupported("새 과제의 「홈페이지 소개」는 하나여야 함")
    _, want = body.split_meta(body.parse_notion(r["intros"][0]["text"]))
    while want and want[-1][0] == "hr":
        want.pop()
    want, empty = with_people(want, r, mapping, files)
    empty += [f"본문({h})" for h in hollow(want) if f"본문({h})" not in empty]
    text = body.render_all(want)
    missing = missing_images(want, site)
    if missing:
        raise body.Unsupported(f"홈페이지 저장소에 없는 그림: {', '.join(missing)}")
    found = funders(r["funder"])
    fund = ", ".join(f[0] for f in found)
    logos = "".join(feature(f[1], f[2]) + "\n" for f in found if f[0] not in no_logo(found, site))
    text += f"\n\n***\n\n#### Funding\n{logos}" if logos else "\n"
    image = image or next((f"images/project/{slug}/main.{x}" for x in ("png", "jpg") if (site / f"images/project/{slug}/main.{x}").exists()), "")
    fields = [("title", r["title_en"], "title(영어 제목)"), ("mintitle", r["mintitle"], "mintitle(짧은 영어 제목)"),
              ("image", image, "image(대표 사진)"), ("group", group, ""), ("tags", r["tags"], "tags"),
              ("fund", fund, "fund(지원 기관)"), ("date_start", r["start"], "date_start"),
              ("date_end", r["end"], "date_end"), ("role", r["role"], "role(역할)")]
    empty = [name for _, value, name in fields if not value] + empty
    head = "---\n"
    if empty:
        head += (f"# 비어 있음: {', '.join(empty)}\n{GUIDE}\npublished: false\n")
    for k, value, _ in fields:
        if k == "tags":
            head += "tags:\n" + "".join(f"  - {scalar(t)}\n" for t in split_tags(value))
        else:
            head += f"{k}: {value if k.startswith('date') else scalar(words(value)) if value else ''}".rstrip() + "\n"
    return head + "---\n" + text, empty


def plan(data, mapping, site, download=notion_api.download):
    """(바꿀 파일 {경로: (전, 후)}, 새 mapping, 바뀌는 점, 알림)을 돌려준다. 아무것도 쓰지 않는다."""
    files, site_dir = site_files(site), site
    mapping = json.loads(json.dumps(mapping))
    changes, did, notes = {}, [], []
    off = set(data.get("off") or [])
    ready, rows_of = {}, {k: data[k] for k in ("members", "projects")}  # ready: 노션 소개까지 그대로 반영된 글 {경로: 덜 채운 것}
    # 덜 채운 소개는 비어 있는 것으로 본다. 홈페이지에 이미 있는 글은 그대로 남는다.
    drafting = {r["id"] for r in data["projects"] if unfinished(r)}
    data = {**data, "projects": [{**r, "intros": []} if r["id"] in drafting else r for r in data["projects"]]}

    def photo_for(r, label, slug, current, seen, year=None, base=None):
        """노션 사진이 지금 파일과 다르면 새 사진을 바꿀 목록에 넣고 그 경로를 돌려준다. 같으면 None."""
        if r["photos"] is None:  # 사본에는 사진이 없다
            return None
        mine = [f for f in r["photos"] if not year or f["name"].startswith(year + "_")]
        if len(mine) != 1:
            notes.append(f"[빈칸] {label} ({slug}): 노션 사진이 비어 있음. 홈페이지 사진은 그대로 둠" if not mine else
                         f"[확인] {label} ({slug}): 노션 사진이 {len(mine)}개라 바꾸지 않음. 하나만 남겨 주세요")
            return None
        if not mine[0]["key"]:
            notes.append(f"[확인] {label} ({slug}): 노션 사진이 외부 링크라 바꾸지 않음. 노션에 파일로 올려 주세요")
            return None
        now = site / current if current else None
        have = now.read_bytes() if now and now.is_file() else None
        last = seen.get(slug)
        if last and last["key"] == mine[0]["key"]:
            return None  # 노션 사진은 지난번 그대로다
        try:
            raw = download(mine[0]["url"])
            if raw != have:
                data, ext = photo.prepare(raw)
        except ValueError as e:
            notes.append(f"[확인] {label} ({slug}): 사진을 바꾸지 않음. {e}")
            return None
        if raw == have or data == have:
            seen[slug] = {"key": mine[0]["key"], "file": photo.digest(have)}
            return None
        if last and have is not None and photo.digest(have) != last["file"]:
            notes.append(f"[직접 고침] {label} ({slug}): 홈페이지 사진이 직접 바뀌어 덮어쓰지 않음")
            return None
        # 본문 그림으로도 쓰는 파일은 덮어쓰지 않고 새 이름으로 둔다.
        posts = [FRONT.sub("", read(p), count=1) for p in (site / "_posts").rglob("*.md")]
        for n in range(1, 100):
            path = f"{base or f'images/project/{slug}/main'}{'' if n == 1 else f'_{n}'}.{ext}"
            if not any(path in t for t in posts):
                break
        target = site / path
        before = target.read_bytes() if target.is_file() else None
        if before != data:
            changes[target] = (before, data)
        did.append(f"[사진] {label} ({slug}): {mine[0]['name']} -> {path}")
        seen[slug] = {"key": mine[0]["key"], "file": photo.digest(data)}
        return path

    def member_page(r, label, known, path, tier):
        """소개(링크, 본문), 현재 소속, 사진. 노션에서 바뀐 것만 반영한다."""
        text = old = changes[path][1] if path in changes else read(path)
        if r["intros"] is not None:
            text = member_body(r, label, known, path, text)
        if tier == "alumni" and r["affiliation"]:
            line = AFFILIATION.search(text)
            now, last = [r["affiliation"], r["affiliation_url"]], known.get("affiliation")
            if line and (not last or last["notion"] == now):
                known["affiliation"] = last or {"notion": now, "site": line.group()}
            elif line and last["site"] != line.group():
                notes.append(f"[직접 고침] {label} ({path.name}): 현재 소속 줄이 홈페이지에서 직접 바뀌어 덮어쓰지 않음")
            else:
                text = set_affiliation(text, r)
                known["affiliation"] = {"notion": now, "site": affiliation_line(r)}
                did.append(f"[수정] {label} ({path.name}): 현재 소속 -> {r['affiliation']}")
        if r["photos"] is not None:
            seen = known.setdefault("photos", {})
            current = (front(text) or {}).get("image")
            image = photo_for(r, label, path.stem, current, seen, base=f"images/members/{path.stem}")
            if image and image != current:
                text = set_field(text, "image", image)
            if not seen:
                known.pop("photos")
        if text != old:
            changes[path] = (changes[path][0] if path in changes else old, text)

    def member_body(r, label, known, path, text):
        start = FRONT.match(text).end()
        have = [b[0] for b in body.parse_site(text[start:])[0]]
        lines = [b for b in have if "Current Affiliation" in str(b[-1])]
        shown = (front(text) or {}).get("links") or {}
        site = short_hash([{k: str(v) for k, v in shown.items()}, [body.key(b) for b in have if b not in lines]])
        last = known.get("intro")
        if len(r["intros"]) != 1:
            if r["intros"]:
                notes.append(f"[확인] {label} ({path.name}): 「홈페이지 소개」가 {len(r['intros'])}개라 고치지 않음. 하나만 남겨 주세요")
            elif not last:
                known["intro"] = {"notion": None, "site": site, "links": []}
            return text
        try:
            links, want = member_intro(r["intros"][0]["text"])
            missing = missing_images(want, site_dir)
            if missing:
                raise body.Unsupported(f"홈페이지 저장소에 없는 그림: {', '.join(missing)}")
            notion = short_hash([links, [body.key(b) for b in want]])
            new = text
            if want:
                merged = body.merge(text[start:], lines + want)
                if merged != text[start:]:
                    new = filled(text[:start] + merged, "본문")
            put = {k: v for k, v in links.items() if str(shown.get(k, "")) != v}
            drop = [k for k in (last or {}).get("links", []) if k not in links and k in shown]
            if put or drop:
                new = set_links(new, put, drop)
        except (body.Unsupported, ValueError) as e:
            notes.append(f"[확인] {label} ({path.name}): 소개를 고치지 않음. {e}")
            return text
        now = {"notion": notion, "site": site, "links": sorted(links)}
        if new == text:
            known["intro"] = now
            return text
        if not last or last["notion"] == notion:
            known["intro"] = last or now
            notes.append(f"[소개 다름] {label} ({path.name}): 노션과 홈페이지가 다르지만 노션이 바뀐 것은 아니라 그대로 둠")
            return text
        if last["site"] != site:
            notes.append(f"[직접 고침] {label} ({path.name}): 소개나 링크가 홈페이지에서 직접 바뀌어 덮어쓰지 않음")
            return text
        known["intro"] = {**now, "site": short_hash([{**{k: str(v) for k, v in shown.items() if k not in drop}, **links},
                                                     [body.key(b) for b in want or [x for x in have if x not in lines]]])}
        what = (["본문"] if want and body.key(tuple(want)) != body.key(tuple(b for b in have if b not in lines)) else []) + sorted({*put, *drop})
        did.append(f"[수정] {label} ({path.name}): 소개 ({', '.join(what)})")
        return new

    def update(path, fields, label, known, tags=None, want=None):
        """바꿀 것을 모은다. 홈페이지에서 직접 고친 파일이면 두고 False를 돌려준다."""
        old, log = read(path), []
        meta = front(old)
        if meta is None:
            notes.append(f"[확인] {label}: {path.name}에 앞머리가 없어 고치지 않음")
            return False
        new = old
        for key, value in fields.items():
            if value is not None and words(meta.get(key)) != words(value):
                new = set_field(new, key, words(value))
                log.append(f"[수정] {label} ({path.name}): {key} {meta.get(key)} -> {value}")
        if tags and [str(t) for t in meta.get("tags") or []] != tags:
            new = set_tags(new, tags)
            log.append(f"[수정] {label} ({path.name}): tags -> {', '.join(tags)}")
        new = filled(new, "tags") if tags else new
        if want is not None:
            end = FRONT.match(new).end()
            try:
                merged = body.merge(new[end:], want)
            except body.Unsupported as e:
                notes.append(f"[확인] {label} ({path.name}): 본문을 고치지 않음. {e}")
                return False
            if merged != new[end:]:
                new = new[:end] + merged
                log.append(f"[수정] {label} ({path.name}): 본문")
            new = filled(new, "본문") if want else new
        synced, slug = known.setdefault("synced", {}), path.stem
        if new != old and synced.get(slug, fingerprint(old)) != fingerprint(old):
            notes.append(f"[직접 고침] {label} ({path.name}): 지난 동기화 뒤 홈페이지에서 직접 고쳐져 덮어쓰지 않음. "
                         "노션과 홈페이지 중 한쪽에 맞춰 주세요")
            return False
        if new != old:
            changes[path] = (old, new)
            did.extend(log or [f"[수정] {label} ({path.name}): 「비어 있음」 목록에서 이미 채운 칸을 뺌"])
        synced[slug] = fingerprint(new)
        return True

    def create(path, text, empty, label):
        if path.exists() or path in changes:
            notes.append(f"[확인] {label}: 짝이 없는데 {path.name}이 이미 있어 새로 만들지 않음. mapping.json을 확인")
            return False
        changes[path] = (None, text)
        did.append(f"[새 파일] {label} -> {path.name} (비어 있음: {', '.join(empty)})")
        return True

    for r in data["members"]:
        label, known = r["name_ko"] or r["id"], mapping["members"].get(r["id"])
        position = position_of(r)
        if position == "졸업생" and r["position"] not in (None, "졸업생"):
            notes.append(f"[졸업생] {label}: Status가 {LEFT}라 졸업생으로 봄 (홈페이지 직위는 {r['position']})")
        if position == HIDDEN:
            notes.append(f"[건너뜀] {label}: 노션에서 표시 안 함" + (f". 기존 파일 {known['file']}은 그대로 둠" if known else ""))
            continue
        if not position:
            notes.append(f"[확인] {label}: 「홈페이지 직위」가 빈칸이고 Position {r['lab_position'] or '빈칸'}은 어느 직위로 보일지 정해지지 않아 그대로 둠")
            continue
        tier = TIERS.get(position)
        if not tier:
            notes.append(f"[확인] {label}: 모르는 직위 {position!r}라서 건너뜀")
            continue
        if not known:
            slug = member_slug(r["name_en"])
            if not slug:
                notes.append(f"[확인] {label}: 영문명이 없거나 파일 이름으로 쓸 수 없어 새 파일을 만들지 못함")
                continue
            if r["status"] == NEWCOMER:
                notes.append(f"[합류 전] {label}: Status가 {NEWCOMER}라 새 파일을 만들지 않음")
                continue
            path = site / "_members" / f"{slug}.md"
            text, empty = new_member(r, tier)
            if create(path, text, empty, label):
                line = len(did) - 1
                known = {"name_ko": r["name_ko"], "name_en": r["name_en"], "file": slug, "synced": {slug: fingerprint(text)},
                         "lab_position": r["lab_position"], "intro": {"notion": None, "site": short_hash([{}, []]), "links": []}}
                member_page(r, label, known, path, tier)
                left = re.search(r"(?m)^# 비어 있음: (.*)$", changes[path][1])
                did[line:] = [f"[새 파일] {label} -> {path.name}" + (f" (비어 있음: {left.group(1)})" if left else "")]
                mapping["members"][r["id"]] = known
            continue
        path = files["members"].get(known["file"])
        if not path:
            notes.append(f"[확인] {label}: 짝 파일 {known['file']}.md가 없음. 새로 만들지 않음")
            continue
        meta = front(read(path)) or {}
        fields = {"tier": tier}
        # 문구는 직위가 바뀔 때, 지금 문구가 표준 문구일 때만 함께 바꾼다.
        if meta.get("tier") != tier and tier != "alumni":
            if meta.get("description") in DESCRIPTIONS.values() and tier in DESCRIPTIONS:
                fields["description"] = DESCRIPTIONS[tier]
            else:
                notes.append(f"[확인] {label}: 직위가 바뀌지만 문구 {meta.get('description')!r}는 그대로 둠")
        # 이름은 노션 값이 지난번과 달라졌을 때만 고친다. 처음부터 다르던 표기는 알리기만 한다.
        if r["name_en"] and r["name_en"] != known["name_en"]:
            fields["name"] = r["name_en"]
        elif r["name_en"] and str(meta.get("name")).strip() != r["name_en"]:
            notes.append(f"[표기 다름] {label}: 노션 {r['name_en']!r}, 홈페이지 {str(meta.get('name')).strip()!r}. 고치지 않음")
        elif not r["name_en"]:
            notes.append(f"[빈칸] {label}: 노션 영문명이 비어 있음 (홈페이지 파일 {known['file']})")
        if tier == "alumni":
            # 졸업생 문구는 Position이 정한다. 지금 다른 사람은 알리기만 하고, Position이 바뀌면 따라간다.
            text = description_for(r, tier)
            if text and text != meta.get("description"):
                if known.get("lab_position", r["lab_position"]) != r["lab_position"]:
                    fields["description"] = text
                else:
                    notes.append(f"[문구 다름] {label}: Position은 {r['lab_position']}인데 홈페이지 문구는 {meta.get('description')!r}. 고치지 않음")
        known["name_ko"] = r["name_ko"]
        if "lab_position" in r and r["photos"] is not None:
            known["lab_position"] = r["lab_position"]
        if update(path, fields, label, known) and "name" in fields:
            known["name_en"] = r["name_en"]
        member_page(r, label, known, path, tier)

    for r in data["projects"]:
        label, known = r["title_ko"], mapping["projects"].get(r["id"])
        if r["id"] in drafting:
            notes.append(f"[작성 중] {label}: 「홈페이지 소개」에 「[작성]」이 남아 있어 소개를 반영하지 않음")
        group = GROUPS.get(r["status"])
        if not group:
            notes.append(f"[확인] {label}: 모르는 상태 {r['status']!r}라서 건너뜀")
            continue
        if not known:
            slug = r["new_file"] or re.sub(r"[^a-z0-9]+", "_", (r["mintitle"] or "").lower()).strip("_")
            if not re.fullmatch(r"[a-z0-9_]+", slug) or not r["start"]:
                notes.append(f"[확인] {label}: 영문 파일 이름(짧은 제목)이나 시작일이 없어 새 글을 만들지 못함")
                continue
            if slug in files["projects"]:
                notes.append(f"[확인] {label}: 짝이 없는데 {slug} 글이 이미 있어 새로 만들지 않음")
                continue
            seen, already = {}, dict(changes)
            try:
                image = photo_for(r, label, slug, None, seen) or ""
                text, empty = new_project(r, group, slug, site, mapping, files, image) if r["intros"] else new_draft(r, group, image)
                if r["funder"] and not r["intros"]:
                    text, why = set_funding(text, funders(r["funder"]), site)
                    empty = [e for e in empty if not e.startswith("fund(")]
                    if why:
                        notes.append(f"[로고 없음] {label}: {why}")
            except body.Unsupported as e:
                changes = already
                notes.append(f"[확인] {label}: 새 글을 만들지 않음. {e}")
                continue
            if create(site / "_posts/project" / f"{r['start']}-{slug}.md", text, empty, label):
                mapping["projects"][r["id"]] = {"title_ko": r["title_ko"], "files": [slug],
                                                  "synced": {f"{r['start']}-{slug}": fingerprint(text)},
                                                  "public": {slug: is_public(text)},
                                                  "funding": funding_state(r["funder"], {slug: (front(text) or {}).get("fund")}, no_logo(funders(r["funder"]), site)),
                                                  **({"photos": seen} if seen else {})}
            else:
                changes = already
            continue
        paths = [files["projects"].get(s) for s in known["files"]]
        if None in paths:
            notes.append(f"[확인] {label}: 짝 파일 중 없는 것이 있어 건너뜀 {known['files']}")
            continue
        metas = [front(read(p)) or {} for p in paths]
        starts, ends = ([str(m[k]) for m in metas if m.get(k)] for k in ("date_start", "date_end"))
        for word, notion, page in (("시작일", r["start"], min(starts, default=None)), ("종료일", r["end"], max(ends, default=None))):
            if notion != page:
                notes.append(f"[날짜 다름] {label}: {word} 노션 {notion}, 홈페이지 {page} ({', '.join(known['files'])}). 고치지 않음")
        known["title_ko"] = r["title_ko"]
        by_year = len(paths) > 1
        if by_year and group == "ongoing" and any(m.get("group") != "ongoing" for m in metas):
            # 연차별 글이 여럿이면 어느 해가 진행 중인지 노션 한 줄로는 알 수 없다.
            notes.append(f"[확인] {label}: 수행중이지만 연차별 글이 {len(paths)}개라 어느 글을 ongoing으로 할지 사람이 정해야 함")
        if not r["intros"] and r["id"] not in drafting:
            notes.append(f"[소개 없음] {label}: 노션에 「홈페이지 소개」가 없어 본문은 그대로 둠")
        for p in paths:
            fields = {} if by_year and group == "ongoing" else {"group": group}
            tags = want = None
            if not r["intros"] and not by_year and r["mintitle"]:
                fields["mintitle"] = r["mintitle"]
            if r["intros"]:
                year = p.name[:4]
                mine = [i for i in r["intros"] if i["label"].endswith(year)] if by_year else r["intros"]
                if len(mine) != 1:
                    notes.append(f"[확인] {label} ({p.name}): 짝이 되는 「홈페이지 소개」가 {len(mine)}개라 고치지 않음")
                    continue
                try:
                    top, want = body.split_meta(body.parse_notion(mine[0]["text"]))
                    missing = missing_images(want, site)
                    if missing:
                        raise body.Unsupported(f"홈페이지 저장소에 없는 그림: {', '.join(missing)}")
                    if not want:
                        raise body.Unsupported("「홈페이지 소개」가 비어 있음")
                    want, lacking = with_people(want, r, mapping, files)
                    if lacking:
                        raise body.Unsupported("소개에 참여 연구원 부분이 없고 노션 Participants로도 채울 수 없음")
                except body.Unsupported as e:
                    notes.append(f"[확인] {label} ({p.name}): 고치지 않음. {e}")
                    continue
                src = {"title": top.get("영어 제목"), "mintitle": top.get("짧은 제목"), "role": top.get("역할"), "tags": top.get("태그")} if by_year else \
                      {"title": r["title_en"], "mintitle": r["mintitle"], "role": r["role"], "tags": r["tags"]}
                blank = [k for k, v in src.items() if not v]
                if blank:
                    notes.append(f"[빈칸] {label} ({p.name}): 노션 {', '.join(blank)} 칸이 비어 홈페이지 값을 그대로 둠")
                tags = split_tags(src.pop("tags"))
                fields.update({k: v for k, v in src.items() if v})
                period = re.findall(r"\d{4}-\d\d-\d\d", top.get("기간", "")) if by_year else []
                meta = front(read(p)) or {}
                if period and period != [str(meta.get("date_start")), str(meta.get("date_end"))]:
                    notes.append(f"[날짜 다름] {label} ({p.name}): 노션 {'~'.join(period)}. 고치지 않음")
            if update(p, fields, label, known, tags, want) and want:
                ready[p] = [*blank, *(f"소개의 {h}" for h in hollow(want))]

    # 지원기관: 노션 값이 지난번과 달라졌을 때만 고친다. 소개가 없거나 본문을 못 고친 과제도 본다.
    for r in data["projects"]:
        known, label = mapping["projects"].get(r["id"]), r["title_ko"]
        paths = [p for p in (files["projects"].get(s) for s in (known["files"] if known else [])) if p]
        if not paths:
            continue
        texts = {p: changes[p][1] if p in changes else read(p) for p in paths}
        now = {re.sub(r"^\d{4}-\d\d-\d\d-", "", p.stem): (front(t) or {}).get("fund") for p, t in texts.items()}
        last = known.get("funding")
        if not last:
            known["funding"] = {"notion": r["funder"], "site": now}  # 처음에는 지금 상태를 기준으로 적기만 한다
            continue
        found = funders(r["funder"])
        # 기관 이름을 몰라 노션 글자 그대로 적어 둔 것은, 이름을 알게 되면 고친다.
        asis = ", ".join(split_tags(r["funder"]))
        renamed = set(now.values()) == {asis} and asis != ", ".join(f[0] for f in found)
        # 로고 파일이 없어 비워 둔 것은, 파일이 생기면 채운다. 사람이 뺀 로고는 되살리지 않는다.
        lost = no_logo(found, site)
        arrived = "waiting" in last and lost != last["waiting"]
        if not r["funder"] or (r["funder"] == last["notion"] and not renamed and not arrived):
            continue
        if now != last["site"]:
            notes.append(f"[직접 고침] {label}: 홈페이지 fund가 직접 바뀌어 노션 지원기관 {r['funder']!r}로 덮어쓰지 않음")
            continue
        for p, text in texts.items():
            new, why = set_funding(text, found, site, arrived)
            if new != text:
                changes[p] = (read(p), new)
                did.append(f"[수정] {label} ({p.name}): fund {front(text).get('fund')} -> {front(new)['fund']}" + ("" if why else ", 로고"))
            if why:
                notes.append(f"[로고 확인] {label} ({p.name}): {why}")
        known["funding"] = funding_state(r["funder"], {s: ", ".join(f[0] for f in found) for s in now}, lost)

    # 사진은 글과 따로 본다. 본문을 고치지 못한 과제도 사진은 바꿀 수 있다.
    for r in data["projects"]:
        known = mapping["projects"].get(r["id"])
        for slug in known["files"] if known else []:
            p = files["projects"].get(slug)
            if not p:
                continue
            seen = known.setdefault("photos", {})
            text = changes[p][1] if p in changes else read(p)
            current = (front(text) or {}).get("image")
            path = photo_for(r, r["title_ko"], slug, current, seen, p.name[:4] if len(known["files"]) > 1 else None)
            if path and path != current:
                changes[p] = (read(p), set_field(text, "image", path))
            if not seen:
                known.pop("photos")

    # 공개 여부는 노션이 정한다. 다 채운 초안은 공개하고, 이미 공개된 글은 「홈페이지 공개」를 끈 때만 내린다.
    def publish(key, label, decide):
        known = mapping["projects"][key]
        for slug in known["files"]:
            p = files["projects"].get(slug)
            if not p:
                continue
            text = changes[p][1] if p in changes else read(p)
            if not front(text):
                continue
            last, now = known.setdefault("public", {}), is_public(text)
            text, want = decide(p, text, now)
            if last.get(slug, now) != now and want != now:
                notes.append(f"[직접 고침] {label} ({p.name}): 공개 여부가 홈페이지에서 직접 바뀌어 {'공개' if now else '비공개'}로 그대로 둠")
                continue
            last[slug] = want
            if want != now:
                text = set_public(text, want)
                did.append(f"[{'공개' if want else '비공개'}] {label} ({p.name})")
            old = changes[p][0] if p in changes else read(p)
            if text != old:
                changes[p] = (old, text)

    for r in data["projects"]:
        label = r["title_ko"]
        if r["id"] not in mapping["projects"] or r["status"] not in GROUPS:
            continue
        by_year = len(mapping["projects"][r["id"]]["files"]) > 1

        def decide(p, text, now):
            if not now:  # 초안을 만들 때 비어 있던 날짜만 채운다. 적혀 있는 날짜는 고치지 않는다
                for k in ("start", "end"):
                    if r[k]:
                        text = re.sub(rf"(?m)^date_{k}[ \t]*:[ \t]*$", f"date_{k}: {r[k]}", text, count=1)
                        text = filled(text, f"date_{k}") if (front(text) or {}).get(f"date_{k}") else text
            meta = front(text)
            lack = [name for name, v in (("지원기관", r["funder"]), ("시작일", r["start"]), ("종료일", r["end"]),
                                         ("대표 사진", r["photos"] is None or r["photos"])) if not v]
            names = {"title": "영어 제목", "mintitle": "짧은 제목", "role": "역할", "tags": "태그"}
            if not by_year:
                lack += [names[k] for k, v in (("title", r["title_en"]), ("mintitle", r["mintitle"]), ("role", r["role"]), ("tags", r["tags"])) if not v]
            lack += [names.get(x, x) for x in ready.get(p, []) if names.get(x, x) not in lack]
            if r["id"] in drafting or not r["intros"]:
                lack.append("홈페이지 소개")
            if now:
                if lack:
                    notes.append(f"[빈칸] {label} ({p.name}): 노션에 덜 채운 것이 있음({', '.join(lack)}). 이미 공개된 글이라 내리지 않음")
                return text, True
            if not lack:
                lack = [f"홈페이지 글의 {k}" for k in ("title", "mintitle", "image", "tags", "fund", "date_start", "date_end", "role") if not meta.get(k)]
                lack += [] if p in ready else ["소개를 글에 반영하지 못함"]
            if lack:
                notes.append(f"[비공개] {label} ({p.name}): 덜 채운 것이 있어 비공개로 둠 ({', '.join(lack)})")
            return text, not lack

        publish(r["id"], label, decide)
    for key in off & set(mapping["projects"]):
        label = mapping["projects"][key]["title_ko"]
        publish(key, label, lambda p, text, now: (text, False))
        notes.append(f"[공개 꺼짐] {label}: 노션 「홈페이지 공개」가 꺼져 있음. 파일은 지우지 않음")

    for kind, rows in rows_of.items():
        ids = {r["id"] for r in rows} | off
        for key, known in mapping[kind].items():
            if key not in ids:
                notes.append(f"[노션에 없음] {known.get('name_ko') or known.get('title_ko')}: 노션 줄이 사라짐. 파일은 그대로 둠")
    paired = {"members": {m["file"] for m in mapping["members"].values()},
              "projects": {s for m in mapping["projects"].values() for s in m["files"]}}
    for kind in files:
        for slug in sorted(set(files[kind]) - paired[kind]):
            notes.append(f"[노션에 없음] {files[kind][slug].relative_to(site)}: 건드리지 않음")
    return changes, mapping, did, notes


def save_mapping(path, mapping):
    write(path, json.dumps(mapping, ensure_ascii=False, indent=2) + "\n")


def apply(changes, mapping, mapping_path):
    for path, (old, new) in changes.items():
        now = None if not path.exists() else path.read_bytes() if isinstance(new, bytes) else read(path)
        if now != old:
            raise SystemExit(f"중단: {path}가 계획을 세운 뒤 바뀌었습니다.")
    for path, (_, new) in changes.items():
        write(path, new)
    save_mapping(mapping_path, mapping)


def check_ids(data, mapping):
    """다른 입력의 id로 만든 짝 표를 쓰면 모든 줄이 새 줄로 보이므로 멈춘다."""
    for kind, word in (("members", "멤버"), ("projects", "과제")):
        ids = {r["id"] for r in data[kind]} | set(data.get("off") or [])
        if mapping[kind] and len(ids & set(mapping[kind])) * 2 < len(mapping[kind]):
            raise SystemExit(f"중단: 짝 표에 있는 {word} 절반 이상이 입력에 없습니다. 키 권한이나 입력 파일을 확인하세요.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["pair", "sync"])
    ap.add_argument("--input", type=Path, default=None, help="노션 대신 읽을 사본 JSON")
    ap.add_argument("--site", type=Path, default=HERE.parents[1])
    ap.add_argument("--mapping", type=Path, default=HERE / "mapping.json")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    data = read_notion.load(a.input)

    if a.command == "pair":
        mapping, lines = pair(data, a.site)
        print("\n".join(lines))
        print(f"\n짝 지은 멤버 {len(mapping['members'])}명, 과제 {len(mapping['projects'])}줄")
        if a.write:
            if a.mapping.exists():
                raise SystemExit(f"{a.mapping}이 이미 있어 저장하지 않았습니다.")
            save_mapping(a.mapping, mapping)
            print(f"저장: {a.mapping}")
        return

    if not a.mapping.exists():
        raise SystemExit("mapping.json이 없습니다. 먼저 pair를 돌려 확인하고 pair --write로 저장하세요.")
    mapping = json.loads(read(a.mapping))
    check_ids(data, mapping)
    changes, mapping, did, notes = plan(data, mapping, a.site)
    for path, (old, new) in changes.items():
        name = str(path.relative_to(a.site))
        if isinstance(new, bytes):
            print(f"사진 {name}: {len(old or b'')} -> {len(new)}바이트")
            continue
        print("".join(difflib.unified_diff((old or "").splitlines(True), new.splitlines(True),
                                           name if old is not None else "(없음)", name)))
    print(f"바뀌는 점 {len(did)}건\n" + "\n".join("  " + x for x in did))
    print(f"\n알림 {len(notes)}건\n" + "\n".join("  " + x for x in notes))
    if a.apply:
        apply(changes, mapping, a.mapping)
        print("\n적용했습니다.")
    else:
        print("\n보여 주기만 했습니다. 파일은 바뀌지 않았습니다.")


if __name__ == "__main__":
    main()
