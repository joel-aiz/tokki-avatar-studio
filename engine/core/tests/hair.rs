//! The hair's ends bent by the engine (hair.rs) as the studio bends them (pipeline/hair_motion.py): the references are
//! the tracks with_hair adds (engine/fixtures/out/hair/, pipeline/engine_bundle.hair_fixtures).
mod common;

use avatar_engine::{assemble, hair, AvatarEngine, Bundle};
use common::selection;

/// How far a hair bone's move (px) may be from the pipeline's in a fixed motion (its head's motion is Python's own
/// values: motions/<name>.json's head chain).
const HAIR_TOL: f64 = 1e-4;
/// In acting: the head's motion is the engine's own acting, worked out from the bundle's acting data, which keeps 5
/// decimals (the root's lean, breath and bounce come out within 5e-6 of Python's). Python alone, its acting head
/// rounded so (in the engine's units), bends celebrate's hair up to 2.7e-3 px away: the hair can be no closer.
const ACTING_HAIR_TOL: f64 = 3e-3;

fn read(path: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(common::out_dir().join(path)).unwrap_or_else(|_| panic!("no {path}: run engine/scripts/fixtures.sh"))).unwrap()
}

fn pair(v: &serde_json::Value) -> [f64; 2] { [v[0].as_f64().unwrap(), v[1].as_f64().unwrap()] }

/// The hair cases of the fixed motions: (motion, combination) of every out/hair/motion__<m>__<c>.json.
fn motion_cases() -> Vec<(String, String)> {
    let mut out: Vec<(String, String)> = std::fs::read_dir(common::out_dir().join("hair")).unwrap()
        .filter_map(|e| {
            let name = e.unwrap().file_name().to_string_lossy().to_string();
            let stem = name.strip_prefix("motion__")?.strip_suffix(".json")?.to_string();
            let (m, c) = stem.rsplit_once("__")?;
            Some((m.to_string(), c.to_string()))
        })
        .collect();
    out.sort();
    out
}

/// The worst difference of the engine's values from a reference file's, and how many were compared: the layers of
/// `shown` (the reference has every layer of the hair, the scene bends those it shows: a hat's front hair, core_hair,
/// is hidden without one).
fn compare(want: &serde_json::Value, shown: &[String], got: &dyn Fn(&str, usize) -> ([f64; 2], [f64; 2]), what: &str, tol: f64) -> (f64, usize) {
    let (mut worst, mut n) = (0.0f64, 0usize);
    let frames = want["frames"].as_u64().unwrap() as usize;
    let layers = want["layers"].as_object().unwrap();
    assert!(!shown.is_empty() && shown.iter().all(|l| layers.contains_key(l)), "{what}: {shown:?} of {:?}", layers.keys());
    for (layer, v) in layers.iter().filter(|(l, _)| shown.contains(l)) {
        for f in 0..=frames {
            let (mid, tip) = got(layer, f);
            for (w, g) in [(pair(&v["mid"][f]), mid), (pair(&v["tip"][f]), tip)] {
                for k in 0..2 {
                    let d = (w[k] - g[k]).abs();
                    assert!(d < tol, "{what} {layer} frame {f}: {g:?}, the pipeline's {w:?}");
                    worst = worst.max(d);
                    n += 1;
                }
            }
        }
    }
    (worst, n)
}

