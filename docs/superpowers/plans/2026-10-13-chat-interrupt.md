# 연기 중단 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 대화를 연기하는 도중에 중단하면 두 아바타가 튀지 않고 대기 상태로 넘어가게 한다. 엔진(`Chat::interrupt`)과 스튜디오 채팅 탭(「중단」 버튼) 양쪽.

**Architecture:** 엔진은 이미 있는 두 장치를 쓴다: 대화의 창을 접어 쉬는 얼굴에서 다시 여는 `fold`, 이전 계획에서 새 계획으로 섞는 `play_blended`. `Chat::interrupt(now)`는 `now`에서 접고 남은 줄도 치운다. 스튜디오는 Rust 엔진을 쓰지 않으므로 같은 섞기를 파이썬(`pipeline/chat_interrupt.py`)에 프레임 단위로 만들어 애니메이션을 굽는다. 섞는 시간은 `acting.INTERRUPT_BLEND` 하나이고 묶음의 `rules`로 엔진에 간다.

**Tech Stack:** Python 3.12(pytest), Rust(cargo test, UniFFI, wasm-bindgen), 스튜디오 화면은 `catalog/viewer.html`의 바닐라 JS, 화면 시험은 puppeteer.

**Spec:** `docs/superpowers/specs/2026-10-13-chat-interrupt-design.md`

## Global Constraints

- 브랜치는 `feature/chat-interrupt`. 커밋 제목은 바뀐 동작을 영어 문장으로 쓴다(이 저장소의 방식). 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 파일 읽기·수정은 Read/Edit/Write 도구로 한다. Bash는 git, 테스트, 빌드에만 쓴다.
- 연기자(`pipeline/acting.py`의 `perform`, Rust `engine/core/src/actor/`)의 로직은 고치지 않는다. `acting.py`에는 상수 `INTERRUPT_BLEND` 하나만 더한다.
- 섞는 시간의 처음 값은 `INTERRUPT_BLEND = 0.4`(초). 스튜디오에서 대기 상태를 보여 주는 시간은 `chat_interrupt.IDLE = 3.0`(초).
- 섞기는 직선이다(뼈의 이동·회전·크기, 모양, 투명도, 색). 한쪽에만 있는 값은 쉬는 값과 섞는다: 움직이지 않는 뼈, 0인 모양, 그 파트의 쉬는 투명도(손에 든 것 `held_R`·`held_LR`·`held_L`·`held_all`은 100, 나머지는 `face_channels.rest_opacity`), 0인 색.
- 엔진 시험의 허용 오차를 넓히거나 경우를 빼서 통과시키지 않는다.
- 파이썬을 고친 뒤 엔진 시험을 돌릴 때는 `engine/scripts/fixtures.sh`를 먼저 돌린다(안 돌리면 `sources` 시험이 실패한다).
- iOS·Android 예제 앱, 스튜디오 액팅 탭, `AvatarEngine::stop`은 고치지 않는다.

## Review Focus

- 중단을 연달아 두 번 부른다(버튼 연타). 두 번째는 거짓을 돌려주고 대화·원점·시드가 바뀌지 않아야 한다. → Task 2의 `interrupting_twice_changes_nothing_the_second_time`.
- 중단 직후(섞기가 끝나기 전)에 새 메시지가 온다. 메시지는 평소처럼 시작 여유 뒤에 말해지고, 번호는 치운 줄 다음이어야 한다. → Task 2의 `a_message_right_after_an_interrupt_is_said_as_any_other`.
- 말하지 않는 메시지(이모지·태그만)만 줄 서 있을 때 중단한다. 그 줄도 치워지고 참을 돌려줘야 한다. → Task 2의 `lines_that_say_nothing_are_put_away_too`.
- 스튜디오에서 대화의 맨 끝 근처(마지막 줄이 끝난 뒤)에서 중단한다. 원래 모션의 끝을 넘는 프레임을 읽어도 오류 없이 마지막 프레임을 써야 한다. → Task 5의 `test_an_interrupt_near_the_end_holds_the_last_frame`.
- 손에 든 아이템이 숨겨진 몸짓 중에 중단한다. 든 것의 투명도가 한 프레임에 100으로 튀지 않고 섞여야 한다. → Task 5의 `test_what_the_hand_holds_comes_back_over_the_blend`.

---

## File Structure

| 파일 | 하는 일 | 바뀌는 태스크 |
|---|---|---|
| `pipeline/acting.py` | 상수 `INTERRUPT_BLEND` | 1 |
| `engine/core/src/rules.rs` | 규칙 항목 `interrupt_blend`와 검사 | 1 |
| `tests/test_engine_bundle.py`, `engine/core/tests/bundle.rs` | 상수가 묶음에 있고 범위를 지키는지 | 1 |
| `engine/core/src/chat.rs` | `Chat::interrupt`, `Chat::interrupt_blend` | 2 |
| `engine/core/tests/chat.rs` | 중단의 시험 | 2 |
| `engine/ffi/mobile/src/lib.rs`, `engine/ffi/web/src/lib.rs` | Swift·Kotlin·웹 바인딩 | 3 |
| `engine/ffi/mobile/tests/api.rs` | 바인딩 시험 | 3 |
| `engine/web/session.js`, `engine/web/main.js`, `engine/web/index.html` | 웹 예제의 「중단」 버튼 | 4 |
| `engine/web/test/example_smoke.mjs` | 웹 예제 시험 | 4 |
| `pipeline/chat_interrupt.py` (새 파일) | 파이썬의 섞기와 중단한 대화의 모션 | 5 |
| `tests/test_chat_interrupt.py` (새 파일) | 그 시험 | 5 |
| `tools/studio_server.py` | `POST /api/chat`의 `interruptAt` | 6 |
| `catalog/viewer.html` | 채팅 탭 「중단」 버튼 | 7 |
| `tests/viewer_chat_interrupt.js` (새 파일), `tests/test_viewer.py` | 서버·화면 시험 | 6, 7 |
| `engine/README.md`, `docs/face-acting.md`, `CLAUDE.md` | 문서 | 8 |

---

### Task 1: 섞는 시간 상수를 묶음으로

**Files:**
- Modify: `pipeline/acting.py` (`END_REST` 줄 바로 아래, 58행 근처)
- Modify: `engine/core/src/rules.rs` (`Rules` 구조체의 `hold_min` 아래, 검사 목록)
- Test: `tests/test_engine_bundle.py`, `engine/core/tests/bundle.rs`

**Interfaces:**
- Produces: 파이썬 `acting.INTERRUPT_BLEND: float`(0.4). Rust `rules.interrupt_blend: f64`(`Shared.rules`의 공개 항목). 묶음 `shared.json`의 `rules.INTERRUPT_BLEND`.

- [ ] **Step 1: 파이썬 시험을 쓴다**

`tests/test_engine_bundle.py`의 `test_every_constant_the_actor_reads_is_in_the_rules` 아래에 더한다.

```python
def test_the_interrupt_blend_is_in_the_rules():
    """The time both avatars take to go over to waiting when a chat is interrupted: the studio (chat_interrupt.py)
    and the engine (Chat::interrupt_blend) read one value."""
    import acting
    assert engine_bundle.rules_data()["INTERRUPT_BLEND"] == acting.INTERRUPT_BLEND
    assert 0 < acting.INTERRUPT_BLEND <= 10  # (the engine blends over 0 to MAX_BLEND = 10 s)
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py::test_the_interrupt_blend_is_in_the_rules -q`
Expected: FAIL, `AttributeError: module 'acting' has no attribute 'INTERRUPT_BLEND'` 또는 `KeyError: 'INTERRUPT_BLEND'`

- [ ] **Step 3: 상수를 더한다**

`pipeline/acting.py`에서 `END_REST = 0.8           # s after the last line` 줄 바로 아래에:

```python
# s both avatars take to go over to waiting when a chat's acting is interrupted (the engine: Chat::interrupt, then
# play_blended over this; the studio's 채팅 「중단」: chat_interrupt.py). Longer: the arms come down slower and the
# mouth lingers; shorter: a raised arm drops
INTERRUPT_BLEND = 0.4
```

`rules_data()`는 `acting.py`의 대문자 상수를 모두 내보내므로 내보내기 코드는 고치지 않는다.

- [ ] **Step 4: 파이썬 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -q`
Expected: 모두 PASS

- [ ] **Step 5: Rust 시험을 쓴다**

`engine/core/tests/bundle.rs`의 `rules_that_are_missing_or_broken_are_a_format_error` 안, `r["LEVEL_FULL"] = 0.0.into();` 줄 아래에 세 줄을 더한다.

```rust
    assert!(is_format(rules_edit(&|r| { r.as_object_mut().unwrap().remove("INTERRUPT_BLEND"); })));
    assert!(is_format(rules_edit(&|r| { r["INTERRUPT_BLEND"] = 0.0.into(); })));
    assert!(is_format(rules_edit(&|r| { r["INTERRUPT_BLEND"] = 10.5.into(); })));
```

- [ ] **Step 6: 기준을 다시 만들고 실패를 확인한다**

Run: `engine/scripts/fixtures.sh && cd engine && cargo test -p avatar-engine --test bundle rules_that_are_missing 2>&1 | tail -5`
Expected: FAIL (`INTERRUPT_BLEND`를 지워도, 0이어도 묶음이 읽힌다)

- [ ] **Step 7: Rust 규칙에 항목과 검사를 더한다**

`engine/core/src/rules.rs`의 `Rules` 구조체에서 `#[serde(rename = "HOLD_MIN")] pub hold_min: f64,` 줄 아래에:

```rust
    /// s both avatars take to go over to waiting when a chat's acting is interrupted (chat.rs: Chat::interrupt_blend)
    #[serde(rename = "INTERRUPT_BLEND")] pub interrupt_blend: f64,
```

같은 파일의 검사에서 `above_zero`를 부르는 목록에 더한다.

