//! The GPU rasteriser (feature "gpu") against the prototype's pictures and the CPU's: `cargo test --features gpu`.
//! A machine without Metal or Vulkan skips these (it says so).
#![cfg(feature = "gpu")]
mod common;
use avatar_engine::gpu::Gpu;
use avatar_engine::{AvatarEngine, Bundle};
use common::{apply_pose, background, off, selection};

// The prototype's pictures: the CPU's bound (render.rs). Measured on the GPU (M3 Max, Metal): see the test's output.
const MAX_OFF: f64 = 0.003;
// The GPU's picture against the CPU's, pixel by pixel: the share of pixels a channel of which is more than 40 apart
// (edges drawn a little otherwise), and the largest gap of a channel anywhere.
const MAX_OFF_CPU: f64 = 0.003;

fn gpu() -> Option<Gpu> {
    match Gpu::new() {
        Ok(g) => Some(g),
        Err(e) => {
            println!("skipped: {e}");
            None
        }
    }
}

/// The share of pixels a channel of which differs by more than 40, and the largest difference.
fn apart(a: &[u8], b: &[u8]) -> (f64, u8) {
    let mut differ = 0usize;
    let mut most = 0u8;
    for (p, q) in a.chunks(4).zip(b.chunks(4)) {
        let d = (0..4).map(|j| p[j].abs_diff(q[j])).max().unwrap();
        most = most.max(d);
        differ += (d > 40) as usize;
    }
    (differ as f64 / (a.len() / 4) as f64, most)
}

#[test]
fn every_pose_draws_on_the_gpu_what_it_draws_on_the_cpu() {
    let Some(gpu) = gpu() else { return };
    println!("gpu: {}", gpu.info());
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let poses = common::poses();
    let out = common::out_dir().join("gpu");
    std::fs::create_dir_all(&out).unwrap();
    let (mut worst_ref, mut worst_cpu) = ((0.0, String::new()), (0.0, String::new()));
    let mut most = 0u8;
    let mut ms = Vec::new();
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring"] {
        let combo = common::combo(id);
        for (name, pose) in poses.as_object().unwrap() {
            let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
            apply_pose(&mut engine, pose);
            let [w, h] = [545u32, 763u32];
            let cpu = engine.render(w, h).to_vec();
            let t0 = std::time::Instant::now();
            let rgba = gpu.read(&engine.shapes(w, h), w, h).unwrap();
            ms.push(t0.elapsed().as_secs_f64() * 1000.0);
            tiny_skia::Pixmap::from_vec(rgba.clone(), tiny_skia::IntSize::from_wh(w, h).unwrap()).unwrap()
                .save_png(out.join(format!("{id}__{name}.png"))).unwrap();
            let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{id}__{name}.png"))).unwrap();
            let o = off(&rgba, &reference, background(&combo));
            let (c, m) = apart(&rgba, &cpu);
            println!("{id} {name}: reference {o:.5}, cpu {c:.5} (most {m})");
            most = most.max(m);
            if o > worst_ref.0 {
                worst_ref = (o, format!("{id} {name}"));
            }
            if c > worst_cpu.0 {
                worst_cpu = (c, format!("{id} {name}"));
            }
        }
    }
    println!("gpu read ms (with the copy back): mean {:.1}, max {:.1}", ms.iter().sum::<f64>() / ms.len() as f64, ms.iter().cloned().fold(0.0, f64::max));
    println!("worst against the reference {:.5} at {}; against the cpu {:.5} at {} (a channel at most {most} apart)", worst_ref.0, worst_ref.1, worst_cpu.0, worst_cpu.1);
    assert!(worst_ref.0 < MAX_OFF, "reference: worst {:.5} at {}", worst_ref.0, worst_ref.1);
    assert!(worst_cpu.0 < MAX_OFF_CPU, "cpu: worst {:.5} at {}", worst_cpu.0, worst_cpu.1);
}

