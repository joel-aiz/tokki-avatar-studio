#![allow(dead_code)]
use std::collections::HashMap;
use std::path::PathBuf;

pub fn out_dir() -> PathBuf {
    let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../fixtures/out");
    assert!(dir.join("bundle/manifest.json").exists(), "no fixtures: run engine/scripts/fixtures.sh");
    dir
}

/// The files of the bundle without its bending hairs (hair/): the hair stands as drawn, as the references made before
/// the hair bent (the acting and the motions are compared with them, unchanged), by its path in the bundle
/// ("manifest.json", "items/top/top003.json", ...).
pub fn bundle_files() -> HashMap<String, Vec<u8>> {
    let mut files = bundle_files_with_hair();
    files.retain(|name, _| !name.starts_with("hair/"));
    files
}

/// Every file of the bundle, its bending hairs too (the hair's own tests).
pub fn bundle_files_with_hair() -> HashMap<String, Vec<u8>> {
    files_of(out_dir().join("bundle"))
}

/// Every file under a bundle's folder, by its path in the bundle.
pub fn files_of(root: PathBuf) -> HashMap<String, Vec<u8>> {
    let mut files = HashMap::new();
    let mut stack = vec![root.clone()];
    while let Some(dir) = stack.pop() {
        for entry in std::fs::read_dir(dir).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                stack.push(path);
            } else {
                let name = path.strip_prefix(&root).unwrap().to_string_lossy().replace('\\', "/");
                files.insert(name, std::fs::read(&path).unwrap());
            }
        }
    }
    files
}

pub fn combo(id: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(out_dir().join(format!("combos/{id}.json"))).unwrap()).unwrap()
}

/// A reference file of the planner (engine/fixtures/out/planner/<name>): Python's answers.
pub fn planner(name: &str) -> serde_json::Value {
    let path = out_dir().join("planner").join(name);
    serde_json::from_slice(&std::fs::read(&path).unwrap_or_else(|_| panic!("no planner/{name}: run engine/scripts/fixtures.sh"))).unwrap()
}

/// The data every avatar shares, of the fixture bundle (its rules are the planner's).
pub fn shared() -> std::sync::Arc<avatar_engine::Shared> {
    avatar_engine::Bundle::from_files(&bundle_files()).unwrap().shared
}

// ---------------------------------------------------------------- two acting plans compared
/// How far a time or a value of a plan may be from the reference's.
pub const PLAN_TOLERANCE: f64 = 1e-9;

/// One place two plans differ: the time it is at (the first in time is the one to look into), the part of the plan
/// ("duration", "lines", "gestures", "marks", "effects", "alive", "plan", or a layer's name) and what differs.
pub struct PlanDifference {
    pub t: f64,
    pub part: String,
    pub what: String,
}

/// What a comparison of two plans went over: keys of the layers' base tracks, gesture tracks (pulses) and their keys,
/// and the greatest difference of a key's time or value among those within the tolerance.
#[derive(Debug, Default, Clone, Copy)]
pub struct PlanCount {
    pub keys: usize,
    pub pulses: usize,
    pub pulse_keys: usize,
    pub worst: f64,
}

impl PlanCount {
    pub fn add(&mut self, other: PlanCount) {
        *self = PlanCount { keys: self.keys + other.keys, pulses: self.pulses + other.pulses, pulse_keys: self.pulse_keys + other.pulse_keys,
                            worst: self.worst.max(other.worst) };
    }
}

fn pair(key: &serde_json::Value) -> (f64, f64) {
    (key[0].as_f64().expect("a key's time"), key[1].as_f64().expect("a key's value"))
}

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() <= PLAN_TOLERANCE
}

/// The first key two tracks ([[t, v], ...]) differ at: (its time, what differs), a key only one has among them.
fn track_difference(got: &serde_json::Value, want: &serde_json::Value, worst: &mut f64) -> Option<(f64, String)> {
    let (got, want) = (got.as_array().expect("a track"), want.as_array().expect("a track"));
    for i in 0..got.len().max(want.len()) {
        match (got.get(i).map(pair), want.get(i).map(pair)) {
            (Some(g), Some(w)) if near(g.0, w.0) && near(g.1, w.1) => *worst = worst.max((g.0 - w.0).abs()).max((g.1 - w.1).abs()),
            (Some(g), Some(w)) => return Some((g.0.min(w.0), format!("key {i}: {g:?}, the reference {w:?}"))),
            (Some(g), None) => return Some((g.0, format!("key {i}: {g:?}, the reference has {} keys", want.len()))),
            (None, Some(w)) => return Some((w.0, format!("key {i}: none of {} keys, the reference {w:?}", got.len()))),
            (None, None) => {}
        }
    }
    None
}

