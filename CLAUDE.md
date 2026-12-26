# avatar-studio

## 공통

- 응답은 항상 한글로 출력, 장황하게 설명하지 않고, 한국 사람이 이해하기 쉽게 핵심위주로 출력함. 
- 그림(Figma 에셋)은 바꿀 수 없다. 에셋에 없는 모양은 기존 파트의 위치·크기에서 계산해 그려 넣는다.
- 모션·액팅을 만들 때는 **다른 모션과 자연스럽게 이어져야 하고, 눈·입·머리·효과가 하나의 동작으로 어우러져야
  한다.** 시작과 끝은 쉬는 얼굴로 이어지고, 바뀌는 순간은 한 프레임에 튀지 않는다. 동시에 여러 부위가 따로 놀지 않게
  함께 들어가거나(감정이 바뀔 때 깜빡임과 고개가 같이), 순서를 두어 한 가지씩(메롱: 혀 → 윙크 → 눈 뜸 → 혀 들어감) 움직인다.
  겹치는 동작끼리 같은 부위를 다투면(윙크 중 깜빡임, 두 눈 찡긋 위 윙크) 하나만 남긴다.
- 수치는 처음부터 확정하지 않는다. 만든 뒤 스튜디오에서 보고 조정한다. 사용자가 여러 번 보고 정한
  값(볼 홍조의 크기·진하기 등)은 바꾸기 전에 확인을 받는다.
- 여러 감정·아이템에 넓힐 일은 대표 몇 개를 먼저 만들어 보이고, 사용자가 보고 괜찮다고 하면 넓힌다.
- 모든 의상에 맞추는 것이 목표지만, 안 되는 아이템을 억지로 맞추느라 다른 옷의 완성도가 떨어지면 그 아이템만 예외로
  팔·다리 움직임을 포기한다(예: 동물 옷 setup036~041과 기모노 setup059~062는 팔을 움직이지 않는다, 모션 타입 `suit`).
  공통 규칙에 그 아이템용 예외를 덧대지 않는다.
- 꼭짓점이 너무 많은 옷(하의·양말·신발에서 2,000개 초과: `regions.HEAVY_POINTS`, 지금은 `bottom012`)은 다리를 따라 움직이면
  모션 용량이 수십 배가 되므로 그려진 그대로 두고, 입은 조합은 다리를 움직이지 않는다(모션 타입 `legfix`). 모션 탭 재생바 아래
  칩으로 모션의 용량·레이어·꼭짓점을 본다.
- 어색하다는 말이 거듭 나오면 방법을 덧대지 말고 되돌린다. 그 뒤 사용자가 정한 최소안으로 간다.
  시도했다가 뺀 방법은 이유와 함께 가이드에 남긴다.
- 확인 방법:
  - 스튜디오: `./studio.sh --open`. 서버는 실행할 때의 코드로 리깅하므로, 파이프라인을 고쳤으면 다시
    실행한다. 모션을 바꾸면 그 모션의 아이템 조각이 낡은 것이 되므로 스튜디오에서 다시 생성한다.
  - 카탈로그: 이 맥에 불러온 버전은 `catalogs/<버전>/`(git 제외)에 하나씩 있고 `catalogs/current`가 지금 버전을 가리킨다
    (`pipeline/catalog_store.py`, `docs/catalog-versions.md`). 처음 열면 「카탈로그 없음」 화면이 뜨니 마스터 json을 불러온다
    (터미널은 `./fetch_catalog.sh <json>`). 전환하면 서버가 다시 켜진다. 모션 조각(`rigged/`)·점검 기록·아이템 모션 설정은 버전마다 따로다.
    새 버전은 기본 몸·얼굴, 기준 아바타, 레이어 규칙이 이전 버전과 같을 때만 그림이 같은 아이템의 모션 조각을 이전 버전에서 가져오고
    (`pipeline/catalog_art.py`), 새 아이템은 「신규」, 그림이 바뀌었는데 설정이 있는 아이템은 「다시 맞춰야 함」으로 표시한다.
    시험·엔진 기준 파일은 `tests/fixtures/catalog/`(0.52.5)로만 돈다(`AVATAR_CATALOG_DIR`, `tests/conftest.py`).
  - 스튜디오 메뉴(2026-12-26): 아이템 [아이템 · 세트](움직임은 아이템 칸의 「움직임」 단추), 모션 [모션 · 작업 기록], 연기, 출시 [모아보기 · 점검 · 릴리즈], 리깅. 탭을 더하면
    `catalog/viewer.html`의 `#modes`(메뉴는 `data-menu`)와 `main.js`의 `TAB_NOTES`(탭에 마우스를 올리면 나오는 한 줄 설명)에 함께 넣고, 시험은 `tests/open_tab.js`로 탭을 연다.
  - 감정 모션 전체 보기: `./run.sh --open` → `output/index.html`
  - 스튜디오 **점검**: 모션 탭(이 아바타의 모든 모션)과 연기 탭 「대본」(지금 대본)의 `점검` 버튼. 프레임마다 그려 깜빡임·급변·시작/끝 자세·몸 앞 팔·입 떨림을 찾는다(`pipeline/checks.py`). 모션·액팅을 고친 뒤 한 번 누른다.
  - 스튜디오 **점검 탭**: 공통의 모션(대표 조합 `catalog/check_combos.json`)·액팅(전체 감정 보기 × 인상 1~4, 기본 꺼짐: v2를 파이프라인으로 옮기기 전까지 v1 조합으로 본다),
    파츠 v1의 의상 영역·몸 앞 팔, 파츠 v2의 외곽선(v2 옷 × 리깅 테스트 포즈, `tools/pose_rig_lab/outline_check.py`)·조합(상의·신발 × 하의 전체, 일체형 한 벌씩 × 포즈: 허리·신발 틈과 옆으로 나온 조각, `tools/pose_rig_lab/combo_check.py`)과 확인된 그림(「기준으로 저장」한 그림 `check_base/`와 달라진 옷)을 한 번에(`tools/check_all.py`, 전체 약 10분, 빠른 점검 약 1분 반; 지난번과 같은 모션은 다시 그리지 않는다: `catalogs/<버전>/check_cache`). 대상만 다른 같은 문제(인상마다 같은 입 떨림, 색만 다른 옷)는 하나로 묶어 보인다. 기록마다 새로 생긴 문제를 표시하고, 문제 아님으로 숨긴 것은
    `catalog/check_ignores.json`에 남는다. 규칙·모션을 크게 바꾸면 빠른 점검, 끝낼 때 전체 점검.
    점검할 때마다 `catalogs/<버전>/check_runs/<날짜-시각>/`에 기록이 남고, 「기록」 메뉴에서 예전 것을 골라 불러온다. 남겨 둘 기록은
    「보관」을 눌러 이름을 붙이면 `catalogs/<버전>/check_kept/<날짜-시각>/`에 복사된다(`build`를 지워도 남는다).
  - **점검 체크리스트** `docs/check-checklist.md`: 점검에서 나온 문제를 고치면 `catalog/check_fixed.json`에 경우(묶음·대상·모션·종류)·원인·
    고친 곳·다시 안 생기게 한 장치를 적고 `tools/check_all.py --checklist`로 문서를 다시 만든다. 같은 경우가 다시 나오면 점검 결과에
    「전에 고친 문제가 다시 생김」, 숨긴 것이 다시 나오면 「이전에 숨김」으로 나온다.
  - 걸린 시간: 스튜디오 서버가 요청·작업·화면 단계마다 걸린 시간을 `build/studio_timing.jsonl`에 남긴다.
    `.venv/bin/python tools/timing_report.py`로 어디서 시간이 드는지 본다(`--since HH:MM`, `--last N`).
  - 테스트: `.venv/bin/python -m pytest tests/`
  - 맥 앱(`app/`): 빌드 `./app/build.sh`(커밋하지 않은 변경이 있으면 멈춤, `--dirty`로 허용), 확인 `./app/verify.sh`, 셸 시험 `cd app && npm test`. 앱의 Python 패키지 버전은 `app/python-constraints.txt`로 고정한다(`requirements.txt`를 바꾸면 함께 고친다, `app/README.md`). 설치·사용·빌드 설명은 `docs/studio-app.md`.
  - git worktree(`catalogs/`가 없음)에서는 점검 도구(`tools/outfit_check.py`, `arm_front_check.py`, `face_sheet.py`, `outfit_frames.py` 등)에
    `AVATAR_CATALOG_DIR=tests/fixtures/catalog`를 준다. 안 주면 「카탈로그를 먼저 불러오세요」로 멈춘다.