/// The fixed motions' picked frames (motions/picks.json) on the GPU: as the prototype draws them, and as the CPU does.
#[test]
fn the_motion_picks_draw_on_the_gpu_what_they_draw_on_the_cpu() {
    let Some(gpu) = gpu() else { return };
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("motions/picks.json")).unwrap()).unwrap();
    let (mut worst_ref, mut worst_cpu, mut n) = ((0.0, String::new()), (0.0, String::new()), 0usize);
    for pick in picks.as_array().unwrap() {
        let (motion, id, frame) = (pick["motion"].as_str().unwrap(), pick["combo"].as_str().unwrap(), pick["frame"].as_u64().unwrap());
        let combo = common::combo(id);
        let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
        engine.play_motion(motion, 0.0, 0.0).unwrap();
        engine.seek(frame as f64 / 30.0);
        let [w, h] = [545u32, 763u32];
        let cpu = engine.render(w, h).to_vec();
        let rgba = gpu.read(&engine.shapes(w, h), w, h).unwrap();
        let name = format!("motion__{motion}__{id}__{frame}");
        let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        let (c, _) = apart(&rgba, &cpu);
        n += 1;
        if o > worst_ref.0 {
            worst_ref = (o, name.clone());
        }
        if c > worst_cpu.0 {
            worst_cpu = (c, name);
        }
    }
    println!("{n} motion frames: worst against the reference {:.5} at {}; against the cpu {:.5} at {}", worst_ref.0, worst_ref.1, worst_cpu.0, worst_cpu.1);
    assert!(n >= 12, "only {n} motion frames");
    assert!(worst_ref.0 < MAX_OFF, "reference: worst {:.5} at {}", worst_ref.0, worst_ref.1);
    assert!(worst_cpu.0 < MAX_OFF_CPU, "cpu: worst {:.5} at {}", worst_cpu.0, worst_cpu.1);
}

#[test]
fn a_transparent_frame_is_premultiplied_as_the_cpus() {
    let Some(gpu) = gpu() else { return };
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.set_transparent(true);
    let [w, h] = [545u32, 763u32];
    let cpu = engine.render(w, h).to_vec();
    let rgba = gpu.read(&engine.shapes(w, h), w, h).unwrap();
    assert_eq!(&rgba[0..4], &[0, 0, 0, 0], "the corner is clear");
    // premultiplied: no channel above the alpha
    assert!(rgba.chunks(4).all(|p| p[0] <= p[3] && p[1] <= p[3] && p[2] <= p[3]));
    let (c, m) = apart(&rgba, &cpu);
    println!("transparent: cpu {c:.5} (most {m})");
    assert!(c < MAX_OFF_CPU);
}

#[test]
fn a_size_the_gpu_cannot_draw_is_an_error_and_the_next_still_draws() {
    let Some(gpu) = gpu() else { return };
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    assert!(gpu.read(&engine.shapes(0, 10), 0, 10).is_err());
    assert!(gpu.read(&engine.shapes(1 << 20, 2), 1 << 20, 2).is_err());
    assert_eq!(gpu.read(&engine.shapes(8, 8), 8, 8).unwrap().len(), 8 * 8 * 4);
    assert!(gpu.failure().is_none());
}

/// The bending hair's picked frames (hair/picks.json) on the GPU: as the prototype draws them, and as the CPU does.
#[test]
fn every_hair_pick_draws_the_reference_on_the_gpu() {
    let Some(gpu) = gpu() else { return };
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("hair/picks.json")).unwrap()).unwrap();
    let (mut worst_ref, mut worst_cpu, mut n) = ((0.0, String::new()), (0.0, String::new()), 0usize);
    for pick in picks.as_array().unwrap() {
        let s = |k: &str| pick[k].as_str().unwrap();
        let (id, frame) = (s("combo"), pick["frame"].as_u64().unwrap());
        let combo = common::combo(id);
        let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
        let name = if s("kind") == "motion" {
            engine.play_motion(s("motion"), 0.0, 0.0).unwrap();
            format!("hair__motion__{}__{id}__{frame}", s("motion"))
        } else {
            let bytes = std::fs::read(common::out_dir().join(format!("performances/{}__{}.json", s("sample"), s("who")))).unwrap();
            engine.play(std::sync::Arc::new(avatar_engine::performance::Performance::from_json(&bytes).unwrap())).unwrap();
            format!("hair__acting__{}__{}__{id}__{frame}", s("sample"), s("who"))
        };
        engine.seek(frame as f64 / 30.0);
        let [w, h] = [545u32, 763u32];
        let cpu = engine.render(w, h).to_vec();
        let rgba = gpu.read(&engine.shapes(w, h), w, h).unwrap();
        let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        let (c, _) = apart(&rgba, &cpu);
        n += 1;
        if o > worst_ref.0 {
            worst_ref = (o, name.clone());
        }
        if c > worst_cpu.0 {
            worst_cpu = (c, name);
        }
    }
    println!("{n} hair frames: worst against the reference {:.5} at {}; against the cpu {:.5} at {}", worst_ref.0, worst_ref.1, worst_cpu.0, worst_cpu.1);
    assert_eq!(n, picks.as_array().unwrap().len(), "pictures compared");
    assert!(worst_ref.0 < MAX_OFF, "reference: worst {:.5} at {}", worst_ref.0, worst_ref.1);
    assert!(worst_cpu.0 < MAX_OFF_CPU, "cpu: worst {:.5} at {}", worst_cpu.0, worst_cpu.1);
}
