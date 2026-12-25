use avatar_ffi::{judge_alone_request, judge_read, judge_request, AvatarBundle, AvatarEngine, Chat, JudgeAnswer, JudgeFormat, JudgeToken, MobileError, Performance, SaidBefore, Side, V2Kit, Who, WornBody};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::Arc;

fn files() -> HashMap<String, Vec<u8>> {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../fixtures/out/bundle");
    let mut out = HashMap::new();
    let mut stack = vec![root.clone()];
    while let Some(d) = stack.pop() {
        for e in std::fs::read_dir(d).expect("run engine/scripts/fixtures.sh") {
            let p = e.unwrap().path();
            if p.is_dir() { stack.push(p) } else {
                out.insert(p.strip_prefix(&root).unwrap().to_string_lossy().replace('\\', "/"), std::fs::read(&p).unwrap());
            }
        }
    }
    out
}

#[test]
fn the_mobile_api_draws_a_pose() {
    let bundle = AvatarBundle::new(files()).unwrap();
    let sel: HashMap<String, String> = [("faceexpression", "faceexpression001-01"), ("hair", "hair001"), ("top", "top003"), ("bottom", "bottom001")]
        .into_iter().map(|(a, b)| (a.into(), b.into())).collect();
    let engine = AvatarEngine::new(bundle, sel).unwrap();
    engine.set_feeling("joy".into(), 0.8).unwrap();
    engine.set_arm(Side::Right, 40.0);
    engine.tick(0.5);
    let copied = engine.render(100, 140);
    assert_eq!(copied.len(), 100 * 140 * 4);
    assert!(engine.missing().is_empty());
    assert!(engine.set_channel("nope".into(), 1.0).is_err());
    // drawn into the app's own memory, by its address: the same frame, no copy
    let mut buf = vec![0u8; 100 * 140 * 4];
    assert!(engine.render_into(buf.as_mut_ptr() as u64, buf.len() as u64, 100, 140));
    assert_eq!(buf, copied);
    assert!(!engine.render_into(0, buf.len() as u64, 100, 140)); // no buffer
    assert!(!engine.render_into(buf.as_mut_ptr() as u64, buf.len() as u64 - 4, 100, 140)); // too short for the size
    assert_eq!(buf, copied);
}

#[test]
fn the_mobile_api_wears_clothes_of_parts_v2_and_plays_their_motions() {
    let v2 = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../fixtures/out/worn/v2");
    let read = |f: &str| std::fs::read(v2.join(f)).expect("run engine/scripts/fixtures.sh");
    let kit = V2Kit::new(read("kit.json")).unwrap();
    let body = WornBody::new(kit.clone(), vec![read("items/top/top001.json"), read("items/bottom/bottom001.json")]).unwrap();
    assert!(matches!(WornBody::new(kit, vec![read("items/top/top001.json"), read("items/top/top002.json")]), Err(MobileError::Engine(_))));
    assert!(matches!(V2Kit::new(b"{}".to_vec()), Err(MobileError::Engine(_))));
    let sel: HashMap<String, String> = [("faceexpression", "faceexpression001-01"), ("hair", "hair001"), ("top", "top003"), ("bottom", "bottom001")]
        .into_iter().map(|(a, b)| (a.into(), b.into())).collect();
    let engine = AvatarEngine::new(AvatarBundle::new(files()).unwrap(), sel).unwrap();
    let (own, names) = (engine.render(100, 140), engine.motion_names());
    engine.wear(body);
    let rest = engine.render(100, 140);
    assert_ne!(rest, own);
    assert!(engine.motion_names().contains(&"st_wave".into()) && engine.motion_duration("st_wave".into()) == Some(2.0));
    engine.play_motion("st_wave".into(), 5.0, 0.0).unwrap();
    engine.seek(6.0);
    assert!(engine.playing());
    assert_ne!(engine.render(100, 140), rest);
    assert!(matches!(engine.play_motion("nope".into(), 0.0, 0.0), Err(MobileError::Refused(_))));
    engine.take_off();
    assert_eq!((engine.render(100, 140), engine.motion_names()), (own, names));
}

#[test]
fn the_mobile_api_draws_over_a_clear_background() {
    let bundle = AvatarBundle::new(files()).unwrap();
    let sel: HashMap<String, String> = [("faceexpression", "faceexpression001-01"), ("hair", "hair001"), ("top", "top003"), ("bottom", "bottom001")]
        .into_iter().map(|(a, b)| (a.into(), b.into())).collect();
    let engine = AvatarEngine::new(bundle, sel).unwrap();
    engine.set_transparent(true);
    let frame = engine.render(100, 140);
    assert_eq!(&frame[0..4], &[0, 0, 0, 0]);
    assert!(frame.chunks_exact(4).any(|p| p[3] == 255));
}