/// The spring alone (hair::lag) on the head's motion of the clip (its head chain) and the combination's hair: the
/// pipeline's values.
#[test]
fn the_spring_is_the_pipelines() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let rules = bundle.manifest.hair_rules.clone().unwrap();
    let (mut worst, mut n, mut files) = (0.0f64, 0usize, 0usize);
    for (m, c) in motion_cases() {
        let scene = assemble(&bundle, &selection(&common::combo(&c)));
        let clips = &bundle.motions[&m];
        let clip = &clips.clips[clips.types[&scene.motion_type]];
        let frames = clips.frames - 1;
        let h = &scene.hair[0];
        let bones = &scene.items[h.item_index].bones;
        let mut values = std::collections::HashMap::new();
        for chain in &h.chains {
            let worlds: Vec<hair::Mat3> = (0..hair::grid_len(frames, &rules)).map(|g| {
                hair::world_of(bones, &chain.base, &|b: &str| clip.head_chain.get(b).map_or([0.0, 0.0, 0.0, 1.0, 1.0], |v| v[g]))
            }).collect();
            let s = h.settings.part(&chain.part);
            let (mid, _) = hair::lag(&worlds, frames, &chain.span, &chain.part, 0.5, s, &rules, true, None);
            let (tip, _) = hair::lag(&worlds, frames, &chain.span, &chain.part, 1.0, s, &rules, true, None);
            values.insert(chain.layer.clone(), (mid, tip));
        }
        let got = |layer: &str, f: usize| {
            let (mid, tip) = &values[layer];
            (mid[f], [tip[f][0] - mid[f][0], tip[f][1] - mid[f][1]])
        };
        let shown: Vec<String> = h.chains.iter().map(|c| c.layer.clone()).collect();
        let (w, k) = compare(&read(&format!("hair/motion__{m}__{c}.json")), &shown, &got, &format!("{m} on {c}"), HAIR_TOL);
        worst = worst.max(w);
        n += k;
        files += 1;
    }
    println!("{files} motions x combinations, {n} values: worst {worst:.2e} px");
    // every code motion on every test combination whose hair bends (engine_bundle.hair_combos: 8 of them)
    let motions = bundle.manifest.motions.len();
    assert!(motions >= 37 && files >= motions * 8, "only {files} cases of {motions} motions");
}

/// A fixed motion played by the engine (play_motion, then seek a frame at a time): its hair bones are the pipeline's.
#[test]
fn a_played_motion_bends_the_hair_as_the_pipeline() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let (mut worst, mut n) = (0.0f64, 0usize);
    for (m, c) in motion_cases() {
        let scene = assemble(&bundle, &selection(&common::combo(&c)));
        let shown: Vec<String> = scene.hair.iter().flat_map(|h| h.chains.iter().map(|c| c.layer.clone())).collect();
        let mut e = AvatarEngine::new(&bundle, &selection(&common::combo(&c))).unwrap();
        e.play_motion(&m, 0.0, 0.0).unwrap();
        let frames = bundle.motions[&m].frames;
        let at: Vec<_> = (0..frames).map(|f| {
            e.seek(f as f64 / 30.0);
            e.controls().bones
        }).collect();
        let got = |layer: &str, f: usize| {
            let v = |b: String| at[f].get(&b).map_or([0.0, 0.0], |v| [v[0] as f64, v[1] as f64]);
            (v(format!("{layer}_mid")), v(format!("{layer}_tip")))
        };
        let (w, k) = compare(&read(&format!("hair/motion__{m}__{c}.json")), &shown, &got, &format!("{m} on {c}"), HAIR_TOL);
        worst = worst.max(w);
        n += k;
    }
    println!("{n} values: worst {worst:.2e} px");
}

/// The spring worked out a frame at a time, as an app seeks, is the same as worked out at once to the end.
#[test]
fn the_spring_worked_out_in_pieces_is_the_same() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let sel = selection(&common::combo("basic"));
    let frames = bundle.motions["smile"].frames - 1;
    let mut step = AvatarEngine::new(&bundle, &sel).unwrap();
    step.play_motion("smile", 0.0, 0.0).unwrap();
    let mut once = AvatarEngine::new(&bundle, &sel).unwrap();
    once.play_motion("smile", 0.0, 0.0).unwrap();
    once.seek(frames as f64 / 30.0);
    for f in 0..=frames {
        step.seek(f as f64 / 30.0);
        once.seek(f as f64 / 30.0);
        let (a, b) = (step.controls().bones, once.controls().bones);
        for name in ["front_hair_mid", "front_hair_tip", "back_hair_mid", "back_hair_tip"] {
            assert!(a.contains_key(name), "{name} frame {f}: no hair bone");
            assert_eq!(a.get(name), b.get(name), "{name} frame {f}");
        }
    }
}

