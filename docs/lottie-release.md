# Lottie 릴리즈: 모션을 모든 아이템의 파츠 Lottie로 만들기

작성일: 2026-12-02. 설계(이유와 정한 것): `docs/superpowers/specs/2026-12-02-lottie-release-design.md`. 계획: `docs/superpowers/plans/2026-12-02-lottie-release.md`.
코드: `pipeline/lottie_release.py`, `tools/studio_server.py`(`/api/lottie-release*`), `catalog/studio/jobs.js`(`releasePicked`), `catalog/release/`(보기 페이지),
`catalog/studio/avatar-core.js`(스튜디오와 보기 페이지가 함께 쓰는 선택 · 규칙 코드).

스튜디오 모션 탭에서 고른 모션을 **모든 아이템의 파츠**(아이템의 카탈로그 레이어 하나) Lottie 파일로 만든다. 서비스 앱이 파츠를 쌓아 조합하는 데 쓸 목록(`release.json`)과,
폴더 안에서 파츠를 쌓아 보는 페이지도 같은 폴더에 담는다. 파츠를 `band`(겹침 위치) 순서로 겹치면 스튜디오가 합친 Lottie와 기준 안에서 같다(11절).
서비스 앱 코드는 이 저장소에 없고 바꾸지 않았다. 목록을 읽어 조합하는 일은 서비스 팀의 몫이다(9절).

## 1. 이름과 차이

두 기능의 이름을 섞어 쓰지 않는다(단추 · 알림 · 폴더 · 문서 모두).

| | Lottie 내보내기 | Lottie 릴리즈 |
|---|---|---|
| 대상 | 지금 편집 중인 아바타 조합 하나 | 모든 아이템(기본 몸 + 카탈로그의 아이템)의 파츠. 편집 중인 조합과 상관없다 |
| 결과 | 모션마다 파일 하나(`output/<날짜_번호>/<모션>.json`) | 폴더 하나(`output/<날짜_번호>/lottie-release/`): 파츠 `.lottie` 파일, `release.json`, 보기 페이지 |
| 모션 조건 | 이 아바타에 생성된 모션만 | 고른 모션을 모든 아이템에 대해 릴리즈가 생성한다(이미 있는 조각은 다시 만들지 않는다) |
| 단추 | 아바타 탭 「내보내기」 바의 「Lottie 내보내기」 | 릴리즈 탭 「모션 릴리즈」의 형식 「Lottie」 + 「릴리즈」 (2026-12-14부터. 전에는 같은 바의 「Lottie 릴리즈」) |

## 2. 쓰는 법

1. 릴리즈 탭의 「모션 릴리즈」에서 카드(아바타 탭 「태깅」에서 릴리즈로 표시한 모션)를 고르고 형식 「Lottie」로 「릴리즈 (n)」를 누른다. 모션을 고르지 않았거나 릴리즈 중이면 단추가 막힌다.
2. 화면이 서버에 먼저 묻는다(`POST /api/lottie-release/check`). 고른 모션 중 하나라도 릴리즈할 수 없으면(3절) **아무것도 시작하지 않고** 안내 상자(`#release-note`)에
   「Lottie 릴리즈를 시작하지 않았습니다. 아래 모션은 릴리즈할 수 없습니다.」와 막힌 모션마다 한 줄(`- 표시 이름 (모션): 이유`)을 보인다. 가능한 모션만 따로 진행하지 않는다.
   상자는 「✕」(`#btn-release-note-close`)를 누르거나 단추를 다시 누를 때까지 남는다. 선택에서 막힌 모션을 빼고 다시 누른다.
3. 모두 가능하면 확인 창이 뜬다: 「모션 n개를 모든 아이템 N개(이 중 생성이 필요한 아이템 M개)의 파츠 Lottie로 만듭니다. (릴리즈하지 않는 아이템 K개는 목록에 적기만 합니다.) 몇 분 걸립니다.」
   M이 0이면 마지막 문장이 「생성은 필요 없고 목록과 파일만 만듭니다.」로 바뀐다. M은 확인 응답의 `toGenerate`다: 릴리즈 대상 아이템 가운데 고른 모션 중 하나라도 조각 저장소에 현재 조각이 없는 아이템의 수
   (`catalog_rig.is_current`, 생성 단계가 건너뛰는 것과 같은 기준. 서버 `release_to_generate`). 정보일 뿐이고 막힘 판정은 바꾸지 않는다. 조각 목록을 읽지 못하거나 저장소에 그 모션이 없으면 모든 아이템을 센다.
   확인 창은 폴더 용량을 알려 주지 않는다(측정과 추정은 11절). 취소하면 아무것도 하지 않는다.
4. 서버 작업(`action: "release"`, 일반 작업 큐)이 돈다. 진행은 단추 글자로 보인다: 「Lottie 릴리즈 중 · 생성 n/m」 다음 「조립 n/m」(두 단계가 각자 n/m을 새로 센다. 막대는 없다).
   - 생성: 고른 모션의 조각(`catalogs/<버전>/rigged/`)이 없거나 낡은 아이템만 새로 만든다. 모션 탭의 「생성」과 달리 덮어쓰지 않는다. 일반 작업 큐는 하나씩 돌므로 이 작업이 끝날 때까지 다른 생성 · 점검 작업이 기다린다.
   - 조립: 아이템마다 파츠를 `.lottie`로 쓰고, 마지막에 페이지 파일과 `release.json`을 쓴다.
   - 폴더(`output/<YYYY-MM-DD_NN>/lottie-release`)는 생성이 끝난 뒤에 만든다(코드를 읽어 안 것). 그래서 앱에서 처음 릴리즈하는 맥은 생성이 몇 분 걸린 뒤에 문서 폴더 접근을 묻고, 허용하지 않으면 「내보내기 폴더(…)에 쓸 수 없습니다」로 멈춘다.
     만든 조각은 남으므로 권한을 주고 다시 누르면 생성을 건너뛴다.
5. 끝나면 오른쪽 아래 안내바(`noteSaved`)가 「Lottie 릴리즈 n개 모션을 저장했습니다」를 보인다. 조각을 만들지 못한 아이템이 있으면 「(생성 못 한 아이템 k개)」가 붙는다. 안내바를 누르면 Finder가 날짜 폴더(`output/<날짜_번호>`)를 연다. 릴리즈는 그 안의 `lottie-release/`다.
6. 실패하면 이유를 안내 상자(`#release-note`)에 「Lottie 릴리즈를 하지 못했습니다: 이유」로 보인다. 상자는 「✕」를 누르거나 단추를 다시 누를 때까지 남는다(몇 분 기다린 뒤에도 읽을 수 있게).
   토스트(1.8초)는 「Lottie 릴리즈를 하지 못했습니다. 이유는 위 안내를 보세요」만 말한다. 폴더를 쓰지 못한 경우의 이유는 「릴리즈 폴더에 쓸 수 없습니다: 경로 (이유)」다. 이때 `release.json`은 만들어지지 않는다.
   실패가 일어난 단계마다 문장이 다르다.
   - 시작 전 확인이 실패하면(이름을 읽지 못한 400, 서버에 닿지 못한 네트워크 오류) 「Lottie 릴리즈를 시작하지 못했습니다: 이유」.
   - 작업을 만드는 요청이 거절되면(409 등) 위의 「하지 못했습니다: 이유」.
   - 진행 상태를 묻는 요청이 실패하면 서버의 작업은 계속 돌 수 있으므로 실패했다고 하지 않는다. 「진행 상태를 받지 못했습니다. 릴리즈는 서버에서 계속 돌 수 있습니다. 끝나도 저장 알림이 뜨지 않으니 잠시 뒤 출력 폴더를 확인해 주세요.」를 보이고 단추는 원래대로 돌아온다.
     저장 알림은 이 화면이 처음부터 지켜본 릴리즈에만 뜬다.
   - 릴리즈를 저장한 뒤 카드를 다시 그리거나 조각 목록을 다시 읽는 데 실패해도 릴리즈 실패로 알리지 않는다. 저장 알림은 그대로 두고 오류는 브라우저 콘솔(`console.error`)에 남는다.

