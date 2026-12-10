mod common;
use avatar_engine::{AvatarEngine, Bundle, EngineError, FORMAT_VERSION};

#[test]
fn a_bundle_reads_its_items_and_follows_aliases() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    assert_eq!(bundle.manifest.format_version, FORMAT_VERSION);
    let top = bundle.pack("top/top003").expect("top003");
    assert!(!top.layers.is_empty() && !top.bones.is_empty());
    let coloring = common::combo("coloring");
    let face = coloring["selection"]["faceexpression"].as_str().unwrap();
    assert!(bundle.pack(&format!("faceexpression/{face}")).is_some()); // (an alias of the basic face)
    assert!(bundle.shared.face.expressions.contains_key("joy"));
}

#[test]
fn another_format_version_is_refused() {
    let mut files = common::bundle_files();
    let mut manifest: serde_json::Value = serde_json::from_slice(&files["manifest.json"]).unwrap();
    manifest["formatVersion"] = 5.into();
    files.insert("manifest.json".into(), serde_json::to_vec(&manifest).unwrap());
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::UnsupportedVersion(5))));
    manifest["formatVersion"] = 2.into();
    files.insert("manifest.json".into(), serde_json::to_vec(&manifest).unwrap());
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::UnsupportedVersion(2))));
    assert_eq!(FORMAT_VERSION, 4);
}

#[test]
fn a_format_4_bundle_has_its_motions() {
    let files = common::bundle_files();
    let bundle = Bundle::from_files(&files).unwrap();
    let manifest: serde_json::Value = serde_json::from_slice(&files["manifest.json"]).unwrap();
    let mut listed: Vec<String> = manifest["motions"].as_object().unwrap().keys().cloned().collect();
    listed.sort();
    assert_eq!(bundle.motion_names(), listed);
    let smile = bundle.motion("smile").expect("smile");
    assert_eq!(smile.frames as u64, manifest["motions"]["smile"]["frames"].as_u64().unwrap());
    assert_eq!(smile.types.len(), smile.types.values().count());
    assert!(smile.types.values().all(|&i| i < smile.clips.len()));
}

#[test]
fn a_format_3_bundle_is_still_read_without_motions() {
    let mut files = common::bundle_files();
    edit(&mut files, "manifest.json", |m| {
        m["formatVersion"] = 3.into();
        m.as_object_mut().unwrap().remove("motions");
    });
    files.retain(|name, _| !name.starts_with("motions/"));
    let bundle = Bundle::from_files(&files).expect("a format 3 bundle loads");
    assert!(bundle.motion_names().is_empty() && bundle.motion("smile").is_none());
}

#[test]
fn a_motion_whose_file_is_missing_is_left_out() {
    let mut files = common::bundle_files();
    files.remove("motions/cry.json");
    let bundle = Bundle::from_files(&files).expect("the bundle loads");
    let names = bundle.motion_names();
    // (the code's 37 and the test designer motion, cry left out)
    assert!(!names.iter().any(|n| n == "cry") && names.len() == 37, "{names:?}");
}

#[test]
fn a_motion_clip_of_the_wrong_length_is_refused() {
    let mut files = common::bundle_files();
    edit(&mut files, "motions/smile.json", |m| {
        let bones = m["clips"][0]["bones"].as_object_mut().unwrap();
        let first = bones.keys().next().unwrap().clone();
        bones[&first].as_array_mut().unwrap().pop();
    });
    assert!(is_format(Bundle::from_files(&files)));
    let mut files = common::bundle_files();
    edit(&mut files, "motions/smile.json", |m| { m["types"]["human"] = 99.into(); });
    assert!(is_format(Bundle::from_files(&files)));
}

#[test]
fn a_bundle_without_face_fade_still_plays_motions() {
    let mut files = common::bundle_files();
    edit(&mut files, "manifest.json", |m| { m.as_object_mut().unwrap().remove("faceFade"); });
    let bundle = Bundle::from_files(&files).expect("a format 4 bundle of stage 1 loads");
    let mut e = AvatarEngine::new(&bundle, &common::selection(&common::combo("mask"))).unwrap();
    e.play_motion("smile", 0.0, 0.0).unwrap();
    e.seek(1.0);
    assert!(e.controls().item_opacity.is_empty());
}