```rust
        for (name, v) in [("SYLLABLE", self.syllable), ("READ_SYLLABLE", self.read_syllable), ("LEVEL_FULL", self.level_full),
                          ("EFFECT_EASE", self.effect_ease), ("INTERRUPT_BLEND", self.interrupt_blend)] {
            above_zero(name, v)?;
        }
        // (an app gives it to play_blended, which takes 0 to MAX_BLEND s)
        if self.interrupt_blend > crate::engine::MAX_BLEND {
            return Err(format!("rules.INTERRUPT_BLEND is above the longest blend ({} s)", crate::engine::MAX_BLEND));
        }
```

`engine`이 비공개 모듈이라 `crate::engine::MAX_BLEND`가 보이지 않으면 `crate::MAX_BLEND`를 쓴다(`lib.rs`가 `pub use engine::{AvatarEngine, Side, MAX_BLEND}`로 내보낸다).

- [ ] **Step 8: Rust 시험이 통과하는지 본다**

Run: `cd engine && cargo test -p avatar-engine 2>&1 | grep -E "^test result|FAILED|panicked" | head -30`
Expected: 모든 `test result: ok`, FAILED 없음

- [ ] **Step 9: 커밋**

```bash
git add pipeline/acting.py tests/test_engine_bundle.py engine/core/src/rules.rs engine/core/tests/bundle.rs
git commit -m "Acting rules: the time an interrupted chat takes to go over to waiting, in the bundle's rules

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: 엔진의 `Chat::interrupt`

**Files:**
- Modify: `engine/core/src/chat.rs` (`fold` 아래, `say` 위)
- Test: `engine/core/tests/chat.rs` (파일 끝)

**Interfaces:**
- Consumes: `rules.interrupt_blend: f64` (Task 1). 이미 있는 것: `Chat::fold(&mut self, origin: f64)`, `Chat::time(&mut self)`, `Chat::check_clock`, `self.quiet`(두 아바타가 쉬기 시작하는 앱 시계), `self.said: Vec<ChatLine>`.
- Produces:
  - `pub fn interrupt(&mut self, now: f64) -> Result<bool, EngineError>`
  - `pub fn interrupt_blend(&self) -> f64`

- [ ] **Step 1: 시험을 쓴다**

`engine/core/tests/chat.rs`의 끝에 더한다. `plans_json`, `Playing`, `frame_differs`는 이 파일에 이미 있는 도우미다.

```rust
// ---------------------------------------------------------------- interrupting
/// A chat of two messages said one after the other, the second long: -> (the chat, a moment the second is being said).
fn being_said(bundle: &Bundle) -> (Chat, f64) {
    let mut chat = Chat::with(bundle, None, false, 3).unwrap();
    chat.say(Who::Other, "나 오늘 시험 봤어.", Some(1.0), None).unwrap();
    chat.say(Who::Me, "정말? 어땠어? 잘 봤어? 나는 네가 잘 볼 줄 알았어. 축하해!", Some(2.0), None).unwrap();
    let second = chat.lines()[1].clone();
    assert!(second.end - second.start > 3.0, "the second message is said for {:.1} s", second.end - second.start);
    (chat, second.start + 1.5)
}

/// An interrupt cuts the line being said off: the window is empty, nothing is said, and the plans from then on open at
/// `now` on the rest face with no words.
#[test]
fn an_interrupt_cuts_the_line_off_and_the_plans_wait() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert_eq!(chat.said(now).map(|(number, _)| number), Some(1));
    assert!(chat.interrupt(now).unwrap());
    assert!(chat.lines().is_empty() && chat.said(now).is_none() && chat.said(now + 1.0).is_none());
    assert_eq!(chat.origin(), now);
    let (me, other) = chat.plans(now).unwrap();
    for plan in [&me, &other] {
        assert_eq!(plan.origin(), now);
        assert!(plan.lines().is_empty(), "a plan after the interrupt says a line");
        assert!(plan.duration() >= chat::HORIZON - 1e-9);
        // (the mouth is shut and no feeling is worn, from the first moment to the last)
        let json = plan.to_json();
        for layer in ["mouth", "emotion", "accent"] {
            for (channel, keys) in json["layers"][layer]["keys"].as_object().into_iter().flatten() {
                let most = keys.as_array().unwrap().iter().map(|k| k[1].as_f64().unwrap().abs()).fold(0.0, f64::max);
                assert!(most < 1e-9, "{layer}.{channel} reaches {most} after the interrupt");
            }
            let pulses = json["layers"][layer]["pulses"].as_object().map_or(0, |p| p.values().map(|tracks| tracks.as_array().map_or(0, Vec::len)).sum());
            assert_eq!(pulses, 0, "{layer} has pulses after the interrupt");
        }
    }
    assert!((chat.interrupt_blend() - bundle.shared.rules.interrupt_blend).abs() < 1e-12 && chat.interrupt_blend() > 0.0);
}

/// The messages still waiting their turn are not acted, and their numbers are not used again.
#[test]
fn the_messages_that_waited_are_not_acted() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert_eq!(chat.say(Who::Other, "고마워!", Some(now), None).unwrap(), 2);
    assert_eq!(chat.say(Who::Me, "오늘 뭐 할 거야?", Some(now), None).unwrap(), 3);
    assert!(chat.lines().iter().filter(|line| line.start > now).count() == 2);
    assert!(chat.interrupt(now).unwrap());
    assert!(chat.lines().is_empty());
    let (me, other) = chat.plans(now).unwrap();
    assert!(me.lines().is_empty() && other.lines().is_empty());
    assert_eq!(chat.say(Who::Other, "응.", Some(now + 5.0), None).unwrap(), 4, "the next number after those put away");
}

/// With both avatars waiting and nothing in the queue an interrupt changes nothing.
#[test]
fn an_interrupt_while_waiting_changes_nothing() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut fresh = Chat::new(&bundle);
    assert!(!fresh.interrupt(0.5).unwrap(), "a chat with no message was interrupted");
    let (mut chat, _) = being_said(&bundle);
    let late = chat.lines().last().unwrap().end + 30.0;
    let (lines, origin, plans) = (format!("{:?}", chat.lines()), chat.origin(), plans_json(&mut chat, late));
    assert!(!chat.interrupt(late).unwrap());
    assert!(format!("{:?}", chat.lines()) == lines && chat.origin() == origin && plans_json(&mut chat, late) == plans);
}

/// Review focus: the button pressed twice. The second interrupt finds nothing to cut and leaves the chat (its origin,
/// its eyes' seed: the plans) as the first left it.
#[test]
fn interrupting_twice_changes_nothing_the_second_time() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert!(chat.interrupt(now).unwrap());
    let plans = plans_json(&mut chat, now);
    assert!(!chat.interrupt(now).unwrap() && !chat.interrupt(now + 0.1).unwrap());
    assert!(chat.origin() == now && plans_json(&mut chat, now) == plans);
}

/// Review focus: a message that comes right after an interrupt (the blend not over) is said as any other, its margin
/// after it came, and its feeling comes on from the rest face.
#[test]
fn a_message_right_after_an_interrupt_is_said_as_any_other() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert!(chat.interrupt(now).unwrap());
    let at = now + 0.1;
    assert_eq!(chat.say(Who::Me, "정말 기뻐!", Some(at), None).unwrap(), 2);
    let line = chat.lines()[0].clone();
    assert!(line.number == 2 && (line.start - (at + chat.start_margin())).abs() < 1e-9, "said from {:.3}, it came at {at:.3}", line.start);
    let (me, _) = chat.plans(at).unwrap();
    assert_eq!(me.origin(), now);
    // (the face before the line is the rest face: nothing of the line cut off is left on it)
    let json = me.to_json();
    for (channel, keys) in json["layers"]["emotion"]["keys"].as_object().into_iter().flatten() {
        for key in keys.as_array().unwrap() {
            let (t, v) = (key[0].as_f64().unwrap() + now, key[1].as_f64().unwrap());
            assert!(t >= at - 1e-9 || v.abs() < 1e-9, "emotion.{channel} is {v} at {t:.3}, before the message came");
        }
    }
}

/// Review focus: messages that say nothing (a tag alone) wait in the window too, and are put away.
#[test]
fn lines_that_say_nothing_are_put_away_too() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Other, "안녕.", Some(1.0), None).unwrap();
    let late = chat.lines()[0].end + 30.0;
    chat.say(Who::Me, "[웃음]", Some(late + 10.0), None).unwrap();
    assert!(chat.interrupt(late).unwrap(), "a message that waited was left in the window");
    assert!(chat.lines().is_empty());
    assert_eq!(chat.say(Who::Other, "응.", Some(late + 20.0), None).unwrap(), 2);
}

/// A time that is no time of the app's clock is refused, and the chat is as it was.
#[test]
fn an_interrupt_at_no_time_is_refused() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    let (lines, plans) = (format!("{:?}", chat.lines()), plans_json(&mut chat, now));
    for bad in [f64::NAN, f64::INFINITY, -1.0, 1e12] {
        assert!(matches!(chat.interrupt(bad), Err(EngineError::Input(_))), "an interrupt at {bad} was taken");
    }
    assert!(format!("{:?}", chat.lines()) == lines && plans_json(&mut chat, now) == plans);
}

