//! A line the avatar says (pipeline/acting.py: perform, 1776-2102): the mood its sentences wear, the glance before an
//! answer, then sentence by sentence the face, the mouth, the head, the eyes, the marks, the gestures and the effects.
//! The random numbers are the line's own (Stage::rng), drawn in Python's order: a draw Python makes is made here at
//! the same place, one it does not make is not.
use super::moves::{ask, bob, bowed_until, bowing, curve, direct, grown, micro, nod_head, question_kind, raspberry};
use super::{check_time, input, rules_error, Said, Stage, EXPR};
use crate::feeling::{at_once, behavior, blend, budget, pause_after, point_of, recipe, LineIn, Sentence, Under};
use crate::mood::{felt_step, mood_worn, Moods};
use crate::mouth::{intonation, latin, mouth_beats, opening, syllable_mouths, MouthBeat, Pose as MouthPose, Syllable};
use crate::performance::{Effect, Line};
use crate::pynum::{py_max, py_min, py_round, py_sum};
use crate::rules::{Behavior, Rules};
use crate::text;
use crate::EngineError;

/// `(PAUSE.get(s.end[:1], 0.3) if s.end else 0.35)`: the rest after a sentence, before its feeling's pace.
fn rest_after(rules: &Rules, s: &Sentence) -> f64 {
    if s.end.is_empty() { 0.35 } else { pause_after(rules, &s.end, 0.3) }
}

/// `sum(1 for ch in text[:upto] if jamo(ch) or ch.lower() in LATIN_MOUTH)`: the syllables said before a place.
fn syllables_before(rules: &Rules, text: &[char], upto: usize) -> usize {
    text.iter().take(upto).filter(|ch| text::jamo(rules, **ch).is_some() || latin(rules, **ch).is_some()).count()
}

/// acting.py: share_of. The name whose share x (0 to 1) falls in, of [(name, share)] laid end to end (the last past
/// their sum).
fn share_of(shares: &[(String, f64)], mut x: f64) -> &str {
    for (name, share) in shares {
        if x < *share {
            return name;
        }
        x -= share;
    }
    shares.last().map_or("", |(name, _)| name.as_str())
}

/// `any(w in text for w in words)`.
fn any_in(words: &[String], text: &[char]) -> bool {
    words.iter().any(|w| text::contains(text, w))
}

/// acting.py: perform (1972-2019). The mouth of a sentence: each beat opens to its vowel, lips shut on ㅁㅂㅍ, closed
/// at the end; as wide as the feeling speaks (a sad voice barely opens, a glad one opens wide). A random number a
/// beat. -> the beats.
fn mouth_of(stage: &mut Stage, s: &Sentence, sylls: &[Syllable], mood: &Behavior) -> Vec<MouthBeat> {
    let rules = stage.rules;
    let channels = &rules.mouth_channels;
    let of = |pose: &MouthPose, ch: &str| pose.iter().find(|(c, _)| c == ch).map_or(0.0, |(_, v)| *v);
    let laughs = |pose: &MouthPose| pose.iter().any(|(c, _)| *c == rules.laugh);
    for ch in channels {
        // shut until the first syllable (not opening across the pause before)
        stage.mouth.add(ch, s.start, 0.0);
    }
    let beats_of = mouth_beats(rules, sylls);
    for (n, beat) in beats_of.iter().enumerate() {
        let (a, b, pose) = (beat.a, beat.b, &beat.pose);
        let mut peak = beat.peak;
        let mut scale = (0.85 + 0.3 * stage.rng.random()) * mood.mouth;
        // as a sentence is said: louder at the start, trailing off, each word stressed on its start
        let before = n.checked_sub(1).and_then(|p| beats_of.get(p));
        let new_word = before.is_none_or(|before| a - before.b > 0.005);
        scale *= intonation(rules, n, beats_of.len(), &s.end) * if new_word { rules.word_stress } else { 1.0 };
        if laughs(pose) && scale != 0.0 {
            // a laugh's bursts all alike (on the laughing face's own open mouth)
            scale = 1.0;
        }
        let mut peak_open = opening(rules, pose) * scale;
        if 0.0 < peak_open && peak_open < rules.mouth_peak_min {
            // a narrow vowel (ㅣ, ㅡ) still opens enough to be a beat
            scale *= rules.mouth_peak_min / peak_open;
            peak_open = rules.mouth_peak_min;
        }
        // shut through the pause, not opening across it
        let after_pause = before.is_some_and(|before| a - before.b > rules.mouth_pause);
        if beat.shut_start {
            // lips pressed for the consonant, a couple of frames, then open
            for ch in channels {
                stage.mouth.add(ch, a - 0.02, 0.0);
                stage.mouth.add(ch, a + rules.lips_hold, 0.0);
            }
            peak = py_max(peak, a + rules.lips_hold + 0.05);
        } else if after_pause {
            for ch in channels {
                stage.mouth.add(ch, a - 0.02, 0.0);
            }
        }
        for ch in channels {
            stage.mouth.add(ch, peak, of(pose, ch) * scale);
        }
        if beat.shut_end {
            // the lips close on the consonant and hold a moment
            for ch in channels {
                stage.mouth.add(ch, b - rules.lips_hold, 0.0);
                stage.mouth.add(ch, b, 0.0);
            }
        } else if let Some(nxt) = beats_of.get(n + 1).filter(|nxt| !nxt.shut_start) {
            // the jaw comes up between beats: closed on a pause, half way else, already shaped toward the next vowel
            let dip = if nxt.a - b > rules.mouth_pause { 0.0 } else { rules.mouth_dip };
            let toward: Vec<f64> = channels.iter().map(|ch| (1.0 - rules.coarticulate) * of(pose, ch) + rules.coarticulate * of(&nxt.pose, ch)).collect();
            // never less than MOUTH_SWING below this beat's peak and the next one's: a jaw coming up half way and
            // opening again at once trembled
            let next_open = py_max(rules.mouth_peak_min, opening(rules, &nxt.pose) * scale);
            let up = py_sum(toward.iter().copied()) * scale * dip;
            let k_up = if up != 0.0 { py_min(1.0, py_max(0.0, py_min(peak_open, next_open) - rules.mouth_swing) / up) } else { 1.0 };
            for (ch, toward) in channels.iter().zip(&toward) {
                stage.mouth.add(ch, if dip != 0.0 { b } else { b + 0.03 }, toward * scale * dip * k_up);
            }
        }
    }
    for ch in channels {
        stage.mouth.add(ch, s.stop + 0.08, 0.0);
    }
    beats_of
}

