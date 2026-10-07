mod common;
use avatar_engine::{AvatarEngine, Bundle};
use common::{apply_pose, background, off, selection};

// Measured: the worst pose is 0.00126 (gloves fold_left), so the planned 0.003 bound was kept.
const MAX_OFF: f64 = 0.003;

#[test]
fn every_pose_draws_the_prototypes_picture() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let poses = common::poses();
    let native = common::out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let mut worst = (0.0, String::new());
    let mut ms = Vec::new();
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring"] {
        let combo = common::combo(id);
        for (name, pose) in poses.as_object().unwrap() {
            let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
            apply_pose(&mut engine, pose);
            let [w, h] = [545u32, 763u32];
            let bg = background(&combo);
            let t0 = std::time::Instant::now();
            let rgba = engine.render(w, h).to_vec();
            ms.push(t0.elapsed().as_secs_f64() * 1000.0);
            std::fs::write(native.join(format!("{id}__{name}.rgba")), &rgba).unwrap();
            let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{id}__{name}.png"))).unwrap();
            let o = off(&rgba, &reference, bg);
            println!("{id} {name}: {o:.5}");
            if o > worst.0 {
                worst = (o, format!("{id} {name}"));
            }
        }
    }
    println!("render ms: mean {:.1}, max {:.1}", ms.iter().sum::<f64>() / ms.len() as f64, ms.iter().cloned().fold(0.0, f64::max));
    println!("worst {:.5} at {}", worst.0, worst.1);
    assert!(worst.0 < MAX_OFF, "worst {:.5} at {}", worst.0, worst.1);
}

#[test]
fn a_tiny_or_odd_canvas_is_drawn_without_a_panic() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let combo = common::combo("basic");
    let bg = background(&combo);
    let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
    assert!(engine.render(0, 0).is_empty());
    assert_eq!(engine.render(1, 1).len(), 4);
    let wide = engine.render(400, 100).to_vec(); // the avatar in the middle, the background either side
    assert_eq!(&wide[0..3], &bg);
    assert_eq!(&wide[(400 * 50 + 399) * 4..(400 * 50 + 399) * 4 + 3], &bg);
}

#[test]
fn an_oversized_canvas_gives_nothing_and_the_next_render_still_works() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    assert!(engine.render(u32::MAX, 2).is_empty());
    assert!(engine.render(2, u32::MAX).is_empty());
    assert_eq!(engine.render(8, 8).len(), 8 * 8 * 4);
}

#[test]
fn a_frame_drawn_into_the_callers_buffer_is_the_engines_own() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.set_feeling("joy", 0.8).unwrap();
    engine.snap();
    let own = engine.render(200, 280).to_vec();
    let mut buf = vec![0u8; 200 * 280 * 4];
    assert!(engine.render_into(&mut buf, 200, 280));
    assert_eq!(buf, own);
}

#[test]
fn a_buffer_of_the_wrong_size_is_left_as_it_was() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    for (len, w, h) in [(8 * 8 * 4 - 1, 8, 8), (8 * 8 * 4 + 4, 8, 8), (0, 0, 0), (16, 0, 4), (16, u32::MAX, u32::MAX)] {
        let mut buf = vec![7u8; len];
        assert!(!engine.render_into(&mut buf, w, h), "{len} {w}x{h}");
        assert!(buf.iter().all(|&b| b == 7), "{len} {w}x{h}");
    }
}