/// An engine that takes the plans of an interrupted chat blended shows, at the moment of the swap, what it showed, and
/// after the blend the waiting plan as it is.
#[test]
fn an_interrupted_chat_is_blended_from_what_was_on_screen() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let selection = common::selection(&common::combo("basic"));
    let (mut chat, now) = being_said(&bundle);
    let (acting, _) = chat.plans(now).unwrap();
    let mut engine = avatar_engine::AvatarEngine::new(&bundle, &selection).unwrap();
    engine.play(acting).unwrap();
    engine.seek(now);
    let before = engine.controls();
    assert!(chat.interrupt(now).unwrap());
    let (waiting, _) = chat.plans(now).unwrap();
    let blend = chat.interrupt_blend();
    engine.play_blended(Arc::clone(&waiting), blend).unwrap();
    engine.seek(now);
    assert_eq!(frame_differs(&before, &engine.controls()), None, "the swap frame is what was on screen");
    engine.seek(now + blend + 0.5);
    let mut alone = avatar_engine::AvatarEngine::new(&bundle, &selection).unwrap();
    alone.play(waiting).unwrap();
    alone.seek(now + blend + 0.5);
    assert_eq!(frame_differs(&alone.controls(), &engine.controls()), None, "after the blend the waiting plan is shown as it is");
}
```

계획의 JSON(`to_json`)은 `layers.<계층>.keys.<채널>`이 `[[시각, 값]]`이고 `layers.<계층>.pulses.<채널>`이 그런 목록의 목록이다. 조합 `basic`은 `engine/core/tests/chat_blend.rs`가 쓰는 것과 같다. 쉬는 계획의 `mouth`·`emotion`·`accent`에 0이 아닌 키나 펄스가 있어 첫 시험이 실패하면, 어느 채널인지 메시지를 그대로 보고한다. 검사를 빼거나 한도를 올리지 않는다.

- [ ] **Step 2: 실패를 확인한다**

Run: `cd engine && cargo test -p avatar-engine --test chat interrupt 2>&1 | tail -8`
Expected: 컴파일 오류 `no method named `interrupt` found for struct `Chat``

- [ ] **Step 3: 구현한다**

`engine/core/src/chat.rs`에서 `fold` 함수가 끝난 바로 아래(`say`의 문서 주석 위)에 더한다.

```rust
    /// The chat's acting is interrupted at `now` (the app's clock): the line being said is cut off there and the
    /// messages still waiting their turn are not acted. -> true if the chat changed: both avatars' plans asked for
    /// next (`plans(now)`) open at `now` on the rest face and wait, and an app shows the avatars going over to them
    /// with `play_blended` over `interrupt_blend` s. False, and nothing changed, when both avatars were waiting
    /// already and no message was in the queue.
    ///
    /// As at a fold, what the rules look back at is carried over (the moods, what each side last heard, recent
    /// gestures and marks: the line cut off counts as said) and the feeling last worn is not; the messages put away
    /// keep their numbers (the next message's number follows them), and all of them are shown as said.
    ///
    /// A `now` before the origin is taken as the origin. Errors: `now` not a number, below 0 or above CLOCK_MAX; the
    /// chat is then as it was.
    pub fn interrupt(&mut self, now: f64) -> Result<bool, EngineError> {
        self.check_clock("now", now)?;
        let now = py_max(now, self.origin);
        let waiting = self.said.iter().any(|line| line.start > now);
        if self.lines.is_empty() || (now >= self.quiet && !waiting) {
            return Ok(false);
        }
        let mut cut = self.clone();
        cut.fold(now)?;
        // (the fold kept the messages still to come as the new window's first: they are put away too)
        let first = u64::try_from(cut.lines.len()).ok().and_then(|n| cut.first.checked_add(n)).ok_or_else(|| input("too many lines to number"))?;
        cut.lines.clear();
        cut.first = first;
        cut.time()?;
        *self = cut;
        Ok(true)
    }

    /// s an app blends the plans of an interrupted chat in over (the rules' INTERRUPT_BLEND; the studio shows the
    /// same).
    pub fn interrupt_blend(&self) -> f64 {
        self.shared.rules.interrupt_blend
    }
```

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `cd engine && cargo test -p avatar-engine --test chat 2>&1 | grep -E "^test result|FAILED|panicked|interrupt" | head -20`
Expected: `interrupt`가 든 시험 8개가 `ok`, `test result: ok`

`a_message_right_after_an_interrupt_is_said_as_any_other`가 줄의 시작 시각에서 실패하면: 접은 뒤 첫 줄은 원점에서 `opening_time` 뒤에 열리는데, 그 값이 `start_margin`보다 크면 줄이 `now + opening_time`에 시작한다. 그 경우 기대값을 `py_max(at + margin, now + actor::opening_time(rules))`로 고치고(동작은 강제 접기 뒤와 같다) 시험 이름 위 주석에 그 사실을 적는다. 구현은 고치지 않는다.

- [ ] **Step 5: 엔진 전체 시험**

Run: `cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | head -40`
Expected: FAILED 없음

- [ ] **Step 6: 커밋**

```bash
git add engine/core/src/chat.rs engine/core/tests/chat.rs
git commit -m "Engine core: a chat's acting is interrupted, the line cut off and the waiting messages put away, both avatars waiting from there

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Swift·Kotlin·웹 바인딩

**Files:**
- Modify: `engine/ffi/mobile/src/lib.rs` (`Chat`의 `start_margin` 아래)
- Modify: `engine/ffi/web/src/lib.rs` (`Chat`의 `said_chars` 아래)
- Test: `engine/ffi/mobile/tests/api.rs`

**Interfaces:**
- Consumes: `avatar_engine::chat::Chat::interrupt(&mut self, now: f64) -> Result<bool, EngineError>`, `interrupt_blend(&self) -> f64` (Task 2).
- Produces: 모바일 `Chat::interrupt(&self, now: f64) -> Result<bool, MobileError>`, `Chat::interrupt_blend(&self) -> f64`(Swift `interrupt(now:)`, `interruptBlend()`; Kotlin `interrupt(now)`, `interruptBlend()`). 웹 `chat.interrupt(now): boolean`, `chat.interruptBlend(): number`.

- [ ] **Step 1: 모바일 시험을 쓴다**

`engine/ffi/mobile/tests/api.rs`에서 `two_sides_chat_and_the_plans_are_played_blended` 시험 아래에 더한다.

```rust
#[test]
fn a_chat_is_interrupted_and_both_avatars_go_over_to_waiting() {
    let (me, other, bundle) = engines();
    let chat = Chat::new(bundle, None, false, 0).unwrap();
    chat.say(Who::Me, "안녕! 오늘 정말 기분 좋아. 날씨도 좋고 시험도 끝났어. 같이 놀러 가자!".into(), Some(1.0), None).unwrap();
    chat.say(Who::Other, "좋아!".into(), Some(1.5), None).unwrap();
    let plans = chat.plans(1.5).unwrap();
    me.play_blended(plans.me.clone(), 0.0).unwrap();
    other.play_blended(plans.other.clone(), 0.0).unwrap();
    let now = chat.lines()[0].start + 1.0;
    me.seek(now);
    other.seek(now);
    assert!(chat.said(now).is_some());
    let before = frame(&me);

    assert!(chat.interrupt(now).unwrap());
    assert!(chat.lines().is_empty() && chat.said(now).is_none());
    let blend = chat.interrupt_blend();
    assert!(blend > 0.0 && blend <= 10.0);
    let waiting = chat.plans(now).unwrap();
    assert!(waiting.me.lines().is_empty() && waiting.other.lines().is_empty());
    me.play_blended(waiting.me.clone(), blend).unwrap();
    other.play_blended(waiting.other.clone(), blend).unwrap();
    me.seek(now);
    assert_eq!(frame(&me), before, "the swap frame is what was on screen");
    me.seek(now + blend + 1.0);
    assert!(is_not_only_background(&frame(&me)));

    assert!(!chat.interrupt(now + 1.0).unwrap(), "interrupted again while waiting");
    assert!(chat.interrupt(f64::NAN).is_err());
    assert_eq!(chat.say(Who::Me, "다시 안녕!".into(), Some(now + 2.0), None).unwrap(), 2);
}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `cd engine && cargo test -p avatar-ffi --test api interrupted 2>&1 | tail -6`
Expected: 컴파일 오류 `no method named `interrupt`` 

- [ ] **Step 3: 모바일 바인딩을 더한다**

`engine/ffi/mobile/src/lib.rs`의 `Chat` 구현에서 `pub fn start_margin(&self) -> f64 { self.chat().start_margin() }` 줄 아래에:

```rust
    /// Interrupts the chat's acting at `now` on the app's clock: the message being said is cut off and those still
    /// waiting are not acted. True when the chat changed: ask for the `plans(now:)` and give them to both engines
    /// with `playBlended` over `interruptBlend()` seconds. False when both avatars were waiting already. Throws for a
    /// `now` that is no time.
    pub fn interrupt(&self, now: f64) -> Result<bool, MobileError> {
        Ok(self.chat().interrupt(now)?)
    }
    /// Seconds the plans of an interrupted chat are blended in over.
    pub fn interrupt_blend(&self) -> f64 { self.chat().interrupt_blend() }
```

- [ ] **Step 4: 웹 바인딩을 더한다**

`engine/ffi/web/src/lib.rs`의 `Chat` 구현에서 `said_chars` 함수 아래(구현 블록의 닫는 `}` 위)에:

```rust
    /// Interrupts the chat's acting at `now` (the app's clock): the message being said is cut off and those still
    /// waiting are not acted. True when the chat changed: take the `plans(now)` and give them to both engines with
    /// `playBlended` over `interruptBlend()` seconds. False when both avatars were waiting already.
    pub fn interrupt(&mut self, now: f64) -> Result<bool, JsValue> {
        self.inner.interrupt(now).map_err(err)
    }
    /// Seconds the plans of an interrupted chat are blended in over.
    #[wasm_bindgen(js_name = interruptBlend)]
    pub fn interrupt_blend(&self) -> f64 { self.inner.interrupt_blend() }
```

- [ ] **Step 5: 시험이 통과하는지 본다**

Run: `cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | head -40`
Expected: FAILED 없음. 웹 바인딩은 `cargo test`가 컴파일만 확인하고, 동작은 Task 4의 예제 시험이 본다.

- [ ] **Step 6: 커밋**

```bash
git add engine/ffi/mobile/src/lib.rs engine/ffi/mobile/tests/api.rs engine/ffi/web/src/lib.rs
git commit -m "Engine bindings: a chat is interrupted from Swift, Kotlin and the web

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: 웹 예제의 「중단」 버튼

**Files:**
- Modify: `engine/web/session.js` (`say` 아래에 `interrupt`, `#replan`에 섞는 시간 인자)
- Modify: `engine/web/index.html` (보내기 버튼 줄)
- Modify: `engine/web/main.js` (버튼 연결)
- Test: `engine/web/test/example_smoke.mjs`

