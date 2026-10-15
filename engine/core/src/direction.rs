//! Directions and waiting (pipeline/acting.py: clean_direction, direction_span, direction_gesture, clean_wait,
//! idle_picks): what an avatar is told to do without a message (where to look, the head's moves, a feeling worn a
//! while), and what it does by itself while it waits (the idle presets). Each function is a port of the Python one
//! named, in Python's order of random draws, so a script with these lines is planned as Python plans it.
use crate::feeling::recipe;
use crate::pynum::{py_max, py_min, py_repr};
use crate::pyrandom::{seed_of, PyRandom};
use crate::rules::Rules;
use crate::EngineError;
use serde_json::{Map, Value};

fn input(message: impl Into<String>) -> EngineError {
    EngineError::Input(message.into())
}

/// A place to look at: one of DIRECT_LOOKS by its name, the other avatar (DIRECT_OTHER), or (x, y).
#[derive(Debug, Clone, PartialEq)]
pub enum Place {
    Named(String),
    Other,
    At(f64, f64),
}

/// Where a direction has the eyes go (acting.clean_direction's "gaze").
#[derive(Debug, Clone, PartialEq)]
pub struct Gaze {
    pub to: Vec<Place>,
    /// s the eyes stay on a place
    pub each: f64,
    /// "random" (else "listed")
    pub random: bool,
    /// each stay varied, a blink with a far move
    pub natural: bool,
    /// the places again once they are all looked at
    pub repeat: bool,
}

/// What takes the place of a direction's feeling's own parts, each only if given ("none": none).
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Parts {
    pub gesture: Option<String>,
    pub mark: Option<String>,
    pub effects: Option<Vec<String>>,
}

/// A direction as the actor reads it (acting.clean_direction): what it leaves out filled in.
#[derive(Debug, Clone, PartialEq)]
pub struct Direction {
    /// (the feeling, its level)
    pub feel: Option<(String, f64)>,
    pub parts: Parts,
    pub gaze: Option<Gaze>,
    /// the head's moves, one after another: nod, shake, bow, tilt, tilt_left, tilt_right
    pub head: Option<Vec<String>>,
    /// s it is held (None: its own length)
    pub hold: Option<f64>,
    /// held till it is released (DIRECT_OPEN): in a script as with no hold given
    pub open: bool,
}

/// A number as Python's `number` of clean_direction takes it: an int or a finite float, not a bool.
fn number(v: &Value) -> Option<f64> {
    match v {
        Value::Number(n) => n.as_f64().filter(|x| x.is_finite()),
        _ => None,
    }
}

fn within(what: &str, v: Option<&Value>, lo: f64, hi: f64) -> Result<f64, EngineError> {
    match v.and_then(number) {
        Some(x) if lo <= x && x <= hi => Ok(x),
        _ => Err(input(format!("direct.{what}: {} to {}", py_repr(lo), py_repr(hi)))),
    }
}

/// `d.get(key)`: a member that is null is none.
fn member<'a>(d: &'a Map<String, Value>, key: &str) -> Option<&'a Value> {
    d.get(key).filter(|v| !v.is_null())
}

fn members<'a>(what: &str, got: &'a Value, known: &[&str]) -> Result<&'a Map<String, Value>, EngineError> {
    match got {
        Value::Object(d) if d.keys().all(|k| known.contains(&k.as_str())) => Ok(d),
        _ => Err(input(format!("direct{what}: an object of {}", known.join(", ")))),
    }
}

