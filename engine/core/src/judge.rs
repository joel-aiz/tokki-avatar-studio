//! Judging a message with the acting model (pipeline/chat_classify.py, formats v4 and v6): what the model is asked about a
//! message (`request`: a system text, the message's sentences with the messages before it, a grammar and a token
//! budget) and how its answer is read into the line's labels (`read`), value for value as the studio reads them. Running
//! the model is outside the core: an app sends the request to the model it has and gives the answer (and the
//! probabilities of its tokens) back.
//!
//! Python's `str` methods are the ones of text.rs (`strip`, `split`, `splitlines`, `isdigit`) and every offset is a code
//! point's. Where Python raises (an `int()` of a digit it cannot read, a `JOIN` it lacks) this returns an error; the
//! messages say which line of the answer, never what was written in it.
use crate::chat::{Labels, TEXT_MAX};
use crate::feeling::{close, emoji_feeling, interjection_feeling, sentences_of, BeatIn, EmotionIn, HiddenIn};
use crate::pynum::{py_round, py_sum};
use crate::rules::Rules;
use crate::text::{self, chars};
use crate::EngineError;

/// The longest answer read, in characters (the grammar's longest is about 8 lines of 20): a model that goes on is cut.
pub const ANSWER_MAX: usize = 4_096;
/// The most tokens of an answer read.
pub const TOKENS_MAX: usize = 2_048;
/// The most characters the pieces of an answer's tokens have in all (a token may be longer than the text it stands for).
pub const TOKENS_CHARS_MAX: usize = 2 * ANSWER_MAX;

fn input(message: impl Into<String>) -> EngineError {
    EngineError::Input(message.into())
}

/// The answer format the model was trained to (chat_classify.py: ACTING_FORMAT): the model decides it, not the rules.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    /// a face and an act a sentence: "<face>[,<act>],<level>[,hold]" (the v5 model)
    V4,
    /// the v4 line with the model's own gesture after the level: "<face>[,<act>],<level>[,<cue>][,hold]" (the Gemma
    /// models), taken by the actor as `kept_cue` says
    V6,
}

/// What to ask the model of a message.
#[derive(Debug, Clone, PartialEq)]
pub struct JudgeRequest {
    /// the model's instructions (PROMPT_V4, PROMPT_V6)
    pub system: String,
    /// the messages before and this one's sentences, numbered
    pub user: String,
    /// the GBNF grammar the answer is made to follow
    pub grammar: String,
    /// the most tokens the answer may have, as the studio sends it (Python's `12 + 8 * count`, v6 `12 + 11 * count`); it can cut an answer
    /// before its last line (the category line), so a model runner is given `run_tokens` instead
    pub max_tokens: u32,
    /// the budget a model runner is given: `2 * max_tokens + 16`. The grammar ends an answer by itself, so the larger
    /// budget changes nothing for an answer that ends within the studio's budget, and lets the longest answer the
    /// grammar allows (a beat line takes up to 11 tokens, so about 12 a sentence, plus the end token) end whole.
    pub run_tokens: u32,
    /// the sentences asked about (the answer has that many beat lines)
    pub count: u32,
}

/// A token of the model's answer: its text and the log of the probability it was chosen with.
#[derive(Debug, Clone, PartialEq)]
pub struct Token {
    pub piece: String,
    pub logprob: f64,
}

/// What the model's answer comes to.
#[derive(Debug, Clone, PartialEq)]
pub struct Judged {
    /// the line's labels, as `Chat::say` takes them; None when the answer could not be read (the word rules act the
    /// message) or the message is held back (`blocked`)
    pub labels: Option<Labels>,
    /// the filter holds the message back (its category is not "none"): it is not acted
    pub blocked: bool,
    /// the filter's category ("none" when the answer has none, or could not be read)
    pub category: String,
    pub severity: u32,
}

/// chat_classify.py: numbered (94). The sentences, "<n>: <sentence>" a line each, numbered from 1.
fn numbered(sentences: &[String]) -> String {
    sentences.iter().enumerate().map(|(k, s)| format!("{}: {s}", k + 1)).collect::<Vec<_>>().join("\n")
}