**Interfaces:**
- Consumes: 웹 `chat.interrupt(now): boolean`, `chat.interruptBlend(): number` (Task 3).
- Produces: `ChatSession.interrupt(): boolean`(중단했으면 참. 계획이 실패하면 `PlanError`를 던진다).

- [ ] **Step 1: 시험을 쓴다**

`engine/web/test/example_smoke.mjs`에서 두 곳을 고친다.

먼저 시험의 가짜 대화(`makeChat`이 돌려주는 객체)에 두 함수를 더한다. `linesJson: () => c.linesJson(),` 줄 아래에:

```js
      interrupt: (now) => c.interrupt(now),
      interruptBlend: () => c.interruptBlend(),
```

그리고 `// the 30 s re-plan: none before 30 s, one at 30 s, again 30 s after` 주석 바로 위에 더한다.

```js
  // 「중단」: the message being said is cut off and those waiting are not acted; both avatars go over to waiting
  session.newChat(false);
  for (let i = 0; i < 10; i++) tick(0.1);
  session.say(true, '안녕! 오늘 정말 기분 좋아. 날씨도 좋고 시험도 끝났어. 같이 놀러 가자!');
  session.say(false, '좋아!');
  let spoke = false;
  for (let i = 0; i < 25 && !spoke; i++) { tick(0.1); spoke = session.bubble() !== null; }
  check(spoke, 'the message was not said before the interrupt');
  const plansBeforeCut = spy.made.plans, listed = session.messages.length;
  check(session.interrupt() === true, 'a chat being acted was not interrupted');
  check(spy.made.plans === plansBeforeCut + 1, 'the interrupt did not plan once');
  check(session.bubble() === null, 'a line is still said after the interrupt');
  check(session.messages.length === listed, 'the interrupt changed the message list');
  check(logs.some((l) => l.includes('(interrupt,')), 'the interrupt logged no plan line');
  for (let i = 0; i < 20; i++) { tick(0.1); check(session.bubble() === null, 'a line is said while the avatars wait'); }
  for (const k of keys) check(notBackground(engines[k]), `after the interrupt ${k}: the frame is only the background`);
  check(session.interrupt() === false && spy.made.plans === plansBeforeCut + 1, 'an interrupt while waiting planned again');
  check(session.say(false, '다시 안녕!') > 0, 'the chat does not go on after an interrupt');
  let again = false;
  for (let i = 0; i < 40 && !again; i++) { tick(0.1); again = session.bubble()?.text === '다시 안녕!'; }
  check(again, 'the message after the interrupt was never said');
```

- [ ] **Step 2: 웹 묶음을 만들고 실패를 확인한다**

Run: `engine/scripts/build-web.sh && node engine/web/test/example_smoke.mjs 2>&1 | tail -3`
Expected: FAIL (`session.interrupt is not a function`)

- [ ] **Step 3: 세션에 중단을 더한다**

`engine/web/session.js`에서 `#replan`이 섞는 시간을 받게 한다. 함수 머리와 두 엔진에 계획을 주는 두 줄을 바꾼다(되돌리는 줄의 `BLEND`는 그대로 둔다).

```js
  #replan(t0, why, blend = BLEND) {
```

```js
      this.engines.other.playBlended(other, blend);
      try {
        this.engines.me.playBlended(me, blend);
```

그리고 `say` 메서드 아래에 더한다.

```js
  // 「중단」: the message being said is cut off, those still waiting are not acted, and both avatars go over to waiting
  // over the chat's own blend. False (nothing done) when they were waiting already. When the chat was interrupted but
  // its plans failed, throws a PlanError (the chat stands interrupted).
  interrupt() {
    if (!this.chat) return false;
    const t0 = this.perfNow();
    if (!this.chat.interrupt(this.now)) return false;
    this.said = null;
    try {
      this.#replan(t0, 'interrupt', this.chat.interruptBlend());
    } catch (e) {
      throw new PlanError(e);
    }
    return true;
  }
```

- [ ] **Step 4: 화면에 버튼을 더한다**

`engine/web/index.html`의 보내기 버튼 줄을 바꾼다.

```html
<div class="row">
  <button id="sendOther" disabled>상대로 보내기</button>
  <button id="sendMe" disabled>나로 보내기</button>
  <button id="interrupt" disabled title="연기를 중단하고 대기 상태로 넘어갑니다">중단</button>
</div>
```

`engine/web/main.js`에서 `$('sendMe').addEventListener('click', () => send(true));` 줄 아래에:

```js
  $('interrupt').addEventListener('click', () => {
    try {
      session.interrupt(); // (false: the avatars were waiting already)
      clearError();
    } catch (e) {
      showMessage(inputOutcome(e).text);
    }
  });
```

같은 파일에서 버튼들을 켜는 줄의 목록에 `'interrupt'`를 더한다.

```js
  for (const id of ['text', 'sendOther', 'sendMe', 'interrupt', 'sample', 'atOnce']) $(id).disabled = false; // 「다시」 stays off until a sample is chosen
```

- [ ] **Step 5: 시험이 통과하는지 본다**

Run: `node engine/web/test/example_smoke.mjs 2>&1 | tail -3`
Expected: FAIL 줄 없음, 마지막 줄이 통과 메시지(고치기 전 `main`에서 찍던 것과 같은 줄)

- [ ] **Step 6: 커밋**

```bash
git add engine/web/session.js engine/web/main.js engine/web/index.html engine/web/test/example_smoke.mjs
git commit -m "Web example: 중단 cuts the acting off and both avatars go over to waiting

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: 파이썬의 섞기와 중단한 대화의 모션

**Files:**
- Create: `pipeline/chat_interrupt.py`
- Test: `tests/test_chat_interrupt.py`

**Interfaces:**
- Consumes: `acting.INTERRUPT_BLEND` (Task 1). 이미 있는 것: `acting.chat_motions(chat, fps, motion_types) -> {who: (Motion, Performance)}`, `acting.chat_script(chat, who)`, `acting.perform(script)`(`"until"`을 주면 그 길이까지), `acting._motion(perf, name, fps, motion_type)`, `acting.CHAT_SIDES`, `acting.FPS`, `rig_model.Motion/BoneMotion/Track/LINEAR`, `face_channels.rest_opacity(part)`, `motions.HELD_R/HELD_LR/HELD_L/HELD_ALL`.
- Produces:
  - `chat_interrupt.IDLE = 3.0`
  - `rest_opacity(part) -> float`
  - `frames_of(motion, frames) -> list[dict]`: 프레임 번호 목록의 값. 한 프레임은 `{"bones": {bone: {"translate", "rotate", "scale"}}, "morphs": {part: {target: float}}, "opacity": {part: float}, "tints": {role: (color, float)}}`
  - `mix(a, b, k) -> dict`: 두 프레임을 섞은 프레임
  - `motion_of(frames, name, fps) -> Motion`
  - `interrupted(chat, at, idle=IDLE, fps=acting.FPS, motion_types=None) -> {who: (Motion, Performance)}`. `at`이 0보다 작거나 대화 길이를 넘으면 `ValueError`.

- [ ] **Step 1: 시험을 쓴다**

`tests/test_chat_interrupt.py`를 만든다. 이 대화는 「나」가 3.79초에 손을 흔들고, 「상대」가 0.9초에 손을 흔들고 6.69~8.30초에 하트 눈 효과를 낸다(계획을 쓸 때 확인한 값. 시험이 다시 확인한다).

```python
import numpy as np
import pytest

import acting
import chat_interrupt
from chat_interrupt import frames_of, interrupted, mix, rest_opacity

CHAT = {"lines": [{"who": "other", "text": "안녕! 오늘 뭐 했어?"},
                  {"who": "me", "text": "[손흔들기] 시험 끝났어! 너무 신나!", "emotion": "joy", "intensity": 0.9},
                  {"who": "other", "text": "진짜 사랑해!", "emotion": "love", "intensity": 1.0}],
        "rate": None, "at_once": False}
FPS = acting.FPS
N = round(acting.INTERRUPT_BLEND * FPS)  # frames of the blend


@pytest.fixture(scope="module")
def whole():
    return acting.chat_motions(CHAT)


def flat(frame):
    """A frame's values as {name: number}."""
    out = {}
    for bone, move in frame["bones"].items():
        for key, v in move.items():
            for i, x in enumerate(np.atleast_1d(v)):
                out[f"bone {bone}.{key}{i}"] = float(x)
    for part, targets in frame["morphs"].items():
        out.update({f"shape {part}.{t}": w for t, w in targets.items()})
    out.update({f"opacity {p}": o for p, o in frame["opacity"].items()})
    out.update({f"tint {r}": amount for r, (_, amount) in frame["tints"].items()})
    return out


def apart(a, b):
    """The largest difference between two frames' values, a value one of them lacks at its rest."""
    x, y = flat(a), flat(b)
    rest = lambda name: (100.0 if ".scale" in name else rest_opacity(name[8:]) if name.startswith("opacity ") else 0.0)
    return max((abs(x.get(n, rest(n)) - y.get(n, rest(n))) for n in x.keys() | y.keys()), default=0.0)


def test_the_chat_has_what_the_moments_below_need(whole):
    assert [g for _, g in whole["me"][1].gestures] == ["wave"]
    assert any(name == "heart_eyes" and start < 7.5 < end for start, end, name in whole["other"][1].effects)
    assert whole["me"][1].lines[1]["t0"] < 4.5 < whole["me"][1].lines[1]["t1"]


def test_a_mix_is_its_first_frame_at_0_and_its_second_at_1(whole):
    a, b = frames_of(whole["other"][0], [30, 220])
    assert apart(mix(a, b, 0.0), a) < 1e-9 and apart(mix(a, b, 1.0), b) < 1e-9
    half = mix(a, b, 0.5)
    assert apart(half, a) > 1e-3 and apart(half, b) > 1e-3
    name = next(n for n in flat(a) if abs(flat(a)[n] - flat(b).get(n, 0.0)) > 1e-3 and n in flat(b))
    assert flat(half)[name] == pytest.approx((flat(a)[name] + flat(b)[name]) / 2, abs=1e-9)


