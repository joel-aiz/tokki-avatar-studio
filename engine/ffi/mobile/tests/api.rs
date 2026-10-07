use avatar_ffi::{AvatarBundle, AvatarEngine, Side};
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
