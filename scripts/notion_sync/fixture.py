"""시험용 가짜 홈페이지와 노션 내용. 사람, 과제, 연락처는 모두 지어낸 것이다."""
import io

from PIL import Image

import body
import sync

ICON = '#### **<i class="fas fa-paper-plane"></i> Current Affiliation : '
CV = ".." + "/assets/documents/cv/HanaKim_CV.pdf"


def picture(size=(300, 200), fmt="PNG", color="red", **k):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, fmt, **k)
    return b.getvalue()


def person(name, description, tier, links, content):
    return f"---\nname: {name}\nimage: images/members/@.jpg\ndescription: {description}\naliases:\n  - x\nlinks:\n{links}tier: {tier}\n---\n{content}"


PLAIN = "#### **Research intersts** \n- *Robot Control* \n- *Haptics*\n\n\n#### **Education**\n- *(2020.03~)  B.S. Robotics*\n"
# (한글 이름, 노션 영문명, 홈페이지 직위, 파일, 내용)
PEOPLE = [
    ("김하나", "Hana Kim", "교수", "hana_kim", person("Hana Kim", "Associate Professor", "pi",
     f"  google-scholar: https://scholar.example/citations?user=a_b&hl=ko\n  email: hana@example.com\n  cv: {CV}\n#  github: old-name\n",
     "# Personal Data\n- **Name:** Hana Kim, Ph.D. \n\n# Activities\n## Reviewer\n- Journal A, Journal B \n## Editor\n- (*Oct 2022 - present*) Journal C")),
    ("이두리", "Duri Lee", "박사과정", "duri_lee", person("Duri Lee", "Ph.D. Researcher", "phd", "  email: duri@example.com\n  github: duri\n",
     "PhD student working on HRI.\nLoves robots.\n\n" + PLAIN)),
    ("박세나", "Sena Park", "석사과정", "sena_park", person("Sena Park", "M.S. Researcher", "master", "  email: sena@example.com\n", PLAIN)),
    ("최네오", "Neo Choi", "석사과정", "neo_choi", person("Neo Choi ", "M.S. Researcher", "master", "", PLAIN)),
    ("정다온", "Daon Jung", "학부연구생", "daon_jung", person("Daon Jung", "B.S. Researcher", "undergrad", "", PLAIN)),
    ("한여울", "Yeoul Han", "졸업생", "yeoul_han", person("Yeoul Han", "M.S. Researcher", "alumni",
     "  email: yeoul@example.com\n  github: yeoul\n  home-page: https://yeoul.example/me?usp=sharing\n  \n",
     ICON + "Ph.D. Student, [Example University (EU)](https://eu.example/)**\n\n#### **Research intersts**\n- *Hierarchical Control*\n- *Quadratic Programming*\n\n\n\n#### **Projects**\n- *2017.03~2017.09*  \n  *Sample Project*")),
    ("오나래", "Narae Oh", "졸업생", "narae_oh", person("Narae Oh", "M.S. Researcher", "alumni", "  email: narae@example.com\n", "#### **Research interests**\n- *Exoskeleton*\n")),
    ("윤가람", "", "졸업생", "garam_yoon", person("Garam Yoon", "M.S. Researcher", "alumni", "  email: garam@example.com\n", "\n" + ICON + "[Sample Co.](https://sample.example/)**\n\n" + PLAIN)),
    ("서온", "", "표시 안 함", None, None),
]


def front(title, mintitle, image, group, tags, fund, start, end, role="Coordinator"):
    return (f"---\ntitle: {title}\nmintitle: {mintitle}\nimage: {image}\ngroup: {group}\ntags:\n" + "".join(f"  - {t}\n" for t in tags)
            + f"fund: {fund}\ndate_start: {start}\ndate_end: {end}\nrole: {role}\n---\n")