/// `' '.join(text.split())`.
fn single_spaced(text: &str) -> String {
    text::split(&chars(text)).iter().map(|word| word.iter().collect::<String>()).collect::<Vec<_>>().join(" ")
}

fn check_text(what: &str, text: &str) -> Result<(), EngineError> {
    if text.chars().count() > TEXT_MAX {
        return Err(input(format!("{what} is longer than {TEXT_MAX} characters")));
    }
    Ok(())
}

/// chat_classify.py: v2_content (102). The model's input: the messages before (`context`: [(said by the sender of this
/// one?, text)], the last CONTEXT_MAX of them) and this one's sentences numbered.
fn v2_content(rules: &Rules, sentences: &[String], context: &[(bool, String)]) -> String {
    talk(rules, context).unwrap_or_default() + &numbered(sentences)
}

/// The input's part before the sentences: the messages before (the last CONTEXT_MAX of `context`) and the line that
/// opens this one's, or None without any.
fn talk(rules: &Rules, context: &[(bool, String)]) -> Option<String> {
    let context = &context[context.len().saturating_sub(rules.context_max)..];
    if context.is_empty() {
        return None;
    }
    let before: Vec<String> =
        context.iter().map(|(mine, text)| format!("{}: {}", if *mine { &rules.me } else { &rules.other }, single_spaced(text))).collect();
    Some(format!("앞 대화:\n{}\n이번 메시지:\n", before.join("\n")))
}

/// The start of the request of a message that comes after `context` (as `request` takes it: said by the sender of that
/// message?), known before the message: (its `system`, the start of its `user`). Every `request` of a message after this
/// talk, by that sender, has this system text and a user text that starts with this one, so a model runner can read it
/// ahead (ActingModel.prepare) and read only the sentences when the message comes. None without a talk before.
///
/// Errors: a context message longer than `chat::TEXT_MAX` characters.
pub fn talk_start(rules: &Rules, format: Format, context: &[(bool, String)]) -> Result<Option<(String, String)>, EngineError> {
    let context = &context[context.len().saturating_sub(rules.context_max)..];
    for (_, before) in context {
        check_text("a message before it", before)?;
    }
    let system = match format {
        Format::V4 => &rules.prompt_v4,
        Format::V6 => &rules.prompt_v6,
    };
    Ok(talk(rules, context).map(|user| (system.clone(), user)))
}

/// The gestures a v6 line can name, in the grammar's order (chat_classify.py: CUES[1:], the keys of CUE_TAGS).
fn cue_words(rules: &Rules) -> Vec<String> {
    rules.cue_tags.iter().map(|(cue, _)| cue.clone()).collect()
}

/// chat_classify.py: answer_grammar (293). The GBNF grammar of a v4 answer for `count` sentences, or with cues a v6
/// one (a gesture may follow the level): exactly that many lines, the labels from the lists.
fn answer_grammar(rules: &Rules, count: usize, cues: bool) -> String {
    let alt = |words: &[String]| words.iter().map(|w| format!("\"{w}\"")).collect::<Vec<_>>().join(" | ");
    let hold = &rules.hold;
    let mut lines = vec![
        format!("root ::= {} tail", vec!["beat"; count].join(" \"\\n\" ")),
        format!("beat ::= face act? \",\" [1-3]{} (\",{hold}\")?", if cues { " cue?" } else { "" }),
        format!("act ::= \",\" ({})", alt(&rules.acts[1..])),
    ];
    if cues {
        lines.push(format!("cue ::= \",\" ({})", alt(&cue_words(rules))));
    }
    lines.extend([
        format!("face ::= {}", alt(&rules.faces)),
        format!(
            "tail ::= (\"\\n\" \"h,\" face \",\" [1-{}])? (\"\\n\" \"c,\" ({}) \",\" [1-3])?",
            count.min(rules.max_beats),
            alt(&rules.categories[..rules.categories.len() - 1])
        ),
    ]);
    lines.join("\n")
}