#[test]
fn no_hair_bones_without_a_bending_hair() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.play_motion("smile", 0.0, 0.0).unwrap();
    engine.seek(1.0);
    assert!(!engine.controls().bones.keys().any(|b| b.ends_with("_mid") || b.ends_with("_tip")));
}

// ---------------------------------------------------------------- acting, and a plan or motion taken over
fn plan(sample: &str, who: &str) -> std::sync::Arc<avatar_engine::performance::Performance> {
    let bytes = std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap();
    std::sync::Arc::new(avatar_engine::performance::Performance::from_json(&bytes).unwrap())
}

const PICK: [(&str, &str); 2] = [("me", "basic"), ("other", "coat")];

/// A sample's acting played by the engine (play, then seek a frame at a time): its hair bones are the pipeline's
/// (the studio's acting: no wind).
#[test]
fn an_acted_plan_bends_the_hair_as_the_pipeline() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let (mut worst, mut n, mut files) = (0.0f64, 0usize, 0usize);
    for sample in ["greeting", "celebrate", "worry", "tease", "short", "effects", "boundary", "bitter"] {
        for (who, combo) in PICK {
            let want = read(&format!("hair/acting__{sample}__{who}.json"));
            let sel = selection(&common::combo(combo));
            let scene = assemble(&bundle, &sel);
            let shown: Vec<String> = scene.hair.iter().flat_map(|h| h.chains.iter().map(|c| c.layer.clone())).collect();
            let mut engine = AvatarEngine::new(&bundle, &sel).unwrap();
            let p = plan(sample, who);
            let frames = want["frames"].as_u64().unwrap() as usize;
            assert_eq!((p.duration() * 30.0).round_ties_even() as usize, frames, "{sample}/{who}: frames");
            engine.play(p.clone()).unwrap();
            let mut seen = Vec::new();
            for f in 0..=frames {
                engine.seek(p.origin() + f as f64 / 30.0);
                seen.push(engine.controls().bones);
            }
            let got = |layer: &str, f: usize| {
                let v = |b: String| seen[f].get(&b).map_or([0.0, 0.0], |v| [v[0] as f64, v[1] as f64]);
                (v(format!("{layer}_mid")), v(format!("{layer}_tip")))
            };
            let (w, k) = compare(&want, &shown, &got, &format!("{sample}/{who}"), ACTING_HAIR_TOL);
            worst = worst.max(w);
            n += k;
            files += 1;
        }
    }
    println!("{files} plans, {n} values: worst {worst:.2e} px");
}

/// Where each bending layer's end is (the tip bone's place: mid + tip), at a moment.
fn tips(engine: &mut AvatarEngine, t: f64) -> Vec<[f64; 2]> {
    engine.seek(t);
    let bones = engine.controls().bones;
    let mut names: Vec<&String> = bones.keys().filter(|b| b.ends_with("_hair_mid")).collect();
    names.sort();
    names.iter().map(|m| {
        let (mid, tip) = (bones[*m], bones[&m.replace("_mid", "_tip")]);
        [(mid[0] + tip[0]) as f64, (mid[1] + tip[1]) as f64]
    }).collect()
}

/// The largest move of an end from one frame to the next over `from..to` (s).
fn largest_step(engine: &mut AvatarEngine, from: f64, to: f64) -> f64 {
    let mut prev = tips(engine, from);
    let mut most = 0.0f64;
    let mut t = from;
    while t < to {
        t += 1.0 / 30.0;
        let now = tips(engine, t);
        for (a, b) in prev.iter().zip(&now) {
            most = most.max(((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2)).sqrt());
        }
        prev = now;
    }
    most
}