NRF, KFS, ETRI = (sync.feature(*sync.FUNDERS[k][1:]) for k in ("한국연구재단", "산림청", "ETRI"))
IUCF = '{%\n  include feature.html\n  image="images/project/funders/hanyang_erica_iucf.png"\n%}'
TEAM = "#### Participating Researchers\n- [Hana Kim](/members/hana_kim)\n- [Duri Lee](/members/duri_lee)\n\n***\n\n#### Funding\n"


def two(a, b):
    return f"{{% capture col1 %}}\n{a}\n{{% endcapture %}}\n{{% capture col2 %}}\n{b}\n{{% endcapture %}}\n{{% include two-col.html col1=col1 col2=col2 %}}\n"


def figure(path, caption="", width=""):
    return ("{%\n  include figure.html\n" + f'  image="{path}"\n' + (f'  caption="{caption}"\n' if caption else "") + (f'  width="{width}"\n' if width else "") + "%}")


def hand(year, topic):
    return front(f"Hand Study {topic}", f"Hand {topic}", f"images/project/hand_{year}/main.{'png' if year == 2024 else 'jpg'}", "past", ["Hand", topic],
                 "Electronics and Telecommunications Research Institute (ETRI)", f"{year}-03-01", f"{year}-11-30") + (
        f"#### Goal of This Project\n- Study {topic} by lifting a pot\n  - Detail of {topic}\n- Second goal\n\n***\n\n" + TEAM + "\n" + ETRI + "\n")


FIG = "images/project/figure_study"
# (노션 과제 이름, 상태, 지원기관, {파일: 내용}, 새 파일 이름)
PROJECTS = [
    ("[시험] 험지 플랫폼", "수행중", "산림청", {"2024-04-01-rough_platform": front("Development of a Rough Terrain Platform", "Rough Platform", "images/project/rough_platform/main.png",
     "ongoing", ["Terrain", "Whole-body control"], "NRF, Korea Forest Service", "2024-04-01", "2028-12-31")
     + "#### Four Scientific Goals\n- Reduce fall accidents\n- Integrate multipurpose tools\n\n***\n\n#### Contents\nA platform for rough terrain costing \\$5.\n\n***\n\n" + TEAM + two(NRF, KFS)}, None),
    ("[시험] 햅틱 장치", "과제종료", "ETRI", {"2024-04-01-haptic_demo": front("Development of a Haptic Demo", "Haptic Demo", "images/project/haptic_demo/main.png",
     "past", ["Haptics"], "Electronics and Telecommunications Research Institute (ETRI)", "2024-04-01", "2024-12-31")
     + "#### Goal\n1. First step\n2. Second step\n\n***\n\n" + TEAM + two(IUCF, ETRI)}, None),
    ("[시험] 연차 과제", "과제종료", None, {f"{y}-03-01-hand_{y}": hand(y, t) for y, t in ((2024, "Alpha"), (2025, "Beta"), (2026, "Gamma"))}, None),
    ("[시험] 그림 과제", "과제종료", "한국연구재단", {"2023-09-01-figure_study": front("Study with Figures", "Figure Study", f"{FIG}/main.png",
     "past", ["Figures"], "NRF", "2023-09-01", "2023-12-31")
     + f"#### Goal\nSome **bold** text.\n\n{figure(FIG + '/main.png', 'Overview', '600px')}\n\n***\n\n#### Results\n"
     + two(figure(FIG + "/1.png", "Left result", "300px"), figure(FIG + "/2.png", "Right result", "300px")) + "\n- One\n- Two\n\n***\n\n" + TEAM + NRF + "\n"}, None),
    ("[시험] 초안 하나", "수행중", None, {}, ("draft_one", "2024-04-01", "2030-12-31")),
    ("[시험] 초안 둘", "수행중", None, {}, ("draft_two", "2025-09-01", "2028-12-31")),
]


