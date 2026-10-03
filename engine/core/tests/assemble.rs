// engine/core/tests/assemble.rs
mod common;
use avatar_engine::{assemble, Bundle};
use common::selection;

#[test]
fn every_test_combination_stacks_as_the_python_assembly() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring"] {
        let combo = common::combo(id);
        let scene = assemble(&bundle, &selection(&combo));
        let want: Vec<String> = combo["order"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().into()).collect();
        assert_eq!(scene.order_names(), want, "{id}");
        assert_eq!(scene.motion_type, combo["motionType"].as_str().unwrap(), "{id}");
        assert!(scene.missing.is_empty(), "{id}: {:?}", scene.missing);
    }
}

#[test]
fn the_palette_paints_the_paths_as_the_python_assembly() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring"] {
        let combo = common::combo(id);
        let scene = assemble(&bundle, &selection(&combo));
        let want = combo["package"]["layers"].as_array().unwrap();
        assert_eq!(scene.layers.len(), want.len(), "{id}");
        for (layer, w) in scene.layers.iter().zip(want) {
            let wps = w["paths"].as_array().unwrap();
            assert_eq!(layer.spec.paths.len(), wps.len(), "{id} {}", layer.spec.name);
            for (p, wp) in layer.spec.paths.iter().zip(wps) {
                if let (Some(fill), Some(wf)) = (p.fill, wp["fill"].as_array()) {
                    for (a, b) in fill.iter().zip(wf) {
                        assert!((a - b.as_f64().unwrap() as f32).abs() < 1e-3, "{id} {}: {fill:?} {wf:?}", layer.spec.name);
                    }
                }
                assert_eq!(p.role.as_deref(), wp["role"].as_str(), "{id} {}", layer.spec.name);
            }
        }
    }
}

#[test]
fn an_item_not_in_the_bundle_is_missing_and_the_rest_assembled() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut sel = selection(&common::combo("basic"));
    sel.insert("headwear".into(), "headwear999".into());
    let scene = assemble(&bundle, &sel);
    assert!(!scene.layers.is_empty());
    // an id the catalog does not have is not worn at all (Catalog.selected_items); one it has but the bundle not:
    sel.insert("headwear".into(), "headwear001".into());
    let scene = assemble(&bundle, &sel);
    assert_eq!(scene.missing, vec!["headwear/headwear001".to_string()]);
}