/// acting.py: perform (1776-2102). A line the avatar says, from the stage's time on: `sentences` are parse_line's,
/// `before` what came before the line (its speaker's mood, whether it answers a question).
pub(super) fn speak(stage: &mut Stage, line: &LineIn, before: &Moods, mut sentences: Vec<Sentence>) -> Result<(), EngineError> {
    let rules = stage.rules;
    let line_no = stage.line_no;
    // the mood (with_moods): a plain sentence wears it, the others feel over it; felt sentences feed it
    let mut felt_mood = before.mood.clone();
    let mut unders: Vec<Under> = Vec::with_capacity(sentences.len());
    for s in sentences.iter_mut() {
        let worn = mood_worn(rules, &felt_mood)?;
        if let (true, Some((mix, level))) = (s.plain, &worn) {
            s.emotion = mix.clone();
            s.intensity = *level;
        }
        unders.push(if s.plain { None } else { worn });
        felt_mood = felt_step(rules, &felt_mood, s);
    }
    if stage.at_once {
        // shown whole: acted in short (AT_ONCE_*)
        (sentences, unders) = at_once(rules, sentences, unders, stage.syllable)?;
    }
    // a classifier's line (beats) or one tagged so: the gestures are its cues' and tags' alone, the word and feeling
    // rules off. A classifier's line (not one of tags only): its feelings are the model's, so a strong one gestures as
    // the rules' would, and a word's gesture comes when the model's feeling agrees with it (GESTURE_AGREE)
    let has_beats = line.beats.as_ref().is_some_and(|beats| !beats.is_empty());
    let tags_only = sentences.iter().any(|s| s.tags.contains(&rules.tags_only));
    let (ruled, modeled) = (!has_beats && !tags_only, has_beats && !tags_only);
    // feelings too brief or too many for a face of their own: glances
    let passing = budget(rules, &mut sentences, stage.syllable)?;
    let clean = text::without_tags(&text::chars(&line.text));
    let line_t0 = stage.t;
    stage.lines.push(Said {
        line: Line { speaker: "bot".into(), text: text::strip(&clean).iter().collect(), line: line_no, t0: line_t0, t1: line_t0, chars: Vec::new() },
        ends: Vec::new(),
    });
    // Performance.lines "chars": a sentence's place in the line's text
    let (mut chars, mut found): (Vec<(u32, f64)>, usize) = (Vec::new(), 0);
    let lead = clean.len() - text::lstrip(&clean).len();
    let said_at = |n: usize, t: f64| -> Result<(u32, f64), EngineError> {
        let n = n.checked_sub(lead).and_then(|n| u32::try_from(n).ok()).ok_or_else(|| input("a sentence is not where its line has it"))?;
        Ok((n, py_round(t, 3)))
    };
    let syll_total: usize = sentences.iter().map(|s| s.text.iter().filter(|c| text::jamo(rules, **c).is_some() || text::py_isalpha(**c)).count()).sum();
    let (first_text, first_mix, first_level) = match sentences.first() {
        Some(s) => (s.text.clone(), s.emotion.clone(), s.intensity),
        None => return Err(input("a line with no sentence to say")),
    };
    // (an answer to a question that is not a plain yes or no: a moment to think first, the eyes up)
    let first_said = text::first_word(&first_text);
    let answering = before.asked && !rules.yes_words.contains(&first_said) && !rules.no_words.contains(&first_said) && syll_total > 8;
    let thoughtful = (first_mix.get("think").is_some() || syll_total > 30 || answering) && !sentences.iter().any(|s| s.cap.is_some_and(|cap| cap != 0.0));
    let first = behavior(rules, &first_mix, first_level, None)?;
    // before answering: a glance away to find the words (up when thinking), then back to the listener
    if thoughtful || (line_no > 0 && stage.rng.random() < py_max(0.5, first.look_away)) {
        let mood = if thoughtful && first.look_to.is_none() { Behavior { look_to: Some([0.55, -0.45]), ..first.clone() } } else { first.clone() };
        let pause = if thoughtful { 0.7 } else { 0.35 };
        stage.glance(stage.t, pause, &mood, 0.4);
        stage.t += pause;
    }
    // (a 메롱 in the line winks itself; thanks, sorry said first bow: direct)
    let line_teases = sentences.iter().any(|x| any_in(&rules.raspberry, &x.text));
    let line_bows = rules.bow_words.iter().any(|w| first_said.starts_with(w.as_str()));
    for k in 0..sentences.len() {
        let mut t = stage.t;
        let (top, face, act, parts, quiet) = {
            let s = &sentences[k];
            let top = s.emotion.top()?.to_string();
            let (face, act) = match s.face.as_deref().filter(|face| !face.is_empty()) {
                Some(face) => (face.to_string(), s.act.clone().unwrap_or_else(|| "none".to_string())),
                None => {
                    let split = rules.split.get(&top).ok_or_else(|| rules_error(format!("shared.json: rules.SPLIT has no {top}")))?;
                    (split.face.clone(), split.act.clone())
                }
            };
            // what this face does, with what its words do laid over (catalog/recipes.json)
            let parts = recipe(rules, &face, &act)?;
            let peak = sentences.iter().map(|x| x.intensity).fold(f64::NEG_INFINITY, py_max);
            // a quiet peak: the line's strongest sentence, at its fullest or turned to ("근데", "사실", after a "…")
            let turned = k.checked_sub(1).and_then(|p| sentences.get(p))
                .is_some_and(|prev| text::starts_with(&prev.end, "…") || rules.turn_words.contains(&text::first_word(&s.text)));
            let quiet = parts.quiet == Some(true) && s.intensity >= rules.accent_from && s.intensity == peak
                && !sentences.iter().take(k).any(|x| x.intensity == peak)
                && (s.intensity >= rules.quiet_from || turned);
            (top, face, act, parts, quiet)
        };
        let capped = sentences[k].cap.filter(|cap| *cap != 0.0);
        if quiet && capped.is_none() {
            // a quiet peak: a pause, the eyes down, then up to the listener
            let v = 0.35 * rules.gaze_gain; // (a small look: GAZE_GAIN)
            stage.gaze.pulse("gaze_y", t, &[(0.0, 0.0), (0.15, v), (rules.quiet_pause - 0.15, v), (rules.quiet_pause + 0.05, 0.0)]);
            stage.gaze_shifts.extend([t + 0.1, t + rules.quiet_pause]);
            t += rules.quiet_pause;
        }
        // a bitter smile: a laugh over a face that is not glad
        let bitter = rules.recipes.bitter_faces.contains(&face)
            && (act == "laugh" || act == "laugh_off" || !text::laugh_runs(&sentences[k].text).is_empty());
        sentences[k].start = t;
        // (the variation: how the head closes it, to which side; whether a word takes a beat, which: drawn every time)
        let end_move = share_of(&rules.vary_end, stage.vary.random());
        let end_side = stage.vary.choice(&[-1.0, 1.0]);
        let (beat_draw, beat_at) = (stage.vary.random(), stage.vary.random());
        // (whether a large move, which: VARY_MOVES)
        let (move_draw, move_at) = (stage.vary.random(), stage.vary.random());
        // a face never quite the same on both sides: each sentence's leans a little, to a side at random
        let mut pose = blend(rules, &sentences[k].emotion, sentences[k].intensity);
        let asym = stage.rng.choice(&[-1.0, 1.0]) * stage.rng.uniform(rules.asym[0], rules.asym[1]);
        match pose.iter_mut().find(|(ch, _)| ch == "asym") {
            Some(entry) => entry.1 = asym,
            None => pose.push(("asym".to_string(), asym)),
        }
        stage.emotion_to(pose, t - rules.lead);
        if let Some((mix, level)) = passing.get(&k) {
            // a feeling passing over the face held (budget), as the take does: region by region (REGION_LAG), its
            // mouth's weight on the lips (a shut one does not hide the teeth for a moment)
            for (ch, w) in blend(rules, mix, *level) {
                let keys: Vec<(f64, f64)> = rules.glance.iter().map(|&[a, v]| (a, v * w)).collect();
                if !ch.starts_with(EXPR) {
                    stage.accent.pulse(&ch, t - rules.lead, &keys);
                    continue;
                }
                for (region, lag) in rules.region_lag.iter() {
                    let on = if region == "mouth" { "lips" } else { region.as_str() };
                    stage.accent.pulse(&format!("{ch}@{on}"), t - rules.lead + lag, &keys);
                }
            }
        }
        let came_on = stage.onset(&sentences[k].emotion, sentences[k].intensity, t - rules.lead)?;
        let under = unders.get(k).ok_or_else(|| input("a sentence with no mood under it"))?.as_ref().map(|(mix, level)| (mix, *level));
        let mood = stage.mood_from(&sentences[k].emotion, sentences[k].intensity, t - rules.lead, under)?;
        if parts.tongue.is_some_and(|need| need != 0.0 && came_on && sentences[k].intensity >= need) && !quiet && !bitter && !sentences[k].hold {
            // the tongue out and back in as the feeling comes on, then the words ("웩": YUCK_*)
            stage.accent.pulse("mouth_open", t, &curve(&rules.yuck_mouth));
            stage.accent.pulse("tongue_out", t, &curve(&rules.yuck_tongue));
            let tongue_in = rules.yuck_tongue.last().map_or(0.0, |key| key[0]);
            for ch in &rules.mouth_channels {
                // (the words' mouth at rest meanwhile: their first eased in under the tongue)
                stage.mouth.add(ch, t, 0.0);
                stage.mouth.add(ch, t + tongue_in, 0.0);
            }
            t += rules.yuck_hold;
        }
        let (mut sylls, stop) = syllable_mouths(rules, &sentences[k].text, t, stage.syllable / mood.speed * if quiet { rules.quiet_slow } else { 1.0 })?;
        // (a plan cannot last this long, or hold this many keys: refused here, before what is laid over the sentence)
        check_time("a sentence ends", stop)?;
        stage.check_keys()?;
        sentences[k].stop = stop;
        let spoken = sylls.len(); // (the sentence's syllables, acted in short or not: how short it is, WHOLE_MAX)
        if let Some(cap) = capped.filter(|cap| stop - t > *cap) {
            // (acted in short: its start said, for its share of the time)
            let kept = sylls.iter().filter(|x| x.t1 <= t + cap).count();
            sylls.truncate(if kept >= 2 { kept } else { 2 });
            // (a sentence with nothing to say, a row of ㅠ or of digits: its share of the time passes in silence.
            // Python raises there, `sylls[-1]` of none: the engine takes the message)
            sentences[k].stop = sylls.last().map_or(t + cap, |last| last.t1);
        }
        sentences[k].syllables = sylls.clone();
        let s = &sentences[k];
        if let Some(at) = text::find_from(&clean, &s.text, found) {
            // each character said as its syllable starts; the end mark with the last
            found = at + s.text.len();
            for (i, syl) in text::syllable_chars(rules, &s.text).into_iter().zip(&sylls) {
                chars.push(said_at(at + i + 1, syl.t0)?);
            }
            chars.push(said_at(found + s.end.len(), s.stop)?);
        }
        let point = point_of(rules, &s.text, &top);
        // the emotion motion whole: a short line that says just this, strongly (a big motion: as strong as WHOLE_FROM
        // says), the model sure of it (or the rules by its word): WHOLE_*
        let motion = parts.motion.as_deref().filter(|motion| !motion.is_empty());
        let from = motion.and_then(|m| rules.whole_from.get(m)).copied().unwrap_or(0.0);
        let whole = motion.is_some() && (ruled || modeled) && spoken <= rules.whole_max
            && s.intensity >= py_max(rules.accent_from, from)
            && s.sure.map_or(point.is_some(), |sure| sure >= rules.whole_min_p)
            && !quiet && !bitter && !s.hold;
        let mark = parts.mark.as_deref().filter(|mark| !mark.is_empty());
        if quiet || bitter || s.hold {
            // (a quiet peak, a bitter smile, a feeling held in: no mark)
        } else if mark.is_some() && (point.is_some() || whole) {
            // on the word that says the feeling
            let n = syllables_before(rules, &s.text, point.unwrap_or(0));
            let at = sylls.get(n.min(sylls.len().saturating_sub(1))).map_or(t + 0.05, |syl| syl.t0);
            stage.mark(mark, s.intensity, at, s.stop + 0.1, rules.mark_point_from);
        } else if came_on {
            // with the face at its fullest
            stage.mark(mark, s.intensity, t + 0.05, s.stop + 0.1, rules.mark_from);
        }
        if came_on && s.intensity >= rules.accent_from {
            // what the feeling does besides its face (the recipe's parts)
            let (start, span) = (s.start, s.stop - s.start);
            let held = |v: f64| [(-0.2, 0.0), (0.35, v), (py_max(0.6, span), v), (py_max(0.6, span) + 0.5, 0.0)];
            if parts.bob == Some(true) && !whole && !bitter {
                // the body bobs twice (the laugh's bounce, smaller)
                stage.body.pulse("bounce", start, &bob(rules));
            }
            if parts.wink == Some(true) && !bitter && !s.tags.iter().any(|tag| tag == "윙크") && !line_teases {
                sentences[k].tags.push("윙크".to_string()); // a wink as the words end (direct)
            }
            if parts.head.as_deref() == Some("bow") && !sentences[k].tags.iter().any(|tag| tag == "꾸벅") && !line_bows {
                sentences[k].tags.push("꾸벅".to_string());
            }
            let side = stage.rng.choice(&[-1.0, 1.0]);
            for part in parts.held.iter().flatten() {
                let keys = held(if part.sided { part.value * side } else { part.value });
                if part.layer == "head" {
                    // (the head's: one of its small moves, grown)
                    stage.head.pulse(&part.channel, start, &grown(rules, &keys));
                } else {
                    stage.accent.pulse(&part.channel, start, &keys);
                }
            }
            if let Some(size) = parts.glance.filter(|size| *size != 0.0 && mood.look_away < rules.speak_away_from) {
                stage.glance(start + 0.15, 0.45, &Behavior { look_to: None, ..mood.clone() }, size);
            }
        }
        let s = &sentences[k];
        if bitter && s.intensity >= rules.mark_point_from {
            // the mouth smiles to one side as the laugh comes (its first burst; the end of the words for the act
            // alone) and as long as it lasts, one small bob
            let laughed: Vec<&Syllable> = sylls.iter().filter(|syl| syl.pose.iter().any(|(c, _)| *c == rules.laugh)).collect();
            let at = laughed.first().map_or_else(|| sylls.last().map_or(s.stop, |syl| syl.t1), |syl| syl.t0);
            let lasts = py_max(laughed.last().map_or(0.0, |syl| syl.t1 - at), rules.bitter_hold);
            for (ch, v) in &rules.bitter_smile {
                stage.accent.pulse(ch, at, &[(-0.2, 0.0), (0.1, *v), (lasts, *v), (lasts + 0.5, 0.0)]);
            }
            stage.body.pulse("bounce", s.stop - 0.3, &[(0.0, 0.0), (0.18, rules.bitter_bob), (0.45, 0.0)]);
        }
        for (name, need) in parts.effects.iter().flatten() {
            // the feeling this strong: its effect
            if s.intensity >= *need {
                // (a line that arrived as the effect was ending does not take it up again: live.rs)
                let on = stage.effects.iter().position(|e| e.name == *name && s.start - rules.lead - e.end <= rules.effect_join && stage.joins(e));
                match on.and_then(|on| stage.effects.get_mut(on)) {
                    Some(on) => on.end = s.stop + rules.effect_after,
                    None => stage.effects.push(Effect { start: py_max(0.3, s.start - rules.lead), end: s.stop + rules.effect_after, name: name.clone() }),
                }
            }
        }
        if came_on && rules.take_before.contains(&top) && s.intensity >= rules.take_from && t - rules.lead - rules.ease_in - rules.take_lead >= 0.0 {
            // the take, just before the face turns (after the start): region by region (REGION_LAG), its mouth on the
            // lips (the "o" shut over a face showing its teeth hid them a moment, as a glance's did)
            for (region, lag) in rules.region_lag.iter() {
                let on = if region == "mouth" { "lips" } else { region.as_str() };
                stage.accent.pulse(&format!("{EXPR}surprise@{on}"), t - rules.lead - rules.ease_in - rules.take_lead + lag, &curve(&rules.take));
            }
        }
        let merong = any_in(&rules.raspberry, &s.text);
        // the line's first word answers yes or no with the head, unless a tag in the line moves it already (below,
        // direct): until that nod or bow at the start is over (bowed), no other move of the head bows it
        let head_tagged = sentences.iter().flat_map(|x| &x.tags).any(|tag| {
            let name: Vec<char> = tag.split(':').next().unwrap_or("").chars().collect();
            rules.head_tags.contains(&text::strip(&name).iter().collect())
        });
        let answer = k == 0 && !head_tagged;
        let bowed = bowed_until(rules, s, answer);
        // (a lift of the head on a word: not over the sentence's close, 대박!, nor over its start's nod, 응 진짜!)
        let lifts = |at: f64, long: f64| at + long <= s.stop - rules.close_from && bowed.is_none_or(|bowed| at - 0.12 >= bowed);
        let stressed = rules.emphasis.iter().find_map(|w| text::find(&s.text, w));
        if let Some(stressed) = stressed.filter(|_| top != "neutral" && !merong) {
            // the face peaks on the stressed word
            let n = syllables_before(rules, &s.text, stressed);
            if let Some(syl) = sylls.get(n) {
                let at = syl.t0;
                for region in &rules.emphasis_on {
                    // (lagging as a feeling comes over the face, REGION_LAG)
                    let lag = rules.region_lag.get(region).ok_or_else(|| rules_error(format!("shared.json: rules.REGION_LAG has no {region}")))?;
                    stage.accent.pulse(&format!("{EXPR}{top}@{region}"), at + lag, &curve(&rules.emphasis_peak));
                }
                stage.accent.pulse("brow_raise", at, &[(-0.12, 0.0), (0.08, 0.35), (0.5, 0.0)]);
                if lifts(at, 0.45) {
                    nod_head(stage, at, &[(-0.12, 0.0), (0.08, -0.2 * mood.head), (0.45, 0.0)], true);
                }
            }
        } else if !merong && !quiet && !s.hold && beat_draw < rules.vary_beat && sylls.len() >= rules.vary_beat_min
            && mood.bob <= 0.02 && mood.tremble <= 0.01
        {
            // no stressed word: now and then a light beat on one (VARY_BEAT), a word in the middle (not the first, nor
            // the last: the sentence's close nods on it); not over a head already bobbing
            let mut words: Vec<usize> = (1..s.text.len()).filter(|&i| s.text[i - 1] == ' ' && s.text[i] != ' ').collect();
            words.pop();
            let at_syll: Vec<usize> = words.iter().map(|&i| syllables_before(rules, &s.text, i))
                .filter(|&n| n >= 1 && n + 3 <= sylls.len()).collect();
            if !at_syll.is_empty() {
                let n = at_syll[((beat_at * at_syll.len() as f64) as usize).min(at_syll.len() - 1)];
                let at = sylls[n].t0;
                stage.accent.pulse("brow_raise", at, &[(-0.12, 0.0), (0.08, rules.vary_beat_brow), (0.45, 0.0)]);
                if lifts(at, 0.4) {
                    nod_head(stage, at, &[(-0.12, 0.0), (0.08, -rules.vary_beat_nod * mood.head), (0.4, 0.0)], true);
                }
            }
        }
        // a body gesture: asked for by a tag, by a word (a greeting waves), or by a strong new feeling
        let asked: Vec<&str> = s.tags.iter().filter_map(|tag| rules.gesture_tags.get(tag)).map(String::as_str).collect();
        let agrees = |gesture: &str| rules.gesture_agree.get(gesture).is_some_and(|feelings| feelings.contains(&top));
        let mut worded: Vec<&str> = Vec::new();
        if ruled || modeled {
            for (g, words) in rules.gesture_words.iter() {
                if any_in(words, &s.text) && (ruled || (modeled && agrees(g))) {
                    worded.push(g);
                }
            }
            if !s.end.contains(&'?') && text::love_end(&s.text) {
                let agreed = ruled || rules.gesture_agree.get("thanks").ok_or_else(|| rules_error("shared.json: rules.GESTURE_AGREE has no thanks"))?.contains(&top);
                if agreed {
                    worded.insert(0, "thanks"); // the heart sent
                }
            }
        }
        if let Some(motion) = motion.filter(|_| whole) {
            // (after a word's own gesture: a greeting waves, a congratulation celebrates)
            worded.push(motion);
        }
        let (mut felt, mut size): (Option<&str>, f64) = (None, 1.0);
        if let Some((g, need)) = parts.gesture.as_ref().filter(|_| (ruled || modeled) && came_on && !quiet && !bitter && !s.hold) {
            if s.intensity >= *need {
                felt = Some(g);
            } else if rules.gesture_small.contains(g) && s.intensity >= rules.gesture_small_from {
                // a little weaker: a small one
                (felt, size) = (Some(g.as_str()), rules.gesture_small_size);
            }
        }
        if felt == Some("hop") && top == "joy" {
            size = rules.joy_hop;
        }
        if !merong {
            // (a rule's gesture: not the same again for a while, nor one rated awkward with the face)
            let made = stage.gestures.iter().map(|done| (done.start, done.name.as_str())).chain(stage.past_gestures.iter().map(|(at, name)| (*at, name.as_str())));
            let awkward = |g: &str| {
                rules.gesture_left_out.iter().any(|x| x == g)
                    || rules.gesture_skip_faces.get(g).is_some_and(|faces| faces.iter().any(|f| *f == face))
            };
            let rested = worded.iter().copied().chain(felt).find(|g| !made.clone().any(|(at, name)| name == *g && t - at < rules.gesture_rest) && !awkward(g));
            if let Some(g) = asked.first().copied().or(rested) {
                let small = felt == Some(g) && asked.is_empty() && worded.is_empty();
                let had = stage.gestures.len();
                stage.gesture(g, t - rules.gesture_lead, if small { size } else { 1.0 })?;
                if whole && stage.gestures.len() > had && motion == Some(g) {
                    // the emotion motion whole: its face over the acting's too (acting.Performance.wholes)
                    if let Some(last) = stage.gestures.last_mut() {
                        last.whole = true;
                    }
                }
            }
        }
        if merong {
            // one gesture, held still: nothing else of the face moves meanwhile (RASPBERRY_TIMES)
            let end = raspberry(stage, &mut sentences[k]);
            let start = sentences[k].start;
            for ch in &rules.mouth_channels {
                stage.mouth.add(ch, start, 0.0);
                stage.mouth.add(ch, end, 0.0);
            }
            stage.said(sentences[k].stop);
            stage.sentence_ends.push(end);
            stage.t = end + rules.lead + rules.ease_in; // the next face starts changing once the tongue is back in
            continue;
        }
        let beats_of = mouth_of(stage, s, &sylls, &mood);
        // the words said, the mouth settles as the feeling does (a smile, lips pressed, lips left parted) over the
        // pause after them
        let pause_after_words = rest_after(rules, s) * mood.pause;
        let merong_next = sentences.get(k + 1).is_some_and(|next| any_in(&rules.raspberry, &next.text));
        if let Some(settle) = rules.settle_mouth.get(&top).filter(|_| pause_after_words >= 0.3 && !merong_next) {
            // (the mouth holds still for a 메롱)
            let hold = py_min(0.9, pause_after_words + 0.3);
            let v = settle.value * s.intensity;
            // (on the lips, face_channels.LIPS: the lips pressed over a face shut already hid the teeth a moment)
            stage.accent.pulse(&format!("{}@lips", settle.name), s.stop, &[(0.0, 0.0), (0.2, v), (hold, v), (hold + 0.4, 0.0)]);
        }
        // the head with the words: bobbing on a glad voice, trembling on an angry or scared one
        if mood.bob > 0.02 {
            for syl in sylls.iter().take(sylls.len().saturating_sub(1)).step_by(3) {
                stage.head.pulse("head_nod", syl.t0, &[(0.0, 0.0), (0.12, mood.bob), (0.3, 0.0)]);
            }
        }
        if mood.tremble > 0.01 && s.stop - s.start > 0.3 {
            let n = ((s.stop - s.start) / 0.1) as usize;
            let mut keys = vec![(0.0, 0.0)];
            keys.extend((0..n).map(|i| ((i + 1) as f64 * 0.1, mood.tremble * if i % 2 == 1 { 1.0 } else { -1.0 })));
            keys.push(((n + 1) as f64 * 0.1, 0.0));
            stage.head.pulse("head_tilt", s.start, &keys);
        }
        // the head: a tilt on a question, a small nod to close a statement, up on an exclamation
        let h = mood.head;
        // (a laugh tosses the head with its bursts: no nod of the sentence's end over them)
        let laughs = |beat: &&MouthBeat| beat.pose.iter().any(|(c, _)| *c == rules.laugh);
        let laughing = beats_of.iter().any(|beat| laughs(&beat));
        // (the close does not nod over the head's own nod or bow from the start still going on: bowed, above)
        let closes = !laughing && bowed.is_none_or(|bowed| s.stop - rules.close_from >= bowed);
        let pause = rest_after(rules, s) * mood.pause + if quiet { rules.quiet_hold } else { 0.0 };
        // now and then a large move (VARY_MOVES), of those this place allows: a big nod or a tilt held closing a
        // statement, the head thrown back on an exclamation, the eyes far away between two sentences
        let stated = closes && !s.end.contains(&'?') && !s.end.contains(&'!');
        // (a big nod says yes: not where the head says no, an answer's first word or a 도리도리)
        let shaken = (answer && rules.no_words.contains(&text::first_word(&s.text))) || s.tags.iter().any(|tag| {
            let name: Vec<char> = tag.split(':').next().unwrap_or("").chars().collect();
            text::strip(&name).iter().collect::<String>() == "도리도리"
        });
        let between = k < sentences.len() - 1 && !quiet && !s.hold;
        // (a big nod, the head thrown back: not while another move bows it, a look down before a short sentence)
        let span = |keys: &[[f64; 2]]| (keys.first().map_or(0.0, |k| k[0]), keys.last().map_or(0.0, |k| k[0]));
        let (a, b) = span(&rules.vary_big_nod);
        let free = !bowing(stage, s.stop + a, s.stop + b);
        let allows = |m: &str| match m {
            "big_nod" => stated && !shaken && free,
            "tilt_hold" => stated && mood.tremble <= 0.01,
            "chin_up" => closes && s.end.contains(&'!') && !s.end.contains(&'?') && mood.tremble <= 0.01 && free,
            "look_aside" => between,
            // (a feeling that looks its own way looks there, far)
            _ => between && mood.look_to.is_none(),
        };
        let allowed: Vec<&str> = rules.vary_moves.iter().map(String::as_str).filter(|m| allows(m)).collect();
        let chosen = (!allowed.is_empty() && move_draw < rules.vary_move)
            .then(|| allowed[((move_at * allowed.len() as f64) as usize).min(allowed.len() - 1)]);
        let size = if h < 1.0 { h } else { 1.0 };
        let scaled = |keys: &[[f64; 2]], by: f64| -> Vec<(f64, f64)> { keys.iter().map(|&[t, v]| (t, v * by)).collect() };
        if s.end.contains(&'?') {
            // asked with the face as the "?" is read, held until an answer may come (QUESTION_*)
            let last = k == sentences.len() - 1;
            let until = s.stop + if last { rules.question_hold } else { py_max(0.3, pause) };
            ask(stage, s, question_kind(rules, s)?, until, h)?;
        } else if chosen == Some("chin_up") {
            // the head thrown back on an exclamation, the brows with it
            stage.head.pulse("head_pitch", s.stop, &scaled(&rules.vary_chin_up, size));
            stage.accent.pulse("brow_raise", s.stop, &[(-0.4, 0.0), (-0.1, 0.35), (0.45, 0.0)]);
        } else if s.end.contains(&'!') {
            if closes {
                // (up, or up leaning to a side: VARY_END)
                nod_head(stage, s.stop, &[(-0.35, 0.0), (-0.1, -0.35 * h), (0.35, 0.0)], true);
                if end_move == "tilt" && mood.tremble <= 0.01 {
                    let v = rules.vary_tilt * end_side * h;
                    stage.head.pulse("head_tilt", s.stop, &[(-0.35, 0.0), (-0.05, v), (0.35, v), (0.75, 0.0)]);
                }
            }
            stage.accent.pulse("brow_raise", s.stop, &[(-0.4, 0.0), (-0.1, 0.35), (0.45, 0.0)]);
        } else if chosen == Some("big_nod") {
            // the rig tab's nod (VARY_BIG_NOD)
            stage.head.pulse("head_pitch", s.stop, &scaled(&rules.vary_big_nod, size));
        } else if chosen == Some("tilt_hold") {
            // a tilt held, to a side
            stage.head.pulse("head_tilt", s.stop, &scaled(&rules.vary_tilt_hold, size * end_side));
        } else if closes && end_move == "double" {
            // a statement closed with two small nods (VARY_END)
            let v = 0.2 * h;
            nod_head(stage, s.stop, &[(-0.35, 0.0), (-0.12, v), (0.06, 0.2 * v), (0.24, v), (0.55, 0.0)], true);
        } else if closes {
            // a nod, or a nod leaning to a side
            let lean = end_move == "tilt" && mood.tremble <= 0.01;
            nod_head(stage, s.stop, &[(-0.3, 0.0), (0.0, if lean { 0.2 } else { 0.3 } * h), (0.4, 0.0)], true);
            if lean {
                // (not grown: a lean, below a question's tilt)
                let v = rules.vary_tilt * end_side * h;
                stage.head.pulse("head_tilt", s.stop, &[(-0.25, 0.0), (0.05, v), (0.45, v), (0.85, 0.0)]);
            }
        }
        // between sentences of a long line: now and then a look away, back before speaking on
        let looking = matches!(chosen, Some("look_aside" | "look_up" | "look_down"));
        if k < sentences.len() - 1 && stage.rng.random() < mood.look_away && !looking {
            stage.glance(s.stop, py_max(pause, 0.3), &mood, 0.3);
        }
        if looking {
            // the eyes far away and back, the head with them
            let [x, y, tilt, pitch] = if chosen == Some("look_aside") {
                // (aside, the feeling's own way where it has one; the head turning with them)
                let [x, y] = mood.look_to.unwrap_or([1.0, 0.05]);
                let far = rules.vary_look_far / py_max(x.abs(), y.abs());
                [x * far * end_side, y * far, 0.0, 0.0]
            } else {
                // (up and aside, thinking; down and back up)
                let [x, y, tilt, pitch] = if chosen == Some("look_up") { rules.vary_look_up } else { rules.vary_look_down };
                [x * end_side, y, tilt * end_side, pitch]
            };
            let hold = py_max(pause, 0.5);
            for (ch, v) in [("gaze_x", x), ("gaze_y", y)] {
                stage.gaze.pulse(ch, s.stop, &[(0.0, 0.0), (0.15, v), (hold, v), (hold + 0.2, 0.0)]);
            }
            for (ch, v) in [("head_turn", rules.vary_look_head * x), ("head_tilt", tilt * size), ("head_pitch", pitch * size)] {
                if v != 0.0 {
                    stage.head.pulse(ch, s.stop + rules.gaze_follow_lag, &[(0.0, 0.0), (0.3, v), (hold, v), (hold + 0.35, 0.0)]);
                }
            }
            stage.gaze_shifts.extend([s.stop + 0.1, s.stop + hold + 0.15]);
        }
        let bursts: Vec<&MouthBeat> = if bitter { Vec::new() } else { beats_of.iter().filter(laughs).collect() };
        if let (Some(first_burst), Some(last_burst)) = (bursts.first(), bursts.last()) {
            // a laugh: each burst tosses the head back and bounces the body, the "^ ^" eyes and raised cheeks come a
            // moment before the first and stay to the end of the last (one look, not by bursts)
            for burst in &bursts {
                let (a, d) = (burst.a, burst.b - burst.a);
                stage.head.pulse("head_nod", a, &[(0.0, 0.0), (rules.laugh_toss_at * d, -rules.laugh_toss * mood.head), (d, 0.0)]);
                stage.body.pulse("bounce", a, &[(0.0, 0.0), (rules.laugh_bounce_at * d, 1.0), (d, 0.0)]);
            }
            let (a0, b1) = (first_burst.a, last_burst.b);
            for (ch, v) in [("eye_smile", 0.75), ("cheek_raise", 0.6)] {
                stage.accent.pulse(ch, a0, &[(-0.3, 0.0), (0.0, v), (b1 - a0, v), (b1 - a0 + 0.4, 0.0)]);
            }
        } else if any_in(&rules.laughter, &s.text) && !bitter {
            // a laugh said by a voice (its own timing): "^ ^" a moment
            stage.accent.pulse("eye_smile", s.start, &[(-0.1, 0.0), (0.15, 0.75), (0.9, 0.75), (1.2, 0.0)]);
        }
        if s.hold && !quiet && s.stop - s.start >= 0.6 {
            // held in: said looking down and aside
            let (side, a, b) = (stage.rng.choice(&[-1.0, 1.0]), s.start + 0.05, py_max(s.start + 0.4, s.stop - rules.speak_back));
            // (a small look: GAZE_GAIN)
            for (ch, v) in [("gaze_x", rules.hold_look[0] * side * rules.gaze_gain), ("gaze_y", rules.hold_look[1] * rules.gaze_gain)] {
                stage.look.pulse(ch, a, &[(0.0, 0.0), (0.25, v), (b - a, v), (b - a + 0.25, 0.0)]);
            }
            stage.gaze_shifts.extend([a + 0.1, b + 0.1]);
        } else if let Some([x, y]) = mood.look_to.filter(|_| {
            // (a quiet peak, a plea: the eyes on the listener)
            mood.look_away >= rules.speak_away_from && s.stop - s.start >= rules.speak_away_min && !quiet && parts.eye_contact != Some(true)
                && !s.tags.iter().any(|tag| tag.starts_with("시선")) && stage.rng.random() < mood.look_away
        }) {
            // said looking away, back for the last words (SPEAK_AWAY_*)
            let (side, a, b) = (stage.rng.choice(&[-1.0, 1.0]), s.start + 0.1, s.stop - rules.speak_back);
            // (a small look: GAZE_GAIN)
            for (ch, v) in [("gaze_x", x * side * rules.speak_away_size * rules.gaze_gain), ("gaze_y", y * rules.speak_away_size * rules.gaze_gain)] {
                stage.look.pulse(ch, a, &[(0.0, 0.0), (0.25, v), (b - a, v), (b - a + 0.25, 0.0)]);
            }
            stage.gaze_shifts.extend([a + 0.1, b + 0.1]);
        }
        direct(stage, s, answer)?;
        let masked = stage.heard.as_deref().and_then(|heard| rules.masked.get(heard));
        if let Some(hidden) = masked.filter(|_| {
            // (not over a glance: one flicker at a time, budget)
            ["calm", "joy", "neutral"].contains(&top.as_str()) && any_in(&rules.masks, &s.text)
                && !s.tags.iter().any(|tag| tag.starts_with("속마음")) && !passing.contains_key(&k)
        }) {
            // "괜찮아" after sad news: the worry shows through
            micro(stage, s, hidden)?;
            stage.heard = None;
        }
        stage.sentence_ends.push(s.stop + 0.05);
        stage.t = s.stop + if capped.is_some() { py_min(pause, rules.at_once_pause) } else { pause };
        stage.said(s.stop);
    }
    // a sigh is breathed out once the line is said, the next words after it
    let said_until = stage.said_until;
    if let Some(last) = stage.marks.last_mut().filter(|last| stage.marked == Some(line_no) && rules.mark_after.contains(&last.1)) {
        last.0 = said_until.ok_or_else(|| input("a sigh after nothing said"))? + 0.1;
    }
    stage.t += 0.2;
    let (t1, ends) = (stage.t, sentences.iter().map(|s| s.stop).collect());
    if let Some(said) = stage.lines.last_mut() {
        said.line.t1 = t1;
        said.line.chars = chars;
        said.ends = ends;
    }
    Ok(())
}