def test_a_value_one_frame_lacks_is_mixed_with_its_rest():
    no_move = {"translate": (0.0, 0.0), "rotate": 0.0, "scale": (100.0, 100.0)}
    a = {"bones": {"arm": {**no_move, "rotate": 40.0}}, "morphs": {"mouth": {"open": 0.8}},
         "opacity": {"heart_eyes": 100.0, "eye_pupil": 0.0, "held_R": 0.0}, "tints": {"mouth": ("#ff0000", 0.6)}}
    b = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    got = mix(a, b, 0.5)
    assert float(got["bones"]["arm"]["rotate"]) == pytest.approx(20.0)
    assert [float(v) for v in got["bones"]["arm"]["scale"]] == [100.0, 100.0]
    assert got["morphs"]["mouth"]["open"] == pytest.approx(0.4)
    assert got["opacity"]["heart_eyes"] == pytest.approx(50.0)   # (an effect's part rests hidden)
    assert got["opacity"]["eye_pupil"] == pytest.approx(50.0)    # (the pupils rest shown)
    assert got["opacity"]["held_R"] == pytest.approx(50.0)       # (what the hand holds rests shown)
    assert got["tints"]["mouth"] == ("#ff0000", pytest.approx(0.3))


@pytest.mark.parametrize("at", [1.6, 4.5, 7.5])  # a gesture's raised arm, a line being said, an eye effect on
def test_an_interrupted_chat_is_the_chat_then_a_blend_then_waiting(whole, at):
    cut = round(at * FPS)
    got = interrupted(CHAT, at)
    for who in acting.CHAT_SIDES:
        motion, perf = got[who]
        assert motion.frames == cut + round((acting.INTERRUPT_BLEND + chat_interrupt.IDLE) * FPS)
        assert [l["t0"] for l in perf.lines] == [l["t0"] for l in whole[who][1].lines]  # (the lines keep their times)
        # up to the interrupt: the chat as it was
        acted = frames_of(whole[who][0], range(cut + 1))
        for f, (want, have) in enumerate(zip(acted, frames_of(motion, range(cut + 1)))):
            assert apart(want, have) < 1e-9, f"{who} frame {f} is not the chat's"
        # the blend: no step larger than the steps of what is blended and the blend's own share of their distance
        frames = frames_of(motion, range(cut, cut + N + 1))
        old = frames_of(whole[who][0], range(cut, cut + N + 1))
        rest = frames_of(motion, range(cut + N, cut + 2 * N + 1))
        far = max(apart(o, frames[-1]) for o in old)
        step = max([apart(x, y) for x, y in zip(old, old[1:])] + [apart(x, y) for x, y in zip(rest, rest[1:])])
        for j, (x, y) in enumerate(zip(frames, frames[1:])):
            assert apart(x, y) <= step + 2 * far / N + 1e-6, f"{who} jumps by {apart(x, y):.2f} at frame {cut + j + 1}"
        # after it: waiting (the mouth shut, no effect shown)
        last = flat(frames_of(motion, [motion.frames])[0])
        assert all(abs(v) < 1e-6 for n, v in last.items() if n.startswith("shape mouth")), "the mouth is not at rest"
        assert last.get("opacity heart_eyes", 0.0) == pytest.approx(0.0)


def test_the_blend_starts_from_the_frame_on_screen_and_ends_on_the_waiting_motion(whole):
    at, who = 4.5, "me"
    cut = round(at * FPS)
    motion, _ = interrupted(CHAT, at)[who]
    waiting = acting._motion(acting.perform({**acting.chat_script({**CHAT, "lines": []}, who),
                                             "until": acting.INTERRUPT_BLEND + chat_interrupt.IDLE}),
                             "waiting", FPS, "human")
    assert apart(frames_of(motion, [cut])[0], frames_of(whole[who][0], [cut])[0]) < 1e-9
    for j in (N, N + 10, round(chat_interrupt.IDLE * FPS)):
        assert apart(frames_of(motion, [cut + j])[0], frames_of(waiting, [j])[0]) < 1e-9, f"frame {j} after the cut"


def test_an_interrupt_near_the_end_holds_the_last_frame(whole):
    """Review focus: interrupted after the last line, the blend reads past the chat's own end."""
    duration = whole["me"][1].duration
    got = interrupted(CHAT, duration - 0.1)
    assert got["me"][0].frames == round((duration - 0.1) * FPS) + round((acting.INTERRUPT_BLEND + chat_interrupt.IDLE) * FPS)
    assert got["me"][0].frames == got["other"][0].frames


def test_what_the_hand_holds_comes_back_over_the_blend():
    """Review focus: a gesture hides what the hand holds (held_R at 0); interrupted there it comes back over the blend,
    not in one frame."""
    hidden = {"bones": {}, "morphs": {}, "opacity": {"held_R": 0.0}, "tints": {}}
    waiting = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    shown = [mix(hidden, waiting, j / N)["opacity"]["held_R"] for j in range(N + 1)]
    assert shown[0] == 0.0 and shown[-1] == 100.0
    assert max(b - a for a, b in zip(shown, shown[1:])) == pytest.approx(100.0 / N)


@pytest.mark.parametrize("at", [-0.1, 1e6, float("nan")])
def test_an_interrupt_outside_the_chat_is_refused(at):
    with pytest.raises(ValueError):
        interrupted(CHAT, at)
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_chat_interrupt.py -q 2>&1 | tail -4`
Expected: FAIL, `ModuleNotFoundError: No module named 'chat_interrupt'`

- [ ] **Step 3: 구현한다**

`pipeline/chat_interrupt.py`를 만든다.

```python
"""A chat's acting interrupted: both avatars go over from what they were acting to waiting (the studio's 채팅 「중단」).

The engine does this as it plays: Chat::interrupt puts the lines away, the plans asked for next open on the rest face,
and AvatarEngine::play_blended mixes the old plan's controls into the new one's (engine/core/src/controls.rs: mix).
The studio plays baked animations, so the same is made here frame by frame: the chat's motion up to `at`, then that
motion (going on) mixed into the motion of a chat with no lines over acting.INTERRUPT_BLEND s, then the waiting.

Not the engine's numbers to the last digit: the eyes' rhythm of the waiting differs (the engine's live rules seed it
anew), and the mix is made at 30 frames a second, not at every drawn moment.
"""
import math

import numpy as np

import acting
import face_channels
from rig_model import LINEAR, BoneMotion, Motion, Track

IDLE = 3.0  # s of waiting shown after the blend
NO_MOVE = {"translate": (0.0, 0.0), "rotate": 0.0, "scale": (100.0, 100.0)}


def rest_opacity(part):
    """A part's opacity where a motion says nothing of it: what the hands hold is drawn whole (the engine's
    Shared::rest_opacity), the rest as the face rules have it."""
    import motions
    held = (motions.HELD_R, motions.HELD_LR, motions.HELD_L, motions.HELD_ALL)
    return 100.0 if part in held else float(face_channels.rest_opacity(part))


def _reader(track):
    """frame -> the track's value there: its key at that frame when it has one (an acted motion has a key a frame:
    read off the curve, a frame took as long as the track has keys), else off the curve."""
    at = {int(t): v for t, v in track.keys if float(t).is_integer()}
    return lambda f: at[f] if f in at else track.value(f)


def frames_of(motion, frames):
    """The motion at these frames (numbers; past its end: its last), each as plain values: {"bones": {bone:
    {"translate", "rotate", "scale"}}, "morphs": {part: {target: weight}}, "opacity": {part: 0..100}, "tints": {role:
    (color, amount)}}."""
    bones = {b: {k: (None if getattr(m, k) is None else _reader(getattr(m, k))) for k in NO_MOVE}
             for b, m in motion.bones.items()}
    morphs = {p: {t: _reader(track) for t, track in targets.items()} for p, targets in motion.morphs.items()}
    opacity = {p: _reader(track) for p, track in motion.opacity.items()}
    tints = {r: (color, _reader(track)) for r, (color, track) in motion.tints.items()}
    out = []
    for f in frames:
        f = max(0, min(int(f), motion.frames))
        out.append({
            "bones": {b: {k: (NO_MOVE[k] if read is None else read(f)) for k, read in moves.items()}
                      for b, moves in bones.items()},
            "morphs": {p: {t: float(read(f)) for t, read in targets.items()} for p, targets in morphs.items()},
            "opacity": {p: float(read(f)) for p, read in opacity.items()},
            "tints": {r: (color, float(read(f))) for r, (color, read) in tints.items()},
        })
    return out


def _lerp(x, y, k):
    x, y = np.asarray(x, float), np.asarray(y, float)
    return x + (y - x) * k


def mix(a, b, k):
    """Two frames (frames_of) mixed in a straight line: a at k = 0, b at k = 1 (the engine's controls::mix). What only
    one of them has is mixed with its rest: a bone that does not move, a shape at 0, the part's rest opacity, a tint of
    amount 0 (its color: b's when it has the tint, else a's)."""
    out = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    for bone in a["bones"].keys() | b["bones"].keys():
        x, y = a["bones"].get(bone, NO_MOVE), b["bones"].get(bone, NO_MOVE)
        out["bones"][bone] = {key: _lerp(x[key], y[key], k) for key in NO_MOVE}
    for part in a["morphs"].keys() | b["morphs"].keys():
        xs, ys = a["morphs"].get(part, {}), b["morphs"].get(part, {})
        out["morphs"][part] = {t: float(_lerp(xs.get(t, 0.0), ys.get(t, 0.0), k)) for t in xs.keys() | ys.keys()}
    for part in a["opacity"].keys() | b["opacity"].keys():
        rest = rest_opacity(part)
        out["opacity"][part] = float(_lerp(a["opacity"].get(part, rest), b["opacity"].get(part, rest), k))
    for role in a["tints"].keys() | b["tints"].keys():
        x, y = a["tints"].get(role), b["tints"].get(role)
        out["tints"][role] = ((y or x)[0], float(_lerp(x[1] if x else 0.0, y[1] if y else 0.0, k)))
    return out


