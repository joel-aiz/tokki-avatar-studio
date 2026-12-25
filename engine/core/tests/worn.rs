//! An outfit of parts v2 worn (worn.rs) against the 리깅 테스트 page: its motions as the page draws them on the same avatar,
//! and an acting on it.
mod common;
use avatar_engine::{performance::Performance, AvatarEngine, Bundle, V2Kit, WornBody};
use common::{background, files_of, off, out_dir, selection};
use std::sync::Arc;

// Measured: 0.0034 (the hand's heart, which the page draws under the hat and the engine, as on a body of parts v1, over
// it), and 0.0064 where confetti falls (the page draws it behind the head, the engine in front as v1's).
const MAX_OFF: f64 = 0.004;
// (and of a barbell half gone: the engine fades each shape, the page the whole, so the bar shows through the plates)
const MAX_OFF_CONFETTI: f64 = 0.007;

fn body(case: &str) -> Arc<WornBody> {
    let path = out_dir().join(format!("worn/{case}.json"));
    Arc::new(WornBody::from_json(&std::fs::read(path).expect("no fixtures: run engine/scripts/fixtures.sh")).unwrap())
}

/// The same clothes put on the kit, bent by the engine itself.
fn rigged(kit: &Arc<V2Kit>, items: &[&str]) -> Arc<WornBody> {
    let files: Vec<Vec<u8>> = items.iter().map(|id| std::fs::read(out_dir().join(format!("worn/v2/items/{id}.json"))).unwrap()).collect();
    Arc::new(WornBody::wearing(kit, &files.iter().map(|f| &f[..]).collect::<Vec<_>>()).unwrap())
}
fn kit() -> Arc<V2Kit> {
    Arc::new(V2Kit::from_json(&std::fs::read(out_dir().join("worn/v2/kit.json")).expect("no fixtures: run engine/scripts/fixtures.sh")).unwrap())
}