- 맥 앱(`docs/studio-app.md`): 저장소 뿌리(`ROOT`) 아래에 쓰는 코드는 `pipeline/app_paths.py`의 `data_path`를 거친다. 앱은 자기 묶음(`ROOT`) 안에 쓰지 않고 `AVATAR_DATA_DIR` 아래에만 쓴다.
  Node나 Chrome이 필요한 기능은 앱 모드(`AVATAR_APP=1`)에서 숨기고 엔드포인트를 `studio_server.APP_LEFT_OUT`에 더한다.
- 커밋은 아이템 하나 또는 감정 하나(같은 원인이면 묶음)에 하나. 제목은 바뀐 움직임을 영어 문장으로
  쓴다(`Accessories: the octopus hat's nose sniffs`, `Sulky: stare at the middle of the screen, ...`).

## 액세서리 모션

액세서리 보조 모션(`pipeline/accessories.py`, 설정 `accessory_parts.json`: 버전 폴더와 git 두 곳, 아래 탭 문단)을 추가하거나 고치기 전에
`docs/accessory-motion-guide.md`를 읽는다. 자주 틀린 규칙:

- 느리고 잔잔하게 만든다. "느리게"는 주기를 늘리지 않고 30프레임 안에서 움직이는 구간을 길게 해서 만든다.
- 계속 반복하지 말고, 했다가 쉰다. 큰 동작은 모션 한 번에 한 번만 하고 60프레임 안에 끝낸다.
- 회전은 아주 살짝만 준다. 빙빙 도는 모션은 실제로 도는 물건에만 쓴다.
- 손에 든 아이템은 앞·뒤 레이어(`<id>`, `<id>_back`)를 한 뼈에 붙인다. 그러지 않으면 갈라져 보인다.
- 반복 주기는 30프레임의 약수, 0프레임은 가만히 있는 자세.
- 움직이면 '모션' 배지가 있어야 한다. 배지 없이 움직이면(설정 없이 꼬리 뼈를 따라 휨) 설정을 넣거나 움직이지 않게 고친다.
- 단단한 물건(아이스크림·부채·칼·막대)은 휘거나 출렁이지 않는다. 몸 뒤 백아이템은 `tailsway`가 있을 때만 꼬리로 휜다.

종류를 새로 만들거나 바꾸거나 지우면 가이드의 종류 표와 사례도 함께 고친다.

스튜디오 아이템 탭에서 고른 헤어 · 악세사리 · 바디템 칸의 「움직임」(`catalog/studio/items.js`, `/api/item-motion/*`)은 아이템 하나의 보조 모션을 아바타와 상관없이
만들고, 지금 쓰는 카탈로그 버전 폴더의 `accessory_parts.json`(헤어는 `hair_motion.json`)을 읽고 쓴다(`catalogs/<버전>/`). git의 `catalog/accessory_parts.json` ·
`catalog/hair_motion.json`은 시험의 설정, 맥에서 처음 카탈로그를 불러올 때 복사하는 시작 설정이다(`accessory_parts.json`은 엔진 기준 파일
`engine/scripts/fixtures.sh`의 설정이기도 하다).
git 파일을 고치면 시험과 앞으로의 첫 불러오기가 바뀌고, 스튜디오가 지금 쓰는 버전은 바뀌지 않는다. 스튜디오가 쓰는 설정을 바꾸려면 버전 폴더의 파일을
고치거나 스튜디오에서 저장한다. 고치기 전에 `docs/item-motion.md`를 읽는다.

- 헤어(`pipeline/hair_motion.py`, `hair_plan.py`, 가이드 6절)는 모든 헤어가 기본으로 끝만 휘어 고개를 따라 출렁인다(정수리 · 이마 위는 고정, 0 · 마지막 프레임은
  쉬는 모양). 설정은 `hair_motion.load()`로만 읽는다. `with_hair`는 리그 · 모션의 사본에만 더하고 `item_rig`에 넣지 않는다(엔진 묶음이 바뀌지 않게). 엔진은 묶음의 `hair/<아이템>.json`(`engine_bundle.hair_pack`)으로 같은 계산을 해서 휜다.
  움직임 계산을 바꾸면 `hair_motion.VERSION`을 올린다.