/// The step across a swap is no larger than the largest step of either played alone.
fn assert_no_jump(across: f64, alone: f64, what: &str) {
    println!("{what}: across the swap {across:.4} px, alone at most {alone:.4} px");
    assert!(alone > 0.01, "{what}: the hair hardly moves ({alone})");
    assert!(across <= alone * 1.01 + 1e-6, "{what}: {across:.4} px across the swap, at most {alone:.4} alone");
}

fn basic_engine(bundle: &Bundle) -> AvatarEngine { AvatarEngine::new(bundle, &selection(&common::combo("basic"))).unwrap() }

#[test]
fn a_swap_does_not_jump_the_hair() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let (a, b) = (plan("greeting", "me"), plan("celebrate", "me"));
    let mut alone = 0.0f64;
    for p in [&a, &b] {
        let mut e = basic_engine(&bundle);
        e.play(p.clone()).unwrap();
        alone = alone.max(largest_step(&mut e, p.origin(), p.origin() + p.duration()));
    }
    let mut e = basic_engine(&bundle);
    e.play(a.clone()).unwrap();
    largest_step(&mut e, 0.0, 1.0);
    e.play_blended(b.clone(), 0.3).unwrap();
    let across = largest_step(&mut e, 1.0, 1.0 + 1.0 / 30.0 - 1e-9);
    assert_no_jump(across, alone, "greeting -> celebrate");
}

#[test]
fn a_swap_between_a_motion_and_a_plan_does_not_jump_the_hair() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let a = plan("greeting", "me");
    let smile = (bundle.motions["smile"].frames - 1) as f64 / 30.0;
    let mut alone = 0.0f64;
    let mut e = basic_engine(&bundle);
    e.play(a.clone()).unwrap();
    alone = alone.max(largest_step(&mut e, 0.0, a.duration()));
    let mut e = basic_engine(&bundle);
    e.play_motion("smile", 0.0, 0.0).unwrap();
    alone = alone.max(largest_step(&mut e, 0.0, smile));
    // a motion -> a plan
    let mut e = basic_engine(&bundle);
    e.play_motion("smile", 0.0, 0.0).unwrap();
    largest_step(&mut e, 0.0, 1.0);
    e.play_blended(a.clone(), 0.3).unwrap();
    assert_no_jump(largest_step(&mut e, 1.0, 1.0 + 1.0 / 30.0 - 1e-9), alone, "smile -> greeting");
    // a plan -> a motion
    let mut e = basic_engine(&bundle);
    e.play(a.clone()).unwrap();
    largest_step(&mut e, 0.0, 1.0);
    e.play_motion("smile", 1.0, 0.3).unwrap();
    assert_no_jump(largest_step(&mut e, 1.0, 1.0 + 1.0 / 30.0 - 1e-9), alone, "greeting -> smile");
}

fn at_rest(end: &[[f64; 2]]) -> bool { !end.is_empty() && end.iter().all(|t| t[0].abs() < 1e-9 && t[1].abs() < 1e-9) }

#[test]
fn the_hair_rests_at_the_end_of_a_plan_taken_up() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let (a, b) = (plan("greeting", "me"), plan("celebrate", "me"));
    let mut e = basic_engine(&bundle);
    e.play(a.clone()).unwrap();
    largest_step(&mut e, 0.0, 1.0);
    e.play_blended(b.clone(), 0.3).unwrap();
    let end = tips(&mut e, b.origin() + (b.duration() * 30.0).round_ties_even() / 30.0); // (its last frame)
    assert!(at_rest(&end), "{end:?}");
    let mut e = basic_engine(&bundle);
    e.play(a.clone()).unwrap();
    largest_step(&mut e, 0.0, 1.0);
    e.play_motion("smile", 1.0, 0.3).unwrap();
    let end = tips(&mut e, 1.0 + (bundle.motions["smile"].frames - 1) as f64 / 30.0);
    assert!(at_rest(&end), "{end:?}");
}