impl Direction {
    /// acting.py: clean_direction (465). A direction from what was written ({"feel"?, "parts"?, "gaze"?, "head"?,
    /// "hold"?}). An error names the member, never what was written in it.
    pub fn clean(rules: &Rules, d: &Value) -> Result<Direction, EngineError> {
        let d = members("", d, &["feel", "parts", "gaze", "head", "hold"])?;
        let (feel, parts, gaze, head, hold) = (member(d, "feel"), member(d, "parts"), member(d, "gaze"), member(d, "head"), member(d, "hold"));
        if feel.is_none() && gaze.is_none() && head.is_none() {
            return Err(input("direct: a feel, a gaze or a head"));
        }
        let open = hold.is_some_and(|h| h.as_str() == Some(rules.direct_open.as_str()));
        let mut out = Direction { feel: None, parts: Parts::default(), gaze: None, head: None, hold: None, open };
        if let Some(head) = head {
            let moves: Option<Vec<String>> = head.as_array().and_then(|moves| {
                moves.iter().map(|m| m.as_str().filter(|m| rules.direct_heads.iter().any(|h| h == m)).map(str::to_string)).collect()
            });
            match moves {
                Some(moves) if !moves.is_empty() && moves.len() <= rules.direct_head_moves => out.head = Some(moves),
                _ => return Err(input(format!("direct.head: 1 to {} of {}", rules.direct_head_moves, rules.direct_heads.join(", ")))),
            }
        }
        if let Some(feel) = feel {
            let feel = members(".feel", feel, &["name", "level"])?;
            let name = feel.get("name").and_then(Value::as_str).filter(|n| rules.split.get(n).is_some() && *n != "neutral");
            let Some(name) = name else { return Err(input("direct.feel.name: a feeling the actor has")) };
            let level = match feel.get("level") {
                None => rules.direct_level,
                given => within("feel.level", given, 0.0, 1.0)?,
            };
            out.feel = Some((name.to_string(), level));
        }
        if let Some(parts) = parts {
            let parts = members(".parts", parts, &["gesture", "mark", "effects"])?;
            if feel.is_none() {
                return Err(input("direct.parts: the parts of a feel"));
            }
            if let Some(gesture) = parts.get("gesture") {
                match gesture.as_str() {
                    Some(g) if g == "none" || rules.gesture_tags.iter().any(|(_, known)| known == g) => out.parts.gesture = Some(g.to_string()),
                    _ => return Err(input("direct.parts.gesture: one the actor has, or \"none\"")),
                }
            }
            if let Some(mark) = parts.get("mark") {
                match mark.as_str() {
                    Some(m) if m == "none" || rules.mark_clips.get(m).is_some() => out.parts.mark = Some(m.to_string()),
                    _ => return Err(input("direct.parts.mark: one the actor has, or \"none\"")),
                }
            }
            if let Some(effects) = parts.get("effects") {
                let names: Option<Vec<&str>> = effects.as_array().and_then(|names| names.iter().map(Value::as_str).collect());
                let known = |n: &str| rules.effect_names.iter().any(|e| e == n);
                let one_of_a_kind = |names: &[&str]| rules.effect_exclusive.iter().all(|group| group.iter().filter(|e| names.contains(&e.as_str())).count() <= 1);
                match names {
                    Some(names) if names.iter().all(|n| known(n)) && one_of_a_kind(&names) => {
                        let mut kept: Vec<String> = Vec::new();
                        for n in names {
                            if !kept.iter().any(|k| k == n) {
                                kept.push(n.to_string());
                            }
                        }
                        out.parts.effects = Some(kept);
                    }
                    _ => return Err(input("direct.parts.effects: a list of effects the actor has, one of a kind")),
                }
            }
        }
        if let Some(gaze) = gaze {
            let gaze = members(".gaze", gaze, &["to", "each", "order", "natural", "repeat"])?;
            let to = gaze.get("to").and_then(Value::as_array).filter(|to| !to.is_empty() && to.len() <= rules.direct_places);
            let Some(to) = to else { return Err(input(format!("direct.gaze.to: 1 to {} places", rules.direct_places))) };
            let mut places = Vec::with_capacity(to.len());
            for p in to {
                let place = match p {
                    Value::String(name) if *name == rules.direct_other => Some(Place::Other),
                    Value::String(name) if rules.direct_looks.get(name).is_some() => Some(Place::Named(name.clone())),
                    Value::Array(xy) if xy.len() == 2 => match (number(&xy[0]), number(&xy[1])) {
                        (Some(x), Some(y)) if (-1.0..=1.0).contains(&x) && (-1.0..=1.0).contains(&y) => Some(Place::At(x, y)),
                        _ => None,
                    },
                    _ => None,
                };
                match place {
                    Some(place) => places.push(place),
                    None => return Err(input(format!("direct.gaze.to: a direction's name, \"{}\" or [x, y] within -1 to 1", rules.direct_other))),
                }
            }
            let random = match gaze.get("order") {
                None => false,
                Some(Value::String(order)) if order == "listed" => false,
                Some(Value::String(order)) if order == "random" => true,
                Some(_) => return Err(input("direct.gaze.order: \"listed\" or \"random\"")),
            };
            let mut flags = [true, false];
            for (k, flag) in ["natural", "repeat"].into_iter().enumerate() {
                match gaze.get(flag) {
                    None => {}
                    Some(Value::Bool(b)) => flags[k] = *b,
                    Some(_) => return Err(input(format!("direct.gaze.{flag}: true or false"))),
                }
            }
            let each = match gaze.get("each") {
                None => rules.direct_each,
                given => within("gaze.each", given, rules.direct_each_range[0], rules.direct_each_range[1])?,
            };
            out.gaze = Some(Gaze { to: places, each, random, natural: flags[0], repeat: flags[1] });
        }
        if let Some(hold) = hold {
            if !out.open {
                out.hold = Some(within("hold", Some(hold), rules.direct_hold_range[0], rules.direct_hold_range[1])?);
            }
        }
        Ok(out)
    }