#[test]
fn a_motion_without_the_human_clip_is_refused() {
    // no clip at all: the engine would read clips[0] for every type and panic
    let mut files = common::bundle_files();
    edit(&mut files, "motions/smile.json", |m| { m["types"] = serde_json::json!({}); m["clips"] = serde_json::json!([]); });
    assert!(is_format(Bundle::from_files(&files)));
    // a type the motion has not plays the human clip, so it must be there
    let mut files = common::bundle_files();
    edit(&mut files, "motions/smile.json", |m| { m["types"].as_object_mut().unwrap().remove("human"); });
    assert!(is_format(Bundle::from_files(&files)));
}

#[test]
fn the_engines_of_a_bundle_share_its_data() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let selection = common::selection(&common::combo("basic"));
    let a = AvatarEngine::new(&bundle, &selection).unwrap();
    let b = AvatarEngine::new(&bundle, &selection).unwrap();
    assert!(std::sync::Arc::ptr_eq(a.shared(), b.shared()));
    assert!(std::sync::Arc::ptr_eq(a.shared(), &bundle.shared));
}

#[test]
fn the_rules_are_read_with_their_order_and_shapes() {
    let rules = &Bundle::from_files(&common::bundle_files()).unwrap().shared.rules;
    assert_eq!(rules.fps, 30);
    assert_eq!(rules.keywords.iter().next().map(|(k, _)| k.as_str()), Some("laugh"));
    assert_eq!(rules.behaviors.iter().next().map(|(k, _)| k.as_str()), Some("neutral"));
    assert_eq!(rules.behaviors.get("neutral").unwrap().blink_every, [2.5, 5.0]);
    assert!(rules.behaviors.get("sad").unwrap().look_to.is_some() && rules.behaviors.get("neutral").unwrap().look_to.is_none());
    assert_eq!(rules.pause.get('\n'), Some(&0.4));
    assert_eq!(rules.shield.get('.'), Some(&'\u{e000}'));
    assert_eq!(rules.unshield.get_char('\u{e000}'), Some(&'.'));
    assert_eq!(rules.wide_ends.get_char('？'), Some(&'?'));
    assert_eq!(rules.emoji_levels.get(3), Some(&1.0));
    assert_eq!(rules.emoji.get("😂").map(|e| (e.face.as_str(), e.act.as_str(), e.level)), Some(("joy", "laugh", 2)));
    assert!(rules.join.iter().any(|j| j.face == "joy" && j.act == "laugh" && j.feeling == "laugh"));
    assert_eq!(rules.recipes.faces.get("touched").unwrap().gesture.as_ref().map(|g| g.0.as_str()), Some("chest"));
    assert_eq!(rules.interjections.get("아오").map(|e| (e.face.as_str(), e.act.as_str(), e.level)), Some(("angry", "none", 2)));
    assert_eq!(rules.whole_from.get("surprised"), Some(&1.0));
    assert_eq!(rules.gesture_info.get("wave").map(|g| g.frames), Some(60));
    assert_eq!(rules.raspberry_times.in_, 0.25);
    assert_eq!((rules.choseong.chars().next(), rules.vowels.chars().last(), rules.jongseong[1].as_str()), (Some('ㄱ'), Some('ㅣ'), "ㄱ"));
}