- 생성 단계가 만든 조각은 조각 저장소에 남는다(없거나 낡은 조각만 만들고 현재인 조각은 그대로 둔다). 이 아바타가 같은 아이템을 쓰면 모션 탭 카드도 그 조각으로 재생된다(작업이 끝나면 화면이 조각 목록을 다시 읽는다).
- 릴리즈 하나는 날짜 폴더 하나를 새로 쓴다. `release.json`이 이미 있는 폴더에는 쓰지 않는다(`build_release`가 거절한다). 같은 날 다시 하면 `_02`, `_03`으로 올라간다.
- 릴리즈가 도는 중에 다시 시작하면 서버가 409(「이미 Lottie 릴리즈를 만들고 있습니다」)로 거절한다.
- 맥 앱에서도 쓴다. 폴더는 `~/Documents/Avatar Studio/Exports/<날짜_NN>/lottie-release/`다(`docs/studio-app.md` 4 · 5절).
- 이 요청은 모션 만들기의 POST와 같은 방어를 받는다: 이 서버가 아닌 `Origin`은 403, JSON이 아니면 415(`MOTION_POSTS`).

## 3. 막는 모션과 미지원 아이템

### 3.1 모션

판정은 모션의 정의만 본다(`lottie_release.motion_status`). 조각 저장소를 읽지 않으므로, 이 맥에 어떤 조각이 있는지가 판정을 바꾸지 않는다.

| 판정 | 어떤 모션 | 안내 문구(`reason`) | 이유 |
|---|---|---|---|
| 가능(`ok`) | 코드 모션 37개 중 35개 | | |
| 막음(`blocked`) | 정의(`motions.ALL`의 `Motion.opacity`)에 `motions.ARM_FRONT_TRACKS`의 트랙(`arm_front_R` · `arm_front_line_R` · `arm_front_edge_R`와 왼팔 짝)이 있는 코드 모션: `think` · `thanks` | 몸 앞으로 오는 팔 | 팔을 몸 앞으로 모으는 모션은 상의 · 원피스 · 몸의 팔 부분을 복사한 사본(`auto_rig.arm_front_copies`)을 모션 중에만 켠다. 사본은 다른 파츠의 복사본이고 `band`가 아이템마다 다르다(`catalog_rig.arm_front_band`). 「아이템의 별개 파츠 하나」가 아니라서 첫 판에서 뺐다. 기술적으로 못 하는 것은 아니다(12절) |
| 미지원(`unsupported`) | 디자이너가 만든 모션(`u_`로 시작, `user_motions/`) 전부 | 디자이너가 만든 모션은 아직 릴리즈할 수 없습니다 | 릴리즈 대상이 맞지만 나중에 만들기로 했다(12절) |

- 하나라도 막히거나 미지원이면 시작하지 않는다. 서버도 같은 판정으로 400을 돌려준다. 서버의 400과 `build_release`의 오류 문장은 `lottie_release.refusal` 한 곳에서 만든다. 화면의 안내 상자는 `catalog/studio/jobs.js`가 확인 응답(`blocked` · `unsupported`)의 `reason`으로 문장을 따로 만든다(모션별 이유만 같다).
- **판정과 조각이 어긋나면**(정의로는 가능한데 조각에 팔 사본이 있으면: `body` · `top` · `setup` · `bottom` 파츠가 카탈로그의 `band`가 아닌 곳에 있음) `ReleaseMismatch`로 릴리즈 전체를 멈추고 모션 · 아이템을 오류에 적는다. 판정이 틀렸다는 뜻이라 아이템 하나의 실패로 넘기지 않는다.

### 3.2 아이템

릴리즈 목록(`release.json`)에는 대상 아이템이 모두 오르고, 미지원 아이템은 이유와 함께 `status: "unsupported"`로 적히며 파일이 없다(`item_supported`).

| 이유(`reason`) | 어떤 아이템 |
|---|---|
| 같은 레이어 키의 레이어가 둘인 아이템입니다 | `catalog/fixes.json`을 적용한 뒤에도 그림이 있는 같은 `layerKey` 레이어가 둘인 아이템(한 파츠로 묶으면 두 그림이 함께 그려진다) |
| 이모지 · 팔레트는 파츠로 내지 않습니다 | 이모지와 팔레트 슬롯. 대상 목록(`_targets`)에 들지 않아 보통 목록에 나오지 않는다 |

고정본 카탈로그 0.52.5(`tests/fixtures/catalog`)에서 센 값: 대상 376(기본 몸 1 + 아이템 375: 얼굴은 표정 24개 대신 인상 그룹 4개, 5.1절), 릴리즈 376, 미지원 0. 레이어 중복은 0개다. 이 맥의 카탈로그는 다를 수 있다.
모션 타입이 사람이 아닌 아이템 10개(스페셜템 3 · 동물 옷 6 · 꼭짓점 많은 하의 1)는 처음에는 미지원이었고 지금은 릴리즈한다(3.3절).

### 3.3 모션 타입이 사람이 아닌 아이템

스페셜템 · 동물 옷 · 꼭짓점 많은 옷은 조합 전체가 **그 타입의 모션**으로 움직인다(`pipeline/motion_types.py`). 입은 아이템 중 이런 것이 있으면 모든 아이템이 사람의 모션이 아니라 그 타입의 변형(뼈 트랙만 다르다)을 따른다.
그래서 사람 아이템의 파츠도 조합의 타입에 따라 달라지고(`wave`에서 팔에 매달린 것이 사람형에서는 팔을 따라 움직이고 통형에서는 몸에 붙어 있다), 목록은 사람 아이템에게 타입별 파츠를 따로 준다.

| 타입 | 어떤 아이템 | 조합에서 |
|---|---|---|
| `tub`(통형) | 스페셜템 `spitem001` · `spitem002` | 몸이 한 덩어리로 움직이고 팔 · 다리가 없다 |
| `animal`(동물형) | (배정된 스페셜템이 없다) | 꼬리가 따로 있는 한 덩어리 |
| `cat`(고양이) | `spitem003` | 앞발 · 다리가 사람의 팔 · 다리처럼 움직인다 |
| `suit`(동물 옷·기모노) | `setup036`~`setup041`, `setup059`~`setup062` | 팔은 고정, 다리는 움직인다 |
| `legfix`(다리 고정) | `bottom012`(꼭짓점이 `regions.HEAVY_POINTS`보다 많은 하의) | 다리는 고정, 팔은 움직인다 |

- **조합의 타입**: 입은 아이템의 타입 중 `TYPE_PRIORITY`(`tub` > `animal` > `cat` > `suit` > `legfix`)에서 먼저 나오는 것. 없으면 `human`이다. 파이프라인의 `motion_types.type_of_selection`과 같은 선택이다(스페셜템이 먼저, 그다음 동물 옷, 그다음 다리 고정). 목록이 `typePriority`로 순서를 주고, 아이템마다 `motionType`을 준다.
- **아이템의 `parts`**는 그 아이템 자신의 타입으로 움직인 파츠다(사람 아이템은 사람형). **`variants`**는 다른 타입의 조합에서 쓸 파츠이고, 그 아이템이 입혀질 수 있는 타입만 있다(사람 아이템은 목록의 모든 타입, 동물 옷은 스페셜템의 타입, 스페셜템은 없다).
  타입 파츠가 사람형과 그림이 같으면 `variants`에 적지 않고(`parts`를 쓴다), 같은 파츠는 같은 파일을 가리킨다. 다른 파츠만 `<layerKey>@<타입>.lottie`로 새로 쓴다(`tub`과 `cat`이 같으면 한 파일을 함께 쓴다). 그래서 용량은 조금만 는다(5절).
- 시험: 타입 아이템 10개 × 릴리즈할 수 있는 모션 35개(350 조합: 대표 입은 모습 + 그 아이템)에서 타입 파츠를 쌓은 그림이 합친 Lottie와 최대 20/255, 8 넘는 픽셀 3% 이하 안이다(최악 12.4/255: `disgust` · `scared`의 효과 겹침, 10절). 저장소에는 아이템 4개(타입마다 하나) × 모션 3개를 고정하는 시험이 있다(13절).
- 타입 조합에서 쓸 파츠를 만들지 못한 모션 · 타입은 `variants[모션][타입]`이 `null`이다. 그 조합은 그릴 수 없다는 뜻이고 요약의 `failed`에도 적힌다(보기 페이지는 「<타입> 조합의 파츠를 만들지 못했습니다」를 보인다).