    /// `json.dumps({k: v for k, v in direct.items() if k != "open"}, sort_keys=True, ensure_ascii=False)` of the
    /// direction as clean_direction makes it: what its random order and stays are drawn from.
    pub fn json(&self) -> String {
        let text = |s: &str| serde_json::to_string(s).unwrap_or_default();
        let list = |items: &[String]| format!("[{}]", items.iter().map(|s| text(s)).collect::<Vec<_>>().join(", "));
        let feel = match &self.feel {
            Some((name, level)) => format!("[{}, {}]", text(name), py_repr(*level)),
            None => "null".into(),
        };
        let gaze = match &self.gaze {
            Some(g) => {
                let to: Vec<String> = g.to.iter().map(|p| match p {
                    Place::Named(name) => text(name),
                    Place::Other => text("other"),
                    Place::At(x, y) => format!("[{}, {}]", py_repr(*x), py_repr(*y)),
                }).collect();
                format!("{{\"each\": {}, \"natural\": {}, \"order\": {}, \"repeat\": {}, \"to\": [{}]}}", py_repr(g.each), g.natural,
                        text(if g.random { "random" } else { "listed" }), g.repeat, to.join(", "))
            }
            None => "null".into(),
        };
        let head = self.head.as_ref().map_or("null".into(), |h| list(h));
        let hold = self.hold.map_or("null".into(), py_repr);
        let mut parts = Vec::new();
        if let Some(effects) = &self.parts.effects {
            parts.push(format!("\"effects\": {}", list(effects)));
        }
        if let Some(gesture) = &self.parts.gesture {
            parts.push(format!("\"gesture\": {}", text(gesture)));
        }
        if let Some(mark) = &self.parts.mark {
            parts.push(format!("\"mark\": {}", text(mark)));
        }
        format!("{{\"feel\": {feel}, \"gaze\": {gaze}, \"head\": {head}, \"hold\": {hold}, \"parts\": {{{}}}}}", parts.join(", "))
    }
}

/// A move of the head a direction makes: (nod | shake | bow | tilt, the side a tilt goes to, s it starts).
#[derive(Debug, Clone, PartialEq)]
pub struct HeadMove {
    pub kind: String,
    pub side: f64,
    pub at: f64,
}

/// A place the eyes stay on: (x, y, s they come to it, s they leave it).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Stop {
    pub x: f64,
    pub y: f64,
    pub arrive: f64,
    pub leave: f64,
}

/// When a direction is acted (acting.direction_span).
#[derive(Debug, Clone, PartialEq)]
pub struct Span {
    /// s its feeling is on (None: it has none)
    pub on: Option<f64>,
    pub stops: Vec<Stop>,
    pub head: Vec<HeadMove>,
    /// s it is held to
    pub stop: f64,
    /// s the avatar is at rest again, looking ahead
    pub end: f64,
    /// s the next line may start
    pub next: f64,
}