def motion_of(frames, name, fps):
    """A Motion whose frame k is frames[k] (a key a frame, linear between: as face_channels.pose_motion's)."""
    m = Motion(name, fps, max(len(frames) - 1, 1))
    keys = lambda values: Track(list(enumerate(values)) + ([(1, values[0])] if len(values) == 1 else []),
                                [LINEAR] * max(len(values) - 1, 1))
    for bone in sorted({b for f in frames for b in f["bones"]}):
        got = [f["bones"].get(bone, NO_MOVE) for f in frames]
        m.bones[bone] = BoneMotion(translate=keys([[float(v) for v in g["translate"]] for g in got]),
                                   rotate=keys([float(g["rotate"]) for g in got]),
                                   scale=keys([[float(v) for v in g["scale"]] for g in got]))
    for part in sorted({p for f in frames for p in f["morphs"]}):
        targets = sorted({t for f in frames for t in f["morphs"].get(part, {})})
        m.morphs[part] = {t: keys([f["morphs"].get(part, {}).get(t, 0.0) for f in frames]) for t in targets}
    for part in sorted({p for f in frames for p in f["opacity"]}):
        m.opacity[part] = keys([f["opacity"].get(part, rest_opacity(part)) for f in frames])
    for role in sorted({r for f in frames for r in f["tints"]}):
        color = next(f["tints"][role][0] for f in frames if role in f["tints"])
        m.tints[role] = (color, keys([f["tints"].get(role, (color, 0.0))[1] for f in frames]))
    m.face_span = (0, m.frames)
    return m


def interrupted(chat, at, idle=IDLE, fps=acting.FPS, motion_types=None):
    """{who: (Motion, Performance)} of both avatars of a chat (acting.chat_motions) interrupted `at` s in: the chat's
    motion up to there, that motion (it goes on) mixed into waiting over acting.INTERRUPT_BLEND s, then `idle` s of
    waiting. The waiting is a chat with no lines, its 0 at `at` (the engine's plans after Chat::interrupt open
    there). The Performance is the whole chat's: its lines keep their times. ValueError: `at` outside the chat."""
    acted = acting.chat_motions(chat, fps, motion_types)
    duration = max(perf.duration for _, perf in acted.values())
    if not (isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at) and 0 <= at <= duration):
        raise ValueError(f"interruptAt: a time of the chat (0 to {duration:.2f} s)")
    blend = acting.INTERRUPT_BLEND
    cut, n, tail = round(at * fps), max(1, round(blend * fps)), round((blend + idle) * fps)
    out = {}
    for who, (motion, perf) in acted.items():
        mtype = (motion_types or {}).get(who, "human")
        quiet = acting.perform({**acting.chat_script({**chat, "lines": []}, who), "until": blend + idle})
        waiting = frames_of(acting._motion(quiet, f"chat_{who}_waiting", fps, mtype), range(tail + 1))
        going_on = frames_of(motion, range(cut + tail + 1))
        frames = going_on[:cut + 1]
        frames += [mix(going_on[cut + j], waiting[j], j / n) for j in range(1, n)]
        frames += waiting[n:]
        out[who] = (motion_of(frames, motion.name, fps), perf)
    return out
```

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_chat_interrupt.py -q 2>&1 | tail -6`
Expected: 12 passed

입 모양의 파트 이름은 `mouth`다(모양 `open`, `o`, `oh`, `smile` 등). 손에 든 것의 트랙(`held_R`, `held_LR`, `held_all`)은 연기 모션에서 처음부터 0이고 쉬는 모션에는 없다. 그래서 중단하면 든 아이템이 섞는 동안 나타난다(쉬는 값 100과 섞인다).

- [ ] **Step 5: 걸리는 시간을 본다**

Run: `.venv/bin/python -m pytest tests/test_chat_interrupt.py -q --durations=5 2>&1 | tail -10`
Expected: 시험 하나가 5초를 넘지 않는다. 넘으면 `_reader`가 곡선을 읽고 있는 것이다(키가 정수 프레임이 아닌 트랙). 그 트랙을 찾아 `frames_of`가 정수 프레임의 키를 쓰는지 확인한다.

- [ ] **Step 6: 커밋**

```bash
git add pipeline/chat_interrupt.py tests/test_chat_interrupt.py
git commit -m "Chat: an interrupted chat's motion, the acting mixed into waiting as the engine blends its plans

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: 서버의 `interruptAt`

**Files:**
- Modify: `tools/studio_server.py` (`clean_chat` 아래에 `interrupt_at`, `chat` 함수와 그 문서 주석, 파일 머리의 `POST /api/chat` 설명)
- Test: `tests/test_viewer.py` (`test_the_chat_api_classifies_and_times_both_avatars` 아래)

**Interfaces:**
- Consumes: `chat_interrupt.interrupted(chat, at, idle, fps, motion_types) -> {who: (Motion, Performance)}`, `chat_interrupt.IDLE`, `acting.INTERRUPT_BLEND` (Task 1, 5).
- Produces: `POST /api/chat`의 본문 `"interruptAt": 초`(선택). 응답에 `"interrupted": {"at": 초, "blend": 초}`가 붙고 `"duration"`이 `at + blend + IDLE`이 된다. 숫자가 아니거나 대화 길이 밖이면 400.

- [ ] **Step 1: 시험을 쓴다**

`tests/test_viewer.py`에서 `test_the_chat_api_classifies_and_times_both_avatars` 함수가 끝난 아래에 더한다.

```python
def test_the_chat_api_interrupts_the_acting(server):
    """POST api/chat with interruptAt: the chat up to there, the blend into waiting, then waiting; the lines keep
    their times. A time that is no time of the chat is refused."""
    import acting
    import chat_interrupt
    base = server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "me", "text": "안녕! 오늘 정말 기분 좋아. 시험도 끝났어."},
                         {"who": "other", "text": "반가워 ㅋㅋ"}]}

    def post(extra):
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps({**body, **extra}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())

    whole = post({})
    assert "interrupted" not in whole
    at = round(whole["lines"][0]["t0"] + 1.0, 2)
    got = post({"interruptAt": at})
    assert got["interrupted"] == {"at": at, "blend": acting.INTERRUPT_BLEND}
    assert got["duration"] == pytest.approx(at + acting.INTERRUPT_BLEND + chat_interrupt.IDLE, abs=1 / 30)
    assert got["duration"] < whole["duration"]
    assert got["me"]["lottie"]["op"] == got["other"]["lottie"]["op"] < whole["me"]["lottie"]["op"]
    assert [(l["t0"], l["t1"], l["chars"]) for l in got["lines"]] == [(l["t0"], l["t1"], l["chars"]) for l in whole["lines"]]
    # drawn: no pop and no jump from before the cut to after the blend (pipeline/checks.py, as the studio's 점검)
    import checks
    fps = got["me"]["lottie"]["fr"]
    cut = round(at * fps)
    around = list(range(max(0, cut - 8), cut + round(acting.INTERRUPT_BLEND * fps) + 20))
    for who in ("me", "other"):
        found = checks.frame_issues(checks.render(got[who]["lottie"], around), fps)
        assert not found, f"{who}: {[{k: v for k, v in i.items() if k != 'picture'} for i in found]}"
    for bad in ("soon", True, -1, 1e6):
        with pytest.raises(urllib.error.HTTPError) as e:
            post({"interruptAt": bad})
        assert e.value.code == 400, bad
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "interrupts_the_acting" 2>&1 | tail -5`
Expected: FAIL, `KeyError: 'interrupted'`

- [ ] **Step 3: 구현한다**

`tools/studio_server.py`에서 `clean_chat` 함수가 끝난 아래에 더한다.

```python
def interrupt_at(body):
    """The time (s) a POST /api/chat body interrupts the chat at, or None; ValueError if it is no time."""
    import math
    at = body.get("interruptAt") if isinstance(body, dict) else None
    if at is None:
        return None
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at) or at < 0:
        raise ValueError("interruptAt: seconds into the chat")
    return float(at)
