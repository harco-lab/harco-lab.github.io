"""노션 API 답 변환과 대표 사진 시험. 네트워크와 진짜 저장소는 쓰지 않는다."""
import io
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import body
import notion_api
import fixture
import read_notion
import sync
from fixture import picture


def run(text, bold=False, italic=False, href=None, **k):
    a = {"bold": bold, "italic": italic, "strikethrough": False, "underline": False, "code": False, **k}
    return {"type": "text", "plain_text": text, "href": href, "annotations": a}


def block(kind, *runs, kids=(), **k):
    return {"id": f"{kind}-{id(runs)}", "type": kind, "has_children": bool(kids), "kids": kids, kind: {"rich_text": list(runs), **k}}


class Fake:
    def __init__(self, blocks):
        self.kids = {}
        def add(i, bs):
            for n, b in enumerate(bs):
                b["id"] = f"{i}.{n}"
                add(b["id"], b["kids"])
            self.kids[i] = list(bs)
        add("root", blocks)

    def pages(self, path, *_):
        return iter(self.kids[path.split("/")[1]])


def convert(*blocks):
    return body.parse_notion("\n".join(notion_api.markdown(Fake(blocks), "root")))


class Text(unittest.TestCase):
    def test_blocks(self):
        got = convert(block("heading_4", run("Goal")),
                      block("bulleted_list_item", run("One "), run("bold ", bold=True), run("x", href="https://harco-lab.github.io/members/duri_lee"),
                            kids=[block("bulleted_list_item", run("Sub"))]),
                      block("bulleted_list_item", run("Two")), block("divider"), block("paragraph", run("Text")), block("paragraph"),
                      block("numbered_list_item", run("First")))
        self.assertEqual(got, [("h", 4, "Goal"), ("li", 0, False, "One **bold** [x](/members/duri_lee)"), ("li", 1, False, "Sub"),
                               ("li", 0, False, "Two"), ("hr",), ("p", "Text"), ("li", 0, True, "First")])

    def test_symbols_stay_text(self):
        for s in ("- not a list", "1. not a list", "# not a title", "a_b_c * d | e [f]", "3 < 5 > 2"):
            got = convert(block("paragraph", run(s)))
            self.assertEqual([body.key(b) for b in got], [("p", s)])
            self.assertEqual([body.key(b[0]) for b in body.parse_site(body.render_all(got))[0]], [("p", s)])

    def test_unknown_is_refused(self):
        for b in (block("callout", run("memo")), block("paragraph", run("u", underline=True)), block("table"), block("child_page"),
                  block("paragraph", run("x"), kids=[block("paragraph", run("y"))]), block("paragraph", run("page", href="/abc")),
                  block("bulleted_list_item", run("x"), kids=[block("paragraph", run("y"))]),
                  {"type": "image", "has_children": False, "kids": (), "image": {"type": "file", "file": {"url": "https://s3/x?sig=SECRET"}, "caption": []}}):
            with self.subTest(b["type"]), self.assertRaises(body.Unsupported) as e:
                convert(b)
            self.assertNotIn("SECRET", str(e.exception))

    def test_only_reading_and_no_private_columns(self):
        n = notion_api.Notion.__new__(notion_api.Notion)
        for path in ("pages", "blocks/x/children", "data_sources/x"):
            with self.assertRaises(notion_api.NotionError):
                n.call(path, {})
        asked = " ".join(notion_api.MEMBER_COLUMNS + notion_api.PROJECT_COLUMNS)
        self.assertIsNone(re.search("Birthday|번호|이메일|시작년월", asked))


class Key(unittest.TestCase):
    def key(self, token, **keychain):
        with mock.patch.dict(notion_api.os.environ, {notion_api.TOKEN: token}), mock.patch.object(notion_api.subprocess, "run", **keychain) as run:
            return notion_api.read_key(), run.called

    def test_token_is_used_before_keychain(self):
        self.assertEqual(self.key(" from-github\n"), ("from-github", False))

    def test_keychain_is_used_without_token(self):
        # 등록하지 않은 GitHub Secret은 빈 글자로 들어온다.
        self.assertEqual(self.key("", return_value=subprocess.CompletedProcess([], 0, "from-keychain\n")), ("from-keychain", True))

    def test_missing_key_is_reported(self):
        for keychain in ({"side_effect": FileNotFoundError}, {"return_value": subprocess.CompletedProcess([], 0, "\n")}, {"return_value": subprocess.CompletedProcess([], 44, "")}):
            with self.subTest(keychain), self.assertRaises(notion_api.NotionError):
                self.key("", **keychain)