/// acting.py: direction_gesture (614). (gesture, size) a direction's feeling makes, or None.
pub fn direction_gesture(rules: &Rules, direct: &Direction) -> Result<Option<(String, f64)>, EngineError> {
    let Some((top, level)) = &direct.feel else { return Ok(None) };
    if let Some(named) = &direct.parts.gesture {
        return Ok(if named == "none" { None } else { Some((named.clone(), 1.0)) });
    }
    let split = rules.split.get(top).ok_or_else(|| input("direct.feel.name: a feeling the actor has"))?;
    let own = recipe(rules, &split.face, &split.act)?.gesture;
    if let Some((name, need)) = &own {
        if *level >= *need {
            return Ok(Some((name.clone(), if name == "hop" && top == "joy" { rules.joy_hop } else { 1.0 })));
        }
        if rules.gesture_small.iter().any(|g| g == name) && *level >= rules.gesture_small_from {
            return Ok(Some((name.clone(), rules.gesture_small_size)));
        }
    }
    Ok(None)
}

/// A place's gaze (x, y): the other avatar is at `toward` (or ahead).
fn place_xy(rules: &Rules, place: &Place, toward: Option<f64>) -> (f64, f64) {
    match place {
        Place::Other => (toward.filter(|t| *t != 0.0).unwrap_or(0.0), 0.0),
        Place::Named(name) => rules.direct_looks.get(name).map_or((0.0, 0.0), |[x, y]| (*x, *y)),
        Place::At(x, y) => (*x, *y),
    }
}

/// acting.py: direction_span (632). When a direction laid from `t` is acted; `label`: its line's number (or the
/// idle pick's "<line>.<who>.<k>"), which with the direction seeds its random order and stays; `toward`: the gaze x
/// of the other avatar. `gesture_hides_face`: the end of the face span (s from the gesture's start) of a gesture
/// whose effects take the place of face parts, when the direction's gesture is one.
pub fn direction_span(rules: &Rules, direct: &Direction, t: f64, label: &str, toward: Option<f64>, hides_until: Option<f64>) -> Span {
    span_held(rules, direct, t, label, toward, hides_until, None)
}

/// direction_span held to `held_to` (s) instead of its own hold (a live chat's direction held till it is released:
/// to the plan's end, or past the moment it is cut there), its last place stayed on till then when it does not
/// repeat. Its random order and stays are drawn as for its own hold: up to the earlier of two such ends the spans
/// are the same.
pub fn span_held(rules: &Rules, direct: &Direction, t: f64, label: &str, toward: Option<f64>, hides_until: Option<f64>, held_to: Option<f64>) -> Span {
    let mut rng = PyRandom::new(seed_of(&format!("{label}:direct:{}", direct.json())));
    let feel = direct.feel.is_some();
    let on = feel.then_some(t + rules.ease_in);
    let held_from = on.unwrap_or(t);
    let round_of = |rng: &mut PyRandom, gaze: &Gaze, last: Option<&Place>| -> Vec<(Place, f64)> {
        let mut places = gaze.to.clone();
        if gaze.random {
            rng.shuffle(&mut places);
            if last.is_some_and(|last| places.len() > 1 && places[0] == *last) {
                let first = places.remove(0);
                places.push(first);
            }
        }
        places.into_iter().map(|p| {
            let stay = gaze.each * if gaze.natural { rng.uniform(rules.direct_vary[0], rules.direct_vary[1]) } else { 1.0 };
            (p, stay)
        }).collect()
    };
    let mut head = Vec::new();
    let mut at = t;
    for name in direct.head.iter().flatten() {
        let kind = name.split('_').next().unwrap_or(name).to_string();
        let side = match name.as_str() {
            "tilt_left" => -1.0,
            "tilt_right" => 1.0,
            _ if kind == "tilt" => rng.choice(&[-1.0, 1.0]),
            _ => 0.0,
        };
        head.push(HeadMove { kind: kind.clone(), side, at });
        at += rules.direct_head_lengths.get(&kind).copied().unwrap_or(0.0) + rules.direct_head_gap;
    }
    let moved = if head.is_empty() { 0.0 } else { at - rules.direct_head_gap - t };
    let first = direct.gaze.as_ref().map_or(Vec::new(), |gaze| round_of(&mut rng, gaze, None));
    let (mut once, mut was): (f64, Option<&Place>) = (0.0, None);
    for (p, stay) in &first {
        once += (if was.is_none_or(|was| was != p) { rules.direct_shift } else { 0.0 }) + stay;
        was = Some(p);
    }
    let hold = direct.hold.unwrap_or_else(|| py_max(py_max(if feel { rules.emoji_hold } else { 0.0 }, t + once - held_from), t + moved - held_from));
    let mut stop = held_to.unwrap_or(held_from + hold);
    if let (Some(on), Some(face_off)) = (on, hides_until) {
        stop = py_max(stop, on - rules.gesture_lead + face_off + 0.1);
    }
    let mut stops: Vec<Stop> = Vec::new();
    let mut at = t;
    let mut was: Option<Place> = None;
    let mut todo = Some(first);
    while let Some(round) = todo.take() {
        if round.is_empty() {
            break;
        }
        let mut finished = true;
        for (p, stay) in round {
            let arrive = at + if was.as_ref().is_none_or(|was| *was != p) { rules.direct_shift } else { 0.0 };
            if arrive >= stop - 1e-9 {
                finished = false;
                break;
            }
            let (x, y) = place_xy(rules, &p, toward);
            stops.push(Stop { x, y, arrive, leave: py_min(arrive + stay, stop) });
            at = stops[stops.len() - 1].leave;
            was = Some(p);
        }
        if finished {
            match direct.gaze.as_ref() {
                Some(gaze) if gaze.repeat => todo = Some(round_of(&mut rng, gaze, was.as_ref())),
                // (held till it is released: the eyes stay on the last place)
                _ if held_to.is_some() => {
                    if let Some(last) = stops.last_mut() {
                        last.leave = stop;
                    }
                }
                _ => {}
            }
        }
    }
    let end = stop + if feel { rules.ease_in } else { rules.direct_shift };
    Span { on, stops, head, stop, end, next: end + rules.lead + rules.ease_in + 0.1 }
}