```

`chat` 함수에서 세 곳을 바꾼다.

문서 주석의 끝에 한 문장을 더한다.

```python
    back is shown, not acted. With "interruptAt" (s): the acting interrupted there, both avatars going over to waiting
    (chat_interrupt.interrupted): {"interrupted": {"at", "blend"}} too, the duration to the end of the waiting."""
```

`import chat_classify` 아래에 `import chat_interrupt`를 더하고, `avatars, messages, rate = clean_chat(body)` 아래에:

```python
    at = interrupt_at(body)
```

모션을 만드는 줄과 길이를 적는 줄을 바꾼다.

```python
        if not acted:
            motions = {}
        elif at is None:
            motions = acting.chat_motions(script, motion_types=mtypes)
        else:  # (ValueError: a time outside the chat)
            motions = chat_interrupt.interrupted(script, at, motion_types=mtypes)
        for who, (motion, perf) in motions.items():
            lottie, missing = catalog_rig.live_compose(catalog, avatars[who], motion, acting_state["head_box"],
                                                       acting_state["rigs"])
            out[who] = {"lottie": lottie, "missing": missing}
            out["duration"] = perf.duration if at is None else motion.frames / motion.fps
```

`return` 문에 중단 정보를 더한다.

```python
    cut = {"interrupted": {"at": at, "blend": acting.INTERRUPT_BLEND}} if at is not None and acted else {}
    return {**out, **cut, "lines": said, "emotions": acting.LABELS, "cues": acting.CUE_TAGS,
            "gestures": gesture_names(), "marks": mark_names(), "acts": acting.ACT_LABELS}
```

파일 머리의 API 목록에서 `POST /api/chat` 설명 끝에 `"interruptAt"?: s the acting is interrupted at (both avatars go over to waiting)`를 더한다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "chat_api" 2>&1 | tail -4`
Expected: 2 passed (기존 `classifies_and_times_both_avatars`와 새 시험)

그린 프레임의 검사(`frame_issues`)가 중단 구간에서 급변을 찾으면 한도를 고치지 않는다. 찾은 프레임과 종류를 그대로 보고한다. 섞는 시간이나 섞는 방법을 다시 정해야 한다는 뜻이고, 그 결정은 사용자가 한다.

- [ ] **Step 5: 커밋**

```bash
git add tools/studio_server.py tests/test_viewer.py
git commit -m "Studio server: a chat is acted up to a time and interrupted there, both avatars going over to waiting

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: 채팅 탭의 「중단」 버튼

**Files:**
- Modify: `catalog/viewer.html` (596행 근처의 버튼, 3347행 근처의 상태, `stopChat`, `btn-chat-play`의 onclick, `showChatAt`, `playChat`, `actChat`)
- Create: `tests/viewer_chat_interrupt.js`
- Test: `tests/test_viewer.py`

**Interfaces:**
- Consumes: `POST /api/chat`의 `interruptAt`과 응답의 `interrupted: {at, blend}`, `duration` (Task 6).
- Produces: 버튼 `#btn-chat-interrupt`. 시험용 `window.studioChatInterrupted = {at, blend, duration}`.

- [ ] **Step 1: 화면 시험 스크립트를 쓴다**

`tests/viewer_chat_interrupt.js`를 만든다.

```js
// Open the studio's 채팅 tab, send a message from each side, press 중단 while the first is acted and read what plays.
// usage: node tests/viewer_chat_interrupt.js <viewer url> <selection json>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 1000 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });
    const disabledBefore = await page.$eval('#btn-chat-interrupt', (b) => b.disabled);
    const send = async (who, text, n) => {
      await page.click(`#chat-who button[data-who="${who}"]`);
      await page.type('#chat-input', text);
      await page.click('#chat-form button[type="submit"]');
      await page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                 { timeout: 300000 }, n);
    };
    await send('other', '안녕! 오늘 뭐 했어? 나는 하루 종일 시험 공부를 했어.', 1);
    await send('me', '시험 끝났어 ㅋㅋ. 생일이라 너무 신나!', 2);
    await page.click('#btn-chat-play');  // from the start
    await page.waitForFunction(() => window.studioChat && window.studioChat.t > 1.8 && window.studioChat.t < 3, { timeout: 20000 });
    await page.click('#btn-chat-interrupt');
    await page.waitForFunction(() => window.studioChatInterrupted || /못했/.test(document.getElementById('chat-need-text').textContent),
                               { timeout: 300000 });
    const interrupted = await page.evaluate(() => window.studioChatInterrupted || null);
    const need = await page.$eval('#chat-need-text', (x) => x.textContent);
    const replayFrom = await page.evaluate(() => window.studioChat.t);
    await new Promise((r) => setTimeout(r, 2500));
    const after = await page.evaluate(() => window.studioChat || null);
    const nowHidden = await page.$eval('#chat-now', (x) => x.hidden);
    const msg = await page.$eval('#chat-msg', (x) => x.textContent);
    await page.waitForFunction((end) => window.studioChat.t >= end - 0.05, { timeout: 20000 }, interrupted ? interrupted.duration : 0);
    const disabledAtEnd = await page.$eval('#btn-chat-interrupt', (b) => b.disabled);
    await page.click('#btn-chat-play');  // 재생: the whole chat again
    await new Promise((r) => setTimeout(r, 300));
    const whole = await page.evaluate(() => ({ t: window.studioChat.t, cut: !!window.studioChatCut }));
    process.stdout.write(JSON.stringify({ disabledBefore, interrupted, need, replayFrom, after, nowHidden, msg, disabledAtEnd, whole }));
  } finally {
    await browser.close();
  }
})();
```

`tests/test_viewer.py`에서 `test_the_chat_api_interrupts_the_acting` 아래에 더한다.

```python
def test_the_chat_room_interrupts_the_acting(server):
    """채팅 「중단」: the acting stops where it is, and is shown from a second before going over to waiting; every
    message is then shown whole, and 재생 plays the whole chat again."""
    import acting
    import chat_interrupt
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat_interrupt.js"), server, json.dumps(SELECTIONS["face2"])],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["disabledBefore"], "중단 can be pressed with nothing playing"
    cut = shown["interrupted"]
    assert cut, shown["need"]
    assert 1.8 < cut["at"] < 3.2 and cut["blend"] == acting.INTERRUPT_BLEND
    assert cut["duration"] == pytest.approx(cut["at"] + cut["blend"] + chat_interrupt.IDLE, abs=1 / 30)
    assert cut["at"] - 1.05 <= shown["replayFrom"] < cut["at"]  # shown from a second before the cut
    assert shown["after"]["t"] > cut["at"] + cut["blend"]
    assert shown["after"]["said"] == shown["after"]["lengths"]  # every message whole, the one cut off too
    assert shown["nowHidden"] and "중단" in shown["msg"]
    assert shown["disabledAtEnd"]
    assert shown["whole"]["t"] < 1.0 and not shown["whole"]["cut"]  # 재생: from the start, the whole chat
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "room_interrupts" 2>&1 | tail -5`
Expected: FAIL (`#btn-chat-interrupt`가 없어 node 스크립트가 오류로 끝난다: `CalledProcessError`)

- [ ] **Step 3: 버튼과 상태를 더한다**

`catalog/viewer.html`에서 「재생」 버튼 줄(`id="btn-chat-play"`) 바로 아래에:

```html
        <button type="button" id="btn-chat-interrupt" disabled title="재생 중인 연기를 여기서 중단하고, 두 아바타가 대기 상태로 넘어가는 모습을 봅니다">중단</button>
```

채팅 상태를 선언한 줄(`let chatMessages = [], chatLines = [], chatRes = null, ...`) 아래에:

```js
  // 「중단」: chatRes is then the interrupted chat (chatRes.interrupted: {at, blend}) and chatWhole the chat as it was
  // acted whole, which 재생 plays again
  let chatWhole = null;
```

`stopChat`을 바꾼다.

```js
  function stopChat() {
    if (chatPlay) chatPlay.stop();
    chatPlay = null; chatRes = null; chatWhole = null; $("chat-now").hidden = true;
    $("btn-chat-interrupt").disabled = true;
  }
```

`btn-chat-play`의 onclick에서 마지막 줄을 바꾼다.

```js
    if (chatWhole) { chatRes = chatWhole; chatWhole = null; }  // (after 중단: the whole chat again)
    if (chatRes) playChat(0); else actChat(0);
```

- [ ] **Step 4: 재생과 말풍선을 고친다**

`showChatAt`에서 `now`를 정하는 줄을 바꾸고, 글자 수를 정한 뒤에 한 줄을 더한다.

```js
    // (an interrupted chat: from the cut on nothing is acted, and every message is shown whole)
    const over = !!(chatRes && chatRes.interrupted) && t >= chatRes.interrupted.at;
    // the message being acted (the last to start by t): under the avatars, and marked in the log
    const now = over ? -1 : chatLines.reduce((k, l, i) => (!l.blocked && l.t0 !== undefined && l.t0 <= t ? i : k), -1);
```

```js
      if ($("chat-at-once").checked && l.t0 <= t) n = l.text.length;  // (the whole message at once, as it starts)
      if (over) n = l.text.length;
      n = Math.min(n, l.text.length);
```

같은 함수의 끝에서 시험이 읽는 값에 중단 여부를 더한다.

```js
    window.studioChat = { t, said, lengths: chatLines.map((l) => l.text.length) };  // tests/viewer_chat.js
    window.studioChatCut = !!(chatRes && chatRes.interrupted);  // tests/viewer_chat_interrupt.js
```

`playChat`의 `tick`에서 버튼을 켜고 끈다.

```js
    const tick = () => {
      const t = now();
      anims.forEach((a) => a.goToAndStop(Math.min(a.totalFrames - 1, t * fps), true));
      showChatAt(t);
      $("btn-chat-interrupt").disabled = !!chatRes.interrupted || t >= end;  // (while a whole chat plays)
      if (t < end) raf = requestAnimationFrame(tick);
    };
```

- [ ] **Step 5: 요청 본문을 한 곳에서 만들고, 중단을 더한다**

`actChat` 위에 함수를 더한다.

```js
  // what POST api/chat is asked with for the chat as it stands
  function chatBody() {
    return { me: effectiveSelection(chatMeSelection()), other: effectiveSelection(chatOtherSelection()),
             messages: chatMessages, rate: Number($("chat-rate").value), atOnce: $("chat-at-once").checked };
  }
```

`actChat`의 요청을 그 함수로 바꾼다.

```js
      const res = await fetchJson("api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(chatBody()) });
```

같은 함수에서 `chatRes = res;` 줄을 바꾼다.

```js
      chatRes = res; chatWhole = null;
```

`actChat` 함수가 끝난 아래에 더한다.

```js
  // 중단: the acting stops where it is (the frame held while the server makes what follows: a second or two), then is
  // shown from a second before: both avatars go over to waiting (pipeline/chat_interrupt.py, as the engine's
  // Chat::interrupt and playBlended do). Shown from before the cut: the going over alone, after a held frame, says
  // little of how it joins the acting
  $("btn-chat-interrupt").onclick = async () => {
    if (!chatPlay || !chatRes || chatRes.interrupted) return;
    const at = Math.round(chatPlay.now() * 100) / 100, whole = chatRes, token = ++chatToken;
    chatPlay.stop();
    $("btn-chat-interrupt").disabled = $("btn-chat-play").disabled = true;
    chatWorking("중단한 뒤의 연기를 만드는 중입니다.");
    try {
      const res = await fetchJson("api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...chatBody(), interruptAt: at }) });
      if (token !== chatToken) return;
      if (!res.me || !res.me.lottie || !res.other.lottie || !res.interrupted) throw new Error("중단한 연기를 받지 못했습니다");
      chatRes = res; chatWhole = whole;
      chatWorkMsg = ""; chatNeed("");
      chatStatus(`${at.toFixed(1)}초에서 중단 · ${res.interrupted.blend}초 동안 대기 상태로`);
      playChat(Math.max(0, at - 1));
      window.studioChatInterrupted = { at: res.interrupted.at, blend: res.interrupted.blend, duration: res.duration };
    } catch (e) {
      if (token !== chatToken) return;
      chatRes = whole;  // (재생 plays the chat as it was)
      chatWorkMsg = ""; chatNeed("중단한 연기를 만들지 못했습니다: " + e.message);
    } finally {
      if (token === chatToken) $("btn-chat-play").disabled = false;
    }
  };
```

- [ ] **Step 6: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "chat" 2>&1 | tail -5`
Expected: 채팅 시험 모두 PASS (기존 것 포함)

`replayFrom`이 범위를 벗어나 실패하면: 스크립트가 값을 읽기 전에 재생이 한두 프레임 흘렀을 수 있다. 화면 쪽에서 `playChat`을 부른 직후에 `window.studioChatInterrupted`에 `from: Math.max(0, at - 1)`을 더해 그 값으로 검사하도록 시험과 스크립트를 함께 고친다. 범위를 넓히지 않는다.

- [ ] **Step 7: 커밋**

```bash
git add catalog/viewer.html tests/viewer_chat_interrupt.js tests/test_viewer.py
git commit -m "Studio 채팅: 중단 stops the acting where it is and shows both avatars going over to waiting

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: 문서와 전체 확인

**Files:**
- Modify: `engine/README.md` (「연기 재생」 아래 「실시간 대화 쓰는 법」, 「실시간 대화의 규칙」 표, 「알려진 한계」, 긴 메시지·밀림 설명)
- Modify: `docs/face-acting.md` (채팅의 「한꺼번에 표시」를 다루는 곳 아래)
- Modify: `CLAUDE.md` (「실시간 엔진」 항목)

**Interfaces:**
- Consumes: Task 1~7의 이름 그대로: `chat.interrupt(now)`, `chat.interruptBlend()`, `INTERRUPT_BLEND`, `pipeline/chat_interrupt.py`, 채팅 탭 「중단」.

- [ ] **Step 1: `engine/README.md`의 쓰는 법에 중단을 더한다**

「실시간 대화 쓰는 법」의 번호 목록에서 7번(오류 설명) 앞에 새 항목을 넣고 뒤 번호를 하나씩 민다.

```markdown
7. 연기를 중단하려면 `chat.interrupt(now)`를 부른다. 말하던 메시지는 그 자리에서 끊기고 줄 서 있던 메시지는 연기하지 않는다. 참을 돌려주면 `plans(now)`로 계획을 다시 받아 두 엔진에 `playBlended(…, chat.interruptBlend())`로 준다. 두 아바타가 그 시간(0.4초) 동안 쉬는 얼굴·쉬는 자세로 섞여 넘어가고, 그 뒤에는 숨쉬고 깜빡이며 기다린다. 거짓이면 이미 기다리는 중이라 할 일이 없다. 중단한 뒤 `lines()`는 비고 `said(now)`는 없으므로, 끊긴 메시지와 연기하지 않은 메시지는 다 말한 것으로 보여 준다. 그 뒤의 `say`는 평소와 같다.
```

Swift 예시 블록의 끝에 더한다.

```swift
if try chat.interrupt(now: now) {                           // 연기 중단: 참이면 계획을 다시 받아 섞는다
    let waiting = try chat.plans(now: now)
    try meEngine.playBlended(performance: waiting.me, blend: chat.interruptBlend())
    try otherEngine.playBlended(performance: waiting.other, blend: chat.interruptBlend())
}
```

Kotlin 예시 블록의 끝에 더한다.

```kotlin
if (chat.interrupt(now)) {                                 // 연기 중단
    val waiting = chat.plans(now)
    meEngine.playBlended(waiting.me, chat.interruptBlend())
    otherEngine.playBlended(waiting.other, chat.interruptBlend())
    waiting.destroy()
}
```

JS 예시 블록의 끝에 더한다.

```js
if (chat.interrupt(now)) {                                 // 연기 중단
  const waiting = chat.plans(now);
  const me = waiting.takeMe(), other = waiting.takeOther();
  meEngine.playBlended(me, chat.interruptBlend());
  otherEngine.playBlended(other, chat.interruptBlend());
  me.free(); other.free(); waiting.free();
}
```

- [ ] **Step 2: 규칙 표와 한계를 고친다**

「실시간 대화의 규칙」 표에서 「갈아탈 때 섞기」 줄 아래에 한 줄을 더한다.

```markdown
| 중단: `interrupt(now)`는 `now`를 원점으로 접고(강제 접기와 같다: 말하던 줄은 잘리고 분위기·마지막으로 들은 말·최근의 몸짓과 기호·시드를 이어받는다. 마지막 표정은 이어받지 않는다) 아직 시작하지 않은 줄도 치운다. 치운 줄의 번호는 다시 쓰지 않는다. 창에 줄이 없거나, 두 아바타가 쉬고 있고 줄 선 메시지가 없으면 아무것도 바꾸지 않는다 | 섞는 시간 0.4초(`INTERRUPT_BLEND`, 묶음의 `rules`) | 메시지가 올 때의 섞기(0.2초)보다 자세 차이가 크다: 팔을 든 몸짓에서 쉬는 자세까지 간다. 값은 스튜디오 채팅 탭의 「중단」으로 보고 정한다 |
```

`atOnce` 설명의 끝 문장 「건너뛰기는 만들지 않았다」를 다음으로 바꾼다.

```markdown
밀린 메시지를 저절로 건너뛰지는 않는다. 앱이 `interrupt`로 연기를 중단할 수 있다
```

「알려진 한계」의 목록에 더한다.

```markdown
- 스튜디오 채팅 탭의 「중단」은 엔진과 같은 규칙을 파이썬으로 따로 만든 것이다(`pipeline/chat_interrupt.py`). 중단 뒤 깜빡임·눈 떨림의 타이밍은 엔진과 다르다(엔진은 중단할 때 눈 시드에 8을 더하고 실시간 대화의 규칙으로 놓는다). 섞는 간격도 다르다(스튜디오는 30fps 프레임마다, 엔진은 그리는 순간마다).
```

같은 절에서 「메시지가 판정보다 빨리 오면 차례로 기다린다. 건너뛰기는 만들지 않았고」로 시작하는 문장의 「건너뛰기는 만들지 않았고」를 「저절로 건너뛰지 않고(앱이 `interrupt`로 중단할 수 있다)」로 바꾼다.

- [ ] **Step 3: `docs/face-acting.md`와 `CLAUDE.md`를 고친다**

`docs/face-acting.md`에서 「메시지의 글자가 화면에 한꺼번에 뜨는 경우」로 시작하는 문단이 속한 절의 끝에 더한다.

```markdown
- **중단**(스튜디오 채팅 탭의 「중단」, 엔진의 `chat.interrupt`): 재생 중에 누르면 그 시각에서 연기를 끊고, 두 아바타가
  `INTERRUPT_BLEND`(0.4초) 동안 쉬는 얼굴·쉬는 자세로 섞여 넘어간 뒤 숨쉬고 깜빡이며 기다린다. 줄 서 있던 메시지는 연기하지
  않는다. 연기자는 중단을 모른다: 원래 대화의 모션과 줄이 없는 대화의 모션을 프레임마다 직선으로 섞는다
  (`pipeline/chat_interrupt.py`, 엔진이 계획을 갈아탈 때 섞는 것과 같은 규칙). 스튜디오는 굽는 동안(1~2초) 화면을 멈췄다가 중단
  1초 앞부터 다시 보여 준다. 섞는 시간은 말하는 중, 팔을 든 몸짓 중, 눈 효과가 켜진 중에 각각 눌러 보고 정한다.
```

`CLAUDE.md`의 「실시간 엔진」 목록에서 「메시지를 이어 붙이는 규칙」 항목 아래에 더한다.

```markdown
- 연기 중단(`chat.interrupt`, 채팅 탭 「중단」)의 섞기는 엔진(`engine/core/src/controls.rs`의 `mix`)과 스튜디오
  (`pipeline/chat_interrupt.py`의 `mix`)에 따로 있다. 한쪽의 섞는 규칙을 고치면 다른 쪽도 고친다. 섞는 시간은
  `acting.INTERRUPT_BLEND` 한 곳이다.
```

- [ ] **Step 4: 전체 확인**

다른 작업과 겹치지 않게 차례로 돌린다.

Run: `.venv/bin/python -m pytest tests/ -q 2>&1 | tail -8`
Expected: 실패 0. `tests/test_viewer.py::test_viewer_stacks_like_python`이 조합 하나에서 「조각 없음」으로 실패하면 그 시험만 다시 돌려 본다(`-k stacks_like_python`). 이 브랜치를 따기 전에도 전체 실행에서 가끔 실패하던 시험이다. 다시 돌려 통과하면 그 사실을 보고에 적고, 통과하지 않으면 원인을 찾는다.

Run: `engine/scripts/fixtures.sh && (cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | head -40)`
Expected: FAILED 없음

Run: `engine/scripts/build-web.sh && node engine/web/test/example_smoke.mjs 2>&1 | tail -3`
Expected: FAIL 줄 없음

- [ ] **Step 5: 커밋**

```bash
git add engine/README.md docs/face-acting.md CLAUDE.md
git commit -m "Docs: how an app interrupts a chat's acting, and what the studio's 중단 shows of it

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 6: 사용자에게 넘긴다**

스튜디오를 다시 띄워(`./studio.sh --open`) 채팅 탭에서 샘플 대화로 세 순간(말하는 중, 팔을 든 몸짓 중, 눈 효과가 켜진 중)에 「중단」을 눌러 보도록 안내한다. 화면을 직접 캡처해 판단하지 않는다. 섞는 시간(`INTERRUPT_BLEND`), 섞는 곡선, 넘어갈 때의 깜빡임은 사용자가 보고 정한다.