#[test]
fn rules_that_are_missing_or_broken_are_a_format_error() {
    let rules_edit = |f: &dyn Fn(&mut serde_json::Value)| {
        let mut files = common::bundle_files();
        edit(&mut files, "shared.json", |s| f(&mut s["rules"]));
        Bundle::from_files(&files)
    };
    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| { s.as_object_mut().unwrap().remove("rules"); });
    assert!(is_format(Bundle::from_files(&files)));
    assert!(is_format(rules_edit(&|r| { r.as_object_mut().unwrap().remove("FPS"); })));
    assert!(is_format(rules_edit(&|r| { r["FPS"] = "thirty".into(); })));
    assert!(is_format(rules_edit(&|r| { r["FPS"] = 0.into(); })));
    assert!(is_format(rules_edit(&|r| { r["LEVEL_FULL"] = 0.0.into(); })));
    assert!(is_format(rules_edit(&|r| { r.as_object_mut().unwrap().remove("INTERRUPT_BLEND"); })));
    assert!(is_format(rules_edit(&|r| { r["INTERRUPT_BLEND"] = 0.0.into(); })));
    assert!(is_format(rules_edit(&|r| { r["INTERRUPT_BLEND"] = 10.5.into(); })));
    assert!(is_format(rules_edit(&|r| { r["BEHAVIORS"]["calm"]["blink_every"] = serde_json::json!([5.0, 3.0]); })));
    assert!(is_format(rules_edit(&|r| { r["ALIVE_PERIOD"] = serde_json::json!([5.5, 2.6]); })));
    assert!(is_format(rules_edit(&|r| { r["BOW"] = serde_json::json!([[0.5, 0.0], [0.1, 1.0]]); })));
    assert!(is_format(rules_edit(&|r| { r["LADDER_SPAN"] = serde_json::json!([0.5, 0.5]); })));
    assert!(is_format(rules_edit(&|r| { r["BOW"] = serde_json::json!([[0.0, 0.0], [0.4, 1.2], [0.4, 1.0]]); })));
    assert!(is_format(rules_edit(&|r| { r["BEHAVIORS"].as_object_mut().unwrap().remove("neutral"); })));
    // a feeling, a gesture, a mark the bundle does not have
    assert!(is_format(rules_edit(&|r| { r["LADDER"]["joy"] = "nowhere".into(); })));
    assert!(is_format(rules_edit(&|r| { r["GESTURE_FACES"]["nowhere"] = serde_json::json!(["joy", 0.3]); })));
    assert!(is_format(rules_edit(&|r| { r["MARK_AFTER"] = serde_json::json!(["nowhere"]); })));
    assert!(is_format(rules_edit(&|r| { r["RECIPES"]["faces"]["joy"]["gesture"] = serde_json::json!(["nowhere", 0.9]); })));
    assert!(is_format(rules_edit(&|r| { r["gestureInfo"].as_object_mut().unwrap().remove("wave"); })));
    assert!(is_format(rules_edit(&|r| { r["PAUSE"]["too long"] = 0.1.into(); })));
    // what a line's text is read with: the letters a Hangul syllable is counted into, an emoji's level and emotion
    assert!(is_format(rules_edit(&|r| { r["CHOSEONG"] = "ㄱㄴㄷ".into(); })));
    assert!(is_format(rules_edit(&|r| { r["JONGSEONG"].as_array_mut().unwrap().pop(); })));
    assert!(is_format(rules_edit(&|r| { r["EMOJI_LEVELS"].as_object_mut().unwrap().remove("3"); })));
    assert!(is_format(rules_edit(&|r| { r["JOIN"].as_array_mut().unwrap().retain(|j| j[0] != serde_json::json!(["love", "none"])); })));
    // what a line's plan is made with: a feeling's face and act, the frames a gesture's face is on, the heart's gesture,
    // the regions a stressed word lags by, the place of a hidden feeling's flicker, a comma's pause
    assert!(is_format(rules_edit(&|r| { r["SPLIT"].as_object_mut().unwrap().remove("joy"); })));
    assert!(is_format(rules_edit(&|r| { r["gestureInfo"]["celebrate"]["faceSpan"] = serde_json::Value::Null; })));
    assert!(is_format(rules_edit(&|r| { r["gestureInfo"]["dizzy"]["faceSpan"] = serde_json::Value::Null; })));
    assert!(is_format(rules_edit(&|r| { r["GESTURE_AGREE"].as_object_mut().unwrap().remove("thanks"); })));
    assert!(is_format(rules_edit(&|r| { r["REGION_LAG"].as_object_mut().unwrap().remove("cheeks"); })));
    assert!(is_format(rules_edit(&|r| { r["MICRO_AT"] = 1.0.into(); })));
    assert!(is_format(rules_edit(&|r| { r["PAUSE"].as_object_mut().unwrap().remove(","); })));
    // a chat's two avatars and the side each looks to
    assert!(is_format(rules_edit(&|r| { r["CHAT_SIDES"].as_object_mut().unwrap().remove("other"); })));
    assert!(is_format(rules_edit(&|r| { r.as_object_mut().unwrap().remove("CHAT_LOOK"); })));
    let message = match rules_edit(&|r| { r["LEVEL_FULL"] = 0.0.into(); }) {
        Err(EngineError::Format(m)) => m,
        _ => panic!("not a format error"),
    };
    assert!(message.contains("LEVEL_FULL"), "{message}");
}

fn edit(files: &mut std::collections::HashMap<String, Vec<u8>>, name: &str, f: impl FnOnce(&mut serde_json::Value)) {
    let mut v: serde_json::Value = serde_json::from_slice(&files[name]).unwrap();
    f(&mut v);
    files.insert(name.into(), serde_json::to_vec(&v).unwrap());
}