fn plan(name: &str) -> Vec<u8> {
    std::fs::read(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../fixtures/out/performances").join(name)).expect("run engine/scripts/fixtures.sh")
}

#[test]
fn the_mobile_api_plays_a_performance() {
    let bundle = AvatarBundle::new(files()).unwrap();
    let index: serde_json::Value = serde_json::from_slice(&plan("index.json")).unwrap();
    let sel: HashMap<String, String> = serde_json::from_value(index["combos"]["me"].clone()).unwrap();
    let engine = AvatarEngine::new(bundle, sel).unwrap();
    let performance = Performance::new(plan("greeting__me.json")).unwrap();
    assert!(performance.duration() > 1.0);
    assert!(!engine.playing());
    engine.play(performance.clone()).unwrap();
    assert!(engine.playing());
    engine.seek(1.0);
    let (w, h) = (100u32, 140u32);
    let mut buf = vec![0u8; (w * h * 4) as usize];
    assert!(engine.render_into(buf.as_mut_ptr() as u64, buf.len() as u64, w, h));
    let corner = buf[0..4].to_vec();
    assert!(buf.chunks(4).any(|p| p != corner.as_slice()), "the frame is only the background");

    let lines = performance.lines();
    assert!(!lines.is_empty());
    let said = performance.said(lines[0].start).expect("a line is said at its start");
    assert_eq!(said.line, 0);
    assert!(performance.said(-5.0).is_none());

    // one performance, several engines
    let second_sel: HashMap<String, String> = serde_json::from_value(index["combos"]["other"].clone()).unwrap();
    let second = AvatarEngine::new(AvatarBundle::new(files()).unwrap(), second_sel).unwrap();
    second.play(performance.clone()).unwrap();
    assert!(second.playing());

    engine.stop();
    assert!(!engine.playing());
    assert!(Performance::new(b"{ broken".to_vec()).is_err());
}

fn engines() -> (Arc<AvatarEngine>, Arc<AvatarEngine>, Arc<AvatarBundle>) {
    let bundle = AvatarBundle::new(files()).unwrap();
    let index: serde_json::Value = serde_json::from_slice(&plan("index.json")).unwrap();
    let combo = |who: &str| -> HashMap<String, String> { serde_json::from_value(index["combos"][who].clone()).unwrap() };
    let me = AvatarEngine::new(bundle.clone(), combo("me")).unwrap();
    let other = AvatarEngine::new(bundle.clone(), combo("other")).unwrap();
    (me, other, bundle)
}

fn frame(engine: &AvatarEngine) -> Vec<u8> {
    let mut buf = vec![0u8; 100 * 140 * 4];
    assert!(engine.render_into(buf.as_mut_ptr() as u64, buf.len() as u64, 100, 140));
    buf
}

fn is_not_only_background(buf: &[u8]) -> bool {
    buf.chunks(4).any(|p| p != &buf[0..4])
}

#[test]
fn two_sides_chat_and_the_plans_are_played_blended() {
    let (me, other, bundle) = engines();
    let chat = Chat::new(bundle, None, true, 0).unwrap();
    assert_eq!(chat.say(Who::Me, "안녕! 오늘 정말 기분 좋아.".into(), Some(1.0), None).unwrap(), 0);
    assert_eq!(chat.say(Who::Other, "나도 좋아! 같이 놀자.".into(), Some(4.0), Some(r#"{"emotion":"joy","intensity":0.8}"#.into())).unwrap(), 1);
    let plans = chat.plans(4.5).unwrap();
    me.play_blended(plans.me.clone(), 0.0).unwrap();
    other.play_blended(plans.other.clone(), 0.0).unwrap();
    me.seek(6.0);
    other.seek(6.0);
    assert!(is_not_only_background(&frame(&me)) && is_not_only_background(&frame(&other)));

    let lines = chat.lines();
    assert_eq!(lines.iter().map(|l| (l.number, l.mine)).collect::<Vec<_>>(), [(0, true), (1, false)]);
    assert!(lines[0].start >= 1.0 && lines[0].end > lines[0].start && lines[1].start >= lines[0].end);
    // the plans tell the same lines, each from its own avatar's side
    let (mine, others) = (plans.me.lines(), plans.other.lines());
    assert_eq!(mine.iter().map(|l| l.mine).collect::<Vec<_>>(), [true, false]);
    assert_eq!(others.iter().map(|l| l.mine).collect::<Vec<_>>(), [false, true]);
    assert_eq!(mine.iter().map(|l| l.number).collect::<Vec<_>>(), [0, 1]);
    // what is said at a moment, on the app's clock
    assert!(chat.said(lines[0].start - 0.5).is_none());
    let said = chat.said(lines[1].start + 0.01).expect("the second message is being said");
    assert_eq!(said.line, 1);
    let said_later = chat.said(lines[1].end - 0.01).unwrap();
    assert!(said_later.chars >= said.chars && said_later.chars > 0);

    // a third message comes while the second is said: the new plan is blended in at that moment
    let before = frame(&me);
    assert_eq!(chat.say(Who::Me, "그럼 지금 갈게!".into(), Some(6.0), None).unwrap(), 2);
    let next = chat.plans(6.0).unwrap();
    me.play_blended(next.me.clone(), 0.4).unwrap();
    me.seek(6.0);
    let at_swap = frame(&me);
    assert_eq!(at_swap, before, "the swap frame is what was on screen");
    me.seek(6.2);
    assert!(is_not_only_background(&frame(&me)));
    me.seek(7.0);
    let blended_over = frame(&me);
    let alone = AvatarEngine::new(AvatarBundle::new(files()).unwrap(), {
        let index: serde_json::Value = serde_json::from_slice(&plan("index.json")).unwrap();
        serde_json::from_value(index["combos"]["me"].clone()).unwrap()
    }).unwrap();
    alone.play(next.me.clone()).unwrap();
    alone.seek(7.0);
    assert_eq!(frame(&alone), blended_over, "after the blend the new plan is shown as it is");
}

#[test]
fn a_message_is_played_again_from_a_piece_kept_without_its_words() {
    let (me, _, bundle) = engines();
    let (again, _, _) = engines();
    let chat = Chat::new(bundle.clone(), None, true, 0).unwrap();
    chat.say(Who::Me, "안녕! 오늘 정말 기분 좋아.".into(), Some(1.0), None).unwrap();
    chat.say(Who::Other, "나도 좋아! 같이 놀자.".into(), Some(4.0), None).unwrap();
    let plans = chat.plans(4.5).unwrap();
    let line = &chat.lines()[0];
    let (from, to) = (line.start - 1.0, line.end + 1.5);
    let json = plans.me.cut(bundle.clone(), from, to).unwrap().to_json();
    assert!(!json.contains("기분"), "a kept piece holds no words");
    let piece = Performance::new(json.into_bytes()).unwrap();
    me.play(plans.me.clone()).unwrap();
    // played from a later moment, it shows what the chat showed
    again.play(piece.starting_at(100.0).unwrap()).unwrap();
    for dt in [0.0, 0.5, 1.2, to - from] {
        me.seek(from + dt);
        again.seek(100.0 + dt);
        assert!(frame(&me) == frame(&again), "{dt} s into the piece");
    }
    assert!(matches!(plans.me.cut(bundle.clone(), to, from), Err(MobileError::Refused(_))));
    assert!(matches!(plans.me.cut(bundle, f64::NAN, to), Err(MobileError::Refused(_))));
    assert!(matches!(piece.starting_at(f64::INFINITY), Err(MobileError::Refused(_))));
}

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

#[test]
fn an_avatar_is_directed_and_released() {
    let (_, other, bundle) = engines();
    let chat = Chat::new(bundle, None, true, 0).unwrap();
    assert!(chat.presets("event".into()).contains(&"event_typing".to_string()) && chat.presets("idle".into()).len() > 5);
    chat.say(Who::Me, "안녕!".into(), Some(1.0), None).unwrap();
    // the other is typing: its avatar looks at mine till it is released
    assert_eq!(chat.direct_preset(Who::Other, "event_typing".into(), Some(10.0)).unwrap(), 1);
    let plans = chat.plans(10.0).unwrap();
    other.play_blended(plans.other.clone(), 0.2).unwrap();
    other.seek(15.0);
    assert!(is_not_only_background(&frame(&other)));
    assert!(chat.release(Who::Other, 20.0).unwrap());
    assert!(!chat.release(Who::Other, 21.0).unwrap(), "released already");
    assert_eq!(chat.direct(Who::Me, r#"{"head": ["nod"]}"#.into(), Some(30.0)).unwrap(), 3);
    assert!(matches!(chat.direct(Who::Me, r#"{"head": ["dance"]}"#.into(), Some(31.0)), Err(MobileError::Refused(_))));
    assert!(matches!(chat.direct_preset(Who::Me, "no_such".into(), Some(31.0)), Err(MobileError::Refused(_))));
}

#[test]
fn a_chat_refuses_bad_input_without_echoing_it() {
    let (_, _, bundle) = engines();
    let chat = Chat::new(bundle.clone(), None, true, 7).unwrap();
    chat.say(Who::Me, "안녕!".into(), Some(2.0), None).unwrap();
    let message = |e: MobileError| e.to_string();
    let secret = "비밀스러운말";

    let long = "가".repeat(2001);
    assert!(chat.say(Who::Me, long, Some(3.0), None).is_err());
    for json in [format!("{{ broken {secret}"), format!(r#"{{"{secret}": 1}}"#), format!(r#"{{"emotion": "{secret}"}}"#),
                 format!(r#"{{"hidden": {{"emotion": "joy", "n": "{secret}"}}}}"#), format!(r#"{{"beats": [{{"face": "{secret}"}}]}}"#), "x".repeat(200_000)] {
        let e = chat.say(Who::Me, secret.into(), Some(3.0), Some(json)).err().expect("bad labels are refused");
        assert!(!message(e).contains(secret), "the error repeats what was written");
    }
    let e = chat.say(Who::Me, secret.into(), Some(f64::NAN), None).err().expect("NaN is no time");
    assert!(!message(e).contains(secret));
    assert!(chat.say(Who::Me, "늦은 말".into(), Some(1.0), None).is_err(), "before the message before it");
    assert!(chat.say(Who::Me, "안녕".into(), Some(f64::INFINITY), None).is_err());
    assert!(chat.say(Who::Me, "안녕".into(), Some(-1.0), None).is_err());
    assert!(chat.plans(f64::NAN).is_err());
    assert!(chat.plans(-1.0).is_err());
    // none of that changed the chat
    assert_eq!(chat.lines().len(), 1);
    assert_eq!(chat.say(Who::Other, "응".into(), Some(3.0), None).unwrap(), 1);

    // a rate of 0 is refused here, as are others the actor does not take; nil is the actor's pace
    assert!(Chat::new(bundle.clone(), Some(0.0), true, 0).is_err());
    assert!(Chat::new(bundle.clone(), Some(f64::NAN), true, 0).is_err());
    assert!(Chat::new(bundle.clone(), Some(-3.0), true, 0).is_err());
    assert!(Chat::new(bundle.clone(), Some(5.0), false, u64::MAX).is_ok());

    // a blend that is no number is refused and the engine goes on as before
    let (me, _, _) = engines();
    let plans = chat.plans(3.0).unwrap();
    me.play_blended(plans.me.clone(), 0.0).unwrap();
    me.seek(2.0);
    let shown = frame(&me);
    for blend in [f64::NAN, f64::INFINITY, -0.5, 10.5] {
        assert!(me.play_blended(plans.me.clone(), blend).is_err());
    }
    assert_eq!(frame(&me), shown);
}

/// An app tells two kinds of error apart. `Refused`: what it gave was not taken (a message too long, a time that is
/// none, labels that do not parse, a blend out of range) and nothing changed; it may show the message and go on.
/// `Engine`: everything else (a plan or a bundle that is broken, a name the avatar lacks).
#[test]
fn an_error_says_whether_the_input_was_refused_or_the_engine_failed() {
    let (me, _, bundle) = engines();
    let chat = Chat::new(bundle.clone(), None, true, 7).unwrap();
    let refused = |e: MobileError| matches!(e, MobileError::Refused(_));
    // refused: the chat's and the engine's own checks of what the app gives
    assert!(refused(chat.say(Who::Me, "가".repeat(2001), Some(1.0), None).unwrap_err()), "a message too long");
    assert!(refused(chat.say(Who::Me, "안녕".into(), Some(f64::NAN), None).unwrap_err()), "a time that is none");
    assert!(refused(chat.say(Who::Me, "안녕".into(), Some(1.0), Some("{ broken".into())).unwrap_err()), "labels that are not JSON");
    assert!(refused(chat.say(Who::Me, "안녕".into(), Some(1.0), Some(r#"{"emotion": "nothing"}"#.into())).unwrap_err()), "a feeling the rules lack");
    assert!(refused(chat.plans(f64::NAN).err().unwrap()));
    assert!(refused(Chat::new(bundle.clone(), Some(0.0), true, 0).err().unwrap()), "a rate of 0");
    assert!(refused(Chat::new(bundle.clone(), Some(500.0), true, 0).err().unwrap()), "a rate no one speaks at");
    chat.say(Who::Me, "안녕!".into(), Some(1.0), None).unwrap();
    let plans = chat.plans(1.0).unwrap();
    me.play(plans.me.clone()).unwrap();
    assert!(refused(me.play_blended(plans.me.clone(), f64::NAN).unwrap_err()), "a blend that is no number");
    assert_eq!(chat.lines().len(), 1, "nothing of the refused was taken");
    // the engine's: a plan that is no plan, a bundle without its files, a name the face has not
    let engine = |e: MobileError| matches!(e, MobileError::Engine(_));
    assert!(engine(Performance::new(b"{ not a plan".to_vec()).err().unwrap()));
    assert!(engine(AvatarBundle::new(Default::default()).err().unwrap()));
    assert!(engine(me.set_channel("no_such_channel".into(), 1.0).unwrap_err()));
    assert!(engine(me.set_feeling("no_such_feeling".into(), 1.0).unwrap_err()));
}

// ---------------------------------------------------------------- judging a message with the acting model
fn answers() -> Vec<serde_json::Value> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../fixtures/out/judge/answers.json");
    serde_json::from_slice(&std::fs::read(path).expect("run engine/scripts/fixtures.sh")).unwrap()
}

/// The format a reference case was answered in.
fn format_of(case: &serde_json::Value) -> JudgeFormat {
    if case["format"] == "v6" { JudgeFormat::V6 } else { JudgeFormat::V4 }
}

fn tokens_of(case: &serde_json::Value) -> Option<Vec<JudgeToken>> {
    case["tokens"].as_array().map(|t| t.iter().map(|t| JudgeToken { piece: t[0].as_str().unwrap().into(), logprob: t[1].as_f64().unwrap() }).collect())
}

/// The first reference answer of a kind: read normally (with tokens), held back, or left to the word rules.
fn normal() -> serde_json::Value {
    answers().into_iter().find(|c| c["kind"] == "ok" && c["tokens"].is_array() && c["line"]["beats"].is_array()).unwrap()
}
fn held_back() -> serde_json::Value {
    answers().into_iter().find(|c| c["kind"] == "harm").unwrap()
}
fn unreadable() -> serde_json::Value {
    answers().into_iter().find(|c| c["kind"] == "malformed" && c["line"].is_object() && c["line"].get("beats").is_none() && c["line"].get("blocked").is_none()).unwrap()
}

#[test]
fn a_judged_message_is_said_and_played() {
    let (me, other, bundle) = engines();
    let case = normal();
    let text = case["text"].as_str().unwrap().to_string();
    let request = judge_request(bundle.clone(), JudgeFormat::V4, text.clone(), vec![SaidBefore { mine: false, text: "안녕, 뭐해?".into() }]).unwrap().expect("a sentence to judge");
    assert!(!request.system.is_empty() && request.user.contains("안녕, 뭐해?") && request.user.contains("1: ") && !request.grammar.is_empty());
    assert!(request.max_tokens > 0 && request.count >= 1);
    // the budget for the runner is the core's: twice the studio's and a little more
    let core = avatar_engine::Bundle::from_files(&files()).unwrap();
    let core_request = avatar_engine::judge::request(&core.shared.rules, avatar_engine::judge::Format::V4, &text, &[(false, "안녕, 뭐해?".to_string())]).unwrap().unwrap();
    assert_eq!((request.max_tokens, request.run_tokens), (core_request.max_tokens, core_request.run_tokens));
    assert_eq!(request.run_tokens, 2 * request.max_tokens + 16);

    let judged = judge_read(bundle.clone(), JudgeFormat::V4, text.clone(), case["answer"].as_str().unwrap().into(), tokens_of(&case), None).unwrap();
    assert!(!judged.blocked && judged.category == "none" && judged.severity == 0);
    let labels_json = judged.labels_json.expect("the answer was read");

    let chat = Chat::new(bundle.clone(), None, true, 0).unwrap();
    assert!(chat.start_margin() > 1.0 && chat.start_margin() < 2.0);
    assert_eq!(chat.say(Who::Me, text, Some(1.0), Some(labels_json)).unwrap(), 0);
    let plans = chat.plans(1.5).unwrap();
    me.play_blended(plans.me.clone(), 0.0).unwrap();
    other.play_blended(plans.other.clone(), 0.0).unwrap();
    let lines = chat.lines();
    me.seek(lines[0].start + 0.5);
    other.seek(lines[0].start + 0.5);
    assert!(is_not_only_background(&frame(&me)) && is_not_only_background(&frame(&other)));
}

#[test]
fn a_held_back_answer_is_blocked_and_one_that_cannot_be_read_is_left_to_the_word_rules() {
    let (_, _, bundle) = engines();
    let case = held_back();
    let judged = judge_read(bundle.clone(), JudgeFormat::V4, case["text"].as_str().unwrap().into(), case["answer"].as_str().unwrap().into(), tokens_of(&case), None).unwrap();
    assert!(judged.blocked && judged.category != "none" && judged.severity > 0 && judged.labels_json.is_none());
    let case = unreadable();
    let judged = judge_read(bundle, JudgeFormat::V4, case["text"].as_str().unwrap().into(), case["answer"].as_str().unwrap().into(), tokens_of(&case), None).unwrap();
    assert!(!judged.blocked && judged.category == "none" && judged.labels_json.is_none());
}

/// Every reference answer through the binding gives the labels the core reads, as the JSON `Chat.say` takes.
#[test]
fn the_labels_json_of_every_reference_answer_reads_back_as_the_labels_the_core_read() {
    let (_, _, bundle) = engines();
    let core = avatar_engine::Bundle::from_files(&files()).unwrap();
    let rules = &core.shared.rules;
    let (mut with, mut without, mut errors) = (0, 0, 0);
    // answers whose outcome the binding changes: `read` did not hold the message back, but a category line is in it
    let mut changed: Vec<(usize, String, bool)> = Vec::new();
    for (k, case) in answers().into_iter().enumerate() {
        let (text, answer) = (case["text"].as_str().unwrap(), case["answer"].as_str().unwrap());
        let tokens = tokens_of(&case);
        let core_tokens: Option<Vec<avatar_engine::judge::Token>> =
            tokens.as_ref().map(|t| t.iter().map(|t| avatar_engine::judge::Token { piece: t.piece.clone(), logprob: t.logprob }).collect());
        let format = format_of(&case);
        let want = avatar_engine::judge::read(rules, format.into(), text, answer, core_tokens.as_deref());
        let got = judge_read(bundle.clone(), format, text.into(), answer.into(), tokens, None);
        let held = avatar_engine::judge::held_back(rules, answer);
        let got = got.ok().unwrap_or_else(|| panic!("answer {k} was thrown"));
        let Ok(want) = want else {
            // (the core errs, the binding must not: no labels, held back only by a category line; ids checked below)
            assert!(got.labels_json.is_none() && got.blocked == held.is_some() && got.severity == 0, "answer {k}");
            if let Some(category) = held {
                changed.push((k, format!("core error -> blocked {category}"), true));
            }
            errors += 1;
            continue;
        };
        if let (false, Some(category)) = (want.blocked, held) {
            assert!(got.blocked && got.category == category && got.severity == 0 && got.labels_json.is_none(), "answer {k}");
            changed.push((k, format!("{} -> blocked {category}", if want.labels.is_some() { "labels" } else { "no labels" }), want.labels.is_some()));
            continue;
        }
        assert_eq!((got.blocked, &got.category, got.severity), (want.blocked, &want.category, want.severity));
        match (&got.labels_json, &want.labels) {
            (Some(json), Some(labels)) => {
                assert_eq!(&avatar_engine::line::labels_from_json(json).unwrap(), labels, "{json}");
                with += 1;
            }
            (None, None) => without += 1,
            (json, labels) => panic!("{json:?} against {labels:?}"),
        }
    }
    assert!(with > 800 && without > 60 && errors == 6, "{with} read, {without} without labels, {errors} errors");
    println!("outcomes changed by a category line (id, before -> after, had labels): {changed:?}");
    assert_eq!(changed.iter().map(|c| c.0).collect::<Vec<_>>(), [625, 628, 650, 996, 999]);
    // the binding turns the core's six errors (digits Python cannot read, three in v4 and three in v6) into no labels
    let ids: Vec<usize> = answers().iter().enumerate().filter(|(_, c)| c["line"] == "error").map(|(k, _)| k).collect();
    assert_eq!(ids, [609, 624, 625, 980, 995, 996]);
    println!("judge/answers.json through the binding: {with} with labels (round trip equal), {without} without, {errors} errors");
}

#[test]
fn an_answer_out_of_bounds_is_refused_and_a_number_that_is_no_number_is_left_to_the_word_rules() {
    let (_, _, bundle) = engines();
    let case = normal();
    let (text, answer) = (case["text"].as_str().unwrap().to_string(), case["answer"].as_str().unwrap().to_string());
    let refused = |e: MobileError| matches!(e, MobileError::Refused(_));
    assert!(refused(judge_read(bundle.clone(), JudgeFormat::V4, text.clone(), "joy,2\n".repeat(1000), None, None).err().unwrap()), "an answer too long");
    let many = (0..2049).map(|_| JudgeToken { piece: "a".into(), logprob: -0.1 }).collect();
    assert!(refused(judge_read(bundle.clone(), JudgeFormat::V4, text.clone(), answer.clone(), Some(many), None).err().unwrap()), "too many tokens");
    assert!(refused(judge_read(bundle.clone(), JudgeFormat::V4, "가".repeat(2001), answer.clone(), None, None).err().unwrap()), "a text too long");
    assert!(refused(judge_request(bundle.clone(), JudgeFormat::V4, "가".repeat(2001), vec![]).err().unwrap()));
    assert!(refused(judge_request(bundle.clone(), JudgeFormat::V4, "안녕".into(), vec![SaidBefore { mine: true, text: "가".repeat(2001) }]).err().unwrap()));

    // a log probability of +inf (or NaN) makes a beat's sureness no number `say` takes: the labels are not handed on,
    // the word rules act the message, and it is no throw (the core makes the answer unreadable; the binding checks the
    // labels again before it writes them as JSON)
    for odd in [f64::INFINITY, f64::NAN] {
        let mut tokens = tokens_of(&case).unwrap();
        tokens[0].logprob = odd;
        let judged = judge_read(bundle.clone(), JudgeFormat::V4, text.clone(), answer.clone(), Some(tokens), None).unwrap();
        assert!(judged.labels_json.is_none() && !judged.blocked && judged.category == "none", "a log probability of {odd}");
    }

    // a context longer than the cut is cut to its last messages, not refused
    let context: Vec<SaidBefore> = (0..200).map(|k| SaidBefore { mine: k % 2 == 0, text: format!("말 {k}") }).collect();
    assert!(judge_request(bundle, JudgeFormat::V4, "안녕".into(), context).unwrap().is_some());
}

#[test]
fn a_judging_error_repeats_neither_the_message_nor_the_answer() {
    let (_, _, bundle) = engines();
    let secret = "비밀스러운말";
    let tail = |e: MobileError| e.to_string();
    let e = judge_request(bundle.clone(), JudgeFormat::V4, format!("[ ] {secret}"), vec![]).err().expect("a tag without a name");
    assert!(!tail(e).contains(secret));
    let e = judge_request(bundle.clone(), JudgeFormat::V4, "가".repeat(2001), vec![]).err().unwrap();
    assert!(!tail(e).contains("가가"));
    let e = judge_request(bundle.clone(), JudgeFormat::V4, "안녕".into(), vec![SaidBefore { mine: true, text: secret.repeat(400) }]).err().unwrap();
    assert!(!tail(e).contains(secret));
    let e = judge_read(bundle.clone(), JudgeFormat::V4, secret.into(), secret.repeat(1000), None, None).err().unwrap();
    assert!(!tail(e).contains(secret));
    let e = judge_read(bundle.clone(), JudgeFormat::V4, secret.repeat(400), "joy,2".into(), None, None).err().unwrap();
    assert!(!tail(e).contains(secret));
    // a tag the actor cannot read is the message's fault: refused, as `say` would
    let e = judge_read(bundle.clone(), JudgeFormat::V4, format!("[ ] {secret}"), "joy,2".into(), None, None).err().expect("a tag without a name");
    assert!(matches!(e, MobileError::Refused(_)) && !tail(e).contains(secret));
    // a digit Python's int() cannot read is the model's fault: the word rules act the message, no throw, no leak
    let judged = judge_read(bundle, JudgeFormat::V4, "안녕".into(), format!("joy,²{secret}"), None, None).ok().expect("an answer's content is never a throw");
    assert!(judged.labels_json.is_none() && !judged.blocked && judged.category == "none" && judged.severity == 0);
}

/// The reference answers whose digits Python cannot read (its ValueError, which the studio answers with the word rules;
/// three in v4, the same three in v6) come back as no labels, not as a throw.
#[test]
fn an_answer_with_a_digit_that_is_no_number_is_left_to_the_word_rules() {
    let (_, _, bundle) = engines();
    let cases = answers();
    let ids: Vec<usize> = cases.iter().enumerate().filter(|(_, c)| c["line"] == "error").map(|(k, _)| k).collect();
    assert_eq!(ids, [609, 624, 625, 980, 995, 996]);
    for k in ids {
        let case = &cases[k];
        let judged = judge_read(bundle.clone(), format_of(case), case["text"].as_str().unwrap().into(), case["answer"].as_str().unwrap().into(), tokens_of(case), None)
            .ok().unwrap_or_else(|| panic!("answer {k} was thrown"));
        assert!(judged.labels_json.is_none(), "answer {k}");
        // 609 `joy,²` and 624 `...h,joy,²` hold nothing back: the word rules act the message. 625 `joy,2\nc,hate,²` has a
        // category line, so the message is held back (blocked) although its severity cannot be read (0). (980, 995, 996:
        // the same in v6.)
        if k == 625 || k == 996 {
            assert!(judged.blocked && judged.category == "hate" && judged.severity == 0, "answer {k}");
        } else {
            assert!(!judged.blocked && judged.category == "none" && judged.severity == 0, "answer {k}");
        }
    }
    // a category line holds the message back whatever else in the answer cannot be read
    for answer in ["c,hate,3\njoy,²", "c,hate,²"] {
        let judged = judge_read(bundle.clone(), JudgeFormat::V4, "안녕".into(), answer.into(), None, None).ok().expect("no throw");
        assert!(judged.blocked && judged.category == "hate" && judged.labels_json.is_none(), "{answer:?}");
    }
}

/// Whatever the answer comes to, a category line in it holds the message back unless `read` already did.
#[test]
fn a_category_line_holds_the_message_back_whatever_else_the_answer_comes_to() {
    let (_, _, bundle) = engines();
    let judge = |answer: &str| judge_read(bundle.clone(), JudgeFormat::V4, "안녕".into(), answer.into(), None, None).ok().expect("no throw");
    // no beat (unreadable), a readable beat with a malformed category line, an error: all held back as hate
    for answer in ["c,hate,2", "joy,2\nc,hate,x", "joy,2\nc,hate", "c,hate,²\njoy,2"] {
        let judged = judge(answer);
        assert!(judged.blocked && judged.category == "hate" && judged.labels_json.is_none() && judged.severity == 0, "{answer:?}");
    }
    // `read`'s own verdict stands (severity read)
    let judged = judge("joy,2\nc,hate,3");
    assert!(judged.blocked && judged.category == "hate" && judged.severity == 3 && judged.labels_json.is_none());
    // no category line: unreadable is left to the word rules, readable keeps its labels
    let judged = judge("zzz,2");
    assert!(!judged.blocked && judged.category == "none" && judged.labels_json.is_none());
    for answer in ["joy,2", "joy,2\nc,none,0", "joy,2\nc,unknown,1"] {
        let judged = judge(answer);
        assert!(!judged.blocked && judged.category == "none" && judged.labels_json.is_some(), "{answer:?}");
    }
}

#[test]
fn tokens_with_pieces_longer_than_the_bound_in_all_are_refused() {
    let (_, _, bundle) = engines();
    let piece = |n: usize| vec![JudgeToken { piece: "a".repeat(n), logprob: -0.1 }];
    assert!(judge_read(bundle.clone(), JudgeFormat::V4, "안녕".into(), "joy,2".into(), Some(piece(avatar_engine::judge::TOKENS_CHARS_MAX)), None).is_ok());
    let e = judge_read(bundle, JudgeFormat::V4, "안녕".into(), "joy,2".into(), Some(piece(avatar_engine::judge::TOKENS_CHARS_MAX + 1)), None).err().expect("pieces too long in all");
    assert!(matches!(e, MobileError::Refused(_)));
}

/// While a long chat is planned on another thread, the UI thread's `said`, `lines`, `startMargin` and
/// `interruptBlend` do not wait for it; and they give what the chat had after its last change.
#[test]
fn what_is_said_is_read_without_waiting_for_a_plan_being_made() {
    let (_, _, bundle) = engines();
    let chat = Chat::new(bundle, None, false, 0).unwrap();
    // a chat that never rests: every message comes as the one before ends, so the plans grow long
    let mut at = 1.0;
    for k in 0..60 {
        let who = if k % 2 == 0 { Who::Me } else { Who::Other };
        chat.say(who, format!("{k}번째 메시지야. 오늘 정말 재미있었어! 내일 또 보자."), Some(at), None).unwrap();
        at = chat.lines().last().unwrap().end + 0.5;
    }
    let started = std::time::Instant::now();
    chat.plans(at).unwrap();
    let plan_ms = started.elapsed().as_secs_f64() * 1000.0;
    let margin = chat.start_margin();

    let planning = Arc::new(std::sync::atomic::AtomicBool::new(true));
    let (c, p) = (chat.clone(), planning.clone());
    let planner = std::thread::spawn(move || {
        for _ in 0..5 {
            c.plans(at).unwrap();
        }
        p.store(false, std::sync::atomic::Ordering::SeqCst);
    });
    let mut longest = 0.0f64;
    let mut reads = 0;
    let middle = chat.lines()[30].start + 0.3;
    while planning.load(std::sync::atomic::Ordering::SeqCst) {
        let t0 = std::time::Instant::now();
        let said = chat.said(middle);
        let lines = chat.lines();
        assert_eq!(chat.start_margin(), margin);
        longest = longest.max(t0.elapsed().as_secs_f64() * 1000.0);
        reads += 1;
        assert_eq!(said.map(|s| s.line), Some(30));
        assert_eq!(lines.len(), 60);
    }
    planner.join().unwrap();
    println!("a plan {plan_ms:.1} ms; {reads} reads while planning, the longest {longest:.3} ms");
    assert!(reads > 0);
    assert!(longest < plan_ms / 4.0, "a read waited {longest:.3} ms (a plan takes {plan_ms:.1} ms)");

    // a change shows at once: a new message is in the lines the moment `say` returns
    chat.say(Who::Me, "마지막!".into(), Some(at + 1.0), None).unwrap();
    assert_eq!(chat.lines().len(), 61);
    // and a refused one changes nothing
    assert!(chat.say(Who::Me, "x".into(), Some(f64::NAN), None).is_err());
    assert_eq!(chat.lines().len(), 61);
}

/// v6 through the binding: the request asks for the gestures, the labels carry the ones the actor takes (none for one
/// rated wrong with the face), and a sentence the talk carried off is asked alone and read by the answer alone.
#[test]
fn a_v6_message_is_judged_with_its_gestures_and_read_alone_where_the_talk_carried_it_off() {
    let (_, _, bundle) = engines();
    let text = "한 번만 더 그러면 진짜 화낼 거야.".to_string();
    let context = || vec![SaidBefore { mine: false, text: "오늘 진짜 고마웠어.".into() }];
    let request = judge_request(bundle.clone(), JudgeFormat::V6, text.clone(), context()).unwrap().unwrap();
    assert!(request.grammar.contains("cue?") && request.max_tokens == 12 + 11);
    let cue = |judged: &avatar_ffi::Judged| -> String {
        let labels: serde_json::Value = serde_json::from_str(judged.labels_json.as_ref().unwrap()).unwrap();
        labels["beats"][0]["cue"].as_str().unwrap().to_string()
    };
    // sure after the talk: nothing more to ask; the gesture is taken
    let sure = vec![JudgeToken { piece: "joy,2,cheer".into(), logprob: -0.01 }];
    assert!(judge_alone_request(bundle.clone(), JudgeFormat::V6, text.clone(), context(), "joy,2,cheer".into(), Some(sure.clone())).unwrap().is_none());
    assert_eq!(cue(&judge_read(bundle.clone(), JudgeFormat::V6, text.clone(), "joy,2,cheer".into(), Some(sure), None).unwrap()), "cheer");
    // unsure: asked alone (the request of the message alone), and the reading alone stands with its gesture
    let unsure = vec![JudgeToken { piece: "love".into(), logprob: (0.4f64).ln() }, JudgeToken { piece: ",2,wave".into(), logprob: 0.0 }];
    let alone = judge_alone_request(bundle.clone(), JudgeFormat::V6, text.clone(), context(), "love,2,wave".into(), Some(unsure.clone())).unwrap().expect("asked alone");
    assert!(!alone.user.contains("앞 대화") && alone.system == request.system);
    let answer = JudgeAnswer { answer: "angry,2,look_away".into(), tokens: Some(vec![JudgeToken { piece: "angry,2,look_away".into(), logprob: -0.01 }]) };
    let judged = judge_read(bundle.clone(), JudgeFormat::V6, text.clone(), "love,2,wave".into(), Some(unsure.clone()), Some(answer)).unwrap();
    let labels: serde_json::Value = serde_json::from_str(judged.labels_json.as_ref().unwrap()).unwrap();
    assert_eq!((labels["beats"][0]["face"].as_str(), cue(&judged).as_str()), (Some("angry"), "look_away"));
    // an angry fist is rated wrong: none
    let fist = JudgeAnswer { answer: "angry,2,fist".into(), tokens: Some(vec![JudgeToken { piece: "angry,2,fist".into(), logprob: -0.01 }]) };
    assert_eq!(cue(&judge_read(bundle.clone(), JudgeFormat::V6, text.clone(), "love,2,wave".into(), Some(unsure), Some(fist)).unwrap()), "none");
    // an answer that cannot be read asks nothing more, and is no throw; an answer alone too long is the app's fault
    assert!(judge_alone_request(bundle.clone(), JudgeFormat::V6, text.clone(), context(), "joy,²".into(), None).unwrap().is_none());
    let long = JudgeAnswer { answer: "joy,2\n".repeat(1000), tokens: None };
    assert!(matches!(judge_read(bundle, JudgeFormat::V6, text, "joy,2".into(), None, Some(long)), Err(MobileError::Refused(_))));
}
