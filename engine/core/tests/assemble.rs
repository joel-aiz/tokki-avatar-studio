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

/// With the bundle's bending hairs, a combination stacks as the Python assembly with them (combos/<id>.json's
/// hairPackage): the same layers in the same order, the hair's skinned to its two bones a layer.
#[test]
fn the_assembly_with_hair_is_the_pipelines() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let mut bent = 0;
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring", "mask"] {
        let combo = common::combo(id);
        let Some(want) = combo.get("hairPackage") else { continue };
        let scene = assemble(&bundle, &selection(&combo));
        let names: Vec<String> = want["layers"].as_array().unwrap().iter()
            .map(|l| format!("{}:{}", l["itemIndex"], l["name"].as_str().unwrap())).collect();
        assert_eq!(scene.order_names(), names, "{id}");
        for (layer, w) in scene.layers.iter().zip(want["layers"].as_array().unwrap()) {
            assert_eq!(layer.spec.skinned, w["skinned"].as_bool().unwrap_or(false), "{id} {}", layer.spec.name);
            let skin: Vec<&str> = w["skinBones"].as_array().map(|a| a.iter().map(|b| b.as_str().unwrap()).collect()).unwrap_or_default();
            assert_eq!(layer.spec.skin_bones.iter().map(String::as_str).collect::<Vec<_>>(), skin, "{id} {}", layer.spec.name);
        }
        for (item, w) in scene.items.iter().zip(want["items"].as_array().unwrap()) {
            let mut got: Vec<&String> = item.bones.keys().collect();
            let mut wb: Vec<String> = w["bones"].as_object().unwrap().keys().cloned().collect();
            got.sort();
            wb.sort();
            assert_eq!(got.into_iter().cloned().collect::<Vec<_>>(), wb, "{id} {}", item.item);
        }
        assert!(!scene.hair.is_empty(), "{id}");
        bent += 1;
    }
    assert!(bent >= 2, "only {bent} combinations with a bending hair");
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
    // an id the catalog does not have is not worn, and the app is told
    sel.insert("headwear".into(), "headwear999".into());
    let scene = assemble(&bundle, &sel);
    assert!(!scene.layers.is_empty());
    assert_eq!(scene.missing, vec!["headwear/headwear999".to_string()]);
    // one the catalog has but the bundle not:
    sel.insert("headwear".into(), "headwear001".into());
    let scene = assemble(&bundle, &sel);
    assert_eq!(scene.missing, vec!["headwear/headwear001".to_string()]);
}

#[test]
fn an_empty_id_leaves_the_slot_bare_and_a_slot_left_out_wears_its_default() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let base = selection(&common::combo("basic"));
    let worn = assemble(&bundle, &base);
    // left out: the catalog's default (hair001, the same as the combination's)
    let mut left_out = base.clone();
    left_out.remove("hair");
    assert_eq!(assemble(&bundle, &left_out).order_names(), worn.order_names());
    // an empty id: no hair at all, and nothing is missing
    let mut bare = base.clone();
    bare.insert("hair".into(), String::new());
    let scene = assemble(&bundle, &bare);
    assert!(scene.missing.is_empty(), "{:?}", scene.missing);
    assert!(scene.layers.len() < worn.layers.len(), "the hair is still worn");
}

#[test]
fn an_id_or_a_slot_the_catalog_does_not_know_is_missing() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let base = selection(&common::combo("basic"));
    let mut sel = base.clone();
    sel.insert("headwear".into(), "headwear999".into());
    assert_eq!(assemble(&bundle, &sel).missing, vec!["headwear/headwear999".to_string()]);
    let mut sel = base.clone();
    sel.insert("nosuchslot".into(), "thing".into());
    assert_eq!(assemble(&bundle, &sel).missing, vec!["nosuchslot/thing".to_string()]);
    // a palette's color too
    let mut sel = base.clone();
    sel.insert("hair_palette".into(), "hair_color_999".into());
    assert_eq!(assemble(&bundle, &sel).missing, vec!["hair_palette/hair_color_999".to_string()]);
}