## 4. 폴더와 파일

```
output/<YYYY-MM-DD_NN>/lottie-release/
  release.json                                          서비스가 읽는 목록(5절)
  lottie/<모션>/<슬롯>/<아이템>/<layerKey>[.<band>].lottie   파츠 하나당 파일 하나(7절)
  index.html  viewer.js  avatar-core.js  vendor/lottie.min.js   보기 페이지(8절)
  thumbs/<슬롯>/<아이템>.png                              보기 페이지의 아이템 그림
  data/catalog.js  data/release.js  data/parts-<모션>.js  보기 페이지가 읽는 데이터(스크립트 파일)
```

- 기본 몸은 슬롯 `base`, 아이템 `-`다: `lottie/smile/base/-/body.lottie`.
- 폴더와 파일 이름은 `[A-Za-z0-9_.-]` 밖의 글자를 `_`로 바꾼다(`_safe_name`).
- 파일 이름은 `<layerKey>.lottie`다. 한 아이템에 같은 `layerKey`의 파츠가 둘 이상이면(효과) `<layerKey>.<band>.lottie`이고 `band`의 `.`은 `_`로 쓴다: `effect.452.lottie`, `effect.-1.lottie`, 628.5는 `628_5`.
- 쓰는 순서: `.lottie` 파일과 `data/parts-<모션>.js`를 아이템마다 쓰고, 이어서 페이지 파일 · 썸네일 · `data/catalog.js` · `data/release.js`를 쓰고, **`release.json`을 마지막에** 임시 이름으로 쓴 뒤 옮긴다.
  그래서 `release.json`이 있는 폴더만 끝난 릴리즈다. 중간에 멈춘 폴더에는 `release.json`이 없다.
- `release.json`이 이미 있는 폴더에는 쓰지 않는다(새 파일이 옛 목록이 가리키는 파일을 덮어쓰지 않게).
- `file://`로 연 페이지는 파일을 읽어 오지 못해서(fetch 불가) 데이터를 스크립트 파일에 담는다. 그래서 같은 파츠가 `.lottie`와 `data/parts-<모션>.js`에 두 벌 들어 있다. `data/parts-<모션>.js`는 압축하지 않은 JSON이라 크다(11절).

## 5. release.json

고정본 카탈로그로 만든 예(줄여 적음. `bytes`의 숫자는 모양을 보이려고 적은 값이다):

```json
{
 "format": 1,
 "catalogVersion": "0.52.5",
 "typePriority": ["tub", "animal", "cat", "suit", "legfix"],
 "typeLabels": {"tub": "통형", "animal": "동물형", "cat": "고양이(spitem003 전용)", "suit": "팔 고정 옷(동물 옷·기모노)", "legfix": "꼭짓점 많은 옷(다리 고정)"},
 "builtAt": "2026-12-02T12:28:04+00:00",
 "motions": [
  {"name": "celebrate", "frames": 90, "fps": 30, "hash": "ce2363a26008b16f", "hairVersion": 1, "hairSettings": {}}
 ],
 "items": [
  {"slot": "hair", "item": "hair028", "status": "ok", "reason": null, "motionType": "human", "marks": [],
   "parts": {"celebrate": [
     {"layerKey": "back_hair", "band": 0, "z": 0, "kind": "layer",
      "visibleWhen": {"noneSelectedHasTag": ["covers:back_hair"]}, "file": "lottie/celebrate/hair/hair028/back_hair.lottie", "bytes": 2417},
     {"layerKey": "core_hair", "band": 540, "z": 5400, "kind": "layer",
      "visibleWhen": {"anySelectedHasTag": ["covers:front_hair"]}, "file": "lottie/celebrate/hair/hair028/core_hair.lottie", "bytes": 3105}
   ]},
   "variants": {"celebrate": {
     "tub": [
      {"layerKey": "back_hair", "band": 0, "z": 0, "kind": "layer",
       "visibleWhen": {"noneSelectedHasTag": ["covers:back_hair"]}, "file": "lottie/celebrate/hair/hair028/back_hair.lottie", "bytes": 2417},
      {"layerKey": "core_hair", "band": 540, "z": 5400, "kind": "layer",
       "visibleWhen": {"anySelectedHasTag": ["covers:front_hair"]}, "file": "lottie/celebrate/hair/hair028/core_hair@tub.lottie", "bytes": 3090}
     ]}}},
  {"slot": "faceexpression", "item": "faceexpression001", "group": "faceexpression001", "source": "faceexpression001-01",
   "ids": {"celebrate": "faceexpression001-celebrate"},
   "status": "ok", "reason": null, "motionType": "human", "marks": [],
   "parts": {"celebrate": [
     {"layerKey": "effect", "band": -1, "z": -10, "kind": "effect", "visibleWhen": null,
      "file": "lottie/celebrate/faceexpression/faceexpression001-celebrate/effect.-1.lottie", "bytes": 1288}
   ]}},
  {"slot": "spitem", "item": "spitem001", "status": "ok", "reason": null, "motionType": "tub", "marks": [],
   "parts": {"celebrate": ["..."]}}
 ]
}
```

| 필드 | 뜻 |
|---|---|
| `format` | 목록 모양의 번호. 지금 1(`RELEASE_FORMAT`) |
| `catalogVersion` | 릴리즈를 만든 카탈로그 버전 |
| `builtAt` | 만든 때(UTC, 초 단위 ISO 8601) |
| `motions[]` | 릴리즈한 모션, 고른 순서. `name`, `frames`, `fps`, `hash`(그 모션을 만든 조각에 적힌 해시. 모션이 바뀌면 달라진다), `hairVersion` · `hairSettings`(만들 때의 헤어 휨 설정. 모션마다 같은 값이 반복된다) |
| `typePriority` | 조합이 움직이는 타입을 고르는 순서(3.3절): 입은 아이템의 `motionType` 중 여기서 먼저 나오는 것. 없으면 `human` |
| `typeLabels` | 타입의 이름(보기 페이지의 뱃지 · 안내용) |
| `items[]` | 대상 아이템: 기본 몸(`base/-`) 먼저, 이어서 카탈로그의 슬롯 · 아이템 순서. 미지원 아이템도 들어 있다 |
| 얼굴 항목(`slot: "faceexpression"`) | 인상 그룹(카탈로그 `itemGroups`)마다 하나다(5.1절). `item`과 `group`은 그룹 id(`faceexpression001`), `source`는 파츠를 만든 카탈로그 아이템, `ids`는 `{모션: 아이템 id}`이고 id는 `<그룹>-<모션>`이다. 다른 슬롯의 항목에는 이 셋이 없다 |
| `items[].motionType` | 그 아이템이 조합에 가져오는 타입: `human`(사람) 또는 `tub` · `animal` · `cat` · `suit` · `legfix` |
| `items[].status` | `ok` · `unsupported` · `stale` · `failed`(아래) |
| `items[].reason` | `ok`가 아니면 이유 |
| `items[].marks` | 카탈로그 비교(`catalog_diff_info`)에 걸린 표식: 「신규」(이 버전에서 새로 생긴 아이템), 「다시 맞춰야 함」(그림이 바뀌었는데 설정이 있는 아이템). 둘 다일 수 있다. 시험 용도라서 이런 아이템도 뺀 것이 아니라 넣는다 |
| `items[].parts` | `{모션: [파츠]}`: 그 아이템 자신의 타입으로 움직인 파츠. 파츠가 없는 아이템은 `{}` |
| `items[].variants` | `{모션: {타입: [파츠] 또는 null}}`: 다른 타입의 조합에서 쓸 파츠(3.3절). 타입 파츠가 `parts`와 같은 아이템 · 모션 · 타입은 없다(`parts`를 쓴다). 타입 아이템이 없는 릴리즈에는 필드 자체가 없다. `null`은 만들지 못했다는 뜻 |
| 파츠 `layerKey` | 카탈로그 레이어 키(`catalog/fixes.json` 적용 후). 효과는 `effect` |
| 파츠 `band` | 겹침 위치. 소수일 수 있다(6절) |
| 파츠 `z` | `round(band × 10)`인 정수(6절) |
| 파츠 `kind` | `layer`(카탈로그 레이어) 또는 `effect`(표정 아이템의 효과) |
| 파츠 `visibleWhen` | 보이는 조건. 파츠의 선언값, 없으면 카탈로그의 `layerVisibilityDefaults[layerKey]`, 둘 다 없거나 효과면 `null`. 카탈로그와 같은 모양이다(`anySelectedHasTag`: 입은 아이템 중 그 태그를 가진 것이 하나라도 있어야 보인다, `noneSelectedHasTag`: 하나도 없어야 보인다) |
| 파츠 `file` | 폴더 안 상대 경로 |
| 파츠 `bytes` | 그 `.lottie` 파일이 디스크에서 차지하는 크기(바이트, 정수). 서비스가 받는 압축된 크기다. 보기 페이지가 보인다(8절). 이 필드를 더하기 전에 만든 폴더의 목록에는 없다(`format`은 1 그대로이고 필드만 더했다. 읽는 쪽은 없을 수 있다고 본다). `typePriority` · `typeLabels` · `motionType` · `variants`도 필드만 더한 것이라 없는 목록(타입 아이템을 넣기 전에 만든 폴더)은 모든 아이템을 사람형으로 읽는다 |