- 아이템 전용 움직임(`u_<아이템>_<번호>`, `accessories.MOVES`)은 숫자 데이터다. 새 움직임 종류를 코드로 만들지 않고 `MOVES`에 더한다.
- 프리뷰는 `accessories.overridden`으로 저장 전 설정을 쓴다. `load()`를 거치지 않고 설정 파일을 직접 읽는 곳을 만들지 않는다.
- 아이템 탭의 목록(`avatar.js`의 `renderGrid`, 「모션 있음 / 없음 / 신규」로 거름) → 고른 칸의 「움직임」 → 아이템 편집 화면(`itemedit.js`, 아바타 모션 편집 화면과 같은 3단:
  아이템만 / 입혀 보기 프리뷰, 이력, 내보내기, 모션이 있으면 빨간 「삭제」: 묻고 나서 설정을 비워 저장)이다. 편집 화면에서 나갈 때 바꾼 카드가 있으면 묻는다(탭 단추도).
- 화면은 요청 → 연출안 카드다(아바타 모션과 같은 방식: 부분마다 문장 · 선택지 · 코멘트 · ✕ · 「다시 다듬기」). AI는 연출안을 받을 때 한 번만
  부르고, 카드를 설정으로 바꾸는 것은 서버(`item_plan.brief_of_plan` → `item_brief.rules_of`)가 한다. 요소 id를 화면에 보이지 않는다(부분은 프리뷰 박스로 고른다).
- 같은 요소의 같은 쪽을 두 종류가 고르면 서버가 거절한다(`item_brief.clash`). 뒤의 종류가 움직이지 않기 때문이다.

## 의상 팔·다리 영역

의상이 팔·다리 모션에서 끌려가거나 조각이 남는 문제(`pipeline/regions.py`, `pipeline/splitting.py`)를 고치기 전에
`docs/outfit-regions.md`를 읽는다. 특히 **실패 사례** 표와 **반복하지 않기 위한 작업 순서**. 자주 틀린 규칙:

- 숫자(점검표의 어긋난 픽셀)만 보고 끝내지 않는다. `tools/outfit_frames.py`로 모션 프레임을 확대해서 본다.
- 규칙 하나를 고치면 전에 고친 아이템(top005·top011·top013·top021·top025·top029·top034·setup011·setup018·setup019·setup033)을 모두 다시 본다.
- 그려진 선은 길이 방향으로 자르지 않는다. 경계를 넘는 가는 조각은 제자리(몸통·소매)로 돌려보낸다.
- 새로 고친 사례는 가이드의 실패 사례 표와 `tests/test_regions.py`의 `REGRESSIONS`에 더한다.

## 관절 규칙

팔·다리를 어디서 얼마나 굽히는지는 `pipeline/joint_rules.py` 한 곳에 있다. 각도를 직접 돌려 보며 정한 방식(가중치로 휨)이고, 리깅 탭·엔진·
모션·액팅이 이 값을 읽는다. 각도를 다른 파일에 따로 적지 않는다.

- 어깨는 고정이다. 숨쉬기 정도(2.5°)만 흔들린다. 자세는 팔꿈치·엉덩이·무릎으로 만든다.
- 팔꿈치는 양쪽 모두 바깥으로 들거나 몸 앞으로 접는다. 접으면 그 팔의 앞 사본을 켠다(오른팔 +, 왼팔 − 방향).
- 다리는 옆으로 벌리기·모으기와 무릎 굽히기만 된다. 치마·코트·로브 밑에서는 다리가 옷 옆으로 나오지 않는 각도까지만(`leg_limits`).
- 앞뒤 순서는 몸 < 다리(왼 < 오른) < 왼팔 < 오른팔. 쉬는 자세의 그림은 바꾸지 않고, 모션에서 필요할 때만 올린다.
- 모든 모션·액팅·리깅 포즈는 `joint_rules.conform`을 거친다(`motions.ALL`, `acting._motion`, `rig_pose.pose_motion`).
  범위를 넘는 키는 범위 끝으로 잘린다. 새 모션은 처음부터 범위 안의 각도로 만든다. 범위를 넘는 값을 넣고 자동으로 잘리게 두지 않는다.
- 저장되는 모션의 다리 각도는 모든 치마·코트에서 다리가 옷 밖으로 나오지 않아야 한다(아이템마다 따로 구워져 조합별로
  줄일 수 없다). 다리 모션을 만들거나 고치면 `tools/outfit_check.py`의 "옷 밖으로 나온 다리"로 확인한다.
- 팔꿈치·엉덩이·무릎의 범위는 `catalog/joint_rules.json`에 있다(리깅 탭 「관절 허용 범위」에서 미리 보고 「저장」하면 이 파일을 쓰고 서버가 다시 켜진다).
  저장한 뒤 다시 만들 것(모션 조각, 엔진 기준 파일)은 리깅 탭 「점검·적용 → 업데이트 필요」가 보인다. 파츠 v2의 관절 범위는 리깅 테스트 「관절 허용 범위」(`tools/pose_rig_lab/joint_rules_v2.json`, 기본 자세에서 돌린 양)로 따로다.
  규칙을 바꾸면 리깅 탭의 팔·손, 다리 탭에서 대표 아바타(바지·치마·원피스·로브)로 보고, 엔진과 파이프라인 그림이 같은지
  (`tests/test_viewer.py`의 `test_the_rig_engine_draws_what_the_pipeline_draws`) 확인한다.

## 몸 앞으로 오는 팔 (턱 괴기)

팔은 몸 뒤층에 그려져서, 팔을 몸 앞으로 모으는 모션은 그 팔의 앞 사본(`auto_rig.arm_front_copies`, 양쪽 팔 모두 있고 왼팔 사본이
오른팔 사본 아래)을 켠다. 사본·윤곽선·팔 모션을 고치기 전에 `docs/emotion-motion-guide.md` 3.5.1절을 읽는다. 자주 틀린 규칙:

- 쉬는 자세에서 사본을 켜기 전후의 그림이 같아야 한다. 다르면 손이 올라가기 시작할 때 깜빡인다(스웨터 몸판·줄무늬·민소매 가장자리).
- 사본에 원래 팔에 붙은 것을 모두 담는다. 장갑·든 것(아래팔 아래 뼈의 파트)을 빠뜨리면 사라진다.
- 사본 한 층 안에서는 아래팔을 위팔보다 나중에 그린다. 아니면 접힌 아래팔 위로 위팔 솔기 선이 보여 팔이 뒤로 접힌 것 같다.
- 윤곽선은 옷의 선과 같게(검정 15%) 사본 뒤에 그리고, 팔이 움직이는 중에만 켠다. 사본에 없는 선을 쉬는 팔에 켜지 않는다.
- 사본의 앞뒤: 아래팔 사본은 모든 위팔 사본 위, 쉬는 자세용 조각(가장자리·덮개)은 그 위, 모두 모자·안경·표정 아래.
- **손에 든 아이템**(오른손 또는 두 손: 바벨·방망이·쥐 인형·꿀단지)은 손 동작 모션 동안 사라졌다가 쉬는 자세로 돌아오면
  나타난다(4프레임에 걸쳐). 자동이다(`auto_rig.held_items`, `motions.with_held`): 새 아이템·새 모션도 따른다. 장갑처럼
  손을 덮어 끼는 것은 제외. 왼손에만 든 것(요술봉·풍선)은 왼팔이 움직이는 동안만 사라진다(`held_L`). 양팔로 안아 몸을 덮는
  것(상자 item016)은 의상으로 잘못 분류되므로 `catalog/fixes.json`의 `heldWhole`에 적는다: 자르지 않고, 팔이나 다리가 움직이는
  동안 사라진다(`held_all`). 손 동작을 새로 만들면
  든 아이템(item013·item021·Item031, 왼손 item023)으로 확인한다.
  쉬는 자세의 앞뒤와 달라지면 켜는 순간 튄다.
- 고친 뒤 `tools/arm_front_check.py`로 모든 상의·일체형·손 아이템·머리·모자를 본다. 숫자(쉬는 자세 변화 px)와 프레임을 둘 다 본다.
  의상 점검(`tools/outfit_check.py`)도 함께 돌린다.

## 파츠 v2 조각 고치기

옷 화면(아이템 탭에서 옷 고르기 → 「포즈별 보기 · 메모」 → 「움직여 보기 · 고치기」)의 「조각 수정」 카드에서 v2 옷의 조각을 점 편집하거나 디자이너 SVG로 바꾼다(`tools/pose_rig_lab/parts_edit.js`,
저장은 `tools/pose_rig_lab/part_overrides.json`, `PUT /api/rig-test/parts`). 고치기 전에 `docs/parts-v2.md`의 「조각 고치기」를 읽는다.
`page.html`이나 `parts_edit.js`를 고치면 `tools/pose_rig_lab/build.py --page-only`로 페이지를 다시 만든다.
페이지의 그림에 새 태그나 필터를 쓰면 「Lottie 내보내기」(`pipeline/parts_v2_lottie.py`)도 읽게 한다. 모르는 것은 거절한다(`docs/parts-v2.md` 「Lottie 내보내기」).
페이지의 휘는 규칙(`rigSvg`와 그 아래 함수)을 고치면 `engine/core/src/v2`도 같이 고치고 `engine/scripts/fixtures.sh` → `cargo test`로 같은지 본다(`docs/parts-v2.md` 「엔진이 직접 그리기」). 조각이나 모션만 고쳤으면 `tools/pose_rig_lab/v2_kit.js`로 다시 내보낸다.
바꾸거나 고친 조각은 「Claude 검사」(`pipeline/part_check.py`, AI 작업 큐 `partcheck`)가 리포트 카드와 수정 제안을 준다. AI의 수정 제안은 숫자 데이터(옮기기·크기·색·되돌리기·
M/L/C/Z 경로)로만 받고 `part_check.clean_report`를 거친다. 화면은 AI의 글을 `esc`로만 넣는다.

디자이너가 올린 상의 · 하의 SVG(「시안」, 아이템 탭의 「+ SVG 올리기」: `pipeline/outfit_drafts.py`, `tools/pose_rig_lab/draft.py`, `catalog/studio/drafts.js`)를 고치기 전에
`docs/parts-v2.md`의 「시안」을 읽는다. 올린 SVG는 밖에서 온 입력이다: `clean_svg`가 허용한 태그와 속성만 받고, 고쳐서 받지 않고 거절한다.

## 모아보기