/// acting.py: clean_wait (557). s a line {"wait"} lasts.
pub fn clean_wait(rules: &Rules, seconds: f64) -> Result<f64, EngineError> {
    let [lo, hi] = rules.wait_range;
    if seconds.is_finite() && lo <= seconds && seconds <= hi {
        return Ok(seconds);
    }
    Err(input(format!("wait: {} to {} s", py_repr(lo), py_repr(hi))))
}

/// What an avatar does by itself while it waits: (s it starts, the idle preset's id, its direction, its span).
#[derive(Debug, Clone)]
pub struct Pick {
    pub start: f64,
    pub id: String,
    pub direct: Direction,
    pub span: Span,
}

/// acting.py: idle_picks (565). What an avatar does by itself while it waits from `t0` to `t1`, in time order: a moment
/// of waiting first (IDLE_FIRST), a rest after each (IDLE_GAP), not one of its last IDLE_RECENT again, all over
/// IDLE_END s before the waiting is. `seed`: what its picks are drawn from ("<line>:wait:<who>" in Python) and
/// `label`: what each pick's span is labelled with before ".<k>" ("<line>.<who>" in Python). `fits`: whether a pick
/// laid is taken, given where it starts and its span (Python's: it is over IDLE_END s before t1); the first that is
/// not ends the picks.
pub fn idle_picks(
    rules: &Rules,
    seed: &str,
    label: &str,
    t0: f64,
    toward: Option<f64>,
    hides: &dyn Fn(&Direction) -> Result<Option<f64>, EngineError>,
    fits: &mut dyn FnMut(f64, &Span) -> bool,
) -> Result<Vec<Pick>, EngineError> {
    IdleDraw::new(rules, seed, label, t0).picks(rules, toward, hides, fits)
}

/// Where idle_picks stands as it draws (its random numbers, the picks it may not make again, how many it made, where
/// the next starts): a wait carried over a fold goes on from where it stood, as if there had been no fold.
#[derive(Clone)]
pub struct IdleDraw {
    rng: PyRandom,
    label: String,
    /// the ids of the picks made (the last IDLE_RECENT; all of them if that is 0, as `out[-0:]` is the whole list)
    made: Vec<String>,
    count: usize,
    /// s the next starts
    at: f64,
}