아이템 `status`(여러 개에 걸리면 앞의 것이 이긴다: `unsupported` > `failed` > `stale` > `ok`):

| `status` | 뜻 |
|---|---|
| `unsupported` | 3.2절. `parts`는 비어 있다 |
| `failed` | 조각을 읽거나 파츠를 만드는 중 다른 오류. 아이템의 `reason`은 `<슬롯>/<아이템>: <모션> <오류 이름>: <글>`이고, 모션마다 오류가 나면 `; `로 잇는다(같은 문장은 한 번만). 같은 아이템의 낡은 조각 문장(`stale` 행)도 함께 들어간다. 오류가 난 모션만 `parts`에서 빠진다. `<오류 이름>: <글>`만은 `build_release`가 돌려주는 요약의 `failed[].error`에 모션마다 따로 있다(`failed[]`의 필드: `slot` · `item` · `motion` · `error`) |
| `stale` | 고른 모션 중 하나라도 조각이 없거나 낡았다(`catalog_rig.is_current`: 스튜디오의 「생성됨」과 같은 기준). `reason`은 「<슬롯>/<아이템>: <모션> 조각이 없거나 낡았습니다. 다시 생성하세요」이고, 모션이 여럿이면 `; `로 잇는다. 만들어진 모션의 `parts`는 남는다 |
| `ok` | 고른 모든 모션에서 파츠를 만들었다 |

한 아이템의 실패(`stale` · `failed`)는 기록하고 다음으로 넘어간다. 폴더를 쓸 수 없는 오류와 `ReleaseMismatch`(3.1절)는 전체를 멈춘다. 낡은 조각이나 없는 조각을 새것처럼 내지 않는다.

### 5.1 얼굴: 인상 × 모션 하나

얼굴은 모션이 연기한다(울음은 `-04`, 화남은 `-05`의 그림을 따르고, 나선 눈 · 하트 눈처럼 번호에 없는 표정도 만든다). 그래서 릴리즈는 카탈로그의 표정 `-01`~`-06`을 내지 않고 인상 그룹마다 얼굴 하나를 낸다.

- **대상**: `faceexpression` 슬롯의 `itemGroups`마다 항목 하나(`face_groups`). 그룹에 들지 않은 얼굴 아이템은 지금처럼 아이템 하나로 둔다.
- **파츠를 만드는 아이템(`source`)**: 그룹의 `defaultItemId`가 슬롯 아이템에 있으면 그것, 아니면 그 그룹의 첫 아이템. 같은 그룹의 `-01`~`-06`은 SVG가 같아서 어느 것으로 만들어도 파츠가 같다.
- **id**: `<그룹>-<모션>`(`face_id`), 예: `faceexpression001-wave`. 파일은 `lottie/<모션>/faceexpression/<id>/<layerKey>.lottie`(타입 파츠는 `@<타입>` 그대로)다.
  서비스는 id의 마지막 `-` 앞을 인상 그룹으로 읽으므로(9절) 모션 이름에 `-`가 있으면 `build_release`가 아무것도 쓰기 전에 거절한다(지금 코드 모션에는 없다).
- **표식**(`marks`): 그룹 구성원 중 하나라도 「신규」 · 「다시 맞춰야 함」이면 그룹 항목에 붙는다(합집합).
- `items=`로 카탈로그 얼굴 아이템(`faceexpression001-03` 등)을 주면 그 그룹 항목으로 바뀐다(같은 그룹 둘이면 하나).
- `-0N` 조각을 모션 얼굴에 합치는 방법은 해 봤다가 뺐다: 우는 눈이 시선을 굴리는 것처럼 두 연기가 같은 부위를 다퉈 어색했다(설계 `docs/superpowers/specs/2026-12-03-lottie-release-face-per-motion-design.md`).

## 6. 파츠 · band · z

- **파츠 하나 = 아이템의 (`layerKey`, `band`) 하나.** `layerKey`는 `catalog/fixes.json`을 적용한 뒤의 카탈로그 레이어다. 스튜디오는 SVG 하나를 움직임 때문에 여러 Lottie 레이어로 쪼개 두므로
  (눈과 입, 후드 등) 같은 (`layerKey`, `band`)의 레이어를 한 Lottie로 묶는다. 파츠 Lottie에는 그 레이어들과 그 레이어가 달린 뼈 사슬(`parent`)만 든다.
- **효과**(눈물 · 기호 · 홍조 · 그늘 · 색종이 등)는 표정 아이템에 속하고 `band`마다 별개 파츠(`kind: "effect"`, `layerKey: "effect"`)다. 표정 레이어와 같은 `band`의 효과는 그 표정 파츠에 묶는다
  (표정 아이템에서 그 `band`에 카탈로그 레이어(`layerKey`)가 하나뿐일 때: 눈 · 입과 섞여 그려진다). 측정한 효과 `band`는 −1 · 451 · 452 · 541 · 720 · 811 · 1000이다.
- **`hair028`**은 `front_hair` 레이어가 둘이다. 스튜디오가 `catalog/fixes.json`으로 둘째를 `core_hair`(앞머리를 가리는 모자를 쓸 때 보이는 앞머리)로 고쳐 쓰므로, 목록은 `front_hair` · `core_hair` · `back_hair` 세 파츠다.
- **`band`는 조각에 적힌 값 그대로다.** 카탈로그의 `layerBands[layerKey]`와 다를 수 있다. 예: 손에 든 아이템(`front_bddeco` · `front_bditem`)의 파츠는 어떤 모션의 조각에서는 628.5 · 629로 올라가 있다(`catalog_rig.item_rig`가 몸 앞 팔 사본 위로 올린다).
  `test_a_held_item_keeps_the_band_of_its_pieces`가 시험 저장소에서 `celebrate`는 카탈로그 위치 그대로, `think`는 올라간 위치임을 본다. 서비스가 `layerBands`로 정렬하면 어긋나므로 목록의 `band`를 쓴다.
- **`z` = `round(band × 10)`.** 서비스의 `zindex`가 정수여서 소수 `band`를 쓸 수 없는 경우를 위한 값이다(설계 문서의 서술이며 서비스 코드에서 다시 확인하지 않았다). 628.5는 6285, −1은 −10이다.
- 한 아이템의 `parts[모션]`은 `band` 오름차순(아래에서 위)이다. 같은 `band`끼리는 합친 Lottie가 위에 그리는 쪽이 뒤에 온다.

## 7. .lottie와 색 그룹 이름

- **dotLottie v1**: zip 안에 `manifest.json`과 `animations/<id>.json` 둘뿐이다. `manifest.json`은
  `{"version":"1","generator":"avatar-studio","author":"avatar-studio","animations":[{"id":"<id>","playMode":"normal"}]}`다.
  `<id>`는 Lottie 이름(`<슬롯>.<아이템>.<layerKey>.<band>`)에서 `[A-Za-z0-9_-]` 밖의 글자를 `_`로 바꾼 것이다(예: `top_top002_top_315`). zip 안 파일의 시각을 고정해서 같은 파츠는 같은 바이트다.
  서비스 앱의 `loadDotLottie`가 읽는 형식에 맞췄다(설계 문서가 서비스 코드를 읽고 정했다. 이 저장소에서 앱으로 읽어 보지는 않았다).