/// What to ask the model about a message, or None when it has no sentence to judge or only interjections (acted as
/// listed: feeling::interjection_feeling); the word rules act it. `context`: the messages before it, oldest first, as
/// (said by the sender of this one?, text); the last CONTEXT_MAX are used. (chat_classify.py: classify_message and
/// ask_v4, ask_v6 for the format.)
///
/// Errors: a text the actor cannot read into sentences (a tag without a name), a text or a context message longer than
/// `chat::TEXT_MAX` characters.
pub fn request(rules: &Rules, format: Format, text: &str, context: &[(bool, String)]) -> Result<Option<JudgeRequest>, EngineError> {
    check_text("the message", text)?;
    let context = &context[context.len().saturating_sub(rules.context_max)..];
    for (_, before) in context {
        check_text("a message before it", before)?;
    }
    let sentences = sentences_of(rules, text)?;
    let mut interjections = true;
    for s in &sentences {
        interjections &= interjection_feeling(rules, &chars(s))?.is_some();
    }
    if sentences.is_empty() || interjections {
        return Ok(None);
    }
    let count = sentences.len().min(rules.max_beats);
    // (the counts are small: MAX_BEATS is at most 9)
    let (system, per, cues) = match format {
        Format::V4 => (&rules.prompt_v4, 8, false),
        Format::V6 => (&rules.prompt_v6, 11, true),
    };
    let max_tokens = 12 + per * count as u32;
    Ok(Some(JudgeRequest {
        system: system.clone(),
        user: v2_content(rules, &sentences[..count], context),
        grammar: answer_grammar(rules, count, cues),
        max_tokens,
        run_tokens: 2 * max_tokens + 16,
        count: count as u32,
    }))
}

// ---------------------------------------------------------------- the answer
/// A beat of the answer as parse_lines writes it.
#[derive(Debug, Clone)]
struct Beat {
    n: usize,
    lv: u32,
    face: String,
    act: String,
    hold: bool,
    /// the model's gesture (v6), "none" when it gave none
    cue: String,
    /// how sure the model was of the face and the act (v4_probs), when its tokens say
    fp: Option<f64>,
}

#[derive(Debug)]
struct Parsed {
    beats: Vec<Beat>,
    /// ("none", 0) when the answer has no hidden line
    hidden: (String, i64),
    category: String,
    severity: u64,
}

/// `int(part)` of a part for which `isdigit()` is true: its value (a number too large to count is the largest). A digit
/// `isdigit()` takes and `int()` does not (a superscript) is Python's ValueError, here an error.
fn int_of(part: &[char], line: usize) -> Result<u64, EngineError> {
    let mut value: u64 = 0;
    for c in part {
        let Some(digit) = text::py_decimal(*c) else {
            return Err(input(format!("line {line} of the answer has a number written in digits which are not a number's")));
        };
        value = value.saturating_mul(10).saturating_add(u64::from(digit));
    }
    Ok(value)
}

/// `JOIN.get((face, act))` taken for what it is when `or` goes on past it: an emotion that is not empty.
fn joined<'a>(rules: &'a Rules, face: &str, act: &str) -> Option<&'a str> {
    rules.join.iter().find(|j| j.face == face && j.act == act).map(|j| j.feeling.as_str()).filter(|feeling| !feeling.is_empty())
}

/// `JOIN[face, "none"]`: Python's KeyError where the rules lack it.
fn joined_face<'a>(rules: &'a Rules, face: &str) -> Result<&'a str, EngineError> {
    rules.join.iter().find(|j| j.face == face && j.act == "none").map(|j| j.feeling.as_str()).ok_or_else(|| input("the rules join no emotion to a face"))
}

fn is_one_of(list: &[String], word: &[char]) -> bool {
    list.iter().any(|w| w.chars().eq(word.iter().copied()))
}

