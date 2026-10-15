//! The GPU through the mobile API (feature "gpu"): `cargo test -p avatar-ffi --features gpu`. Without the feature
//! the GPU is not there and says so; with it, a macOS CAMetalLayer stands in for the iOS app's.
use avatar_ffi::{AvatarBundle, AvatarEngine, GpuContext, MobileError};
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

fn engine() -> Arc<AvatarEngine> {
    let sel: HashMap<String, String> = [("faceexpression", "faceexpression001-01"), ("hair", "hair001"), ("top", "top003"), ("bottom", "bottom001")]
        .into_iter().map(|(a, b)| (a.into(), b.into())).collect();
    AvatarEngine::new(AvatarBundle::new(files()).unwrap(), sel).unwrap()
}

#[cfg(not(feature = "gpu"))]
#[test]
fn a_build_without_the_gpu_says_so_and_draws_on_the_cpu() {
    assert!(matches!(GpuContext::new(), Err(MobileError::Gpu(_))));
    assert_eq!(engine().render(10, 10).len(), 400);
}

#[cfg(all(feature = "gpu", target_os = "macos"))]
mod on_a_layer {
    use super::*;
    use avatar_ffi::GpuSurface;
    use objc2_core_foundation::CGSize;
    use objc2_quartz_core::CAMetalLayer;

    fn context() -> Option<Arc<GpuContext>> {
        match GpuContext::new() {
            Ok(c) => Some(c),
            Err(e) => {
                println!("skipped: {e}");
                None
            }
        }
    }

    #[test]
    fn an_avatar_is_drawn_on_a_metal_layer_frame_after_frame() {
        let Some(gpu) = context() else { return };
        println!("gpu: {}", gpu.info());
        let layer = CAMetalLayer::new();
        layer.setDrawableSize(CGSize::new(272.0, 381.0));
        let address = objc2::rc::Retained::as_ptr(&layer) as usize as u64;
        let surface = GpuSurface::new(gpu.clone(), address, 272, 381).unwrap();
        let engine = engine();
        engine.set_feeling("joy".into(), 0.8).unwrap();
        let mut shown = 0;
        let t0 = std::time::Instant::now();
        for k in 0..60 {
            engine.tick(1.0 / 60.0);
            if k == 30 {
                surface.resize(545, 763).unwrap(); // a layout: the drawable grew
                engine.set_transparent(true); // and the layer goes see-through with the engine
            }
            shown += surface.draw(engine.clone()).unwrap() as u32;
        }
        println!("{shown} of 60 frames shown, {:.2} ms a frame", t0.elapsed().as_secs_f64() * 1000.0 / 60.0);
        assert!(shown > 0);
        assert!(!layer.isOpaque(), "a transparent engine's layer is see-through");
        assert!(gpu.failure().is_none());
    }

    #[test]
    fn a_layer_the_gpu_cannot_use_and_a_size_it_cannot_draw_are_gpu_errors() {
        let Some(gpu) = context() else { return };
        assert!(matches!(GpuSurface::new(gpu.clone(), 0, 100, 100), Err(MobileError::Gpu(_))));
        let layer = CAMetalLayer::new();
        let address = objc2::rc::Retained::as_ptr(&layer) as usize as u64;
        assert!(matches!(GpuSurface::new(gpu.clone(), address, 0, 100), Err(MobileError::Gpu(_))));
        let surface = GpuSurface::new(gpu.clone(), address, 64, 64).unwrap();
        assert!(matches!(surface.resize(1 << 20, 64), Err(MobileError::Gpu(_))));
        assert!(surface.draw(engine()).is_ok(), "a refused size leaves the surface as it was");
        assert!(gpu.failure().is_none());
    }
}