- **Lottie 내용**: 캔버스 545×763(`catalog_rig.CANVAS`), 모션의 fps · 프레임 수(`ip` 0, `op` = 프레임 수), 이미지 에셋 없음.
- **색**: 스튜디오는 색 그룹 이름을 `<이름>#c:<id>`로 붙인다. 릴리즈는 `<id>`로 고쳐 쓴다(`_name_groups_by_id`). 서비스 앱은 키패스 `**.<id>.**.Color`로 색을 바꾸는 것으로 설계 문서가 적고 있다.
  **기본 팔레트 색은 구워서 낸다**(`catalog.colors({})`). 색을 바꾸려면 서비스가 그룹 이름으로 칠한다. 앱에서 색이 실제로 바뀌는지는 확인하지 못했다(11절).
  시험(`test_color_groups_are_named_by_part_id_and_the_default_colors_are_baked`)은 `#c:`가 남지 않았다는 것과 기본 색이 구워졌다는 것을 본다.

## 8. 보기 페이지

폴더의 `index.html`을 더블클릭해 연다(`file://`). 맥의 기본 브라우저로 열리는데, 시험은 Chrome에서만 열어 봤다(`tests/viewer_release_page.js`: node + Chrome). 서버도 네트워크도 쓰지 않는다. 외부 주소(CDN 포함)를 부르지 않고, 데이터는 스크립트 파일(`data/*.js`)에 있다. 보기 전용이고 기본색만 보인다.

- 화면: 위에 카탈로그 버전 · 만든 때 · 모션(프레임 수, fps) · 해시. 왼쪽에 무대(545:763)와 모션 선택(`#motion`) · 「정지/재생」(`#play`) · 「레이어 구성」(아래), 오른쪽에 탭 · 슬롯 · 아이템 격자. 아이템 그림은 `thumbs/`다.
- **용량 표시**(목록의 파츠 `bytes`, 5절): 단위는 Finder와 같은 10진수다(1 KB = 1000 B, KB는 소수 한 자리, MB는 두 자리).
  - 무대 아래 「레이어 구성」: 지금 입은 조합이 그리는 파츠를 위쪽 레이어부터 한 줄씩(레이어 · 아이템 · `band` · 용량) 보이고, 위에 「레이어 N개 · 전체 용량 X」를 보인다. 전체는 그린 파츠의 `.lottie` 용량의 합이다
    (파츠마다 따로 받는 파일이라 하나의 파일 크기가 아니다). 줄에 마우스를 올리면 파츠 키와 `z`가 보인다. 아이템을 고르거나 모션을 바꾸면 따라 바뀐다.
  - 아이템 버튼: 이름 아래에 그 아이템의 파츠 용량 합(고른 모션 기준)이고, title에 파츠마다 한 줄(`<layerKey> <용량>`)이 있다. 그리지 않는 아이템(미지원 · 생성 못 함 · 낡음)은 용량을 보이지 않는다.
  - `bytes`가 없는 목록(이 필드를 더하기 전에 만든 폴더)은 줄의 용량이 「—」, 위의 줄이 「용량 정보 없음」이고 버튼에는 용량이 없다. 레이어 구성은 그대로 보인다. 용량이 필요하면 그 모션을 새 폴더로 다시 릴리즈한다.
- 아이템 고르기는 스튜디오 편집 화면과 같은 규칙이다(셋업 ↔ 부분 의상, 스페셜템 ↔ 의상 등). 코드를 따로 두지 않고 스튜디오의 `catalog/studio/avatar-core.js`를 폴더에 그대로 복사해 쓴다.
  규칙으로 잠긴 아이템은 「잠김」으로 흐려지고, 상태가 `ok`가 아닌 아이템(미지원 · 생성 못 함 · 조각이 없거나 낡음)은 비활성이며 뱃지와 title에 이유가 보인다. 「신규」 · 「다시 맞춰야 함」 뱃지도 보인다.
  모션 타입이 사람이 아닌 아이템에는 타입 이름 뱃지(`typeLabels`)가 붙는다.
- **얼굴 칸**은 인상 그룹마다 버튼 하나(「인상 1」~「인상 4」, 그룹 이름)를 한 줄로 보인다(5.1절). 버튼의 `data-item`과 주소의 선택은 그룹의 `source` 아이템이고, title 첫 줄은 그 모션의 id(`faceexpression001-wave`)다.
  주소의 선택이 같은 그룹의 다른 표정(`faceexpression001-03`)이어도 그 그룹 버튼이 선택되고 그 그룹의 얼굴을 그린다. 그려진 얼굴 파츠의 키는 `faceexpression/<id>/<파일 이름>`이다.
- **모션 타입**: 입은 아이템 중 타입이 있는 것이 있으면 조합의 타입을 `typePriority`로 정하고(3.3절), 모든 아이템의 파츠를 그 타입의 것(`variants`, 없으면 `parts`)으로 그린다. 「레이어 구성」 위 줄에 「모션 타입 <이름>」이 붙고 용량도 그 타입 파츠의 합이다.
  그 타입 파츠가 `null`인 아이템은 그리지 않고 「그리지 않은 아이템」 아래에 이유를 적는다. 타입을 쓰기 전에 만든 목록은 모든 아이템이 사람형이다.
- 서비스가 레이어마다 뷰를 겹치는 방식(설계 문서)에 맞춰 그린다: 보이는 파츠마다 lottie-web 플레이어(SVG)를 하나씩 `band` 순서로 겹친다. 효과 파츠는 그 표정 아이템을 입었을 때 그린다. 같은 `band`의 파츠는 목록 순서다.
  한 번에 한 모션의 파츠 데이터만 메모리에 두고, 모션을 고를 때 `data/parts-<모션>.js`를 읽는다.
- **주소로 상태를 연다**: `index.html#s=<선택 JSON의 base64url>&m=<모션>`.
  `s`는 슬롯 → 아이템 id(비운 슬롯은 `null`)의 JSON을 UTF-8로 base64url(`+`→`-`, `/`→`_`, 끝의 `=` 제거)한 것이다. 아이템을 고를 때마다 주소가 바뀌므로(`history.replaceState`; `file://`가 거절하면 갱신하지 않는다) 주소를 복사하면 같은 조합이 열린다.
  읽을 수 없는 `s`는 기본 선택, 모르는 슬롯 · 아이템은 버리고 나머지를 유지(`sanitizeSelection`), 릴리즈에 없는 `m`은 첫 모션이다. 목록에 없거나 `ok`가 아닌 아이템이 주소에 있어도 그리지 않고 「그리지 않은 아이템: …」을 보인다.
- 시험이 쓰는 DOM 표식: `#stage[data-ready="0|1"]`(1이면 그렸다), `#stage > .part[data-part="<슬롯>/<아이템>/<파일 이름에서 .lottie를 뺀 것>"]`(아래에서 위 순서), `button.item[data-slot][data-item]`(안의 `.size`: 용량), `button.none[data-slot]`, `#motion`, `#info`, `#note`, `#layers-summary[data-count][data-total][data-motion-type]`, `#layers tbody tr[data-part][data-bytes]`(위쪽 레이어부터).
- 웹의 lottie-web은 모든 플레이어를 한 루프로 돌려서, 파츠 사이 어긋남이 앱과 같지 않다. 앱에서의 동기는 따로 확인해야 한다.

## 9. 서비스가 하는 일

서비스 앱(iOS, 저장소 `tokki-ios-native`)은 이 저장소에 없고 바꾸지 않았다. 이 절의 서비스 설명은 2026-12-02에 서비스 코드를 읽고 쓴 설계 문서에서 가져왔고, 이 저장소에서 다시 확인할 수 없다.
서비스는 카탈로그의 아이템 레이어마다 `AvatarItem` 하나를 만들고 `zindex = layerBands[layerKey]`로 정렬해 뷰를 하나씩 겹친다. 지금 Lottie가 있는 레이어는 얼굴 표정과 이모지뿐이고 몸 · 옷 · 헤어는 SVG다.