대표 상의·일체형을 고른 자세로 한 번에 보는 페이지(`tools/joint_split/`, 스튜디오의 모아보기 탭 또는
`.venv/bin/python tools/joint_split/server.py` → http://127.0.0.1:8777/). 엔진과 같은 방식(가중치로 휨)으로만 그린다.
자세는 `catalog/studio/rig.js`의 `RIG_ARMS`·`RIG_LEGS`(모아보기만 쓴다)이고 팔 줄과 다리 줄로 나뉜다. 한 줄만 고르면 나머지는 쉬는 자세로, 두 줄에서
함께 고르면 팔 자세마다 다리 자세를 합쳐 그린다. 결과는 의상을 2열로 놓는다. 치마·코트 밑 다리는 그 옷의 한계(`leg_limits`)까지만 돌린다.
팔꿈치를 몸 앞으로 접으면 리깅 탭의 엔진(`catalog/rig_engine.js`)과 같은 규칙으로 그 팔의 앞 사본을 켠다.

- 상단에서 파츠 v2를 고르면 모아보기는 이 페이지 대신 리깅 테스트 페이지의 모아보기(`catalog/rig_test/index.html?view=grid`, `tools/pose_rig_lab/page.html`)를
  연다: v2로 바꾼 옷(상의는 샘플 바지, 하의는 샘플 셔츠와, 일체형은 한 벌 통째로)을 리깅 테스트의 포즈로 한 줄에 옷 하나씩, 고른 포즈를 그 줄 폭에 맞춰(포즈 하나 최대 240px) 그린다. 서버 없이도 열린다.
- 자세 목록은 `catalog/studio/rig.js`의 `RIG_ARMS`·`RIG_LEGS`와 페이지에 같은 내용으로 있다. 한쪽을 고치면
  다른 쪽도 고친다(`tests/test_lab.py`가 다르면 실패한다).

- 팔·다리를 관절에서 둥근 끝 조각으로 잘라 돌리는 방식은 해 봤다가 뺐다. 다시 시도하지 않는다. 이유는
  `docs/outfit-regions.md`의 "해 봤다가 뺀 방법"에 있다.
- 팔을 들거나 굽힐 때의 문제는 의상 영역 쪽(`pipeline/regions.py`, `pipeline/splitting.py`, `pipeline/weights.py`)에서
  모든 옷에 공통인 규칙으로 고친다.
- 이 페이지를 고치면 고치기 전후로 같은 옷·같은 자세의 그림이 같은지 비교한다(그리기 코드를 정리하다 결과가 달라진 적이 있다).
- 굽힘의 결함은 바깥쪽에만 보인다. 자세는 양방향으로 본다.

## 감정·상태 모션

감정·상태 모션(`pipeline/motions.py`, `pipeline/generated.py`)을 추가하거나 고치기 전에
`docs/emotion-motion-guide.md`를 읽는다. 자주 틀린 규칙:

- 어떤 아바타 조합에도 맞는 공통 모션으로 만든다.
- 0프레임과 마지막 프레임은 쉬는 얼굴. 들어감(`on`) → 유지 → 돌아옴(`off`), `face_span`을 적는다.
- 효과는 필요한 영역에만(무서움 그림자는 눈까지), 한 줄로 쭉 가지 말고 끊어서 자연스럽게.
- 그래픽(땀방울·하트·기호)은 플랫하게: 테두리 없는 단색 면이나 단순한 선. 테두리·하이라이트·흰 테두리를 넣지 않는다.
- 팔은 위팔을 거의 두고 팔꿈치에서 접는다. 팔이 핵심이면 모션 타입(통형·동물형) 버전도 만든다.
- 입 모양은 얼굴 그림의 기본 입을 따른다. 그림에 없는 이를 만들지 않는다(인상 3은 이 없이 벌어진다).
- 동물 탈 귀는 감정 모션의 `motions.ears`로 감정을 거든다. 15° 이하로 하고, 쫑긋은 몸이 들썩이는 순간에 맞춘다.
  새 감정을 만들면 귀도 정한다(액세서리 가이드 "감정별 귀").
- 고양이 옷(`spitem003`, 모션 타입 `cat`)의 앞발은 그려진 모양 그대로 둔다. 안쪽으로 조금 모으는 것(`CAT_TUCK`)만,
  그 감정에 도움이 될 때만 쓴다. 바깥으로 들기, 팔꿈치 접기, 곧은 소매로 바꾸기는 해 봤다가 어색해서 뺐다.

감정을 새로 만들거나 크게 바꾸면 가이드의 모션 표도 함께 고친다.

## 모션 만들기

스튜디오 모션 탭의 '+' 카드로 디자이너가 말로 부탁해 모션을 만든다(`pipeline/motion_edit.py`, `motion_graphics.py`, `motion_style.py`,
`motion_plan.py`, `motion_brief.py`, `motion_parts.py`, `user_motions.py`, `motion_ai.py`, `local_settings.py`, `tools/motion_layers.py`,
`catalog/studio/create.js`·`plan.js`·`brief.js`·`settings.js`·`history.js`). 고치기 전에 `docs/motion-creator.md`를 읽는다.
자주 틀린 규칙:

- 디자이너가 만든 모션은 `motions.ALL`이 아니라 `user_motions/`(git에서 빠짐, 각자 맥에만)에 있다. 시험·전체 점검·`run.sh`에는
  들어가지 않는다. `catalog_rig.all_motions()`만 스튜디오 모션 탭과 리깅 작업에 더해 준다. 시험이나 도구가 이 폴더를 보게 만들지 않는다
  (`AVATAR_USER_MOTIONS_DIR`을 빈 폴더로). 엔진 묶음(릴리즈 탭의 엔진 빌드, `engine_bundle.py --all`)에는 모션 탭 「태깅」에서 릴리즈로 표시한 것 중
  새 그림이 없는 것만 들어간다(파일의 `"release": true`, `user_motions.released`). 새로 만들거나 고친 모션은 테스트가 된다. 코드 모션은 처음에 모두 릴리즈이고,
  테스트로 바꾼 것만 `user_motions/.marks/code.json`에 남아 묶음에서 빠진다. 엔진 기준 파일은 `tests/fixtures/user_motions/`
  (`tools/user_motion_fixtures.py`로 만듦)만 읽는다.
- 모션 탭은 카드를 누르면(만들지 않은 것도) 아래 바에 편집·삭제·생성이 뜬다. 디자이너 모션의 삭제는 `user_motions/.trash/`로 옮길 뿐이고 「휴지통」에서 복구·영구 삭제한다. 코드 모션은 지울 수 없다(단추가 막히고 서버는 400).
- AI는 모션 데이터(편집 층)만 만든다. 코드를 실행하지 않고, 받은 것은 `clean_edit`을 거쳐야 `build`에 넣는다. 새 그림은 편집 층의 `graphics`(도형·키 숫자 데이터)로만
  받고 `motion_graphics.clean_graphics`가 팔레트 색, 면 또는 선 하나, 상한, 캔버스 안, 양 끝에서 숨김으로 맞춘다.
- AI가 쓴 글은 SVG·HTML에 그대로 들어가지 않는다. 도형을 숫자와 팔레트 색으로 읽고 `motion_graphics`가 SVG를 다시 쓴다(`piece_markup`은 팔레트 밖 색을 거절).
  화면은 서버가 다시 쓴 SVG를 `<img>` 데이터 주소로만 보인다.
- 밖에서 온 Lottie(표식 없는 참고용)는 `drawScenesInFrame` + `lottieForScenes`로만 그린다(샌드박스 프레임, 네트워크 없음, 표현식 끔).
  `playCreateLottie`나 페이지의 lottie-web에 그대로 주지 않는다.
- `motion_graphics.with_graphics`는 리그 사본에만 그림을 더한다(`live_compose`가 리그를 호출 사이에 들고 있다). 그림 없는 모션은 같은 리그를 받아
  조각·`motion_hash`·JSON이 예전과 바이트까지 같아야 한다.
- 그림의 움직임 거리는 대표 얼굴 r의 px로 정한다(트랙은 모든 아바타가 같이 쓴다). 모양과 쉬는 자리는 얼굴마다 그 얼굴의 r이다. 그래서 r이 큰 인상 4는
  그림이 더 크고 덜 움직인다: 알려진 한계다.
- 기호의 모양·색·자리나 리깅의 기준점(`geometry["marks"]`)을 바꾸면 `.venv/bin/python tools/motion_graphics_reference.py`로
  `catalog/motion_graphics_reference.json`을 다시 쓴다(안 하면 `tests/test_motion_graphics.py`가 실패). AI의 팔레트는 `generated.py`의 색 상수에서 읽으므로 색을 바꾸면 팔레트도 바뀐다.
- 코드 모션을 고치거나 더하거나 감정 모션 가이드의 모션 표를 고치면 `.venv/bin/python tools/motion_layers.py`로 `catalog/motion_layers.json`(연출안이 빌려 올
  코드 모션마다의 이름표·길이·설명·움직이는 부위)을 다시 쓴다(안 하면 `tests/test_motion_layers.py`가 실패). 빌려 올 수 있는 것은 코드 모션(`motions.ALL`)뿐이다.
- 「기호」 칸에서 가져온 기존 기호(`mark`, `motion_brief.IMPORTABLE`)는 `imported_graphic`으로 새 그림이 되고, 베이스의 같은 기호는 `drop`에 들어가 빠져 두 번 보이지 않는다
  (`studio_server.drop_base_mark` · `without_played_mark`). 화면이 보낸 `mark`가 목록에 없으면 400이다. 만든 모션에는 기호 칸에서 고른 기호만 나온다:
  목록의 다른 기호는 베이스 것도 AI가 재생한 것도 뺀다(`unpicked_marks` · `drop_unpicked_marks` · `without_unpicked_clips`, 베이스 프리뷰도). 목록에 없는 기호(관자놀이 땀 등)는 둔다.
  연출안의 기호 항목은 베이스의 기호를 빼거나 「기호 칸에서 고르기」로 기호 칸을 바꾸자고 제안할 뿐이다. 베이스의 기호 항목(부위가 모두 기호 칸의 기호:
  `item_marks`)도 기호 칸이 정한다: 그 기호가 기호 칸에 없으면 카드에 「기호 칸에서 고르지 않아 빠집니다」로 빠져 보이고 만들기도 뺀다(`held_to_mark`).
  그 항목의 ✕는 기호 칸을 비우고 되돌리기는 다시 고른다. 그래서 디자이너가 뺀 기호를 가져온 기호로 되살리지 않는다.
- 「이어서 고치기」의 이전 시안은 서버에 저장된 시안의 정리된 편집 층뿐이다. 요청 본문이 준 편집 층은 읽지 않는다.
- 작업 기록 탭(모션 메뉴)은 서버가 남긴 시안(`build/motion_drafts`)과 아이템 버전(`build/item_drafts`)을 `from`으로 이은 작업 단위로 함께 보이고, 누르면
  만들기 화면(아이템 작업은 아이템 편집 화면)의 이력에 그 작업을 연다. 두 저장소의 작업 묶기는 `studio_server.works_of` 한 곳이다.
  시안 하나의 결과는 만들기 · 되돌리기 · 다시 열기 모두 `studio_server.draft_result` 한 곳에서 만든다. 결과에 칸을 더하면 여기서 더한다.
- 「Lottie 다시 가져오기」(`pipeline/lottie_reimport.py`)는 원래 Lottie를 `catalog_rig.compose`로 다시 합쳐(표식의 조합 · 조각 도장이 같을 때만) 고친 곳만 읽고, 규칙은 고친 트랙에만 맞춘다. 고치지 않은 파일은 원래 모션 그대로 돌아와야 한다.
- 가져온 Lottie가 베이스가 되면 그 이름은 `import:<id>`다(`build/motion_imports/`, 최근 20개). 베이스를 이름으로 찾는 곳은 모두 `studio_server.base_motion` 한 곳을 거치고 `all_motions()`로 직접 찾지 않는다.
- AI의 답은 이미 돈이 들었다. 맞출 수 있는 것(범위·길이·겹침·관절)은 자르거나 빼고 「고친 곳」에 적는다. 거절은 모르는 이름과 형식이 틀린 값에만.
  관절 범위는 `clean_edit`이 베이스·몸짓과 더한 값으로 맞춘다. `build`의 `conform`이 조용히 자르게 두지 않는다. 처음부터 만드는 길이는 120프레임까지.
- 얼굴은 처음과 끝에 기존 모션의 가장 짧은 들어감·돌아옴(4·6프레임)만큼 쉬는 얼굴로 둔다(`motion_edit._rest_ends`). `face_span`이 0프레임이나
  마지막 프레임에 닿으면 안경 같은 눈 가림 아이템이 모션 내내 흐려져 양 끝에서 튄다.
- 모션 만들기의 엔드포인트는 다른 사이트의 요청을 받지 않는다(이 서버가 아닌 `Origin`은 403, JSON이 아닌 POST는 415, `MOTION_POSTS`).
  `claude -p`는 사용자의 MCP·훅·CLAUDE.md·스킬·설정 파일을 올리지 않는 옵션(`motion_ai.CLAUDE_ISOLATION`)으로 부른다. Claude Code가 바뀌면 `claude --help`로 다시 본다.
- API 키는 `.env.local`의 `ANTHROPIC_API_KEY`에만 둔다. 응답·로그·오류 문구·타이밍 기록·사용 기록·커밋에 넣지 않는다. 설정 값에 줄바꿈이나
  줄 구분 문자가 있으면 거절한다.
- 만들기와 연출안 받기(「다시 다듬기」도)는 같은 전용 작업 큐에서 한 번에 하나만 돈다(어느 쪽이든 돌고 있으면 409, `CREATE_ACTIONS`). 일반 작업 큐에 올리지 않는다:
  `claude -p`가 몇 분 걸리는 동안 생성·점검·미리보기가 기다린다.
- 스타일 검사의 범위는 기존 모션(`motions.ALL`)에서 읽는다. 손으로 정한 숫자를 더하기 전에 기존 모션이 모두 통과하는지 본다. 경고는 보이기만 하고 고치지 않는다.
- 재료(채널·기호·효과·몸짓)는 리깅 탭 쪽(`face_channels.py`, `rig_pose.py`)에서 늘린다. `motion_edit.build`는 기호·효과·몸짓·팔 앞 사본의 재생을
  `rig_pose`와 따로 구현하고 있어서, `rig_pose`의 재생 규칙을 고치면 `build`의 같은 부분도 고친다.
- 부위 판정은 `motion_parts.part_of_track` 한 곳이다. 새 기호·효과·몸짓·뼈를 더하면 그 트랙이 올바른 부위로 가는지 `tests/test_motion_parts.py`가 본다.
- 연출안(`motion_plan.clean_plan`)은 항목(흐름·얼굴·고개와 시선·몸과 팔·새 그림·기호)마다 쉬운 문장, 빌려 온 코드 모션, 선택지를 가진다. 흐름 항목은 하나이고 선택지·✕가 없으며
  다른 흐름은 `flows`에만 있다. 베이스의 층도 항목(`base: true`)이고 ✕는 그 층을 `drop`으로 뺀다. 무엇이 베이스의 층인지와 ✕로 무엇을 빼는지는
  같은 판정(`base_parts`: 베이스가 실제로 움직이는 부위)으로 정한다(`plan_drop`). 카드는 `plan.js`, AI의 글은 `esc`로만.
- 연출안의 새 그림이 베이스의 그림과 이름이 같으면 베이스의 그 그림을 `drop`에 넣고 연출안의 그림으로 다시 그린다(`drop_redrawn`). 이름을 바꿔 둘 다 두지 않는다.
- 시간은 흐름의 구간 한 곳에서 정한다. 새 그림의 보이는 때는 그 그림의 첫 구간 시작부터 끝 구간 끝까지다(`graphic_span`). 문장과 시간만 바뀌는 선택은 화면에서 바로 반영하고(AI 없음),
  새 그림이 더해지는 방법은 「다시 다듬기 필요」로 「다시 다듬기」를 거친다. 다른 흐름을 고르면 흐름 항목의 문장도 그 흐름의 설명으로 바뀐다.
- 연출안에 맞추는 것은 서버가 한다. 길이·기준점·크기·자리·영역·그림의 보이는 때는 `plan_frame`(연출안에서 뽑은 길이와 그림 자리)을
  `motion_brief.prepare`(AI 답을 정리하기 전)와 `motion_brief.apply_brief`(정리한 뒤)에 주어 맞추고, 뺀 베이스의 층은 `plan_drop`, 고른 모양은 `lock_shapes`로 맞춘다.
  고른 모양 후보는 고정이다: 만드는 AI는 키만 더하고 서버가 조각·pivot·도형을 덮어쓴다. 움직임·개수는 경고만(`motion_brief.graphic_warnings`).
- 그대로 만들 수 없는 요청은 연출안의 `asks`(AI가 판단)로 보이고 대신할 방법을 하나 골라야 만든다(마지막은 늘 「빼고 만들기」). 서버는 AI를 부르기 전에 400으로 거절한다:
  `plan_block`의 문장(만들 항목 없음 → 방법 안 고름 → 새 그림이 더해지는 방법을 고름, 화면의 `planBlock`과 같은 순서·문구), 옛 지시서(`brief`)가 든 본문(`OLD_PLAN`). 옛 지시서는 변환하지 않는다.
  「만들 항목」은 연출안 자신의 항목(제안만 하고 기호 칸에서 고르지 않은 기호는 빼고), ✕로 뺀 베이스의 층(베이스에서 층만 빼는 것도 만들기다), 남은 새 그림, 기호 칸의 기호다.
- 옛 지시서(`brief`)로 만든 시안도 읽고 미리 보고 이어서 고칠 수 있다. 이어서 고치면 요청 글만 채우고 카드는 열지 않는다(연출안을 새로 받는다).
- 「다시 다듬기」는 요청 글과 모든 코멘트, 지금 카드를 보낸다. 같은 요청 글이면 코멘트 없는 항목은 서버가 디자이너가 둔 그대로 되돌리고(`keep_uncommented`), 코멘트로 고쳐 쓰인 항목은
  `revised`(「코멘트 반영」)다. 새 그림이 더해지는 방법을 골랐으면 AI가 그 그림을 그리고 그 요청을 뺀다. 그리지 않았으면 방법을 다시 고르게 둔다(고른 그대로 막히지 않는다).
  요청 글이 바뀌었으면(`planRequest`와 다르면) 예전 요청 글도 함께 보내 새 요청에 맞게 다시 쓰게 하고(`REQUEST_CHANGED_TEXT`) 통째로 받는다. 코멘트는 「이대로 만들기」에서 모양과 구간 시간을 바꾸지 않는다.
- 범위 밖 변경은 되돌리지 않고 보인다. 되돌리기는 AI 없이 편집 층에서(`motion_parts.revert_part`).
- 고칠 범위는 드롭다운 체크 목록이다(`create.js`의 `createScopeParts`). 처음에 모두 골라져 있고, 모두 고르면 모션 전체(범위를 보내지 않는다), 하나도 없고
  「사용자 설정」 박스도 없으면 두 만들기를 막는다(`createScopeEmpty`). 베이스·기호는 목록을 바꾸지 않는다. 고른 부위는 프리뷰에 쉬는 자세의 조각 박스로 보이고
  (`studio_server.part_boxes`, 기호는 기호 자리의 정사각형, 모두 골랐으면 전체를 감싼 박스 하나: `brief.js`의 `scopeBoxesSvg`), 「박스 표시」로 그 박스와
  「사용자 설정」 박스를 함께 숨긴다.
- 「사용자 설정」 박스는 고칠 부위(일부만 골랐을 때, 부위의 조각 하나라도 박스가 절반 이상 덮는 부위: 한쪽 눈·한쪽 볼만 덮어도 들어간다)와 새 그림의 자리를
  함께 정한다(`motion_brief.seat_in_area`·`area_brief`). AI의 연출안과 연출안 없는 만들기에서 이번에 새로 생긴 그림만 박스에 앉히고,
  디자이너가 고친 것이나 연출안이 있는 만들기의 AI 요청에는 박스를 더하지 않는다. 연출안 없는 만들기는 박스보다 큰 그림만 줄이고 키우지 않는다.

## 얼굴 연기(액팅)

얼굴 채널·표정·연기자(`pipeline/face_channels.py`, `pipeline/expressions.py`, `pipeline/acting.py`)와 스튜디오
연기 탭(「대본」 · 「대화」, 옛 액팅 · 채팅 탭)을 고치기 전에 `docs/face-acting.md`를 읽는다. 자주 틀린 규칙:

- 액팅의 감정 표정은 감정 모션의 얼굴에서 가져온다(`expressions.py`). 새로 그리지 않고, 모션에 없는 것만 채널로 보탠다.
  모션 표정을 고치면 액팅도 바뀌니 `tools/face_sheet.py --expressions`로 함께 본다.
- 표정은 말보다 먼저 들어온다. 시선은 기본이 듣는 사람이고, 피했다가 말 차례를 넘길 때 돌아온다.
- 오래 유지하는 강한 표정(`^ ^` 눈 등)은 짧게 쓰고, 유지 구간은 약하게(가는 눈) 둔다.
- 층(감정·시선·입…)마다 곡선을 따로 두고 더한다. 한 층의 키가 다른 층의 곡선을 끊지 않게 한다.
- 채널·감정·규칙을 바꾸면 가이드의 표도 고치고, 연기 탭 「대본」에서 샘플 대본으로 인상 1~4를 본다.

## 실시간 엔진 (`engine/`)

Rust 엔진은 파이썬의 얼굴 규칙과 연기 재생, 대사에서 연기 계획을 만드는 규칙(`acting.perform`의 채팅 경로), 연기 모델에 보낼
요청과 답 읽기(`chat_classify.py`의 v4 경로)를 옮긴 것이다. 파이썬을 고치면 엔진과 어긋날 수 있다. 엔진을 고치기 전에
`engine/README.md`를 읽는다. 자주 틀릴 규칙:

- `pipeline/face_channels.py`, `acting.py`, `chat_classify.py`, `expressions.py`, 몸짓·기호·효과 모션과 정해진 모션 클립(`motions.py`, 묶음의 `motions/`),
  `motion_types.py`, `joint_rules.py`(범위는 `catalog/joint_rules.json`), 얼굴 아이템 흐림(`fragments.py`의 `EYE_COVER_FADE`·`FACE_ITEM_FADE`, `catalog/fixes.json`의 `coversEyes`), 아이템 보조 모션(`accessories.py`, git의 `catalog/accessory_parts.json`: 기준 파일은 이 파일로 만든다), 헤어 휨(`hair_motion.py`, git의 `catalog/hair_motion.json`), 시험용 디자이너 모션(`tests/fixtures/user_motions/`), `catalog/recipes.json`, `catalog/chat_samples.json`을 고치면
  `engine/scripts/fixtures.sh` → `cd engine && cargo test`를 돌린다. `pytest`만으로는 엔진과 어긋난 것이 드러나지 않는다.
  기준 파일을 다시 만들지 않고 `cargo test`만 돌리면 「기준이 소스보다 낡았다」는 시험이 바뀐 파일을 알려 주며 실패한다.
- 값만 바꾼 것(표정 세기, 클립, 상수, 단어 목록, 레시피)은 다시 내보내면 끝난다. 로직을 바꾼 것은 시험이 알려 주는
  곳(샘플·프레임·부품·함수)을 Rust에서 같이 고친다. 허용 오차를 넓히거나 경우를 빼서 통과시키지 않는다.
- 연기자가 읽는 상수를 `acting.py`에 새로 만들면 `tests/test_engine_bundle.py`가 내보내기에서 빠진 것을 알려 준다.
  Rust의 `engine/core/src/rules.rs`에도 같은 이름으로 더한다. `catalog/recipes.json`에 새 키를 더하면 Rust 타입을 고치기
  전에는 엔진이 묶음을 읽지 못한다.
- `acting.py`의 정규식은 Rust에 같은 판정을 하는 함수로 옮겨져 있다. 정규식을 고치면 `cargo test`가 그 함수를 알려 주므로
  함수도 같이 고친다.
- 메시지를 이어 붙이는 규칙(`engine/core/src/chat.rs`, `actor/live.rs`)은 파이썬에 없고 엔진에만 있다. 고치면
  `engine/README.md`의 규칙 표도 고친다.
- 연기 중단(`chat.interrupt`, 연기 탭 「대화」의 「중단」)의 섞기는 엔진(`engine/core/src/controls.rs`의 `mix`)과 스튜디오
  (`pipeline/chat_interrupt.py`의 `mix`)에 따로 있다. 한쪽의 섞는 규칙을 고치면 다른 쪽도 고친다. 섞는 시간은
  `acting.INTERRUPT_BLEND` 한 곳이다.
- 아이폰의 모델 실행(`engine/apple/ActingModel`)은 스튜디오의 llama-server와 같은 답을 내도록 그 서버와 같은 llama.cpp
  커밋에 고정돼 있다. 연기 모델 파일이나 스튜디오의 llama-server 버전이 바뀌면 `tools/record_judge.py`로 답을 다시 기록하고
  `engine/scripts/build-llama-apple.sh`의 커밋을 서버 버전에 맞춘 뒤 `cd engine/apple/ActingModel && swift test`를 돌린다.
- 유해 표현으로 걸러진 메시지는 엔진이 스튜디오보다 엄격하게 가린다(답이 깨졌어도 분류 줄이 있으면 가림, 답이 토큰 한도에
  잘리면 연기하지 않음). 이 차이는 일부러 둔 것이다. 판정 쪽을 고칠 때 느슨한 쪽으로 맞추지 않는다.
- 앱 개발 쪽에 넘길 iOS·Android 패키지는 스튜디오 「릴리즈」 탭의 「엔진 빌드」로 만든다(`tools/engine_package.py` → `build/engine_package/`). 엔진 빌드는 `./studio.sh --engine-build`나 `.env.local`의 `AVATAR_ENGINE_BUILD=1`로 켰을 때만 보인다(앱에는 없다).
  빌드 스크립트가 만드는 파일의 위치나 이름을 바꾸면 `engine_package.py`의 모으는 곳과 `tests/test_engine_package.py`도 고친다.
- 앱 개발 쪽이 읽는 문서는 `docs/engine-app-guide.md`다(상황별로 무엇을 부르는지, 패키지를 새로 받았을 때 할 일). 앱이 부르는 함수,
  앱이 지켜야 할 것, 묶음의 내용(아이템의 위치·모양)이 바뀌면 그 문서의 해당 절과 「바뀐 것과 앱이 할 일」 표에 한 줄을 더하고, 문서
  머리의 「반영한 마지막 커밋」 해시와 날짜를 바꾼다. 스튜디오에만 있고 엔진에 없는 것은 「아직 엔진에 없는 것」 표에 둔다.
- 그리기는 「모양 계산」(`engine/core/src/draw.rs`의 `frame`)과 래스터(CPU `raster`, GPU `gpu.rs`)로 나뉜다. iOS는 Metal이 되면 GPU,
  아니면 CPU로 그린다(Android는 Vulkan 1.1 이상만 GPU로 할 계획, 지금은 CPU). 그리기를 고치면 `cargo test --features gpu`로 GPU 그림도
  기준·CPU와 비교하고, CPU 그리기는 예비로 늘 남긴다(`MobileError.Gpu`가 나면 앱이 `renderInto`로 넘어간다).
- 엔진에서 보기에 괜찮은 작은 차이는 파이썬을 고치지 않고 `engine/README.md`의 「알려진 한계」에 적는다(든 아이템: 엔진은
  평소에 보이고 손 몸짓 동안만 숨긴다).
