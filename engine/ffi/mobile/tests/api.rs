use avatar_ffi::{AvatarBundle, AvatarEngine, Chat, MobileError, Performance, Side, Who};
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