릴리즈 목록이 하는 일은 파츠마다 겹침 위치와 보이는 조건과 파일을 주는 것이다. 서비스가 쓰려면 다음을 한다(서비스 팀의 일이며 이 저장소는 만들지 않는다):

1. `release.json`의 `motions[]`에서 모션을 고르고, 입은 아이템(기본 몸 `base/-` 포함)마다 `items[]`에서 `slot` · `item`으로 찾는다.
   얼굴은 사용자의 인상 그룹(카탈로그 얼굴 아이템 id의 마지막 `-` 앞, 서비스의 `updatingFaceExpression`이 쓰는 접두사)을 `item`(= `group`)으로 찾고, 그 모션의 아이템 id는 `ids[모션]`(`<그룹>-<모션>`)이다.
   모션을 재생하는 동안 얼굴은 이 파츠가 맡고, 서비스의 표정 `.lottie`(`-01`~`-06`)는 쓰지 않는다(5.1절). 모션이 끝난 뒤 표정 `.lottie`로 돌아가는 방법은 서비스가 정한다.
2. 입은 아이템의 `motionType`과 `typePriority`로 조합의 타입을 정한다(3.3절: 먼저 나오는 타입, 없으면 `human`). `status`가 `ok`인 아이템마다 조합의 타입이 `human`이면 `parts[모션]`을, 아니면 `variants[모션][타입]`을(없으면 `parts[모션]`을) 쓴다.
   `variants[모션][타입]`이 `null`이면 그 조합은 그릴 수 없다. 그 밖의 아이템(`unsupported` · `stale` · `failed`)은 그 모션의 파츠가 없다. 그때 무엇을 그릴지는 정하지 않았다.
3. 파츠마다 `visibleWhen`을 입은 아이템들의 태그에 견줘 보일지 정한다(5절). 목록의 `visibleWhen`은 카탈로그의 `visibleWhen`과 같은 모양이다(서비스가 레이어에 쓰는 계산을 그대로 쓸 수 있는지는 확인하지 않았다).
   효과(`kind: "effect"`)는 `visibleWhen`이 없고, 그 표정 아이템을 입었을 때 보인다. 아이템이 규칙으로 빠지는 것(`rules`의 `unset`)은 카탈로그대로 먼저 정한다(보기 페이지는 `avatar-core.js`의 `resolveAvatar`가 한다).
4. 보이는 파츠를 `band` 오름차순(또는 `z`)으로 쌓는다. 서비스 카탈로그의 `layerBands`에 없는 `band`(효과, 628.5 · 629의 손에 든 아이템)도 목록이 위치를 주므로 쌓을 수 있다.
5. 색은 7절의 그룹 이름으로 입힌다.

보기 페이지(8절)는 이 방식(파츠마다 플레이어, `band` 순서)으로 그려 보는 확인용이다. 서비스의 카탈로그 데이터는 이 스튜디오의 것과 다를 수 있다(10절).

## 10. 알려진 차이

- **스튜디오 카탈로그와 서비스 마스터 카탈로그의 차이.** 스튜디오는 `catalog/fixes.json`으로 마스터의 데이터 오류를 고쳐 쓴다. `hair028`의 둘째 `front_hair`는 `visibleWhen`이 `covers:front_hair`를
  「있어야 하고 없어야 한다」로 요구해 마스터의 값으로는 어떤 조합에서도 조건을 채우지 못한다. 스튜디오는 이를 `core_hair`로 고쳐 모자를 쓸 때 보이게 하고, `hair032`도 같은 이유로 `visibleWhen`을 고친다.
  릴리즈 목록은 고친 값을 주므로 서비스가 마스터의 원래 값으로 그리면 목록과 다르게 그릴 수 있다. 서비스 마스터를 고치는 일은 이 문서의 범위 밖이다.
- **합친 Lottie와의 차이.** 파츠를 `band` 순서로 겹친 그림은 `catalog_rig.compose`의 합친 Lottie와 최대 20/255, 8을 넘게 다른 픽셀 3% 이하의 차이가 있다(이 맥의 조각으로 잰 최악 19.4/255, 2.5%: `scared`, 11절).
  이 차이는 순서가 아니라 기준(합친 쪽)을 그리는 `rlottie`의 반올림에서 온다. 불투명도 7%인 도형 수십 개가 겹친 효과(공포 그늘)를 합친 쪽은 하나씩 8비트로 바로 그려서 4~11 어둡게 나오고,
  같은 구조의 단순 도형으로 재현했다. 레이어 불투명도가 애니메이션이면 차이가 0이었다.
- **같은 `band`의 파츠 순서.** 보기 페이지는 목록 순서로 겹친다. 합친 Lottie(`compose`)는 서로 다른 아이템의 같은 `band`에서 먼저 입은 아이템을 위에 그린다.
  시험한 조합에는 `band`가 같은 파츠 쌍이 없었다. 실제 카탈로그에서 생기는지, 서비스의 정렬이 같은 `zindex`를 안정적으로 다루는지는 보지 않았다.
- **헤어.** 헤어 휨(`pipeline/hair_motion.py`)은 파츠 Lottie에 들어 있다. 엔진은 아직 헤어를 휘지 않는다고 `hair_motion.py` 머리말이 적고 있다(엔진 쪽은 직접 확인하지 않았다).
- **플레이어.** 보기 페이지의 파츠 사이 동기는 앱과 같지 않다(8절).

## 11. 확인한 것과 확인하지 못한 것

**확인한 것**(시험은 13절):

- 파츠를 `band` 순서로 겹친 그림이 합친 Lottie와 기준(최대 20/255, 8을 넘는 픽셀 3% 이하) 안에서 같다. 범위가 다른 측정 두 가지가 있다. 섞어 읽지 않는다.
  - **저장소에 고정한 시험**(`test_item_parts_stack_like_the_merged_lottie`): 고정본 카탈로그(0.52.5)의 시험 조합 2개(`outfit`, `face2`: 원피스 `setup001`과 손에 든 `item002` 포함)와 모션 6개(`smile` · `wave` · `angry` · `sulky` · `scared` · `celebrate`)의
    프레임 두 장씩을 비교한다. 이 문서를 쓰면서 같은 계산으로 다시 쟀더니 최대 12.07/255, 8을 넘는 픽셀 1.08%(`scared` 프레임 30)였고 `scared` 밖의 프레임은 모두 7 이하였다.
  - **구현 중 이 맥의 조각 저장소에서 잰 것**(저장소에 시험으로 남기지 않았다): 모션 11개(`wave` · `think` · `thanks` · `idle` · `hop` · `celebrate` · `scared` · `disgust` · `cry` · `angry` · `surprised`)에서 그 모션의 조각이 현재인 아이템
    (헤어 4 · 상의 8 · 하의 5 · 모자 5, 얼굴 · 머리 · 손에 든 아이템 일부)으로 쟀다. `wave` · `think` · `thanks`는 헤어 × 상의 × 하의 × 모자 80조합씩(최대 약 10/255),
    `celebrate` · `scared` · `disgust` · `cry` · `angry` · `surprised` · `hop` · `wave`는 얼굴 · 머리 · 손에 든 아이템 52조합(최대 10~19/255), `idle`도 쟀다. 전체 최악이 19.4/255, 2.5%(`scared`)다.
    이 값들은 이 문서를 쓰면서 다시 재지 않았다(구현 기록).
- **모션 타입이 사람이 아닌 아이템**(3.3절): ① 타입 아이템 10개 × 모션 35개 = 350 조합(대표 입은 모습 `outfit` + 그 아이템)에서 타입 파츠를 쌓은 그림이 합친 Lottie와 기준 안이다. 이 맥에서 잰 최악은 12.4/255(`disgust` + `spitem001`), 실패 0.
  ② 이 맥에서 `idle`을 실제로 릴리즈한 폴더의 `.lottie`를 `release.json`대로 골라(조합의 타입에 따라 `variants` 또는 `parts`) 쌓고, 대표 입은 모습에 모든 아이템을 하나씩 바꿔 끼운 조합(타입마다 355~392개)과 합친 Lottie를 비교했다.
  최악은 `tub` 8.0/255 · `cat` 9.1 · `suit` 9.1 · `legfix` 11.3, 8을 넘는 픽셀 0.00%, 비교하지 못한 조합 0(`idle`만 잼. 위 ①이 다른 모션을 본다. 저장소에는 남기지 않았다).
