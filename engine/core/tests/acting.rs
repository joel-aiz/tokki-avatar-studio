mod common;

use avatar_engine::performance::{clamp_time, Performance};
use avatar_engine::{Bundle, EngineError};
use std::collections::BTreeMap;

const SAMPLES: [&str; 6] = ["greeting", "celebrate", "worry", "tease", "short", "effects"];

fn plan(sample: &str, who: &str) -> Performance {
    let path = common::out_dir().join(format!("performances/{sample}__{who}.json"));
    Performance::from_json(&std::fs::read(path).unwrap()).unwrap()
}

fn acting() -> avatar_engine::ActingData {
    Bundle::from_files(&common::bundle_files()).unwrap().shared.acting
}

#[test]
fn every_frames_pose_is_the_actors() {
    let acting = acting();
    let (mut frames, mut values, mut worst, mut at) = (0, 0, 0.0f64, String::new());
    for sample in SAMPLES {
        for who in ["me", "other"] {
            let perf = plan(sample, who);
            let path = common::out_dir().join(format!("acting/{sample}__{who}.poses.json"));
            let want: serde_json::Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
            let fps = want["fps"].as_f64().unwrap();
            for (k, pose) in want["poses"].as_array().unwrap().iter().enumerate() {
                let want: BTreeMap<String, f64> = pose.as_object().unwrap().iter().map(|(c, v)| (c.clone(), v.as_f64().unwrap())).collect();
                let got = perf.pose(&acting, k as f64 / fps);
                for ch in want.keys().chain(got.keys()) {
                    let (g, w) = (got.get(ch).copied().unwrap_or(0.0), want.get(ch).copied().unwrap_or(0.0));
                    let d = (g - w).abs();
                    assert!(d < 1e-4, "{sample}/{who} frame {k} {ch}: {g} want {w}");
                    if d > worst {
                        worst = d;
                        at = format!("{sample}/{who} frame {k} {ch}");
                    }
                    values += 1;
                }
                frames += 1;
            }
        }
    }
    assert!(frames > 500 && values > 1000);
    println!("frames {frames}, channel values {values}, largest difference {worst:e} ({at})");
}

#[test]
fn the_line_being_said_is_told() {
    let perf = plan("greeting", "me");
    let lines = perf.lines();
    assert!(lines.len() >= 2);
    for (i, l) in lines.iter().enumerate() {
        let before = perf.said(l.t0 - 1e-6);
        match i.checked_sub(1) {
            Some(p) if lines[p].t1 > l.t0 - 1e-6 => assert_eq!(before.map(|b| b.0), Some(p)),
            _ => assert!(before.map_or(true, |b| b.0 < i)),
        }
        let at = perf.said(l.t0).unwrap();
        assert_eq!(at.0, i);
        let mut last = 0;
        let mut t = l.t0;
        while t < l.t1 {
            let (n, c) = perf.said(t).unwrap();
            assert_eq!(n, i);
            assert!(c >= last, "characters said shrank at {t}");
            last = c;
            t += 0.01;
        }
        assert!(last > 0);
    }
    let last = lines.last().unwrap();
    assert!(perf.said(last.t1 + 0.001).is_none());
    assert!(perf.said(-1.0).is_none());
}

#[test]
fn a_plan_of_nothing_rests() {
    let perf = Performance::from_json(br#"{"formatVersion": 1, "duration": 0, "layers": {}}"#).unwrap();
    let acting = acting();
    assert!(perf.pose(&acting, 0.0).values().all(|v| *v == 0.0));
    assert!(perf.said(0.0).is_none());
    assert_eq!(perf.duration(), 0.0);
}

#[test]
fn a_broken_plan_is_refused() {
    assert!(matches!(Performance::from_json(b"{not json"), Err(EngineError::Performance(_))));
    assert!(matches!(Performance::from_json(b""), Err(EngineError::Performance(_))));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 2, "duration": 1, "layers": {}}"#),
        Err(EngineError::UnsupportedPerformance(2))
    ));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 1, "duration": "long", "layers": {}}"#),
        Err(EngineError::Performance(_))
    ));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 1, "duration": -1, "layers": {}}"#),
        Err(EngineError::Performance(_))
    ));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 1, "duration": 1, "layers": {"gaze": {"keys": {"gaze_x": [[0, "a"]]}}}}"#),
        Err(EngineError::Performance(_))
    ));
}

#[test]
fn any_bytes_are_read_or_refused_without_a_panic() {
    for bytes in [&b"null"[..], b"[]", b"{}", b"\xff\xfe", br#"{"formatVersion":1,"duration":1e999,"layers":{}}"#,
                  br#"{"formatVersion":1,"duration":1,"layers":{"a":{"keys":{"x":[[0]]}}}}"#,
                  br#"{"formatVersion":1,"duration":1,"layers":{},"alive":[{"channel":"a","amplitude":1,"periods":[],"phases":[],"lifted":false}]}"#] {
        let r = Performance::from_json(bytes);
        if let Ok(p) = r {
            let _ = p.pose(&acting(), 0.5);
        }
    }
}

#[test]
fn the_time_is_kept_inside_the_plan() {
    assert_eq!(clamp_time(f64::NAN, 3.0), 0.0);
    assert_eq!(clamp_time(-1.0, 3.0), 0.0);
    assert_eq!(clamp_time(5.0, 3.0), 3.0);
    assert_eq!(clamp_time(1.5, 3.0), 1.5);
}

fn shared_with(edit: impl Fn(&mut serde_json::Value)) -> Result<Bundle, EngineError> {
    let mut files = common::bundle_files();
    let mut shared: serde_json::Value = serde_json::from_slice(&files["shared.json"]).unwrap();
    edit(&mut shared);
    files.insert("shared.json".into(), serde_json::to_vec(&shared).unwrap());
    Bundle::from_files(&files)
}

#[test]
fn acting_data_a_bundle_lacks_or_breaks_is_a_format_error() {
    assert!(matches!(shared_with(|s| { s.as_object_mut().unwrap().remove("acting"); }), Err(EngineError::Format(_))));
    let short = |s: &mut serde_json::Value| {
        let a = &mut s["acting"]["gestures"];
        let g = a.as_object_mut().unwrap().values_mut().next().unwrap();
        let bones = g["clips"][0]["bones"].as_object_mut().unwrap();
        bones.values_mut().next().unwrap().as_array_mut().unwrap().pop();
    };
    assert!(matches!(shared_with(short), Err(EngineError::Format(_))));
    let index = |s: &mut serde_json::Value| {
        let g = s["acting"]["gestures"].as_object_mut().unwrap().values_mut().next().unwrap();
        g["types"].as_object_mut().unwrap().insert("human".into(), 99.into());
    };
    assert!(matches!(shared_with(index), Err(EngineError::Format(_))));
    let five = |s: &mut serde_json::Value| {
        let g = s["acting"]["gestures"].as_object_mut().unwrap().values_mut().next().unwrap();
        g["clips"][0]["bones"].as_object_mut().unwrap().values_mut().next().unwrap()[0].as_array_mut().unwrap().pop();
    };
    assert!(matches!(shared_with(five), Err(EngineError::Format(_))));
    assert!(shared_with(|_| {}).is_ok());
}