/// chat_classify.py: parse_lines (262). The v2 answer of v4 lines, or with cues v6 lines, for `count` sentences, or
/// None: each line is a hidden feeling ("h,<face>,<n>"), the filter's category ("c,<category>,<severity>") or a beat
/// ("<face>[,<act>],<level>[,hold]"; with cues "<face>[,<act>],<level>[,<cue>][,hold]").
fn parse_lines(rules: &Rules, answer: &str, count: usize, cues: bool) -> Result<Option<Parsed>, EngineError> {
    let cue_words = cue_words(rules);
    let mut out = Parsed { beats: Vec::new(), hidden: ("none".to_string(), 0), category: "none".to_string(), severity: 0 };
    let answer = chars(answer);
    for (k, line) in text::splitlines(text::strip(&answer)).into_iter().enumerate() {
        let number = k + 1;
        let parts: Vec<&[char]> = text::split_at_char(line, ',').into_iter().map(text::strip).collect();
        let is = |part: &[char], word: &str| part.iter().copied().eq(word.chars());
        if parts.len() == 3 && is(parts[0], "h") && is_one_of(&rules.faces, parts[1]) && text::isdigit(parts[2]) {
            let face: String = parts[1].iter().collect();
            out.hidden = (joined_face(rules, &face)?.to_string(), i64::try_from(int_of(parts[2], number)?).unwrap_or(i64::MAX));
        } else if parts.len() == 3 && is(parts[0], "c") && is_one_of(&rules.categories, parts[1]) && text::isdigit(parts[2]) {
            out.category = parts[1].iter().collect();
            out.severity = int_of(parts[2], number)?;
        } else if parts.len() >= 2 && is_one_of(&rules.faces, parts[0]) && out.beats.len() < count {
            let hold = is(parts[parts.len() - 1], &rules.hold);
            let parts = if hold { &parts[..parts.len() - 1] } else { &parts[..] };
            // (a v6 gesture after the level: taken off first)
            let cue = (cues && parts.len() >= 3 && is_one_of(&cue_words, parts[parts.len() - 1])).then(|| parts[parts.len() - 1].iter().collect::<String>());
            let parts = if cue.is_some() { &parts[..parts.len() - 1] } else { parts };
            if parts.len() != 2 && parts.len() != 3 {
                continue;
            }
            let last = parts[parts.len() - 1];
            if !text::isdigit(last) {
                continue;
            }
            let level = int_of(last, number)?;
            let level = u32::try_from(level).ok().filter(|level| rules.v2_levels.get(*level).is_some());
            let Some(level) = level else { continue };
            if parts.len() == 3 && !is_one_of(&rules.acts[1..], parts[1]) {
                continue;
            }
            let act = if parts.len() == 3 { parts[1].iter().collect() } else { "none".to_string() };
            let cue = cue.unwrap_or_else(|| "none".to_string());
            out.beats.push(Beat { n: 1 + out.beats.len(), lv: level, face: parts[0].iter().collect(), act, hold, cue, fp: None });
        }
    }
    Ok(if out.beats.is_empty() { None } else { Some(out) })
}

/// chat_classify.py: v4_probs (311), and v6_probs' "fp" (the same of a v6 line). The probability of each beat line's
/// label (its face and act, not its level, nor a gesture after it), in order: e to the sum of the log probabilities of the tokens that overlap the label's text. An infinite sum is
/// Python's (math.exp of an infinity); a finite one too large for exp is Python's OverflowError, here an infinite
/// probability too. (`read` takes a probability that is not finite for an answer it cannot read.)
fn v4_probs(rules: &Rules, tokens: &[Token]) -> Vec<f64> {
    let (mut all, mut spans) = (Vec::new(), Vec::new());
    for token in tokens {
        let piece = chars(&token.piece);
        spans.push((all.len(), all.len() + piece.len(), token.logprob));
        all.extend(piece);
    }
    let (mut out, mut at) = (Vec::new(), 0);
    for line in all.split(|c| *c == '\n') {
        let parts = text::split_at_char(line, ',');
        if is_one_of(&rules.faces, parts[0]) && parts.len() >= 2 {
            let level = parts.iter().position(|x| text::isdigit(x)).unwrap_or(parts.len() - 1);
            // (",".join(parts[:level]): the parts and the commas between them)
            let (a, b) = (at, at + parts[..level].iter().map(|p| p.len()).sum::<usize>() + level.saturating_sub(1));
            let sum = py_sum(spans.iter().filter(|(s, e, _)| *s < b && *e > a).map(|(_, _, lp)| *lp));
            out.push(sum.exp());
        }
        at += line.len() + 1;
    }
    out
}