/// The time of the first key of a channel's keys or gestures (to place a channel only one plan has).
fn first_time(tracks: &serde_json::Value) -> f64 {
    fn least(v: &serde_json::Value) -> f64 {
        match v.as_array() {
            Some(items) if items.len() == 2 && items[0].is_number() && items[1].is_number() => items[0].as_f64().unwrap(),
            Some(items) => items.iter().map(least).fold(f64::INFINITY, f64::min),
            None => f64::INFINITY,
        }
    }
    least(tracks)
}

/// A list of clips or lines ([{start | t0, ...}]) compared item by item: numbers within the tolerance, the rest equal.
fn list_differences(part: &str, got: &serde_json::Value, want: &serde_json::Value, time_key: &str, out: &mut Vec<PlanDifference>) {
    let empty = Vec::new();
    let (got, want) = (got.as_array().unwrap_or(&empty), want.as_array().unwrap_or(&empty));
    let time = |item: &serde_json::Value| item.get(time_key).and_then(|t| t.as_f64()).unwrap_or(f64::INFINITY);
    fn same(a: &serde_json::Value, b: &serde_json::Value) -> bool {
        match (a, b) {
            (serde_json::Value::Number(a), serde_json::Value::Number(b)) => near(a.as_f64().unwrap(), b.as_f64().unwrap()),
            (serde_json::Value::Array(a), serde_json::Value::Array(b)) => a.len() == b.len() && a.iter().zip(b).all(|(a, b)| same(a, b)),
            (serde_json::Value::Object(a), serde_json::Value::Object(b)) => a.len() == b.len() && a.iter().all(|(k, v)| b.get(k).is_some_and(|w| same(v, w))),
            _ => a == b,
        }
    }
    for i in 0..got.len().max(want.len()) {
        match (got.get(i), want.get(i)) {
            (Some(g), Some(w)) if same(g, w) => {}
            (Some(g), Some(w)) => {
                // (what differs inside it, key by key, when it is an object)
                let inside = g.as_object().zip(w.as_object()).map(|(g, w)| {
                    g.keys().chain(w.keys()).filter(|k| !g.get(*k).zip(w.get(*k)).is_some_and(|(a, b)| same(a, b)))
                        .map(|k| format!("{k}: {} / {}", g.get(k).unwrap_or(&serde_json::Value::Null), w.get(k).unwrap_or(&serde_json::Value::Null)))
                        .collect::<std::collections::BTreeSet<_>>().into_iter().collect::<Vec<_>>().join("; ")
                });
                let what = inside.unwrap_or_else(|| format!("{g} / {w}"));
                out.push(PlanDifference { t: time(g).min(time(w)), part: part.into(), what: format!("{part} {i} (got / reference): {what}") });
            }
            (Some(g), None) => out.push(PlanDifference { t: time(g), part: part.into(), what: format!("{part} {i}: {g}, the reference has {}", want.len()) }),
            (None, Some(w)) => out.push(PlanDifference { t: time(w), part: part.into(), what: format!("{part} {i}: none of {}, the reference {w}", got.len()) }),
            (None, None) => {}
        }
    }
}

