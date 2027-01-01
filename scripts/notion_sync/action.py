"""GitHub Actions(.github/workflows/sync-notion.yml)에서 노션을 한 번 읽어 홈페이지 파일과 mapping.enc를 고친다.

  python3 action.py 요약.md    PR 본문으로 쓸 요약을 그 파일에 적는다

공개 저장소의 실행 기록은 누구나 볼 수 있다. 그래서 알림 내용, 이름, 모르는 오류의 내용은 출력하지 않는다.
"""
import sys
from pathlib import Path

import mapping_lock
import notion_api
import read_notion
import sync


def summary(files, notes):
    lines = ["## 요약", "",
             f"- 노션에서 바뀐 내용으로 홈페이지 파일 {len(files)}개를 고쳤습니다." if files else
             "- 홈페이지 파일은 그대로이고, 노션과 홈페이지의 짝 표(`mapping.enc`)만 바뀌었습니다.",
             f"- 프로그램이 고치지 않고 넘긴 알림이 {notes}건 있습니다. 공개 저장소라 내용은 적지 않습니다. "
             "맥에서 `python3 scripts/notion_sync/sync.py sync`로 볼 수 있습니다.", ""]
    if files:
        lines += ["## 바뀐 파일", "", *(f"- `{f}`" for f in files), ""]
    lines += ["## 병합하기 전에", "",
              "- 내용이 틀렸으면 노션을 고치고 다시 실행해 주세요. 이 브랜치를 직접 고치면 다음 실행 때 사라집니다.",
              "- 병합하지 않고 닫으면 다음 실행 때 같은 PR이 다시 열립니다.", ""]
    return "\n".join(lines)


def run(site, plain=mapping_lock.PLAIN, locked=mapping_lock.LOCKED, load=read_notion.load, download=notion_api.download):
    """한 번 맞춘다. (고친 파일, 알림 수, 짝 표가 바뀌었는지)"""
    mapping = mapping_lock.read_locked(locked)
    data = load(None)
    sync.check_ids(data, mapping)
    changes, new, _, notes = sync.plan(data, mapping, site, download)
    moved = bool(changes) or new != mapping
    if moved:
        sync.apply(changes, new, plain)
        mapping_lock.lock(plain, locked)
    return sorted(str(p.relative_to(site)) for p in changes), len(notes), moved


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    try:
        files, notes, moved = run(sync.HERE.parents[1])
    except (mapping_lock.LockError, notion_api.NotionError) as e:  # 이 둘의 문구에는 노션 내용이 없다
        raise SystemExit(f"중단: {e}")
    except Exception as e:  # 다른 오류의 문구에는 이름 같은 노션 내용이 섞일 수 있다
        raise SystemExit(f"중단: {type(e).__name__}. 맥에서 python3 scripts/notion_sync/sync.py sync를 돌려 원인을 확인하세요.") from None
    Path(sys.argv[1]).write_text(summary(files, notes), encoding="utf-8")
    print(f"고친 파일 {len(files)}개, 알림 {notes}건" if moved else f"노션과 같습니다. 알림 {notes}건")


if __name__ == "__main__":
    main()