/// chat_classify.py: kept_cue. The gesture the actor takes of a beat: none when the model gave none, when people rated it
/// wrong (not in CUE_ALLOW) or wrong with this face (CUE_SKIP_FACES). (CUE_MIN_P_V6 is None: no sureness is asked;
/// engine_bundle.py refuses to write rules with one.)
fn kept_cue<'a>(rules: &Rules, face: &str, cue: &'a str) -> &'a str {
    let allowed = rules.cue_allow.iter().any(|c| c == cue);
    let skipped = rules.cue_skip_faces.get(cue).is_some_and(|faces| faces.iter().any(|f| f == face));
    if cue == "none" || !allowed || skipped { "none" } else { cue }
}

/// chat_classify.py: to_line_v2 (566) of a v4 or v6 label: the line's beats sentence by sentence, the hidden feeling.
/// (Neither label has a reaction.)
fn to_line_v2(rules: &Rules, text: &str, parsed: &Parsed) -> Result<Labels, EngineError> {
    let sentences = sentences_of(rules, text)?;
    let mut beats: Vec<Option<BeatIn>> = vec![None; sentences.len()];
    for b in &parsed.beats {
        let Some(slot) = b.n.checked_sub(1).filter(|k| *k < beats.len()) else { continue };
        // chat_classify.face_min_p: a face that colors the whole face when it is wrong from a higher sureness
        let min_p = rules.face_min_p_for.get(&b.face).copied().unwrap_or(rules.face_min_p);
        let unsure = b.fp.is_some_and(|fp| fp < min_p);
        if unsure {
            if let Some((face, act, intensity)) = emoji_feeling(rules, &chars(&sentences[slot]))? {
                if act != "nod" {
                    // unsure of the face, and the sentence has an emoji: its face, as it says
                    let emotion = joined(rules, &face, &act).map_or_else(|| joined_face(rules, &face), Ok)?.to_string();
                    beats[slot] = Some(BeatIn {
                        emotion: Some(EmotionIn::Name(emotion)),
                        intensity: Some(intensity),
                        cue: Some("none".to_string()),
                        face: Some(face),
                        act: Some(act),
                        sure: None,
                        hold: Some(false),
                    });
                    continue;
                }
            }
        }
        // (`read` has made sure every sureness is finite)
        let level = if unsure { rules.plain_level } else { *rules.v2_levels.get(b.lv).ok_or_else(|| input("a level the rules do not have"))? };
        // (the face worn, what the words do over it: a pair with no name of its own wears its face)
        let emotion = joined(rules, &b.face, &b.act).map_or_else(|| joined_face(rules, &b.face), Ok)?.to_string();
        beats[slot] = Some(BeatIn {
            emotion: Some(EmotionIn::Name(emotion)),
            intensity: Some(level),
            cue: Some(kept_cue(rules, &b.face, &b.cue).to_string()),
            face: Some(b.face.clone()),
            act: Some(b.act.clone()),
            sure: b.fp,
            hold: Some(b.hold),
        });
    }
    let beats = if beats.iter().any(Option::is_some) {
        beats
    } else {
        vec![Some(BeatIn { emotion: Some(EmotionIn::Name("calm".to_string())), intensity: Some(rules.plain_level), cue: Some("none".to_string()), ..BeatIn::default() })]
    };
    let (feel, n) = &parsed.hidden;
    let hidden = (rules.feels.contains(feel) && 1 <= *n && *n <= beats.len() as i64).then(|| HiddenIn { emotion: feel.clone(), n: n - 1 });
    Ok(Labels { beats: Some(beats), hidden, ..Labels::default() })
}