/// A plan taken over at 1.0 s, its blend over, sought back to 0.5 s (before it took over): the hair holds the first
/// frame it was worked out from (no panic, no move from nothing).
#[test]
fn seeking_before_a_swap_holds_the_first_hair_frame() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let (a, b) = (plan("greeting", "me"), plan("celebrate", "me"));
    let mut e = basic_engine(&bundle);
    e.play(a.clone()).unwrap();
    largest_step(&mut e, 0.0, 1.0);
    e.play_blended(b.clone(), 0.3).unwrap();
    tips(&mut e, 1.5); // (the blend over: the plan taken over from let go of)
    let first = tips(&mut e, 1.0);
    let before = tips(&mut e, 0.5);
    assert!(!first.is_empty());
    assert_eq!(before, first);
}

/// How long the hair takes over a long plan the engine made (a chat's waiting plan, its idle presets), played on the
/// basic combination: seeking to its end at once, and a frame at a time, with the bundle's hair and without it.
/// `cargo test --release -p avatar-engine --test hair measure_the_hair_of_a_long_plan -- --ignored --nocapture`
#[test]
#[ignore]
fn measure_the_hair_of_a_long_plan() {
    let with = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let without = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = avatar_engine::chat::Chat::with(&without, None, true, 7).unwrap();
    let (me, _) = chat.plans(0.0).unwrap();
    let sel = selection(&common::combo("basic"));
    let (origin, duration) = (me.origin(), me.duration());
    let time = |bundle: &Bundle, step: bool| {
        let mut e = AvatarEngine::new(bundle, &sel).unwrap();
        e.play(me.clone()).unwrap();
        let started = std::time::Instant::now();
        if step {
            for f in 0..=(duration * 30.0) as usize {
                e.seek(origin + f as f64 / 30.0);
            }
        } else {
            e.seek(origin + duration);
        }
        started.elapsed().as_secs_f64() * 1e3
    };
    let (once, once_plain) = (time(&with, false), time(&without, false));
    let (step, step_plain) = (time(&with, true), time(&without, true));
    println!("a plan of {duration:.0} s: to its end at once {once:.1} ms ({once_plain:.1} ms without hair), \
              a frame at a time {step:.1} ms ({step_plain:.1} ms without hair): the hair {:.1} ms / {:.1} ms",
             once - once_plain, step - step_plain);
}

