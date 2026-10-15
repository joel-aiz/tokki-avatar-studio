//! The plans this machine's build makes for some chats, written to out/native/plan__<id>__<me|other>.json (and the list
//! of the chats with their settings to out/native/plan_chats.json): the web build plans the same chats through its
//! `Chat` and `web/test/parity.mjs` compares the two, the arithmetic of another platform (wasm) against this one.
mod common;

use avatar_engine::chat::{Chat, Labels, Who};
use avatar_engine::feeling::LineIn;
use avatar_engine::Bundle;
use serde_json::{json, Value};

/// Chats of each of these sets are taken, spread over the set.
const SPREAD: [(&str, usize); 3] = [("rules", 10), ("corpus", 10), ("v4", 10)];
/// The seed and the moment the plans are made at: the chat's lines come without times, as a script's.
const SEED: u64 = 0;
const NOW: f64 = 0.0;

fn ids(set: &str) -> Vec<String> {
    common::planner("chats/index.json")[set].as_array().unwrap().iter().map(|id| id.as_str().unwrap().to_string()).collect()
}

/// The chats the web build is compared on: 3 samples, then `SPREAD`.
fn chosen() -> Vec<String> {
    let mut out: Vec<String> = ids("samples").into_iter().take(3).collect();
    for (set, n) in SPREAD {
        let all = ids(set);
        assert!(all.len() >= n, "{set} has {} chats", all.len());
        out.extend((0..n).map(|k| all[k * all.len() / n].clone()));
    }
    out
}

#[test]
fn the_plans_of_some_chats_are_written_for_the_web_build_to_match() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let native = common::out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let mut list = Vec::new();
    let mut keys = 0;
    for id in chosen() {
        let file = common::planner(&format!("chats/{id}.json"));
        let rate = file["chat"].get("rate").and_then(Value::as_f64);
        let at_once = file["chat"]["at_once"].as_bool().unwrap_or(false);
        let lines: Vec<LineIn> = serde_json::from_value(file["chat"]["lines"].clone()).unwrap();
        let mut chat = Chat::with(&bundle, rate, at_once, SEED).unwrap();
        // (a direction is directed; a wait is a script's: a live chat waits between its messages by itself)
        for line in lines.iter().filter(|line| line.wait.is_none()) {
            let who = if line.who == "me" { Who::Me } else { Who::Other };
            let labels = Labels { emotion: line.emotion.clone(), intensity: line.intensity, beats: line.beats.clone(), hidden: line.hidden.clone(), reaction: line.reaction.clone() };
            match &line.direct {
                Some(direct) => chat.direct(who, &direct.to_string(), None),
                None => chat.say(who, &line.text, None, (labels != Labels::default()).then_some(labels)),
            }
            .unwrap_or_else(|e| panic!("{id}: {e}"));
        }
        let (me, other) = chat.plans(NOW).unwrap_or_else(|e| panic!("{id}: {e}"));
        for (who, plan) in [("me", me), ("other", other)] {
            let json = plan.to_json();
            keys += json.to_string().len();
            std::fs::write(native.join(format!("plan__{id}__{who}.json")), json.to_string()).unwrap();
        }
        list.push(json!({"id": id, "rate": rate, "atOnce": at_once, "lines": lines.len()}));
    }
    std::fs::write(native.join("plan_chats.json"), json!({"seed": SEED, "now": NOW, "chats": list}).to_string()).unwrap();
    println!("{} chats planned by this build, {keys} bytes of plans written to out/native", list.len());
    assert_eq!(list.len(), 3 + SPREAD.iter().map(|(_, n)| n).sum::<usize>());
}