fn is_format(r: Result<Bundle, EngineError>) -> bool { matches!(r, Err(EngineError::Format(_))) }

#[test]
fn an_item_without_its_file_is_listed_missing_and_the_rest_is_drawn() {
    let mut files = common::bundle_files();
    files.remove("items/top/top003.json");
    let bundle = Bundle::from_files(&files).expect("the bundle loads");
    let mut selection = common::selection(&common::combo("basic"));
    selection.insert("top".into(), "top003".into());
    let mut engine = AvatarEngine::new(&bundle, &selection).unwrap();
    assert_eq!(engine.missing(), ["top/top003"]);
    assert_eq!(engine.render(64, 64).len(), 64 * 64 * 4);
}

#[test]
fn a_malformed_bundle_is_a_format_error() {
    let mut files = common::bundle_files();
    files.insert("shared.json".into(), b"{not json".to_vec());
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "catalog.json", |c| { c.as_object_mut().unwrap().remove("slots"); });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| { s.as_object_mut().unwrap().remove("face"); });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| { s["face"].as_object_mut().unwrap().remove("lookHead"); });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| { s["joints"]["knee"].as_object_mut().unwrap().remove("R"); });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "items/top/top003.json", |p| {
        let bones = p["bones"].as_object_mut().unwrap();
        let names: Vec<String> = bones.keys().take(2).cloned().collect();
        bones.get_mut(&names[0]).unwrap()["parent"] = names[1].clone().into();
        bones.get_mut(&names[1]).unwrap()["parent"] = names[0].clone().into();
    });
    assert!(is_format(Bundle::from_files(&files)));
}

#[test]
fn a_short_hex_color_is_drawn_without_a_panic() {
    let mut files = common::bundle_files();
    edit(&mut files, "catalog.json", |c| {
        for slot in c["slots"].as_object_mut().unwrap().values_mut() {
            for item in slot["items"].as_array_mut().into_iter().flatten() {
                if let Some(p) = item.get_mut("palette").and_then(|p| p.as_object_mut()) {
                    for v in p.values_mut() {
                        *v = "#fff".into();
                    }
                }
            }
        }
    });
    let bundle = Bundle::from_files(&files).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &common::selection(&common::combo("coloring"))).unwrap();
    assert_eq!(engine.render(64, 64).len(), 64 * 64 * 4);
}

#[test]
fn an_alias_to_a_source_not_in_the_manifest_is_missing() {
    let mut files = common::bundle_files();
    let combo = common::combo("coloring");
    let face = combo["selection"]["faceexpression"].as_str().unwrap().to_string();
    edit(&mut files, "manifest.json", |m| { m["aliases"][format!("faceexpression/{face}")] = "nowhere/none".into(); });
    let bundle = Bundle::from_files(&files).unwrap();
    assert!(bundle.pack(&format!("faceexpression/{face}")).is_none());
    let mut engine = AvatarEngine::new(&bundle, &common::selection(&combo)).unwrap();
    assert!(engine.missing().iter().any(|m| m == &format!("faceexpression/{face}")));
    assert_eq!(engine.render(64, 64).len(), 64 * 64 * 4);
}

#[test]
fn face_data_the_rules_cannot_read_is_a_format_error() {
    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| {
        s["face"]["channels"].as_array_mut().unwrap().retain(|c| c["name"] != "teary");
    });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| { s["face"]["channels"][0]["lo"] = 2.0.into(); });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| {
        let bones = s["face"]["expressions"].as_object_mut().unwrap().values_mut()
            .find_map(|e| e["face"]["bones"].as_object_mut().filter(|b| !b.is_empty())).unwrap();
        let first = bones.values_mut().next().unwrap();
        first.as_array_mut().unwrap().pop();
    });
    assert!(is_format(Bundle::from_files(&files)));

    let mut files = common::bundle_files();
    edit(&mut files, "shared.json", |s| {
        let e = s["face"]["expressions"].as_object_mut().unwrap();
        let joy = e["joy"].clone();
        e.insert("joy@eyes".into(), joy);
    });
    assert!(is_format(Bundle::from_files(&files)));
}