/// A plan taken up while a motion swings the hair goes on from the motion's springs: its own hair a frame after the
/// swap (what is shown less the motion's share of the blend) is where the motion's was at the swap, not at rest
/// (basic). A gust (wind) is no spring but the motion's own curve, so it goes with the motion's share of the blend:
/// on the windy hair what is shown does not jump while the blend lasts.
#[test]
fn a_takeover_carries_the_springs() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let a = plan("greeting", "me");
    let blend = 0.3;
    for id in ["basic", "wind"] {
        let sel = selection(&common::combo(id));
        let mut most = 0.0f64; // (the largest step of the motion alone and of the plan alone)
        let mut e = AvatarEngine::new(&bundle, &sel).unwrap();
        e.play(a.clone()).unwrap();
        most = most.max(largest_step(&mut e, 0.0, a.duration()));
        // the motion alone: where its ends are, frame by frame, and the moment they are furthest out
        let mut alone = AvatarEngine::new(&bundle, &sel).unwrap();
        alone.play_motion("smile", 0.0, 0.0).unwrap();
        let frames = bundle.motions["smile"].frames - 1;
        let out: Vec<Vec<[f64; 2]>> = (0..=frames).map(|f| tips(&mut alone, f as f64 / 30.0)).collect();
        let size = |v: &[[f64; 2]]| v.iter().map(|t| t[0].hypot(t[1])).fold(0.0, f64::max);
        let at = (5..frames - 5).max_by(|x, y| size(&out[*x]).total_cmp(&size(&out[*y]))).unwrap();
        for f in 0..frames {
            for (p, q) in out[f].iter().zip(&out[f + 1]) {
                most = most.max((p[0] - q[0]).hypot(p[1] - q[1]));
            }
        }
        assert!(size(&out[at]) > 1.0, "{id}: the motion hardly swings the hair ({})", size(&out[at]));
        // the motion taken up by the plan at that frame
        let mut e = AvatarEngine::new(&bundle, &sel).unwrap();
        e.play_motion("smile", 0.0, 0.0).unwrap();
        for f in 0..=at {
            e.seek(f as f64 / 30.0);
        }
        e.play_blended(a.clone(), blend).unwrap();
        let shown = tips(&mut e, (at + 1) as f64 / 30.0);
        let k = (1.0 / 30.0) / blend;
        let swap_at = at as f64 / 30.0;
        if id == "wind" {
            // the gust the plan has not (its own hair a frame after the swap is that far from the motion's): dropped at
            // once it would move the ends that much in a frame; over the blend each frame's step stays under half of it
            let gust = shown.iter().zip(&out[at + 1]).zip(&out[at])
                .map(|((s, o), w)| { let n = [(s[0] - (1.0 - k) * o[0]) / k, (s[1] - (1.0 - k) * o[1]) / k]; (n[0] - w[0]).hypot(n[1] - w[1]) })
                .fold(0.0, f64::max);
            let mut e = AvatarEngine::new(&bundle, &sel).unwrap();
            e.play_motion("smile", 0.0, 0.0).unwrap();
            for f in 0..=at {
                e.seek(f as f64 / 30.0);
            }
            e.play_blended(a.clone(), blend).unwrap();
            let across = largest_step(&mut e, swap_at, swap_at + blend + 2.0 / 30.0);
            println!("{id}: the gust {gust:.3} px goes over the blend: at most {across:.3} px a frame (alone {most:.3})");
            assert!(gust > 1.0 && across < gust / 2.0, "{id}: {across:.3} px a frame over the blend, the gust {gust:.3} px");
            continue;
        }
        let own: Vec<[f64; 2]> = shown.iter().zip(&out[at + 1])
            .map(|(s, o)| [(s[0] - (1.0 - k) * o[0]) / k, (s[1] - (1.0 - k) * o[1]) / k]).collect();
        let gap = own.iter().zip(&out[at]).map(|(n, o)| (n[0] - o[0]).hypot(n[1] - o[1])).fold(0.0, f64::max);
        println!("{id}: swapped at frame {at}, the ends {:.3} px out; the plan's own a frame later {gap:.3} px from there", size(&out[at]));
        assert!(gap < 0.25 * size(&out[at]), "{id}: the plan's hair starts {gap:.3} px from the motion's ({:.3} px out)", size(&out[at]));
    }
}

/// A long run keeps only the head's matrices its springs still read (the probe's window ahead of each point), not
/// every one from the start: worked out over 10 minutes it holds as few as over 10 seconds.
#[test]
fn a_long_run_holds_only_the_head_it_still_reads() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let rules = std::sync::Arc::new(bundle.manifest.hair_rules.clone().unwrap());
    let scene = assemble(&bundle, &selection(&common::combo("basic")));
    let held = |frames: usize| {
        let mut run = hair::HairRun::new(&scene.hair, &rules, false, frames, 0, &|_| None);
        // (a head nodding slowly, so that the springs have something to follow)
        run.advance(frames, &scene, &|g, b| (b == "head").then(|| [0.0, 0.0, (g as f64 * 0.01).sin() * 5.0, 1.0, 1.0]));
        run.held()
    };
    let (short, long) = (held(300), held(18_000));
    println!("matrices held: {short} over 10 s, {long} over 10 min");
    assert!(long <= short, "{long} matrices held over 10 min, {short} over 10 s");
}
