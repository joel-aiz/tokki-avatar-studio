use avatar_ffi::{AvatarBundle, AvatarEngine, Performance, Side};
use std::collections::HashMap;
use std::path::PathBuf;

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