- 몸 앞 팔 사본(`think` · `thanks`), 위의 모든 효과 `band`, 손에 든 아이템의 `band`도 파츠가 조각에 적힌 `band`를 지키면 같은 기준 안에서 쌓인다(설계 문서: `think` · `thanks`는 최대 차이 약 10/255).
  그래서 목록이 카탈로그의 `layerBands`가 아니라 파츠마다 `band`를 준다.
- 보기 페이지가 Chrome에서 `file://`로 열리고 외부 요청이 0이다. 시험은 스크린샷 없이 DOM(그려진 파츠의 순서, 버튼의 상태, 주소)만 본다. 배치와 모양은 시험으로 확인하지 못한다.
- 폴더를 쓸 수 없을 때(권한 · 없음) 한국어 오류로 멈추고 `release.json`이 남지 않는다. `release.json`이 있는 폴더는 거절하고 손대지 않는다.
- 맥 앱 모드에서 릴리즈의 엔드포인트와 작업이 막히지 않는다(`test_the_release_is_left_in_in_the_mac_app`). 앱을 빌드해 릴리즈를 돌려 보지는 않았다.
- 작은 폴더의 크기(고정본 카탈로그로 기본 몸 · `hair028` · `top002` · `faceexpression001-01`을 `smile` · `celebrate`로 만든 것. `spitem001`은 미지원이라 목록에만 있다. 얼굴을 인상 그룹으로 바꾸기 전에 쟀고, 얼굴 파츠의 내용은 같다): `.lottie`는 `smile` 30,537바이트 · `celebrate` 106,096바이트,
  같은 모션의 `data/parts-<모션>.js`는 161,767 · 988,229바이트(5.3배 · 9.3배).

- **타입 아이템을 넣은 `idle` 릴리즈**(이 맥, 실제 카탈로그 0.52.5, 보기 페이지 포함. 얼굴을 인상 그룹으로 바꾸기 전이라 얼굴이 24개였다): 아이템 396개 전부 `ok`, `.lottie` 489개 합계 1,802,176바이트(1.80 MB). 이전(타입 아이템 없이) 441개 1.50 MB에서 타입 아이템 자신의 파츠 10개(142 KB)와
  타입 파츠 38개(159 KB: `tub` 32개 아이템 · `cat` 32개 · `suit` 33개 아이템에 타입 파츠가 있고, `tub`과 `cat`은 같은 파일을 함께 쓴다. `legfix`는 `idle`에서 다리가 움직이지 않아 0)가 더해졌다. `release.json` 201 KB, `data/parts-idle.js` 13.5 MB, `thumbs/` 3.8 MB, 폴더 19.9 MB.
  타입 파츠는 팔 · 다리가 움직이는 모션에서 더 많다(`wave`: 아이템 47개에 타입마다 약 180 KB).
- **최종 검토에서 잰 크기와 시간**(최종 검토자가 이 맥에서 잼. 이 맥의 **현재 조각만** 썼고 생성 단계는 돌리지 않았다. 전체 릴리즈가 아니다): `build_release`를 릴리즈 대상 386개 아이템으로 `talk`와 `celebrate`에 돌렸다.
  - 시간 5.6초, 최대 메모리 124 MB. 파츠 171개(`talk` 80개 아이템, `celebrate` 45개 아이템: 이 맥에서 그 모션의 조각이 현재인 아이템만 파츠가 만들어졌다. 나머지는 조각이 없거나 낡아 목록에 `stale`로 적힌다).
  - 폴더 16.7 MB: `.lottie` 합계 1.17 MB, `data/parts-talk.js` 4.2 MB, `data/parts-celebrate.js` 6.8 MB, `thumbs/` 3.8 MB(386개 전부), `release.json` 147 KB.
  - **추정**(측정이 아니다. 위 크기를 아이템 수에 비례해 단순하게 늘렸다): 모션 하나당 약 35~40 MB, 만들 수 있는 모션 35개 전체로 약 1.2~1.4 GB.
  - 없는 조각을 만드는 생성 단계와 전체를 끝까지 돌린 릴리즈는 한 번도 돌리지 않았다. 커밋하기 전에 모션 하나로 전체 릴리즈를 한 번 돌려 시간과 폴더 크기를 확인하기를 권한다.

**확인하지 못한 것**:

- **서비스 앱(iOS)에서의 재생.** 아바타 하나에 파츠 뷰 8~15개를 겹쳤을 때의 동기 · 프레임 성능(지금은 얼굴 · 이모지에만 Lottie를 쓴다), 색 키패스(`**.<id>.**.Color`)가 파츠 `.lottie`에서 실제로 색을 바꾸는지.
- **Chrome 밖의 브라우저.** 보기 페이지는 Chrome에서만 열어 봤다. 더블클릭은 맥의 기본 브라우저(흔히 Safari)로 열고, 페이지는 `structuredClone` · `Object.hasOwn`과 `file://`의 스크립트 읽기를 쓴다. 다른 브라우저에서 열리는지는 확인하지 못했다.
- **안드로이드.** `LayerComposer`는 iOS 코드의 주석에만 있고 안드로이드 코드는 보지 않았다.
- **전체 카탈로그(약 395개 아이템) 릴리즈를 끝까지 돌린 것.** 위 크기와 시험의 아이템 몇 개만 만들어 봤고, 현재 조각만으로 조립한 시간과 크기를 쟀을 뿐이다. 생성 시간은 작업 기록의 아이템당 1~2초(모든 모션 기준)로 짐작하면 10분 안팎이지만 이는 추정이고 전체를 돌려 재지 않았다.
  **전체 릴리즈의 폴더 크기도 위 비례 추정뿐이다.** `data/parts-<모션>.js`가 `.lottie`의 5~9배이므로 전체 릴리즈는 클 수 있다. 아주 큰 모션에서는 브라우저의 문자열 한도(V8)에 걸릴 위험이 있다(확인하지 않았다).
- 디자이너 모션의 파츠(미지원이라 만들지 않는다).
- 모션 타입 아이템의 파츠를 서비스 앱에서 재생하는 것. 타입 조합의 합친 그림과 같다는 것만 확인했다.
- 겹침 측정의 범위는 위 두 가지뿐이다. 신발 · 양말의 모든 종류와 아이템 전체는 하지 않았다.

## 12. 나중에 넓힐 것

기록이며 약속이 아니다.

- **디자이너 모션**(`u_*`). 릴리즈 대상이 맞고 나중에 구현하기로 했다. 코드 모션과 달리 편집 층의 새 그림 · `drop`을 읽어야 막힘을 판정할 수 있다. `CLAUDE.md`가 시험 · 도구가 `user_motions/`를 보지 않게 하라고 한다(`tests/conftest.py`가 `AVATAR_USER_MOTIONS_DIR`을 빈 임시 폴더로 둔다).
- **몸 앞으로 오는 팔**(`think` · `thanks`). 목록의 `band`대로 쌓으면 맞는다는 측정이 있다(11절). 풀려면 `lottie_release.motion_status`의 막는 판정, `_check_arm_copies`(어긋남 감지),
  그 시험(`test_the_code_motions_that_bring_an_arm_in_front_are_blocked`, `test_a_mismatch_between_the_check_and_the_pieces_stops_the_release`)을 함께 고친다.
- **전체 릴리즈를 한 번 끝까지 돌려** 시간과 폴더 크기를 재는 것. 크면 `.lottie`와 `data/parts-<모션>.js` 두 벌을 줄이는 방법은 정하지 않았다.

## 13. 개발자용

### 고치는 곳