/// Every place two plans (Performance::to_json, engine_bundle.performance_json) differ: times and values within
/// PLAN_TOLERANCE, the structure exact (layers, channels, the number and order of keys and gestures, the clips, the
/// lines): what only one side has is a difference.
pub fn plan_differences(got: &serde_json::Value, want: &serde_json::Value, count: &mut PlanCount) -> Vec<PlanDifference> {
    let mut out = Vec::new();
    let none = serde_json::Map::new();
    let object = |v: &serde_json::Value| -> serde_json::Map<String, serde_json::Value> { v.as_object().unwrap_or(&none).clone() };
    let (g, w) = (object(got), object(want));
    for key in g.keys().chain(w.keys()).collect::<std::collections::BTreeSet<_>>() {
        if !(g.contains_key(key) && w.contains_key(key)) {
            out.push(PlanDifference { t: f64::NEG_INFINITY, part: "plan".into(), what: format!("only one plan has \"{key}\"") });
        }
    }
    if got["formatVersion"] != want["formatVersion"] {
        out.push(PlanDifference { t: f64::NEG_INFINITY, part: "plan".into(), what: format!("formatVersion {} / {}", got["formatVersion"], want["formatVersion"]) });
    }
    let (dg, dw) = (got["duration"].as_f64().unwrap_or(f64::NAN), want["duration"].as_f64().unwrap_or(f64::NAN));
    if !near(dg, dw) {
        // (at the end of the longer one: a length is what the rest adds up to, so what differs before it is named first)
        out.push(PlanDifference { t: dg.max(dw), part: "duration".into(), what: format!("duration {dg}, the reference {dw}") });
    }
    let (lg, lw) = (object(&got["layers"]), object(&want["layers"]));
    for layer in lg.keys().chain(lw.keys()).collect::<std::collections::BTreeSet<_>>() {
        let (Some(a), Some(b)) = (lg.get(layer), lw.get(layer)) else {
            out.push(PlanDifference { t: f64::NEG_INFINITY, part: layer.clone(), what: format!("only one plan has the layer {layer}") });
            continue;
        };
        for kind in ["keys", "pulses"] {
            let (ca, cb) = (object(&a[kind]), object(&b[kind]));
            for channel in ca.keys().chain(cb.keys()).collect::<std::collections::BTreeSet<_>>() {
                let (ta, tb) = match (ca.get(channel), cb.get(channel)) {
                    (Some(ta), Some(tb)) => (ta, tb),
                    (one, other) => {
                        let (whose, tracks) = if one.is_some() { ("the plan made", one) } else { ("the reference", other) };
                        out.push(PlanDifference { t: first_time(tracks.unwrap()), part: layer.clone(),
                                                  what: format!("layer {layer}, channel {channel}: only {whose} has {kind} of it") });
                        continue;
                    }
                };
                if kind == "keys" {
                    count.keys += tb.as_array().map_or(0, Vec::len);
                    if let Some((t, what)) = track_difference(ta, tb, &mut count.worst) {
                        out.push(PlanDifference { t, part: layer.clone(), what: format!("layer {layer}, channel {channel}, {what}") });
                    }
                    continue;
                }
                let (pa, pb) = (ta.as_array().expect("pulses"), tb.as_array().expect("pulses"));
                count.pulses += pb.len();
                count.pulse_keys += pb.iter().map(|p| p.as_array().map_or(0, Vec::len)).sum::<usize>();
                for i in 0..pa.len().max(pb.len()) {
                    match (pa.get(i), pb.get(i)) {
                        (Some(x), Some(y)) => {
                            if let Some((t, what)) = track_difference(x, y, &mut count.worst) {
                                out.push(PlanDifference { t, part: layer.clone(), what: format!("layer {layer}, channel {channel}, pulse {i}, {what}") });
                            }
                        }
                        (one, other) => {
                            let (whose, track) = if one.is_some() { ("the plan made", one) } else { ("the reference", other) };
                            out.push(PlanDifference { t: first_time(track.unwrap()), part: layer.clone(),
                                what: format!("layer {layer}, channel {channel}, pulse {i}: only {whose} has it ({} / {} pulses): {}", pa.len(), pb.len(), track.unwrap()) });
                        }
                    }
                }
            }
        }
    }
    list_differences("gestures", &got["gestures"], &want["gestures"], "start", &mut out);
    list_differences("marks", &got["marks"], &want["marks"], "start", &mut out);
    list_differences("effects", &got["effects"], &want["effects"], "start", &mut out);
    list_differences("lines", &got["lines"], &want["lines"], "t0", &mut out);
    list_differences("alive", &got["alive"], &want["alive"], "no time", &mut out);
    out
}

/// The plan made is the reference's (plan_differences finds nothing). Else the failure names `label` (the chat) and
/// the first difference in time order (the layer, the channel, which key, both values), and how many more there are.
pub fn assert_plan(got: &serde_json::Value, want: &serde_json::Value, label: &str) -> PlanCount {
    let mut count = PlanCount::default();
    let differences = plan_differences(got, want, &mut count);
    if let Some(first) = differences.iter().min_by(|a, b| a.t.total_cmp(&b.t)) {
        panic!("{label}: {} (at {} s; {} differences in all)", first.what, first.t, differences.len());
    }
    count
}

pub fn poses() -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(out_dir().join("poses.json")).unwrap()).unwrap()
}

pub fn selection(combo: &serde_json::Value) -> std::collections::BTreeMap<String, String> {
    combo["selection"].as_object().unwrap().iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())).collect()
}

use avatar_engine::{AvatarEngine, Side};

/// A reference pose (engine/fixtures/out/poses.json) set on the engine and snapped to.
pub fn apply_pose(engine: &mut AvatarEngine, pose: &serde_json::Value) {
    for (k, v) in pose.get("face").and_then(|f| f.as_object()).into_iter().flatten() {
        engine.set_channel(k, v.as_f64().unwrap() as f32).unwrap();
    }
    for (k, v) in pose.get("feel").and_then(|f| f.as_object()).into_iter().flatten() {
        engine.set_feeling(k, v.as_f64().unwrap() as f32).unwrap();
    }
    if let Some(l) = pose.get("look") {
        let g = |k: &str| l.get(k).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32;
        engine.set_look(g("x"), g("y"), g("head"));
    }
    for (side, key) in [(Side::Left, "L"), (Side::Right, "R")] {
        if let Some(a) = pose.get("arms").and_then(|a| a.get(key)) {
            engine.set_arm(side, a[1].as_f64().unwrap() as f32);
        }
        if let Some(l) = pose.get("legs").and_then(|a| a.get(key)) {
            engine.set_leg(side, l[0].as_f64().unwrap() as f32, l[1].as_f64().unwrap() as f32);
        }
    }
    engine.snap();
}

