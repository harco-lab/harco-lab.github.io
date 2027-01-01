"""구성원 사진, 현재 소속, 소개, 새 인원 시험. 소개는 홈페이지 파일에서 거꾸로 만들어 쓴다."""
import unittest

import body
import notion_api
import sync
import test_api
from test_api import block, convert, picture, run

LABEL = {v: k for k, v in sync.LINKS.items()}


class Members(test_api.Photo):
    def setUp(self):
        super().setUp()
        for r in self.data["members"]:
            known = self.mapping["members"].get(r["id"])
            r["photos"], r["intros"] = [], []
            r["status"] = "Ex-employee" if r["position"] == "졸업생" else "Active Employee"
            if not known:
                continue
            text = sync.read(self.site / "_members" / f"{known['file']}.md")
            meta, content = sync.front(text), text[sync.FRONT.match(text).end():]
            blocks = [b[0] for b in body.parse_site(content)[0] if "Current Affiliation" not in str(b[0])]
            links = "".join(f"- {LABEL[k]}: {v}\n" for k, v in (meta.get("links") or {}).items())
            r["intros"] = [{"label": "홈페이지 소개", "text": links + "\n" + body.render_all(blocks)}]
            r["photos"] = [self.put(known["file"], (self.site / meta["image"]).read_bytes())]
            line = sync.AFFILIATION.search(text)
            r["affiliation"] = "지금 소속" if line else None
        self.assertEqual(self.go(), {})  # 지금 그대로면 아무것도 바뀌지 않는다
        self.assertEqual(self.go(), {})

    def who(self, name):
        return next(r for r in self.data["members"] if r["name_ko"] == name)

    def only(self, *paths):
        c = self.go()
        self.assertEqual(sorted(c), sorted(paths))
        self.assertEqual(self.go(), {})
        return c

    def intro(self, name, old, new):
        i = self.who(name)["intros"][0]
        self.assertEqual(i["text"].count(old), 1)
        i["text"] = i["text"].replace(old, new)

    def test_photo(self):
        self.who("박세나")["photos"] = [self.put("a.jpg", picture(fmt="JPEG"))]
        self.only("images/members/sena_park.jpg")
        self.who("박세나")["photos"] = [self.put("a.png", picture())]
        c = self.only("images/members/sena_park.png", "_members/sena_park.md")
        self.assertIn("image: images/members/sena_park.png\n", c["_members/sena_park.md"][1])
        self.who("박세나")["photos"] = []
        self.only()

    def test_affiliation(self):
        r = self.who("한여울")
        r["affiliation"], r["affiliation_url"] = "New Co.", "https://new.example/"
        old, new = self.only("_members/yeoul_han.md")["_members/yeoul_han.md"]
        a, b = ([l for l in x.splitlines() if "Affiliation" in l] for x in (old, new))
        self.assertEqual(b, ['#### **<i class="fas fa-paper-plane"></i> Current Affiliation : [New Co.](https://new.example/)**'])
        self.assertEqual(old.replace(a[0], b[0]), new)
        r = self.who("오나래")  # 소속 줄이 없던 졸업생
        r["affiliation"], r["affiliation_url"] = "Lab (A)", "https://a.example/x_(y)"
        self.assertIn("---\n#### **<i class=\"fas fa-paper-plane\"></i> Current Affiliation : [Lab (A)](https://a.example/x_%28y%29)**\n\n#### **Research",
                      self.only("_members/narae_oh.md")["_members/narae_oh.md"][1])
        r["affiliation"] = None
        self.only()
        self.who("박세나")["affiliation"] = "재학생은 표시하지 않음"
        self.only()

    def test_affiliation_before_leaving_shows_after_leaving(self):
        r = self.who("박세나")
        r["affiliation"] = "Some Co."
        self.only()
        r["status"] = "Ex-employee"
        c = self.only("_members/sena_park.md")["_members/sena_park.md"][1]
        self.assertIn("Current Affiliation : Some Co.**", c)
        self.assertIn("tier: alumni", c)

    def test_intro_and_links(self):
        self.intro("한여울", "Quadratic Programming", "Convex Programming")
        old, new = self.only("_members/yeoul_han.md")["_members/yeoul_han.md"]
        self.assertEqual(new, old.replace("Quadratic Programming", "Convex Programming"))
        self.intro("한여울", "- GitHub: yeoul\n", "- LinkedIn: https://www.linkedin.com/in/x\n")
        old, new = self.only("_members/yeoul_han.md")["_members/yeoul_han.md"]
        self.assertEqual(sync.front(new)["links"], {"email": "yeoul@example.com", "linked-in": "https://www.linkedin.com/in/x",
                                                    "home-page": "https://yeoul.example/me?usp=sharing"})
        self.assertEqual(new[sync.FRONT.match(new).end():], old[sync.FRONT.match(old).end():])
        self.intro("김하나", "- CV:", "- GitHub: abc\n- CV:")
        old, new = self.only("_members/hana_kim.md")["_members/hana_kim.md"]
        self.assertIn("\n  cv: ../assets/documents/cv/HanaKim_CV.pdf\n  github: abc\n#  github: old-name\ntier: pi\n", new)

    def test_every_member_every_line(self):
        n = 0
        for r in self.data["members"]:
            known = self.mapping["members"].get(r["id"])
            if not known:
                continue
            keep = r["intros"][0]["text"]
            links, want = sync.member_intro(keep)
            i = next(i for i, b in enumerate(want) if b[0] == "li")
            changed = want[:i] + [want[i][:-1] + ("Changed line",)] + want[i + 1:]
            r["intros"][0]["text"] = "\n".join(f"- {LABEL[k]}: {v}" for k, v in links.items()) + "\n\n" + body.render_all(changed)
            changes, _, _, _ = sync.plan(self.data, self.mapping, self.site, self.store.__getitem__)
            self.assertEqual([p.stem for p in changes], [known["file"]])
            old, new = next(iter(changes.values()))
            a, b = old.splitlines(), new.splitlines()
            self.assertEqual((len(a), sum(x != y for x, y in zip(a, b))), (len(b), 1), known["file"])
            r["intros"][0]["text"] = keep
            n += 1
        self.assertEqual(n, 8)

    def test_hand_edit_and_bad_intro_are_left(self):
        p = self.site / "_members/yeoul_han.md"
        p.write_text(p.read_text().replace("Hierarchical Control", "Hand edit"))
        self.only()
        self.intro("한여울", "Quadratic Programming", "Convex Programming")
        self.only()
        self.assertIn("[직접 고침] 한여울", "\n".join(self.notes))
        self.who("박세나")["intros"][0]["text"] += "\n\n<table>\n"
        self.only()
        self.assertIn("박세나 (sena_park.md): 소개를 고치지 않음", "\n".join(self.notes))
        self.who("이두리")["intros"] = []
        self.only()

    def test_alumni_description_follows_position_change_only(self):
        r = self.who("윤가람")
        r["lab_position"] = "박사과정"
        self.mapping["members"][r["id"]]["lab_position"] = "박사과정"
        self.only()
        self.assertIn("[문구 다름] 윤가람", "\n".join(self.notes))
        r["lab_position"] = "박사후연구원"
        old, new = self.only("_members/garam_yoon.md")["_members/garam_yoon.md"]
        self.assertEqual(new, old.replace("M.S. Researcher", "Post-doc Researcher"))

    def newcomer(self, **k):
        r = {"id": "new-1", "name_ko": "홍길동", "name_en": "Gil Dong Hong", "position": None, "lab_position": "석사과정",
             "status": "Active Employee", "homepage_file": None, "affiliation": None, "affiliation_url": None,
             "photos": [self.put("x.jpg", picture(fmt="JPEG"))],
             "intros": [{"label": "홈페이지 소개", "text": "- 이메일: [a@example.com](mailto:a@example.com)\n- GitHub: gd\n\n#### **Education**\n\n- One\n"}], **k}
        self.data["members"].append(r)
        return r

    def test_new_member_complete(self):
        self.newcomer()
        c = self.only("_members/gildong_hong.md", "images/members/gildong_hong.jpg")
        self.assertEqual(c["_members/gildong_hong.md"], (None, "---\nname: Gil Dong Hong\nimage: images/members/gildong_hong.jpg\n"
                         "description: M.S. Researcher\naliases:\nlinks:\n  email: a@example.com\n  github: gd\ntier: fourth\n---\n"
                         "#### **Education**\n- One\n"))

    def test_new_member_partial_then_filled(self):
        r = self.newcomer(photos=[], intros=[])
        self.assertIn("# 비어 있음: image(사진), links(이메일 등), 본문\n", self.only("_members/gildong_hong.md")["_members/gildong_hong.md"][1])
        r["photos"] = [self.put("y.png", picture())]
        r["intros"] = [{"label": "홈페이지 소개", "text": "- 이메일: a@example.com\n\nHello\n"}]
        c = self.only("_members/gildong_hong.md", "images/members/gildong_hong.png")["_members/gildong_hong.md"][1]
        self.assertNotIn("비어 있음", c)
        self.assertTrue(c.endswith("tier: fourth\n---\nHello\n"), c)

    def test_new_member_not_created(self):
        r = self.newcomer(status="To onboard")
        self.only()
        self.assertIn("[합류 전]", "\n".join(self.notes))
        for k in ({"name_en": None}, {"lab_position": "석박사통합과정"}, {"lab_position": None}, {"name_en": "Old Student"}):
            r.update({"status": "Active Employee", "name_en": "Gil Dong Hong", "lab_position": "석사과정", **k})
            self.only()
            self.assertIn("홍길동", "\n".join(self.notes))

    def test_new_alumnus(self):
        self.newcomer(status="Ex-employee", lab_position="박사과정", affiliation="X Co.")
        c = self.only("_members/gildong_hong.md", "images/members/gildong_hong.jpg")["_members/gildong_hong.md"][1]
        self.assertIn("description: Ph.D. Researcher\n", c)
        self.assertIn("---\n#### **<i class=\"fas fa-paper-plane\"></i> Current Affiliation : X Co.**\n\n#### **Education**\n", c)

    def test_line_break_and_first_intro_of_draft(self):
        self.assertEqual(convert(block("bulleted_list_item", run("a\nb", italic=True))), [("li", 0, False, "*a<br />b*")])
        r = self.row("초안 둘")
        r["intros"] = [{"label": "홈페이지 소개", "text": "#### Goal\n\n- One\n\n---\n\n#### Participating Researchers\n\n- A\n"}]
        r["funder"] = "IITP"
        c = self.only("_posts/project/2025-09-01-draft_two.md")["_posts/project/2025-09-01-draft_two.md"][1]
        self.assertIn("---\n#### Goal\n- One\n\n***\n\n#### Participating Researchers\n- A\n\n***\n\n#### Funding\n{%", c)


for name in dir(test_api.Photo):  # 과제 시험은 test_api.py에서 이미 돈다
    if name.startswith("test_") and name not in vars(Members):
        setattr(Members, name, None)

if __name__ == "__main__":
    unittest.main()