#[test]
fn a_worn_bodys_motions_are_the_pages() {
    // (with the things carried, not among the fixture bundle's: the pictures' own)
    let (mut files, more) = (files_of(out_dir().join("bundle")), files_of(out_dir().join("worn/carried")));
    let [mut manifest, theirs] = [&files, &more].map(|f| serde_json::from_slice::<serde_json::Value>(&f["manifest.json"]).unwrap());
    for (k, v) in theirs["items"].as_object().unwrap() { manifest["items"][k] = v.clone() }
    files.extend(more.into_iter().filter(|(name, _)| name.starts_with("items/")));
    files.insert("manifest.json".into(), manifest.to_string().into_bytes());
    let bundle = Bundle::from_files(&files).unwrap();
    let picks: Vec<serde_json::Value> = serde_json::from_slice(&std::fs::read(out_dir().join("worn/picks.json")).unwrap()).unwrap();
    let native = out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let kit = kit();
    let (mut worst, mut far) = ((0.0, String::new()), vec![]);
    for (p, live) in picks.iter().flat_map(|p| [(p, false), (p, true)]) {
        let [case, combo, motion] = ["case", "combo", "motion"].map(|k| p[k].as_str().unwrap());
        let (combo, frame) = (common::combo(combo), p["frame"].as_u64().unwrap());
        let mut worn = selection(&combo);
        worn.extend(p["carried"].as_object().unwrap().iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())));
        let mut engine = AvatarEngine::new(&bundle, &worn).unwrap();
        assert!(engine.missing().is_empty(), "{:?}", engine.missing());
        let items: Vec<&str> = p["items"].as_array().unwrap().iter().map(|i| i.as_str().unwrap()).collect();
        engine.wear(Some(if live { rigged(&kit, &items) } else { body(case) }));
        engine.play_motion(motion, 0.0, 0.0).unwrap();
        engine.seek(frame as f64 / 30.0);
        let name = format!("{case}__{motion}__{frame}");
        let rgba = engine.render(545, 763).to_vec();
        tiny_skia::Pixmap::from_vec(rgba.clone(), tiny_skia::IntSize::from_wh(545, 763).unwrap()).unwrap()
            .save_png(native.join(format!("worn__{name}{}.png", if live { "__live" } else { "" }))).unwrap();
        let reference = tiny_skia::Pixmap::load_png(out_dir().join(format!("worn/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        println!("{name}{}: {o:.5}", if live { " bent here" } else { "" });
        if o >= if motion == "auto_celebrate" || case == "barbell" && frame == 3 { MAX_OFF_CONFETTI } else { MAX_OFF } { far.push(format!("{name} {live} {o:.5}")) }
        if o > worst.0 {
            worst = (o, name);
        }
    }
    println!("worst {:.5} at {}", worst.0, worst.1);
    assert!(far.is_empty(), "{far:?}");
}

fn plan(name: &str) -> Arc<Performance> {
    Arc::new(Performance::from_json(&std::fs::read(out_dir().join(format!("performances/{name}.json"))).unwrap()).unwrap())
}

/// Share of the pixels that change by more than 40 in a channel between two frames.
fn change(a: &[u8], b: &[u8]) -> f64 {
    a.chunks(4).zip(b.chunks(4)).filter(|(p, q)| (0..3).any(|j| p[j].abs_diff(q[j]) > 40)).count() as f64 / (a.len() / 4) as f64
}

#[test]
fn an_acting_goes_on_a_worn_body_and_what_cuts_a_gesture_does_not_jump() {
    goes_on(body("plain"), &["auto_think", "st_wave"]);
}
#[test]
fn an_acting_goes_on_clothes_the_engine_bends() {
    let kit = kit();
    let body = rigged(&kit, &["top/top001", "bottom/bottom001"]);
    let names = body.motion_names();
    goes_on(body, &names.iter().map(String::as_str).collect::<Vec<_>>());
}
fn goes_on(body: Arc<WornBody>, names: &[&str]) {
    let bundle = Bundle::from_files(&files_of(out_dir().join("bundle"))).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("wind"))).unwrap();
    let own = engine.motion_names();
    engine.wear(Some(body));
    assert_eq!(engine.motion_names(), names);
    let bundles = own.iter().find(|n| !names.contains(&n.as_str())).unwrap();
    assert!(engine.play_motion(bundles, 0.0, 0.0).is_err() && !engine.playing());
    // a wave at 3.7 s; another plan is taken up in the middle of it, a fixed motion in the middle of that plan's own
    let (first, second) = (plan("effects__other"), plan("greeting__me"));
    let (cut, cut_again) = (4.6, 11.2);
    engine.play(first).unwrap();
    let mut frames: Vec<Vec<u8>> = Vec::new();
    let (mut swapped, mut fixed) = (false, false);
    for k in 90..460 {
        let t = k as f64 / 30.0;
        engine.seek(t);
        if t >= cut && !swapped {
            engine.play_blended(second.clone(), 0.2).unwrap();
            swapped = true;
        }
        if t >= cut_again && !fixed {
            engine.play_motion("auto_think", t, 0.2).unwrap();
            fixed = true;
        }
        frames.push(engine.render(273, 382).to_vec());
    }
    // (over by 14.9 s: up to 20 frames of letting go of the wave, then its 3 s)
    assert!(!engine.playing());
    assert_eq!(engine.motion_duration("auto_think"), Some(3.0));
    // the hand is up beside the face at 4.1 s and was not at 3.6 s
    let raised = |t: f64| { let f = &frames[(t * 30.0) as usize - 90]; (190..215).flat_map(|y| (160..200).map(move |x| (y * 273 + x) * 4)).map(|i| f[i..i + 3].to_vec()).collect::<Vec<_>>() };
    let moved = raised(3.6).iter().zip(raised(4.1)).filter(|(p, q)| (0..3).any(|j| p[j].abs_diff(q[j]) > 40)).count();
    assert!(moved > 100, "the body does not wave: {moved} px");
    // a jump is one frame that changes far more than those beside it
    let changes: Vec<f64> = frames.windows(2).map(|w| change(&w[0], &w[1])).collect();
    for (k, w) in changes.windows(3).enumerate() {
        assert!(w[1] < 0.005 + 2.0 * w[0].max(w[2]), "a jump at {:.2} s: {w:?}", (k + 92) as f64 / 30.0);
    }
    // taken off: the avatar as it was
    engine.wear(None);
    assert_eq!(engine.motion_names(), own);
    let bare = AvatarEngine::new(&bundle, &selection(&common::combo("wind"))).unwrap().render(273, 382).to_vec();
    assert!(engine.render(273, 382) == &bare[..]);
}