impl std::fmt::Debug for IdleDraw {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "IdleDraw {{ {}.{} at {} }}", self.label, self.count, self.at)
    }
}

impl IdleDraw {
    /// A wait from `t0`: its first pick a moment later (IDLE_FIRST).
    pub fn new(rules: &Rules, seed: &str, label: &str, t0: f64) -> IdleDraw {
        let mut rng = PyRandom::new(seed_of(seed));
        let at = t0 + rng.uniform(rules.idle_first[0], rules.idle_first[1]);
        IdleDraw { rng, label: label.to_string(), made: Vec::new(), count: 0, at }
    }

    /// s the next pick starts.
    pub fn next_at(&self) -> f64 {
        self.at
    }

    /// The same, its times `by` s later (a chat folded: the plans' 0 moved).
    pub fn shifted(&self, by: f64) -> IdleDraw {
        IdleDraw { at: self.at + by, ..self.clone() }
    }

    /// The idle presets, made directions.
    fn presets(rules: &Rules) -> Result<Vec<(&str, Direction)>, EngineError> {
        rules.direct_presets.iter().filter(|p| p.group == "idle").map(|p| Ok((p.id.as_str(), Direction::clean(rules, &p.direct)?))).collect()
    }

    /// The next pick, drawn (None: no preset to pick).
    fn next(&mut self, rules: &Rules, idle: &[(&str, Direction)], toward: Option<f64>, hides: &dyn Fn(&Direction) -> Result<Option<f64>, EngineError>) -> Result<Option<Pick>, EngineError> {
        let recent: &[String] = if idle.len() > 1 {
            let n = rules.idle_recent.min(idle.len() - 1);
            let from = if n == 0 { 0 } else { self.made.len().saturating_sub(n) };
            &self.made[from..]
        } else {
            &[]
        };
        let free: Vec<usize> = (0..idle.len()).filter(|&k| !recent.iter().any(|id| id == idle[k].0)).collect();
        if free.is_empty() {
            return Ok(None);
        }
        let (id, direct) = &idle[free[self.rng.below(free.len() as u32) as usize]];
        let span = direction_span(rules, direct, self.at, &format!("{}.{}", self.label, self.count), toward, hides(direct)?);
        Ok(Some(Pick { start: self.at, id: id.to_string(), direct: direct.clone(), span }))
    }

    /// The pick drawn is made: the next starts a rest after it (IDLE_GAP).
    fn made(&mut self, rules: &Rules, pick: &Pick) {
        self.made.push(pick.id.clone());
        if rules.idle_recent > 0 && self.made.len() > rules.idle_recent {
            self.made.remove(0);
        }
        self.count += 1;
        self.at = pick.span.end + self.rng.uniform(rules.idle_gap[0], rules.idle_gap[1]);
    }

    /// The picks from here on, while `fits` takes them (given where each starts and its span).
    pub fn picks(&self, rules: &Rules, toward: Option<f64>, hides: &dyn Fn(&Direction) -> Result<Option<f64>, EngineError>,
                 fits: &mut dyn FnMut(f64, &Span) -> bool) -> Result<Vec<Pick>, EngineError> {
        let idle = IdleDraw::presets(rules)?;
        let mut draw = self.clone();
        let mut out = Vec::new();
        while let Some(pick) = draw.next(rules, &idle, toward, hides)? {
            if !fits(pick.start, &pick.span) {
                break;
            }
            draw.made(rules, &pick);
            out.push(pick);
        }
        Ok(out)
    }

    /// Where it stands at `t`: past the picks over by then (the one being made at `t`, if any, still to draw).
    pub fn at(&self, rules: &Rules, t: f64, toward: Option<f64>, hides: &dyn Fn(&Direction) -> Result<Option<f64>, EngineError>) -> Result<IdleDraw, EngineError> {
        let idle = IdleDraw::presets(rules)?;
        let mut draw = self.clone();
        loop {
            let mut ahead = draw.clone();
            match ahead.next(rules, &idle, toward, hides)? {
                Some(pick) if pick.span.end <= t => {
                    ahead.made(rules, &pick);
                    draw = ahead;
                }
                _ => return Ok(draw),
            }
        }
    }
}