class Photo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name) / "site"
        fixture.site(self.site)
        self.map = Path(tmp.name) / "map.json"
        path = Path(tmp.name) / "in.json"
        path.write_text(json.dumps(fixture.data()), encoding="utf-8")
        self.data = read_notion.load(path)
        self.mapping, _ = sync.pair(self.data, self.site)
        self.store = {}
        for r in self.data["projects"]:
            files = self.mapping["projects"].get(r["id"], {}).get("files", [])
            r["photos"] = [self.put(sync.site_files(self.site)["projects"][s].name[:4] + "_" + s, self.now(s)[1]) for s in files]
        self.go()  # 새 과제 초안 둘
        self.assertEqual(self.go(), {})

    def now(self, slug):
        p = sync.site_files(self.site)["projects"][slug]
        i = sync.front(sync.read(p))["image"]
        return i, (self.site / i).read_bytes()

    def put(self, name, data):
        key = f"/{len(self.store)}/{name}"
        self.store[key] = data
        return {"name": name, "key": key, "url": key}

    def go(self):
        changes, self.mapping, self.did, self.notes = sync.plan(self.data, self.mapping, self.site, self.store.__getitem__)
        sync.apply(changes, self.mapping, self.map)
        return {str(p.relative_to(self.site)): v for p, v in changes.items()}

    def modes(self):
        return {p: p.stat().st_mode for p in self.site.rglob("*") if p.is_file()}

    def row(self, word):
        return next(r for r in self.data["projects"] if word in r["title_ko"])

    def test_same_format_replaces_only_the_picture(self):
        self.data["members"][2]["position"] = "졸업생"
        modes = self.modes()
        self.assertEqual(len(self.go()), 1)
        self.row("험지")["photos"] = [self.put("new.png", picture())]
        self.assertEqual(list(self.go()), ["images/project/rough_platform/main.png"])
        self.assertEqual(self.now("rough_platform")[1], picture())
        self.assertEqual(self.modes(), modes)
        self.assertEqual(self.go(), {})

    def test_reuploaded_same_picture_changes_nothing(self):
        self.row("험지")["photos"] = [self.put("again.png", self.now("rough_platform")[1])]
        self.assertEqual(self.go(), {})

    def test_other_format_keeps_old_file(self):
        self.row("험지")["photos"] = [self.put("new.jpg", picture(fmt="JPEG"))]
        self.assertEqual(sorted(self.go()), ["_posts/project/2024-04-01-rough_platform.md", "images/project/rough_platform/main.jpg"])
        self.assertTrue((self.site / "images/project/rough_platform/main.png").exists())
        self.assertEqual(self.go(), {})

    def test_etri_year(self):
        r = self.row("연차")
        r["photos"][1] = self.put("2025_new.jpg", picture(fmt="JPEG"))
        self.assertEqual(list(self.go()), ["images/project/hand_2025/main.jpg"])
        r["photos"][1] = self.put("no_year.jpg", picture(fmt="JPEG", color="blue"))
        self.assertEqual(self.go(), {})
        self.assertIn("hand_2025", "\n".join(self.notes))

    def test_big_phone_photo_is_shrunk_and_location_removed(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # 옆으로 누운 사진
        exif.get_ifd(0x8825)[1] = "N"
        self.row("험지")["photos"] = [self.put("p.jpg", picture((4000, 3000), "JPEG", exif=exif))]
        self.go()
        im = Image.open(io.BytesIO(self.now("rough_platform")[1]))
        self.assertEqual((im.size, len(im.getexif())), ((1800, 2400), 0))

    def test_picture_used_in_body_is_not_overwritten(self):
        for slug, r in ((s, r) for r in self.data["projects"] for s in self.mapping["projects"][r["id"]]["files"]):
            old = self.now(slug) if r["photos"] else None
            if old and old[0] in sync.FRONT.sub("", sync.read(sync.site_files(self.site)["projects"][slug])):
                r["photos"] = [self.put("x.png", picture())]
                self.go()
                self.assertEqual((self.site / old[0]).read_bytes(), old[1])
                self.assertEqual(self.now(slug), (f"images/project/{slug}/main_2.png", picture()))
                self.assertEqual(self.go(), {})
                return
        self.fail("본문에 쓰인 대표 사진이 없음")

    def test_bad_photo_and_hand_changed_photo_are_left(self):
        r = self.row("험지")
        for bad in (b"not a picture", picture(fmt="WEBP")):
            r["photos"] = [self.put("b", bad)]
            self.assertEqual(self.go(), {})
        (self.site / "images/project/rough_platform/main.png").write_bytes(picture(color="green"))
        r["photos"] = [self.put("n.png", picture())]
        self.assertEqual(self.go(), {})
        self.assertIn("[직접 고침]", "\n".join(self.notes))

    FOREST = "_posts/project/2024-04-01-rough_platform.md"
    HUB = "_posts/project/2025-09-01-draft_two.md"

    def test_ex_employee_is_alumni_unless_hidden(self):
        rows = {m["name_ko"]: m for m in self.data["members"]}
        for m in rows.values():
            m["status"] = "Active Employee"
        self.assertEqual(self.go(), {})
        rows["최네오"]["status"] = rows["서온"]["status"] = "Ex-employee"
        c = self.go()
        self.assertEqual(list(c), ["_members/neo_choi.md"])
        self.assertEqual(c["_members/neo_choi.md"][1], c["_members/neo_choi.md"][0].replace("tier: master", "tier: alumni"))
        self.assertEqual(self.go(), {})
        rows["최네오"]["status"] = "Active Employee"
        self.assertEqual(list(self.go()), ["_members/neo_choi.md"])

    def test_position_order(self):
        def at(position=None, lab=None, status="Active Employee"):
            return sync.position_of({"position": position, "lab_position": lab, "status": status})
        self.assertEqual(at("표시 안 함", "석사과정", "Ex-employee"), "표시 안 함")
        self.assertEqual(at("석사과정", "석사과정", "Ex-employee"), "졸업생")
        self.assertEqual(at("박사과정", "석박사통합과정"), "박사과정")
        for lab, want in (("교수", "교수"), ("연구교수", "연구교수"), ("박사후연구원", "박사후연구원"), ("박사과정", "박사과정"),
                          ("석사과정", "석사과정"), ("학부연구원", "학부연구생"), ("석박사통합과정", None), ("연구지원", None), (None, None)):
            self.assertEqual(at(lab=lab), want)

    def test_blank_homepage_position(self):
        r = next(m for m in self.data["members"] if m["name_ko"] == "박세나")
        r["position"], r["lab_position"] = None, "석박사통합과정"
        self.assertEqual(self.go(), {})
        self.assertIn("석박사통합과정", "\n".join(self.notes))
        r["lab_position"] = "박사과정"
        self.assertEqual(list(self.go()), ["_members/sena_park.md"])

    def test_project_without_intro_takes_short_title_and_funder(self):
        r = self.row("초안 둘")
        r["mintitle"], r["funder"] = "짧은 이름", "IITP"
        c = self.go()
        self.assertEqual(list(c), [self.HUB])
        text = c[self.HUB][1]
        for part in ("\nmintitle: 짧은 이름\n", "\nfund: IITP\n", "published: false", "---\n#### Funding\n{%\n", "funders/iitp.png",
                     "# 비어 있음: title(영어 제목), image(사진), tags, role(역할), 본문\n"):
            self.assertIn(part, text)
        self.assertEqual(self.go(), {})
        r["mintitle"] = r["funder"] = None  # 빈칸이면 홈페이지 값을 둔다
        self.assertEqual(self.go(), {})

    def test_funder_change_on_existing_projects(self):
        self.row("햅틱")["funder"] = "한국연구재단"
        c = self.go()
        path = "_posts/project/2024-04-01-haptic_demo.md"
        self.assertEqual(list(c), [path])
        old, new = c[path]
        self.assertEqual(new, old.replace("fund: Electronics and Telecommunications Research Institute (ETRI)", "fund: NRF")
                         .replace("funders/etri.png", "funders/nrf.png").replace("https://www.etri.re.kr/intro.html", "https://www.nrf.re.kr/index"))
        self.assertIn("hanyang_erica_iucf.png", new)
        self.assertEqual(self.go(), {})
        self.row("연차")["funder"] = "IITP"
        self.assertEqual(len(self.go()), 3)

    def test_unknown_funder_keeps_logo_and_is_reported(self):
        self.row("험지")["funder"] = "없는기관"
        c = self.go()
        self.assertEqual(c[self.FOREST][1], c[self.FOREST][0].replace("fund: NRF, Korea Forest Service", "fund: 없는기관"))
        self.assertIn("로고 파일이 없어", "\n".join(self.notes))
        self.assertEqual(self.go(), {})

    def test_hand_changed_fund_is_left(self):
        p = self.site / self.FOREST
        p.write_text(p.read_text().replace("fund: NRF, Korea Forest Service", "fund: KFS"))
        self.row("험지")["funder"] = "IITP"
        self.assertEqual(self.go(), {})
        self.assertIn("[직접 고침]", "\n".join(self.notes))

    def test_new_draft_takes_short_title_and_funder(self):
        from test_sync import fake_project
        path = self.site.parent / "one.json"
        path.write_text(json.dumps({"members": [], "projects": [{**fake_project(), "intros": []}]}))
        self.data["projects"].append(read_notion.load(path)["projects"][0])
        text = next(iter(self.go().values()))[1]
        for part in ("mintitle: Sample Robot Project\n", "fund: NRF\n", "funders/nrf.png"):
            self.assertIn(part, text)
        self.assertNotIn("fund(", text)
        self.assertEqual(self.go(), {})

    def template(self, *first):
        """노션 새 과제 템플릿의 「홈페이지 소개」를 실제 변환 경로로 읽은 글."""
        todo = lambda s: run("[작성] " + s)
        blocks = (block("heading_4", run("Goal of This Project")), block("paragraph", *(first or [todo("과제의 목표를 적습니다.")])), block("divider"),
                  block("heading_4", run("Project Contents")), block("bulleted_list_item", todo("연구 내용을 적습니다.")), block("divider"),
                  block("heading_4", run("Participating Researchers")), block("bulleted_list_item", todo("영문 이름을 적습니다.")))
        return "\n".join(notion_api.markdown(Fake(blocks), "root"))

    def test_unfinished_intro_is_reported_not_copied(self):
        r, etri = self.row("험지"), self.row("연차")
        keep, year = r["intros"], etri["intros"][1]["text"]
        line = lambda *runs: "\n".join(notion_api.markdown(Fake([block("paragraph", *runs)]), "root"))
        for text in (self.template(), self.template(run("A finished goal.")), keep[0]["text"].replace("Integrate", "Combine") + line(run("[작성] 한 줄")),
                     keep[0]["text"].replace("Integrate", "Combine") + line(run("[작성]", bold=True), run(" 한 줄"))):
            r["intros"] = [{"label": "홈페이지 소개", "text": text}]
            self.assertEqual(self.go(), {})
            self.assertEqual([n for n in self.notes if "험지" in n and "작성" in n],
                             [f"[작성 중] {r['title_ko']}: 「홈페이지 소개」에 「[작성]」이 남아 있어 소개를 반영하지 않음"])
        r["intros"] = [{"label": "홈페이지 소개", "text": keep[0]["text"].replace("Integrate", "Combine")}]
        self.assertEqual(list(self.go()), [self.FOREST])  # 다 채우면 반영한다
        # 연차별 소개는 한 해라도 덜 채웠으면 셋 다 그대로 둔다
        etri["intros"][0]["text"] = etri["intros"][0]["text"].replace("lifting a pot", "lifting a pan")
        etri["intros"][1]["text"] = year + line(run("[작성] 한 줄"))
        self.assertEqual(self.go(), {})
        etri["intros"][1]["text"] = year
        self.assertEqual(len(self.go()), 1)

    def test_new_project_from_template(self):
        from test_sync import fake_project
        path = self.site.parent / "one.json"
        path.write_text(json.dumps({"members": [], "projects": [fake_project()]}))
        r = read_notion.load(path)["projects"][0]
        done, r["intros"] = r["intros"], [{"label": "홈페이지 소개", "text": self.template()}]
        self.data["projects"].append(r)
        (name, (_, text)), = self.go().items()
        self.assertIn("published: false", text)
        for part in ("작성]", "Goal of This Project", "Participating Researchers"):
            self.assertNotIn(part, text)
        self.assertEqual(self.go(), {})
        r["intros"] = done
        c = self.go()
        self.assertEqual(list(c), [name])
        for part in ("title: Development of a Sample Robot\n", "- First goal with **bold**\n", "funders/nrf.png", "published: false"):
            self.assertIn(part, c[name][1])
        self.assertIn("# 비어 있음: image(사진)\n", c[name][1])
        self.assertEqual(self.go(), {})

    def test_funder_without_logo_shows_short_name_only(self):
        r = self.row("초안 둘")
        r["funder"] = "IITP"
        self.go()
        r["funder"] = "한국산업단지공단"
        text = self.go()[self.HUB][1]
        self.assertIn("\nfund: KICOX\n", text)
        for part in ("iitp", "Funding", "***"):
            self.assertNotIn(part, text)
        self.assertEqual(self.go(), {})
        r["funder"] = "IITP"
        self.assertIn("funders/iitp.png", self.go()[self.HUB][1])
        # 학교 로고와, 로고가 있는 다른 기관의 로고는 남는다
        self.row("햅틱")["funder"] = "한국산업기술기획평가원"
        text = self.go()["_posts/project/2024-04-01-haptic_demo.md"][1]
        self.assertIn("\nfund: KEIT\n", text)
        self.assertIn("hanyang_erica_iucf.png", text)
        self.assertNotIn("etri.png", text)
        self.row("험지")["funder"] = "한국연구재단, 한국산업단지공단"
        text = self.go()[self.FOREST][1]
        self.assertIn("\nfund: NRF, KICOX\n", text)
        self.assertEqual(re.findall(r"funders/(\w+)", text), ["nrf"])
        self.assertEqual(self.go(), {})

    def filled_project(self, **k):
        from test_sync import fake_project
        path = self.site.parent / "one.json"
        path.write_text(json.dumps({"members": [], "projects": [{**fake_project(), **k}]}))
        r = read_notion.load(path)["projects"][0]
        r["photos"] = [self.put("a.png", picture())]
        self.data["projects"].append(r)
        return r, "_posts/project/2026-10-01-sample_robot_project.md"

    def public(self, name):
        return sync.is_public((self.site / name).read_text())

    def test_full_project_is_public_and_switch_hides_it(self):
        r, name = self.filled_project()
        self.go()
        self.assertTrue(self.public(name))
        before = (self.site / name).read_bytes()
        r["role"] = r["funder"] = None  # 공개된 글은 빈칸이 생겨도 내리지 않는다
        self.assertEqual(self.go(), {})
        self.assertIn("내리지 않음", "\n".join(self.notes))
        r["role"], r["funder"] = "Coordinator", "한국연구재단"
        self.data["projects"].remove(r)  # 줄이 지워진 것은 알리기만 한다
        self.assertEqual(self.go(), {})
        self.assertIn("노션 줄이 사라짐", "\n".join(self.notes))
        self.data["off"] = [r["id"]]
        self.assertEqual(list(self.go()), [name])
        self.assertEqual((self.site / name).read_bytes(), before.replace(b"---\n", b"---\npublished: false\n", 1))
        self.assertEqual(self.go(), {})
        self.data["off"] = []
        self.data["projects"].append(r)
        self.go()
        self.assertEqual((self.site / name).read_bytes(), before)
        self.assertEqual(self.go(), {})

    def test_draft_becomes_public_only_when_all_is_filled(self):
        r, name = self.filled_project()
        full = {k: r[k] for k in ("title_en", "role", "tags", "funder", "end", "intros", "photos")}
        r.update({k: [] if k in ("intros", "photos") else None for k in full})
        self.go()
        for k in full:
            self.assertFalse(self.public(name), k)
            self.assertIn("[비공개]", "\n".join(self.notes))
            r[k] = [{"label": "홈페이지 소개", "text": self.template()}] if k == "intros" else full[k]
            self.go()
        self.assertFalse(self.public(name))  # 소개에 [작성]이 남음
        r["intros"] = [{"label": "홈페이지 소개", "text": full["intros"][0]["text"] + "\n#### Results\n"}]
        self.go()
        self.assertFalse(self.public(name))  # 제목만 있는 부분이 있음
        r["intros"] = full["intros"]
        self.assertEqual(list(self.go()), [name])
        text = (self.site / name).read_text()
        self.assertTrue(text.startswith("---\ntitle: Development of a Sample Robot\n"), text[:200])
        self.assertIn("\ndate_end: 2027-09-30\n", text)
        self.assertEqual(self.go(), {})

    def test_hand_changed_publicness_is_left(self):
        p = self.site / self.FOREST
        p.write_text(p.read_text().replace("---\n", "---\npublished: false\n", 1))
        self.assertEqual(self.go(), {})
        r, name = self.filled_project(role=None)
        self.go()
        self.assertFalse(self.public(name))
        p = self.site / name
        p.write_text(p.read_text().replace("published: false\n", ""))  # 사람이 먼저 공개함
        self.assertEqual(self.go(), {})
        p.write_text(p.read_text().replace("First goal", "1st goal").replace("---\n", "---\npublished: false\n", 1))
        r["role"] = "Coordinator"  # 본문을 직접 고친 초안은 다 채워도 건드리지 않는다
        self.assertEqual(self.go(), {})
        self.assertFalse(self.public(name))

    def test_logo_is_filled_when_file_arrives(self):
        folder = self.site / "images/project/funders"
        self.row("초안 둘")["funder"] = "한국산업단지공단"
        self.row("험지")["funder"] = "한국연구재단, 한국산업단지공단"
        self.go()
        self.assertEqual(self.go(), {})
        (folder / "kicox.png").write_bytes(picture())
        c = self.go()
        self.assertEqual(sorted(c), sorted([self.HUB, self.FOREST]))
        self.assertEqual(re.findall(r"funders/(\w+)", c[self.HUB][1]), ["kicox"])
        self.assertEqual(c[self.HUB][1].count("#### Funding"), 1)
        self.assertEqual(re.findall(r"funders/(\w+)", c[self.FOREST][1]), ["nrf", "kicox"])
        self.assertEqual(self.go(), {})
        p = self.site / self.HUB  # 사람이 로고를 빼면 되살리지 않는다
        p.write_text(p.read_text().split("#### Funding")[0])
        self.assertEqual(self.go(), {})

    def test_funder_written_as_is_is_renamed_once_known(self):
        """기관을 모를 때 한글 그대로 적힌 글과 남은 옛 로고가, 이름을 알게 되면 고쳐진다."""
        r = self.row("초안 둘")
        r["funder"] = "IITP"
        self.go()
        known = sync.FUNDERS.pop("한국산업단지공단")
        try:
            r["funder"] = "한국산업단지공단"
            text = self.go()[self.HUB][1]
        finally:
            sync.FUNDERS["한국산업단지공단"] = known
        self.assertIn("\nfund: 한국산업단지공단\n", text)
        self.assertIn("iitp.png", text)
        c = self.go()
        self.assertEqual(list(c), [self.HUB])
        self.assertIn("\nfund: KICOX\n", c[self.HUB][1])
        self.assertNotIn("iitp.png", c[self.HUB][1])
        self.assertEqual(self.go(), {})

    def test_new_project_with_photo(self):
        from test_sync import fake_project
        path = self.site.parent / "one.json"
        path.write_text(json.dumps({"members": [], "projects": [fake_project()]}))
        r = read_notion.load(path)["projects"][0]
        r["photos"] = [self.put("a.png", picture())]
        self.data["projects"].append(r)
        self.assertEqual(sorted(self.go()), ["_posts/project/2026-10-01-sample_robot_project.md", "images/project/sample_robot_project/main.png"])
        self.assertEqual(self.now("sample_robot_project"), ("images/project/sample_robot_project/main.png", picture()))
        self.assertEqual(self.go(), {})


if __name__ == "__main__":
    unittest.main()