def notion_text(blocks):
    """홈페이지 블록 -> 노션에서 읽은 글."""
    def one(b):
        return f"![{b[2]}]({body.HOME}/{b[1]})"
    out = []
    for b in blocks:
        if b[0] == "cols":
            out.append("<columns>\n" + "".join(f"<column>\n{one(x)}\n</column>\n" for x in b[1]) + "</columns>")
        elif b[0] == "li":
            out.append("    " * b[1] + ("1. " if b[2] else "- ") + b[3])
        else:
            out.append({"img": one, "hr": lambda _: "---"}.get(b[0], body.render)(b))
    lines = ""
    for i, text in enumerate(out):
        lines += ("" if not i else "\n" if blocks[i - 1][0] == blocks[i][0] == "li" else "\n\n") + text
    return lines + "\n"


def site(root):
    """가짜 홈페이지 파일을 만든다. 일부는 실행 권한이 있는 파일이다(실제 저장소처럼)."""
    people = {f: t for _, _, _, f, t in PEOPLE if f}
    people["old_student"] = person("Old Student", "B.S. Researcher", "undergrad", "", PLAIN)
    for slug, text in people.items():
        sync.write(root / "_members" / f"{slug}.md", text.replace("@", slug, 1))
        sync.write(root / "images/members" / f"{slug}.jpg", picture((200, 260), "JPEG", (len(slug) * 9, 80, 120)))
    for n, (_, _, _, posts, _) in enumerate(PROJECTS):
        for stem, text in posts.items():
            sync.write(root / "_posts/project" / f"{stem}.md", text)
            image = sync.front(text)["image"]
            sync.write(root / image, picture((320, 200), "PNG" if image.endswith("png") else "JPEG", (n * 30, int(stem[3]) * 20, 90)))
    for name in ("1", "2"):
        sync.write(root / FIG / f"{name}.png", picture(color="blue"))
    # KEIT와 KICOX는 로고 파일이 없는 경우를 시험하려고 뺀다.
    for logo in {f[1] for f in sync.FUNDERS.values()} - {"keit.png", "kicox.png"} | {sync.UNIVERSITY_LOGO}:
        sync.write(root / "images/project/funders" / logo, b"logo")
    for path in ("_members/neo_choi.md", "_posts/project/2024-04-01-rough_platform.md"):
        (root / path).chmod(0o755)


def data():
    """노션 사본(JSON으로 쓸 수 있는 모양)."""
    members = [{"id": f"member-{i:02}", "name_ko": ko, "name_en": en, "position": position, "homepage_file": slug if slug and not en else ""}
               for i, (ko, en, position, slug, _) in enumerate(PEOPLE, 1)]
    projects = []
    for i, (title, status, funder, posts, draft) in enumerate(PROJECTS, 1):
        row = {"id": f"project-{i:02}", "title_ko": title, "status": status, "funder": funder, "participants": ["member-01", "member-02"], "intros": [],
               "homepage_files": [s[11:] for s in posts]}
        if draft:
            row.update(zip(("new_file", "start", "end"), draft))
        for stem, text in posts.items():
            meta, blocks = sync.front(text), [b[0] for b in body.parse_site(text[sync.FRONT.match(text).end():])[0]]
            row["start"], row["end"] = row.get("start") or str(meta["date_start"]), str(meta["date_end"])
            tags = ", ".join(meta["tags"])
            if len(posts) > 1:
                top = f"- 영어 제목: {meta['title']}\n- 짧은 제목: {meta['mintitle']}\n- 기간: {meta['date_start']} ~ {meta['date_end']}\n- 역할: {meta['role']}\n- 태그: {tags}\n\n"
                row["intros"].append({"label": f"홈페이지 소개 {stem[:4]}", "text": top + notion_text(blocks)})
            else:
                row.update(title_en=meta["title"], mintitle=meta["mintitle"], role=meta["role"], tags=tags)
                row["intros"].append({"label": "홈페이지 소개", "text": notion_text(blocks)})
        projects.append(row)
    return {"members": members, "projects": projects}