// ---------------------------------------------------------------- the bending hairs (hair/<item>.json)
#[test]
fn the_bundle_reads_the_bending_hairs() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    for item in ["hair001", "hair028"] {
        let h = &bundle.hairs[item];
        assert_eq!(h.item, item);
        assert!(h.layers.iter().all(|l| l.skinned), "{item}");
        assert!(h.chains.iter().any(|c| c.part == "front") && h.chains.iter().any(|c| c.part == "back"), "{item}");
        assert!(bundle.manifest.hair_settings.contains_key(item), "{item}");
    }
    assert_eq!(bundle.manifest.hair_rules.as_ref().unwrap().STEP, 0.25);
}

#[test]
fn a_hair_without_its_file_stands_as_drawn() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    assert!(!bundle.manifest.hair.is_empty() && bundle.hairs.is_empty());
    let scene = avatar_engine::assemble(&bundle, &common::selection(&common::combo("basic")));
    assert!(scene.hair.is_empty());
    assert!(scene.layers.iter().filter(|l| l.spec.name.ends_with("_hair")).all(|l| !l.spec.skinned));
}

#[test]
fn a_bundle_without_hair_bends_no_hair() {
    let mut files = common::bundle_files_with_hair();
    edit(&mut files, "manifest.json", |m| {
        let m = m.as_object_mut().unwrap();
        m.remove("hair");
        m.remove("hairSettings");
        m.remove("hairRules");
    });
    let bundle = Bundle::from_files(&files).unwrap();
    assert!(bundle.hairs.is_empty());
    let mut engine = AvatarEngine::new(&bundle, &common::selection(&common::combo("basic"))).unwrap();
    engine.play_motion("smile", 0.0, 0.0).unwrap();
    engine.seek(1.0);
    assert!(!engine.controls().bones.keys().any(|b| b.ends_with("_mid") || b.ends_with("_tip")));
}

#[test]
fn every_motion_clip_has_its_head_chain() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut moved = 0;
    for (name, m) in &bundle.motions {
        for c in &m.clips {
            // (a clip that turns the head carries it; one that leaves it at rest has nothing to carry)
            assert_eq!(c.head_chain.contains_key("head"), c.bones.contains_key("head"), "{name}");
            assert!(c.head_chain.values().all(|v| v.len() == 4 * (m.frames - 1) + 5), "{name}");
            moved += c.head_chain.len();
        }
    }
    assert!(moved > 30, "{moved}");
}

#[test]
fn a_head_chain_of_the_wrong_length_is_refused() {
    let mut files = common::bundle_files();
    edit(&mut files, "motions/smile.json", |m| { m["clips"][0]["headChain"]["head"].as_array_mut().unwrap().pop(); });
    assert!(is_format(Bundle::from_files(&files)));
}

/// Hair rules the spring cannot run on are refused as the face's are: a step or probe that is no whole part of a
/// frame, a swing, settle or flutter of 0 (they divide), a gust whose times do not go forward, a part without its
/// swing. A bundle with other rules that run is read, its head chains as long as those rules read.
#[test]
fn hair_rules_the_spring_cannot_run_on_are_a_format_error() {
    let broken: [(&str, fn(&mut serde_json::Value)); 8] = [
        ("a step over a frame", |r| r["STEP"] = 3.0.into()),
        ("no step", |r| r["STEP"] = 0.0.into()),
        ("a step no whole part of a frame", |r| r["STEP"] = 0.3.into()),
        ("a probe no whole number of steps", |r| r["PROBE"] = 0.3.into()),
        ("a swing of 0", |r| r["SWING"]["front"] = 0.0.into()),
        ("no settle", |r| r["SETTLE"] = 0.0.into()),
        ("a gust going back", |r| r["WIND_SPAN"] = serde_json::json!([0.1, 0.35, 0.3, 0.9])),
        ("a part without its swing", |r| { r["SWING"].as_object_mut().unwrap().remove("back"); }),
    ];
    for (what, change) in broken {
        let mut files = common::bundle_files_with_hair();
        edit(&mut files, "manifest.json", |m| change(&mut m["hairRules"]));
        assert!(is_format(Bundle::from_files(&files)), "{what}: read");
    }
    // (the head chains are as long as the rules read: a probe of a whole frame reads two steps more at each end)
    let mut files = common::bundle_files_with_hair();
    edit(&mut files, "manifest.json", |m| m["hairRules"]["PROBE"] = 1.0.into());
    assert!(is_format(Bundle::from_files(&files)), "head chains shorter than the rules read");
}
