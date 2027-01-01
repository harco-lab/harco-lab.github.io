"""구성원과 과제 본문 시험. 가짜 홈페이지(fixture.py)에서, 실제 명령을 그대로 돌린다."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import body  # noqa: E402
import fixture  # noqa: E402


class Scenario(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.site = self.dir / "site"
        fixture.site(self.site)
        self.original = self.files()
        self.data = fixture.data()
        self.save()
        self.run_cli("pair", "--write")
        self.run_cli("sync", "--apply")  # 과제 초안 둘을 먼저 반영한 기준 상태
        self.base = self.files()

    def save(self):
        (self.dir / "in.json").write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

    def run_cli(self, *args):
        r = subprocess.run([sys.executable, HERE / "sync.py", *args, "--input", self.dir / "in.json",
                            "--site", self.site, "--mapping", self.dir / "map.json"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def files(self):
        return {str(p.relative_to(self.site)): p.read_bytes() for p in self.site.rglob("*") if p.is_file()}

    def row(self, name):
        return next(r for r in self.data["members"] if r["name_ko"] == name)

    def sync_twice(self):
        """미리보기는 아무것도 안 쓰고, 두 번째 적용은 아무것도 안 바꾸는지 보고 달라진 파일을 돌려준다."""
        self.save()
        self.run_cli("sync")
        self.assertEqual(self.files(), self.base)
        self.run_cli("sync", "--apply")
        once, mapping = self.files(), (self.dir / "map.json").read_bytes()
        self.assertIn("바뀌는 점 0건", self.run_cli("sync", "--apply"))
        self.assertEqual(self.files(), once)
        self.assertEqual((self.dir / "map.json").read_bytes(), mapping)
        self.assertLessEqual(set(self.base), set(once), "파일이 지워짐")
        return {k: v for k, v in once.items() if self.base.get(k) != v}

    def lines(self, changed, path):
        old, new = (x[path].decode().splitlines() for x in (self.base, changed))
        return [l for l in old if l not in new], [l for l in new if l not in old]

    def test_0_baseline_no_member_change_two_drafts(self):
        new = {"_posts/project/2024-04-01-draft_one.md", "_posts/project/2025-09-01-draft_two.md"}
        self.assertEqual({k: v for k, v in self.base.items() if k not in new}, self.original)
        self.assertLessEqual(new, set(self.base))
        self.assertEqual(self.sync_twice(), {})

    def test_a_master_to_alumni(self):
        self.row("박세나")["position"] = "졸업생"
        c = self.sync_twice()
        self.assertEqual(list(c), ["_members/sena_park.md"])
        self.assertEqual(self.lines(c, "_members/sena_park.md"), (["tier: fourth"], ["tier: alumni"]))

    def test_b_master_to_phd(self):
        self.row("박세나")["position"] = "박사과정"
        c = self.sync_twice()
        self.assertEqual(list(c), ["_members/sena_park.md"])
        self.assertEqual(self.lines(c, "_members/sena_park.md"),
                         (["description: M.S. Researcher", "tier: fourth"], ["description: Ph.D. Researcher", "tier: third"]))

    def test_c_new_member(self):
        self.data["members"].append({"id": "member-99", "name_ko": "홍길동", "name_en": "Gil Dong Hong", "position": "석사과정"})
        c = self.sync_twice()
        self.assertEqual(list(c), ["_members/gildong_hong.md"])
        text = c["_members/gildong_hong.md"].decode()
        self.assertIn("name: Gil Dong Hong\nimage:\ndescription: M.S. Researcher\n", text)
        self.assertIn("tier: fourth\n", text)
        self.assertIn("# 비어 있음: image(사진)", text)

    def test_d_english_name_change(self):
        self.row("최네오")["name_en"] = "Ne-O Choi"
        c = self.sync_twice()
        self.assertEqual(list(c), ["_members/neo_choi.md"])
        self.assertEqual(self.lines(c, "_members/neo_choi.md"), (["name: Neo Choi "], ["name: Ne-O Choi"]))

    def test_new_row_never_overwrites_existing_file(self):
        self.data["members"].append({"id": "member-98", "name_ko": "옛학생", "name_en": "Old Student", "position": "학부연구생"})
        self.assertEqual(self.sync_twice(), {})

    # ---------- 과제 본문 ----------
    FOREST = "_posts/project/2024-04-01-rough_platform.md"

    def project(self, word):
        return next(r for r in self.data["projects"] if word in r["title_ko"])

    def edit_intro(self, word, old, new, n=0):
        intro = self.project(word)["intros"][n]
        self.assertEqual(intro["text"].count(old), 1)
        intro["text"] = intro["text"].replace(old, new)

    def test_body_one_line(self):
        self.edit_intro("험지", "Integrate multipurpose tools", "Combine multipurpose tools")
        c = self.sync_twice()
        self.assertEqual(list(c), [self.FOREST])
        self.assertEqual(c[self.FOREST], self.base[self.FOREST].replace(b"Integrate multipurpose tools", b"Combine multipurpose tools"))

    def test_body_year_section_and_fields(self):
        self.edit_intro("연차", "lifting a pot", "lifting a pan")
        self.edit_intro("연차", "역할: Coordinator", "역할: Co-investigator", 1)
        self.project("험지")["tags"] = "Terrain, Hydraulics"
        c = self.sync_twice()
        self.assertEqual(sorted(c), ["_posts/project/2024-03-01-hand_2024.md", self.FOREST, "_posts/project/2025-03-01-hand_2025.md"])
        self.assertIn(b"tags:\n  - Terrain\n  - Hydraulics\nfund:", c[self.FOREST])

    def test_caption_change_keeps_width(self):
        self.edit_intro("그림", "Right result", "New right result")
        c = self.sync_twice()
        path = "_posts/project/2023-09-01-figure_study.md"
        self.assertEqual(c[path], self.base[path].replace(b"Right result", b"New right result"))

    def test_hand_edit_is_not_overwritten(self):
        path = self.site / self.FOREST
        path.write_bytes(path.read_bytes().replace(b"Reduce fall", b"").replace(b"Four Scientific", b"4 Scientific"))
        self.base = self.files()
        out = self.run_cli("sync")
        self.assertIn("[직접 고침]", out)
        self.assertEqual(self.sync_twice(), {})
        self.edit_intro("험지", "Integrate multipurpose", "Combine multipurpose")
        self.assertEqual(self.sync_twice(), {})

    def test_hand_edit_outside_notion_does_not_block(self):
        path = self.site / self.FOREST
        path.write_bytes(path.read_bytes().replace(b"https://www.forest.go.kr", b"https://english.forest.go.kr"))
        self.base = self.files()
        self.edit_intro("험지", "Integrate multipurpose", "Combine multipurpose")
        c = self.sync_twice()
        self.assertIn(b"https://english.forest.go.kr", c[self.FOREST])
        self.assertIn(b"Combine multipurpose", c[self.FOREST])

    def test_unknown_notion_content_is_reported_not_copied(self):
        for bad in ('<callout icon="x">\n내부 메모\n</callout>\n', "![](notion-file-block://abc)\n",
                    "![](https://harco-lab.github.io/images/project/none/9.png)\n"):
            with self.subTest(bad=bad):
                keep = self.project("험지")["intros"][0]["text"]
                self.project("험지")["intros"][0]["text"] = keep + "\n" + bad
                self.assertEqual(self.sync_twice(), {})
                self.assertIn("고치지 않음", self.run_cli("sync"))
                self.project("험지")["intros"][0]["text"] = keep

    def test_missing_intro_keeps_body(self):
        self.project("험지")["intros"] = []
        self.assertEqual(self.sync_twice(), {})
        self.assertIn("[소개 없음]", self.run_cli("sync"))

    def test_new_project_with_intro(self):
        self.data["projects"].append(fake_project())
        c = self.sync_twice()
        self.assertEqual(list(c), ["_posts/project/2026-10-01-sample_robot_project.md"])
        text = c["_posts/project/2026-10-01-sample_robot_project.md"].decode()
        for part in ("title: Development of a Sample Robot\n", "published: false", "fund: NRF\n", "group: ongoing\n",
                     "#### Goal of This Project\n- First goal with **bold**\n",
                     "***\n\n#### Participating Researchers\n- [Hana Kim](/members/hana_kim)\n- [Duri Lee](/members/duri_lee)\n\n***\n\n#### Funding\n",
                     'image="images/project/funders/nrf.png"'):
            self.assertIn(part, text)

    def test_every_block_change_round_trips(self):
        """과제 글의 모든 블록을 하나씩 고치고, 빼고, 끼워 넣어 다시 읽으면 노션과 같고 Funding은 그대로인지."""
        n = 0
        for path in sorted((self.site / "_posts/project").glob("*.md")):
            text = path.read_text(encoding="utf-8").split("---\n", 2)[2]
            blocks = [b[0] for b in body.parse_site(text)[0]]
            tail = text[text.find("#### Funding"):]
            for i, b in enumerate(blocks):
                wants = [blocks[:i] + blocks[i + 1:]]
                wants += [blocks[:i + 1] + [x] + blocks[i + 1:] for x in (("p", "New text."), ("li", 0, False, "New item"), ("h", 4, "New"))]
                if isinstance(b[-1], str) and b[0] != "hr":
                    wants.append(blocks[:i] + [b[:-1] + (b[-1] + " changed",)] + blocks[i + 1:])
                for want in wants:
                    # 상위 항목 없는 하위 목록은 노션에 있을 수 없다.
                    if any(y[0] == "li" and y[1] > (x[1] + 1 if x[0] == "li" else 0) for x, y in zip(want, want[1:])):
                        continue
                    while want and want[-1][0] == "hr":
                        want = want[:-1]
                    out = body.merge(text, want)
                    self.assertEqual([body.key(x[0]) for x in body.parse_site(out)[0]], [body.key(x) for x in want])
                    self.assertTrue(out.endswith(tail))
                    n += 1
        self.assertGreater(n, 200)
        print(f"본문 고침 {n}가지", file=sys.stderr)


def fake_project():
    return {"id": "project-99", "title_ko": "[시험] 가짜 과제", "status": "수행중", "start": "2026-10-01", "end": "2027-09-30",
            "title_en": "Development of a Sample Robot", "mintitle": "Sample Robot Project", "role": "Coordinator",
            "tags": "Robot, Sample", "funder": "한국연구재단", "participants": ["member-01", "member-02"],
            "intros": [{"label": "홈페이지 소개", "text": "#### Goal of This Project\n\n- First goal with <b>bold</b>\n- Second goal\n\n---\n\n"
                        "#### Project Contents\n\nSome text costing \\$5.\n\n![A caption](https://harco-lab.github.io/images/project/figure_study/1.png)\n"}]}


if __name__ == "__main__":
    unittest.main()