/// The category of the filter that an answer holds a message back by, read leniently: the first line `c,<category>[,...]`
/// whose category is one of the rules' but "none", whatever follows it (no severity, a digit `int()` cannot read, more
/// parts). Lines are split as `parse_lines` splits them. For a caller whose `read` returned an `Err` or an `Ok` that is not
/// `blocked`: a category line in the answer still holds the message back.
pub fn held_back(rules: &Rules, answer: &str) -> Option<String> {
    let answer = chars(answer);
    for line in text::splitlines(text::strip(&answer)) {
        let parts: Vec<&[char]> = text::split_at_char(line, ',').into_iter().map(text::strip).collect();
        if parts.len() >= 2 && parts[0].iter().copied().eq("c".chars()) && is_one_of(&rules.categories, parts[1]) {
            let category: String = parts[1].iter().collect();
            if category != "none" {
                return Some(category);
            }
        }
    }
    None
}

/// The model's answer to a request as the line's labels (chat_classify.py: ask_v4 336-341 and to_line 412 / to_line_v2).
/// `tokens`: the answer's tokens with the log probabilities they were chosen with, when the model gave them (without,
/// the labels carry no sureness).
///
/// The labels are None when the answer could not be read (the message is acted by the word rules) and when it is
/// `blocked` (its category is not "none": the message is held back, not acted).
///
/// Contract: `Ok` with `labels: None` (unreadable) and any `Err` both mean "act the message by the word rules"; the
/// labels of an `Ok` are always ones `Chat::say` takes. A sureness (from the log probabilities) that is NaN, infinite or
/// too large for `exp` makes the answer unreadable (Python carries on with NaN and infinity, and raises OverflowError
/// for a too large finite sum; the numbers are the model runner's, not the caller's mistake). A NaN log probability
/// that no label's text overlaps changes nothing, as in Python.
///
/// Errors: what Python raises on a digit `int()` cannot read in a line of the answer (the model's text), and what was
/// given wrongly and Python does not check: an answer longer than ANSWER_MAX characters, more than TOKENS_MAX tokens,
/// tokens whose texts are longer than twice ANSWER_MAX in all, a text longer than `chat::TEXT_MAX` or one the actor
/// cannot read into sentences.
///
/// After an `Err` caused by the answer (not the caller's bounds), or an `Ok` that is not `blocked`, a caller asks
/// `held_back`: an answer that cannot be used (or whose category line `read` ignored) may still hold the message back.
pub fn read(rules: &Rules, format: Format, text: &str, answer: &str, tokens: Option<&[Token]>) -> Result<Judged, EngineError> {
    read_with_alone(rules, format, text, answer, tokens, None)
}

/// The answer read into its lines with the sureness of each beat (chat_classify.py: ask_v4, ask_v6: parse_lines,
/// v4_probs), or None when it cannot be read; the bounds `read` keeps checked first.
fn parsed_answer(rules: &Rules, format: Format, text: &str, answer: &str, tokens: Option<&[Token]>) -> Result<Option<Parsed>, EngineError> {
    if answer.chars().count() > ANSWER_MAX {
        return Err(input(format!("the answer is longer than {ANSWER_MAX} characters")));
    }
    let tokens = tokens.unwrap_or(&[]);
    if tokens.len() > TOKENS_MAX {
        return Err(input(format!("the answer has more than {TOKENS_MAX} tokens")));
    }
    if tokens.iter().map(|t| t.piece.chars().count()).sum::<usize>() > TOKENS_CHARS_MAX {
        return Err(input(format!("the answer's tokens are longer than {TOKENS_CHARS_MAX} characters in all")));
    }
    let count = sentences_of(rules, text)?.len().min(rules.max_beats);
    let Some(mut parsed) = parse_lines(rules, answer, count, format == Format::V6)? else { return Ok(None) };
    let probs = v4_probs(rules, tokens);
    if probs.len() >= parsed.beats.len() {
        for (beat, p) in parsed.beats.iter_mut().zip(probs) {
            beat.fp = Some(py_round(p, 3));
        }
    }
    Ok(Some(parsed))
}

