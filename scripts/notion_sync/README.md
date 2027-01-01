# 노션 동기화

노션 Members와 Project 표의 내용을 홈페이지 파일(`_members`, `_posts/project`, `images`)에 옮긴다.
노션은 읽기만 하고, 커밋과 push는 하지 않는다. 파일을 지우지도 않는다.

```bash
python3 scripts/notion_sync/run.py         # 1분쯤마다 다시 읽고 localhost:4000에 보여 준다. 끄기: Ctrl+C
python3 scripts/notion_sync/run.py once    # 한 번만 읽는다
python3 scripts/notion_sync/sync.py sync   # 바꿀 내용만 보여 준다
```

과제의 공개 여부는 노션이 정한다.

- 「홈페이지 공개」가 켜져 있고 칸, 대표 사진, 「홈페이지 소개」가 모두 차면 공개한다. 아니면 `published: false`인 초안으로 둔다.
- 소개에 「[작성]」이 남아 있으면 아직 안 채운 것으로 보고 옮기지 않는다.
- 이미 공개된 글은 빈칸이 생겨도 내리지 않고 알리기만 한다. 「홈페이지 공개」를 끄면 비공개로 바꾼다.
- 홈페이지 파일을 사람이 직접 고친 글은 덮어쓰지 않고 알린다.
- 새 지원기관은 `images/project/funders/`에 로고를 넣고 `sync.py`의 `FUNDERS`에 더한다.

필요한 것:

- macOS, Python 3.9 이상, `pyyaml`, `pillow`, 홈페이지를 띄우는 Ruby 환경
- 키체인의 노션 읽기 전용 키 (service `harco-homepage-notion`, account `harco`)
- 이 폴더의 `mapping.json`: 노션 줄과 홈페이지 파일의 짝 표. 저장소에는 넣지 않으므로 쓰던 컴퓨터에서 따로 옮긴다.
- `main`이 아닌 브랜치. `main`에서는 멈춘다.

시험은 가짜 홈페이지로 돌며 노션과 네트워크를 쓰지 않는다.

```bash
cd scripts/notion_sync && python3 -m unittest
```