use avatar_engine::Controls;

/// `got` against a reference's controls (bones, morphs, opacity, tints as the pipeline writes them), both ways:
/// a key only one side has is compared with its rest value (a bone not moved, a morph at 0, a tint at 0, an
/// opacity of 100 for a part in `visible_at_rest`, else 0). Bones, morphs and tints within 1e-3, opacity within 0.05.
pub fn assert_controls(got: &Controls, want: &serde_json::Value, visible_at_rest: &[String], label: &str) {
    let num = |v: &serde_json::Value| v.as_f64().unwrap() as f32;
    let rest_opacity = |part: &str| if visible_at_rest.iter().any(|p| p == part) { 100.0 } else { 0.0 };
    let no_move = [0.0, 0.0, 0.0, 1.0, 1.0];
    let empty = serde_json::Map::new();
    let obj = |k: &str| want.get(k).and_then(|v| v.as_object()).unwrap_or(&empty);
    for (bone, w) in obj("bones") {
        let g = got.bones.get(bone).copied().unwrap_or(no_move);
        for j in 0..5 {
            assert!((g[j] - num(&w[j])).abs() < 1e-3, "{label} bone {bone}: {g:?} want {w}");
        }
    }
    for (bone, g) in &got.bones {
        if !obj("bones").contains_key(bone) {
            assert!((0..5).all(|j| (g[j] - no_move[j]).abs() < 1e-3), "{label} extra bone {bone}: {g:?}");
        }
    }
    for (part, ts) in obj("morphs") {
        for (t, w) in ts.as_object().unwrap() {
            let g = got.morphs.get(part).and_then(|m| m.get(t)).copied().unwrap_or(0.0);
            assert!((g - num(w)).abs() < 1e-3, "{label} morph {part}.{t}: {g} want {w}");
        }
    }
    for (part, ts) in &got.morphs {
        for (t, g) in ts {
            if obj("morphs").get(part).and_then(|m| m.get(t)).is_none() {
                assert!(g.abs() < 1e-3, "{label} extra morph {part}.{t}: {g}");
            }
        }
    }
    for (part, w) in obj("opacity") {
        let g = got.opacity.get(part).copied().unwrap_or_else(|| rest_opacity(part));
        assert!((g - num(w)).abs() < 0.05, "{label} opacity {part}: {g} want {w}");
    }
    for (part, g) in &got.opacity {
        if !obj("opacity").contains_key(part) {
            assert!((g - rest_opacity(part)).abs() < 0.05, "{label} extra opacity {part}: {g}");
        }
    }
    for (role, w) in obj("tints") {
        let (hex, amt) = got.tints.get(role).map(|(h, a)| (h.as_str(), *a)).unwrap_or(("", 0.0));
        if !hex.is_empty() {
            assert_eq!(hex, w[0].as_str().unwrap(), "{label} tint {role}");
        }
        assert!((amt - num(&w[1])).abs() < 1e-3, "{label} tint {role} amount: {amt} want {}", w[1]);
    }
    for (role, (_, amt)) in &got.tints {
        if !obj("tints").contains_key(role) {
            assert!(amt.abs() < 1e-3, "{label} extra tint {role}: {amt}");
        }
    }
}

/// Share of pixels differing by more than 40 in a channel, the reference composited onto the engine's background.
pub fn off(engine_rgba: &[u8], reference: &tiny_skia::Pixmap, bg: [u8; 3]) -> f64 {
    let mut differ = 0usize;
    for (k, px) in reference.pixels().iter().enumerate() {
        let c = px.demultiply();
        let a = c.alpha() as f32 / 255.0;
        let r = [c.red(), c.green(), c.blue()];
        let mut worst = 0i32;
        for j in 0..3 {
            let want = (r[j] as f32 * a + bg[j] as f32 * (1.0 - a)).round() as i32;
            worst = worst.max((want - engine_rgba[k * 4 + j] as i32).abs());
        }
        differ += (worst > 40) as usize;
    }
    differ as f64 / reference.pixels().len() as f64
}

pub fn background(combo: &serde_json::Value) -> [u8; 3] {
    combo["background"].as_array().map(|c| std::array::from_fn(|j| (c[j].as_f64().unwrap() * 255.0).round() as u8)).unwrap_or([255, 255, 255])
}
