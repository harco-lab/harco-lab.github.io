"""짝 표 mapping.json을 비밀번호로 잠가 mapping.enc로 만들거나 다시 푼다. 저장소에는 잠근 파일만 넣는다.

  python3 mapping_lock.py lock    mapping.json을 잠가 mapping.enc로 저장한다
  python3 mapping_lock.py open    mapping.enc를 풀어 mapping.json으로 저장한다(쓰던 것은 mapping.old.json으로 남긴다)

비밀번호는 환경 변수 NOTION_MAPPING_KEY나 맥 키체인에서 읽고 어디에도 출력하지 않는다.
"""
import json
import os
import subprocess
import sys

import notion_api
import sync

PLAIN, LOCKED = sync.HERE / "mapping.json", sync.HERE / "mapping.enc"
TOKEN, SERVICE = "NOTION_MAPPING_KEY", "harco-homepage-mapping"
# 맥(LibreSSL)과 GitHub(OpenSSL)에서 똑같이 풀리도록 방식을 모두 적는다.
CIPHER = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "600000", "-md", "sha256", "-a", "-pass", f"env:{TOKEN}"]


class LockError(RuntimeError):
    pass


def openssl(data, *options):
    key = notion_api.read_key(TOKEN, SERVICE, "짝 표 비밀번호")
    try:
        return subprocess.run([*CIPHER, *options], input=data, capture_output=True, timeout=120, env={**os.environ, TOKEN: key})
    except FileNotFoundError:
        raise LockError("openssl이 없어 짝 표를 잠그거나 풀지 못함") from None


def read_locked(locked=LOCKED):
    """mapping.enc -> 짝 표"""
    if not locked.exists():
        raise LockError(f"{locked.name}가 없음. 짝 표가 있는 컴퓨터에서 mapping_lock.py lock을 먼저 실행")
    r = openssl(locked.read_bytes(), "-d")
    try:
        if r.returncode:
            raise ValueError
        mapping = json.loads(r.stdout.decode("utf-8"))
        if not {"members", "projects"} <= set(mapping):
            raise ValueError
    except (ValueError, TypeError):
        raise LockError(f"{locked.name}를 풀지 못함. 비밀번호가 다르거나 파일이 깨짐") from None
    return mapping


def lock(plain=PLAIN, locked=LOCKED):
    """내용이 그대로면 다시 잠그지 않는다(잠글 때마다 파일이 달라진다). 새로 잠갔으면 True."""
    mapping = json.loads(sync.read(plain))
    if locked.exists() and read_locked(locked) == mapping:
        return False
    r = openssl(sync.read(plain).encode("utf-8"), "-salt")
    if r.returncode:
        raise LockError(f"짝 표를 잠그지 못함 (openssl 코드 {r.returncode})")
    sync.write(locked, r.stdout)
    return True


def unlock(plain=PLAIN, locked=LOCKED):
    """쓰던 mapping.json이 다르면 mapping.old.json으로 남긴다. 바꿨으면 True."""
    mapping = read_locked(locked)
    if plain.exists():
        old = sync.read(plain)
        try:
            if json.loads(old) == mapping:
                return False
        except ValueError:
            pass
        sync.write(plain.with_name("mapping.old.json"), old)
    sync.save_mapping(plain, mapping)
    return True


def main():
    if sys.argv[1:] not in (["lock"], ["open"]):
        raise SystemExit(__doc__)
    try:
        if sys.argv[1] == "lock":
            print("mapping.enc로 잠갔습니다." if lock() else "mapping.enc가 이미 같은 내용입니다.")
        else:
            print("mapping.json으로 풀었습니다." if unlock() else "mapping.json이 이미 같은 내용입니다.")
    except (LockError, notion_api.NotionError, OSError) as e:
        raise SystemExit(f"중단: {e}")


if __name__ == "__main__":
    main()
