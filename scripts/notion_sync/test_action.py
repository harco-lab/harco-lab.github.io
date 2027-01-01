"""짝 표 잠그기와 GitHub Actions 실행 시험. 가짜 홈페이지로 돌며 노션과 네트워크를 쓰지 않는다."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import action
import fixture
import mapping_lock
import notion_api
import read_notion
import sync


def key(value):
    return mock.patch.dict(notion_api.os.environ, {mapping_lock.TOKEN: value})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.plain, self.locked = self.dir / "mapping.json", self.dir / "mapping.enc"
        password = key("시험 password")
        password.start()
        self.addCleanup(password.stop)


class Lock(Base):
    MAPPING = {"members": {"member-01": {"name_ko": "김하나", "file": "hana_kim"}}, "projects": {}}

    def setUp(self):
        super().setUp()
        sync.save_mapping(self.plain, self.MAPPING)
        self.assertTrue(mapping_lock.lock(self.plain, self.locked))

    def test_round_trip_hides_the_content(self):
        text = self.locked.read_text(encoding="ascii")
        for word in ("김하나", "hana", "member"):
            self.assertNotIn(word, text)
        self.assertEqual(mapping_lock.read_locked(self.locked), self.MAPPING)

    def test_same_content_is_not_locked_again(self):
        before = self.locked.read_bytes()
        self.assertFalse(mapping_lock.lock(self.plain, self.locked))
        self.assertEqual(self.locked.read_bytes(), before)

    def test_wrong_password_or_broken_file_is_reported(self):
        with key("other"), self.assertRaises(mapping_lock.LockError):
            mapping_lock.read_locked(self.locked)
        with key("other"), self.assertRaises(mapping_lock.LockError):  # 다른 비밀번호로 덮어쓰지 않는다
            mapping_lock.lock(self.plain, self.locked)
        self.locked.write_text("broken", encoding="ascii")
        with self.assertRaises(mapping_lock.LockError):
            mapping_lock.read_locked(self.locked)
        self.locked.unlink()
        with self.assertRaises(mapping_lock.LockError):
            mapping_lock.read_locked(self.locked)

    def test_open_keeps_the_previous_file(self):
        self.assertFalse(mapping_lock.unlock(self.plain, self.locked))
        self.plain.write_text('{"mine": 1}', encoding="utf-8")
        self.assertTrue(mapping_lock.unlock(self.plain, self.locked))
        self.assertEqual(json.loads(self.plain.read_text(encoding="utf-8")), self.MAPPING)
        self.assertEqual((self.dir / "mapping.old.json").read_text(encoding="utf-8"), '{"mine": 1}')


class Action(Base):
    def setUp(self):
        super().setUp()
        self.site = self.dir / "site"
        fixture.site(self.site)
        self.data = fixture.data()
        mapping, _ = sync.pair(self.load(), self.site)
        sync.save_mapping(self.plain, mapping)
        mapping_lock.lock(self.plain, self.locked)
        self.go()  # 과제 초안 둘을 먼저 반영한 기준 상태
        self.plain.unlink()  # GitHub에는 잠근 파일만 있다

    def load(self, _=None):
        path = self.dir / "in.json"
        path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        return read_notion.load(path)

    def go(self):
        return action.run(self.site, self.plain, self.locked, self.load)

    def test_nothing_changed(self):
        before = self.locked.read_bytes()
        files, _, moved = self.go()
        self.assertEqual((files, moved), ([], False))
        self.assertEqual(self.locked.read_bytes(), before)
        self.assertFalse(self.plain.exists())

    def test_change_reaches_the_site_and_the_locked_mapping(self):
        row = next(r for r in self.data["projects"] if r["title_ko"] == "[시험] 햅틱 장치")
        row["mintitle"] = "New Haptic Demo"
        before = self.locked.read_bytes()
        files, _, moved = self.go()
        self.assertEqual((files, moved), (["_posts/project/2024-04-01-haptic_demo.md"], True))
        self.assertIn("mintitle: New Haptic Demo", sync.read(self.site / files[0]))
        self.assertNotEqual(self.locked.read_bytes(), before)
        self.plain.unlink()
        self.assertEqual(self.go()[::2], ([], False))  # 새로 잠근 짝 표에서 이어진다

    def main(self, **run):
        out = io.StringIO()
        with mock.patch.object(action, "run", **run), mock.patch.object(action.sys, "argv", ["action.py", str(self.dir / "body.md")]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                action.main()
            except SystemExit as e:
                self.assertNotIn(e.code, (None, 0))
                out.write(str(e))
        return out.getvalue()

    def test_public_log_has_no_notion_content(self):
        self.assertNotIn("김하나", self.main(side_effect=ValueError("김하나: 잘못된 값")))
        self.assertIn("노션 응답 401", self.main(side_effect=notion_api.NotionError("노션 응답 401")))
        row = next(r for r in self.data["projects"] if r["title_ko"] == "[시험] 햅틱 장치")
        row.update(mintitle="New Haptic Demo", end="2030-01-01")  # 고칠 것 하나, 알림 하나
        result = self.go()
        self.assertGreater(result[1], 0)
        text = self.main(return_value=result) + (self.dir / "body.md").read_text(encoding="utf-8")
        self.assertIn("_posts/project/2024-04-01-haptic_demo.md", text)
        for name in [r["title_ko"] for r in self.data["projects"]] + [r["name_ko"] for r in self.data["members"]]:
            self.assertNotIn(name, text)


if __name__ == "__main__":
    unittest.main()
