"""노션 줄을 읽는 부분. path가 없으면 노션 API(notion_api.py), 있으면 사본 JSON을 읽는다.

load()가 돌려주는 모양:
  members : [{id, name_ko, name_en, position(홈페이지 직위), lab_position(Position), status, homepage_file,
              affiliation(현재 소속), affiliation_url, photos, intros}] (사본에 photos, intros가 없으면 None이고 보지 않는다)
  projects: [{id, title_ko, status, start, end, homepage_files, new_file,
              title_en, mintitle, role, tags(쉼표로 나눈 글), funder(지원기관),
              participants(멤버 id 목록), intros[{label, text}](「홈페이지 소개」 토글 안쪽 글),
              photos[{name, key, url}](「대표 사진」, 사본에는 없음)}]
  off     : 「홈페이지 공개」가 꺼진 과제의 id 목록 (사본에 없으면 [])
빈칸은 None(목록은 [])이다. id는 줄마다 고유하고 변하지 않아야 한다(API에서는 페이지 id).
"""
import json

import notion_api


def load(path):
    if path is None:
        raw = notion_api.fetch_all()
    else:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)

    def text(row, key):
        return (row.get(key) or "").strip() or None

    data = {
        "members": [
            {**{k: text(r, k) for k in ("id", "name_ko", "name_en", "position", "lab_position", "status", "homepage_file",
                                       "affiliation", "affiliation_url")},
             "photos": r.get("photos"), "intros": r.get("intros")}
            for r in raw["members"]
        ],
        "projects": [
            {**{k: text(r, k) for k in ("id", "title_ko", "status", "start", "end", "new_file",
                                       "title_en", "mintitle", "role", "tags", "funder")},
             "homepage_files": r.get("homepage_files") or [],
             "participants": r.get("participants") or [], "intros": r.get("intros") or [],
             "photos": r.get("photos")}
            for r in raw["projects"]
        ],
    }
    for kind, rows in data.items():
        ids = [r["id"] for r in rows]
        if None in ids or len(ids) != len(set(ids)):
            raise SystemExit(f"입력 오류: {kind}에 id가 없거나 겹치는 줄이 있습니다.")
    data["off"] = raw.get("off") or []
    return data