| 바꾸려는 것 | 고치는 곳 |
|---|---|
| 막는 모션 | `motions.ARM_FRONT_TRACKS`의 트랙 이름. 판정(`lottie_release.motion_status`)이 정의를 읽으므로 새 팔 모션은 자동으로 막힌다 |
| 미지원 아이템 | `lottie_release.item_supported`와 `UNSUPPORTED_*` 문구 |
| 모션 타입 · 타입 파츠 | `lottie_release`의 `TYPE_PRIORITY` · `item_type` · `combination_type` · `item_parts(motion_type=)` · `_variant_types` · `_write_variant`. 보기 페이지는 `viewer.js`의 `combinationType` · `partsOf`. 타입을 더하거나 순서를 바꾸면 `motion_types.type_of_selection`과 같은지 `test_the_priority_of_the_types_is_the_pipelines_choice_of_a_combinations_type`가 본다 |
| 얼굴 인상 그룹 · id | `lottie_release`의 `face_groups` · `face_id` · `_face_target` · `_source`(`_targets` · `release_items`가 쓴다), `build_release`의 얼굴 기록(`group` · `source` · `ids`)과 모션 이름 검사. 보기 페이지는 `viewer.js`의 `recordFor` · `listedItem` · `nameIn` · `keyOf`. 서버는 `release_items`(카탈로그 아이템)로 조각을 만들고 폴더는 `_targets`(그룹)로 쓴다 |
| 파츠 나누기 · `band` | `lottie_release.item_parts`(`catalog_rig.compose`의 쌓는 방식을 아이템 하나씩 되풀이한다) |
| 파일 이름 · `.lottie` | `_part_files` · `_band_text` · `_safe_name` · `animation_id` · `write_dotlottie` |
| 목록의 모양 | `build_release`의 `listing`. 모양을 바꾸면 `RELEASE_FORMAT`을 올릴지 정하고 이 문서 5절과 시험을 함께 고친다 |
| 서버 | `tools/studio_server.py`: `clean_release` · `release_scope` · `release_to_generate` · `release_check` · `start_release` · `release_marks` · `run_release`, 작업 종류 `release`(`worker`), `MOTION_POSTS`의 두 엔드포인트 |
| 스튜디오 화면 | `catalog/studio/jobs.js`의 `releasePicked`, `catalog/viewer.html`의 `#btn-release-picked` · `#release-note` · `#btn-release-note-close` |
| 보기 페이지 | `catalog/release/index.html` · `viewer.js`. 폴더에 복사되는 파일은 `lottie_release.PAGE_SOURCES`, 페이지가 읽는 카탈로그는 `_viewer_catalog`(`UNREAD_TOP` 등 코어가 안 읽는 것을 뺀 사본) |
| 공용 코어 | `catalog/studio/avatar-core.js`(`boot.js`의 `STUDIO_SCRIPTS`가 `avatar.js`보다 먼저 읽는다). 복사본을 만들지 않는다 |

### 지킬 것

- 막는 판정은 조각이나 카탈로그를 읽지 않는다. 하나라도 막히면 아무것도 시작하지 않는다. 서버의 400과 `build_release`의 오류는 `refusal` 한 곳에서 만들고, 화면의 안내 상자는 `jobs.js`가 확인 응답의 `reason`으로 따로 만든다. 모션별 이유 문구(`BLOCKED_ARM_FRONT` · `UNSUPPORTED_USER_MOTION`)만 함께 쓰므로, 이유를 바꾸면 그 상수를 고치고 안내문의 머리글과 줄 모양은 `refusal`과 `jobs.js`에서 따로 고친다.
- 아이템 하나의 실패는 기록하고 계속한다. 폴더를 쓸 수 없는 오류와 `ReleaseMismatch`만 전체를 멈춘다.
- 「생성됨」 판정은 `catalog_rig.is_current`(스튜디오와 같은 기준)다. 낡은 조각을 새것처럼 내지 않는다.
- 기존 결과(Lottie 내보내기 · 조각 저장소 · 리깅 · 엔진 묶음)를 바꾸지 않는다. `item_parts`는 저장소를 읽기만 한다.
- 시험이 `user_motions/`나 이 맥의 `catalogs/`를 보지 않는다(`tests/conftest.py`가 `AVATAR_USER_MOTIONS_DIR`을 빈 임시 폴더로, `AVATAR_CATALOG_DIR`을 `tests/fixtures/catalog`(0.52.5)로 정한다).
- 단추 · 알림 · 폴더 · 문서에서 「Lottie 내보내기」와 「Lottie 릴리즈」를 섞지 않는다(1절).

### 시험

```
.venv/bin/python -m pytest tests/test_lottie_release.py tests/test_lottie_release_server.py tests/test_viewer_release.py -q
```

| 시험 | 보는 것 |
|---|---|
| `tests/test_lottie_release.py`(88) | 모션 판정, 얼굴 인상 그룹(그룹마다 항목 하나 · id · 경로 · `-`가 든 모션 거절 · 얼굴 칸 버튼), 파츠 나누기(`hair028` · 효과 · 손에 든 아이템 · 색 그룹 · 뼈), 합친 Lottie와의 픽셀 비교(20/255 · 3%: 사람 조합과 타입 아이템 4개 × 모션 3개), 조합의 타입 선택, `.lottie` 구조, `build_release`(목록 · 상태 · 표식 · 타입 파츠 · 폴더 거절 · 쓰기 오류), 폴더 안의 페이지와 데이터, 페이지 동작(Chrome: 타입 조합 그리기 · 우선순위 · 뱃지 · 만들지 못한 타입 · 옛 목록) |
| `tests/test_lottie_release_server.py`(18) | `/api/lottie-release/check`(`toGenerate`: 현재 조각 · 빠진 조각 · 한 번만 세기 · 공유 리그 · 읽지 못하는 목록) · `/api/lottie-release`(거절 문장, 작업, 새 날짜 폴더, 409, Origin · JSON 검사, 쓸 수 없는 폴더, 표식, 앱 모드에서 열려 있음) |
| `tests/test_viewer_release.py`(15) | 모션 탭 선택 바의 단추 · 안내 상자(막힘, 단계별 실패 문장, 토스트가 사라진 뒤에도 남음) · 확인 창(생성이 필요한 아이템 수) · 안내바 · 저장 뒤 화면 오류(Chrome, `tests/viewer_release.js`) |
| `tests/test_viewer.py`의 `test_the_selection_core_gives_the_results_it_gave_before_it_moved` | 공용 코어의 결과가 코어를 `avatar.js`에서 옮기기 전과 같다(특성 시험: `tests/viewer_core.js`가 만든 `tests/fixtures/viewer_core_expected.json`과 비교) |

- Chrome(`/Applications/Google Chrome.app`)과 `node`가 없으면 페이지를 여는 시험은 건너뛴다. 건너뛴 시험은 통과로 보지 않는다.
- 페이지를 여는 시험은 `tests/viewer_release_page.js`(폴더 열기), `tests/viewer_release.js`(스튜디오 화면 조작)가 DOM만 읽어 JSON으로 돌려준다.
- **`AVATAR_RELEASE_ITEMS`**(`slot/item,slot/item`, 시험 전용): 서버가 이 아이템만 생성하고 목록에 올린다(`release_scope`). 전체 릴리즈가 수 분 걸려서 서버 시험이 쓴다. 평소에는 설정하지 않는다.
  확인 답의 `items` · `unsupportedItems` · `toGenerate`도 같은 범위로 센다.
- **공용 코어를 고치면** 위 특성 시험이 통과해야 한다. 결과를 일부러 바꾸는 경우가 아니면 `viewer_core_expected.json`을 다시 쓰지 않는다. 보기 페이지를 여는 시험(`test_lottie_release.py`의 `needs_chrome`이 붙은 시험)도 함께 돈다.
- 보기 페이지의 원본(`catalog/release/`)을 고치면 이미 만든 릴리즈 폴더는 바뀌지 않는다. 새 릴리즈를 만들어야 반영된다.
- **앱 빌드.** `app/build.sh`는 `git ls-files`의 파일만 담는다(`docs/studio-app.md` 13절). `pipeline/lottie_release.py` · `catalog/release/` · `catalog/studio/avatar-core.js`는 `pipeline/*` · `catalog/*` 규칙에 이미 걸려
  `build.sh`를 고칠 필요는 없지만, **커밋하기 전에 만든 앱에는 이 파일들이 없다**. 같은 커밋에 넣은 뒤에 빌드한다.