/// chat_classify.py: near_faces. Two faces the same or near: the actor eases between them (CLOSE) or one is the other's
/// milder face (LADDER).
fn near_faces(rules: &Rules, a: &str, b: &str) -> bool {
    a == b || close(rules, a, b) || rules.ladder.get(a).is_some_and(|m| m == b) || rules.ladder.get(b).is_some_and(|m| m == a)
}

/// What to ask the model of the message alone, once it has answered `request` with the talk before (`context`): the
/// request of the message alone when the talk was given and the model was unsure of a sentence (under TALK_UNSURE) of
/// an answer the filter does not hold back, else None (chat_classify.py: classify_message, unsure_after_talk). The talk
/// can carry a message off: after a loving talk a threat was read as loving. Then `read_with_alone` reads both.
///
/// Errors: as `request`, and as `read` for the answer.
pub fn alone_request(rules: &Rules, format: Format, text: &str, context: &[(bool, String)], answer: &str, tokens: Option<&[Token]>) -> Result<Option<JudgeRequest>, EngineError> {
    check_text("the message", text)?;
    if context.is_empty() {
        return Ok(None);
    }
    let Some(parsed) = parsed_answer(rules, format, text, answer, tokens)? else { return Ok(None) };
    let unsure = parsed.category == "none" && parsed.beats.iter().any(|b| b.fp.is_some_and(|fp| fp < rules.talk_unsure));
    if unsure { request(rules, format, text, &[]) } else { Ok(None) }
}

/// `read` of the answer given with the talk before, and of the answer to `alone_request` when there is one (its
/// answer and tokens): each sentence the model was unsure of after the talk (under TALK_UNSURE) is read as alone where
/// it is sure of it alone (ALONE_SURE) and the two faces are far apart (chat_classify.py: by_itself). The hidden
/// feeling and the filter's category are the answer's with the talk; a sentence read alone has the gesture of the
/// answer alone (v6). An answer alone that cannot be read, or that is an error, changes nothing (Python acts the
/// rules' for it).
pub fn read_with_alone(rules: &Rules, format: Format, text: &str, answer: &str, tokens: Option<&[Token]>, alone: Option<(&str, Option<&[Token]>)>) -> Result<Judged, EngineError> {
    check_text("the message", text)?;
    let unreadable = || Judged { labels: None, blocked: false, category: "none".to_string(), severity: 0 };
    let Some(mut parsed) = parsed_answer(rules, format, text, answer, tokens)? else { return Ok(unreadable()) };
    let severity = u32::try_from(parsed.severity).unwrap_or(u32::MAX);
    if parsed.category != "none" {
        return Ok(Judged { labels: None, blocked: true, category: parsed.category, severity });
    }
    if let Some(Ok(Some(by))) = alone.map(|(answer, tokens)| parsed_answer(rules, format, text, answer, tokens)) {
        for b in parsed.beats.iter_mut() {
            let Some(a) = by.beats.iter().find(|a| a.n == b.n) else { continue };
            if b.fp.is_some_and(|fp| fp < rules.talk_unsure) && a.fp.is_some_and(|fp| fp >= rules.alone_sure) && !near_faces(rules, &a.face, &b.face) {
                *b = a.clone();
            }
        }
    }
    // (a sureness that is not a number or not finite is the model runner's: `Chat::say` would refuse the labels, so
    // the answer counts as unreadable and the word rules act the message)
    if parsed.beats.iter().any(|b| b.fp.is_some_and(|fp| !fp.is_finite())) {
        return Ok(unreadable());
    }
    let labels = to_line_v2(rules, text, &parsed)?;
    Ok(Judged { labels: Some(labels), blocked: false, category: parsed.category, severity })
}
