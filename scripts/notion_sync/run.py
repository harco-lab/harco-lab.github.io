"""노션을 읽어 지금 브랜치와 localhost:4000에 반영한다. 노션에는 쓰지 않고, 커밋과 push도 하지 않는다.

  python3 run.py         켜 두면 1분쯤마다 노션을 다시 읽는다. 끄기: Ctrl+C
  python3 run.py once    한 번만 읽고 끝낸다
"""
import fcntl
import json
import re
import signal
import socket
import subprocess
import sys
import time

import body
import read_notion
import sync
from notion_api import NotionError

SITE, MAPPING = sync.HERE.parents[1], sync.HERE / "mapping.json"
URL, EVERY = "http://localhost:4000", 60
PREVIEW = ["bundle", "exec", "jekyll", "serve", "--host", "127.0.0.1", "--port", "4000", "--livereload", "--unpublished"]


def say(text):
    print(f"{time.strftime('%H:%M:%S')} {text}", flush=True)


def screen_on():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", 4000)) == 0


def once(last_notes):
    """한 번 맞춘다. (바뀐 점, 알림)"""
    branch = subprocess.run(["git", "-C", SITE, "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    if branch in ("", "main"):
        raise SystemExit("중단: main 브랜치에서는 고치지 않습니다. 다른 브랜치로 옮긴 뒤 실행하세요.")
    if not MAPPING.exists():
        raise SystemExit("중단: 짝 표 mapping.json이 없습니다. README.md를 확인하세요.")
    data = read_notion.load(None)
    mapping = json.loads(sync.read(MAPPING))
    sync.check_ids(data, mapping)
    changes, new_mapping, did, notes = sync.plan(data, mapping, SITE)
    if changes or new_mapping != mapping:
        sync.apply(changes, new_mapping, MAPPING)
    if notes != last_notes:
        fresh = [n for n in notes if n not in (last_notes or [])]
        if fresh:
            print("알림 (고치지 않은 것)\n" + "\n".join("  " + n for n in fresh), flush=True)
    if did:
        say(f"노션에서 바뀐 {len(did)}건을 반영했습니다. 화면은 몇 초 뒤 바뀝니다.")
        print("\n".join("  " + d for d in did), flush=True)
    return did, notes


def main():
    watch = sys.argv[1:] != ["once"]
    if sys.argv[1:] not in ([], ["once"]):
        raise SystemExit(__doc__)
    lock = open(sync.HERE / "notion.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("이미 다른 창에서 돌고 있습니다.")
    server = None
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        if watch and not screen_on():
            log = open(sync.HERE / "preview.log", "a")
            server = subprocess.Popen(PREVIEW, cwd=SITE, stdout=log, stderr=log, start_new_session=True)
            say("홈페이지 화면을 켜는 중입니다.")
            for _ in range(120):
                if screen_on() or server.poll() is not None:
                    break
                time.sleep(1)
            if not screen_on():
                raise SystemExit(f"화면을 켜지 못했습니다. {sync.HERE / 'preview.log'}를 확인하세요.")
        print(f"팀 {URL}/team   과제 {URL}/project", flush=True)
        notes = None
        while True:
            try:
                did, notes = once(notes)
                if not did and not watch:
                    say("노션과 같습니다. 바뀐 파일이 없습니다.")
                elif not did:
                    say("노션과 같습니다.")
            except (NotionError, body.Unsupported, ValueError, KeyError, TypeError, OSError) as e:
                say(f"이번에는 반영하지 못했습니다. {type(e).__name__}: {e}")
                if not watch:
                    raise SystemExit(1)
            except SystemExit as e:
                if not watch or re.search("브랜치|짝 표 mapping", str(e)):
                    raise
                say(str(e))
            if not watch:
                if not screen_on():
                    say("화면은 꺼져 있습니다. once 없이 실행하면 화면도 켜집니다.")
                return
            time.sleep(EVERY)
    except KeyboardInterrupt:
        print()
        say("끝냈습니다.")
    finally:
        if server and server.poll() is None:
            server.terminate()


if __name__ == "__main__":
    main()
