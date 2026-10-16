//! A line's text as the actor reads it (pipeline/acting.py): characters as Python's `str` and `re` class them, the
//! `str` methods the actor calls, and its regexes, each written again as a function. A text is its code points
//! (`&[char]`): Python indexes a str by them, and so do the plan's times and indices.
//!
//! No regex crate: beside each function is the regex it was written from, as a constant. The bundle carries the
//! same texts from Python (shared.json rules "_patterns") and tests/planner_text.rs compares them: when a regex
//! changes in acting.py that test fails and names the function to write again. A regex written inline in a Python
//! function cannot be compared so: it is quoted in the comment of the function that stands for it.
//!
//! The characters: std's own classes are Unicode's of this toolchain and not always Python's (`char::is_alphabetic`
//! takes the vowel signs of Indic scripts and the letter numbers, `is_whitespace` leaves U+001C..U+001F out), so each
//! class is Python 3.12's here (Unicode 15.0), by tables made from engine/fixtures/out/planner/charclasses.json. The
//! same test sweeps every code point; when it fails (a newer Python or toolchain) it prints the tables to paste.
use crate::rules::Rules;

/// The code points of a text.
pub fn chars(text: &str) -> Vec<char> {
    text.chars().collect()
}

// ---------------------------------------------------------------- characters, as Python classes them
fn within(ranges: &[(u32, u32)], c: char) -> bool {
    let c = c as u32;
    ranges.binary_search_by(|&(lo, hi)| if hi < c { std::cmp::Ordering::Less } else if lo > c { std::cmp::Ordering::Greater } else { std::cmp::Ordering::Equal }).is_ok()
}

/// `str.isspace()`, a regex's `\s`: what `str.strip()` and `str.split()` cut at.
const SPACES: [(u32, u32); 10] = [
    (0x0009, 0x000D), (0x001C, 0x0020), (0x0085, 0x0085), (0x00A0, 0x00A0), (0x1680, 0x1680), (0x2000, 0x200A), (0x2028, 0x2029),
    (0x202F, 0x202F), (0x205F, 0x205F), (0x3000, 0x3000),
];

/// A regex's `\d`: the decimal digits of every script.
const DIGITS: [(u32, u32); 64] = [
    (0x0030, 0x0039), (0x0660, 0x0669), (0x06F0, 0x06F9), (0x07C0, 0x07C9), (0x0966, 0x096F), (0x09E6, 0x09EF), (0x0A66, 0x0A6F),
    (0x0AE6, 0x0AEF), (0x0B66, 0x0B6F), (0x0BE6, 0x0BEF), (0x0C66, 0x0C6F), (0x0CE6, 0x0CEF), (0x0D66, 0x0D6F), (0x0DE6, 0x0DEF),
    (0x0E50, 0x0E59), (0x0ED0, 0x0ED9), (0x0F20, 0x0F29), (0x1040, 0x1049), (0x1090, 0x1099), (0x17E0, 0x17E9), (0x1810, 0x1819),
    (0x1946, 0x194F), (0x19D0, 0x19D9), (0x1A80, 0x1A89), (0x1A90, 0x1A99), (0x1B50, 0x1B59), (0x1BB0, 0x1BB9), (0x1C40, 0x1C49),
    (0x1C50, 0x1C59), (0xA620, 0xA629), (0xA8D0, 0xA8D9), (0xA900, 0xA909), (0xA9D0, 0xA9D9), (0xA9F0, 0xA9F9), (0xAA50, 0xAA59),
    (0xABF0, 0xABF9), (0xFF10, 0xFF19), (0x104A0, 0x104A9), (0x10D30, 0x10D39), (0x11066, 0x1106F), (0x110F0, 0x110F9), (0x11136, 0x1113F),
    (0x111D0, 0x111D9), (0x112F0, 0x112F9), (0x11450, 0x11459), (0x114D0, 0x114D9), (0x11650, 0x11659), (0x116C0, 0x116C9), (0x11730, 0x11739),
    (0x118E0, 0x118E9), (0x11950, 0x11959), (0x11C50, 0x11C59), (0x11D50, 0x11D59), (0x11DA0, 0x11DA9), (0x11F50, 0x11F59), (0x16A60, 0x16A69),
    (0x16AC0, 0x16AC9), (0x16B50, 0x16B59), (0x1D7CE, 0x1D7FF), (0x1E140, 0x1E149), (0x1E2F0, 0x1E2F9), (0x1E4F0, 0x1E4F9), (0x1E950, 0x1E959),
    (0x1FBF0, 0x1FBF9),
];

/// What `str.isdigit()` takes besides the decimal digits (DIGITS): the superscripts, subscripts and circled or
/// otherwise written digits, which `int()` does not read.
const OTHER_DIGITS: [(u32, u32); 20] = [
    (0x00B2, 0x00B3), (0x00B9, 0x00B9), (0x1369, 0x1371), (0x19DA, 0x19DA), (0x2070, 0x2070), (0x2074, 0x2079), (0x2080, 0x2089),
    (0x2460, 0x2468), (0x2474, 0x247C), (0x2488, 0x2490), (0x24EA, 0x24EA), (0x24F5, 0x24FD), (0x24FF, 0x24FF), (0x2776, 0x277E),
    (0x2780, 0x2788), (0x278A, 0x2792), (0x10A40, 0x10A43), (0x10E60, 0x10E68), (0x11052, 0x1105A), (0x1F100, 0x1F10A),
];

/// What `char::is_alphanumeric` takes and a regex's `\w` does not: the marks and symbols Unicode calls alphabetic
/// though they are no letters (vowel signs, circled letters) and the letters and numbers Unicode has added since
/// Python's 15.0. A range may run over code points std refuses anyway.
const NOT_WORD: [(u32, u32); 191] = [
    (0x0345, 0x036F), (0x05B0, 0x05C7), (0x0610, 0x061A), (0x064B, 0x065F), (0x0670, 0x0670), (0x06D6, 0x06E4), (0x06E7, 0x06ED),
    (0x0711, 0x0711), (0x0730, 0x073F), (0x07A6, 0x07B0), (0x0816, 0x0817), (0x081B, 0x0823), (0x0825, 0x0827), (0x0829, 0x082C),
    (0x088F, 0x0897), (0x08D4, 0x0903), (0x093A, 0x093B), (0x093E, 0x094F), (0x0955, 0x0957), (0x0962, 0x0963), (0x0981, 0x0983),
    (0x09BE, 0x09CC), (0x09D7, 0x09D7), (0x09E2, 0x09E3), (0x0A01, 0x0A03), (0x0A3E, 0x0A51), (0x0A70, 0x0A71), (0x0A75, 0x0A83),
    (0x0ABE, 0x0ACC), (0x0AE2, 0x0AE3), (0x0AFA, 0x0B03), (0x0B3E, 0x0B57), (0x0B62, 0x0B63), (0x0B82, 0x0B82), (0x0BBE, 0x0BCC),
    (0x0BD7, 0x0BD7), (0x0C00, 0x0C04), (0x0C3E, 0x0C56), (0x0C5C, 0x0C5C), (0x0C62, 0x0C63), (0x0C81, 0x0C83), (0x0CBE, 0x0CDC),
    (0x0CE2, 0x0CE3), (0x0CF3, 0x0D03), (0x0D3E, 0x0D4C), (0x0D57, 0x0D57), (0x0D62, 0x0D63), (0x0D81, 0x0D83), (0x0DCF, 0x0DDF),
    (0x0DF2, 0x0DF3), (0x0E31, 0x0E31), (0x0E34, 0x0E3A), (0x0E4D, 0x0E4D), (0x0EB1, 0x0EB1), (0x0EB4, 0x0EBC), (0x0ECD, 0x0ECD),
    (0x0F71, 0x0F83), (0x0F8D, 0x0FBC), (0x102B, 0x103E), (0x1056, 0x1059), (0x105E, 0x1060), (0x1062, 0x1064), (0x1067, 0x106D),
    (0x1071, 0x1074), (0x1082, 0x108D), (0x108F, 0x108F), (0x109A, 0x109D), (0x1712, 0x1713), (0x1732, 0x1733), (0x1752, 0x1753),
    (0x1772, 0x1773), (0x17B6, 0x17C8), (0x1885, 0x1886), (0x18A9, 0x18A9), (0x1920, 0x1938), (0x1A17, 0x1A1B), (0x1A55, 0x1A74),
    (0x1ABF, 0x1B04), (0x1B35, 0x1B43), (0x1B80, 0x1B82), (0x1BA1, 0x1BAD), (0x1BE7, 0x1BF1), (0x1C24, 0x1C36), (0x1C89, 0x1C8A),
    (0x1DD3, 0x1DF4), (0x24B6, 0x24E9), (0x2DE0, 0x2DFF), (0xA674, 0xA67B), (0xA69E, 0xA69F), (0xA7CB, 0xA7CF), (0xA7D2, 0xA7D2),
    (0xA7D4, 0xA7D4), (0xA7DA, 0xA7F1), (0xA802, 0xA802), (0xA80B, 0xA80B), (0xA823, 0xA827), (0xA880, 0xA881), (0xA8B4, 0xA8C5),
    (0xA8FF, 0xA8FF), (0xA926, 0xA92A), (0xA947, 0xA952), (0xA980, 0xA983), (0xA9B4, 0xA9BF), (0xA9E5, 0xA9E5), (0xAA29, 0xAA36),
    (0xAA43, 0xAA43), (0xAA4C, 0xAA4D), (0xAA7B, 0xAA7D), (0xAAB0, 0xAAB0), (0xAAB2, 0xAAB4), (0xAAB7, 0xAAB8), (0xAABE, 0xAABE),
    (0xAAEB, 0xAAEF), (0xAAF5, 0xAAF5), (0xABE3, 0xABEA), (0xFB1E, 0xFB1E), (0x10376, 0x1037A), (0x105C0, 0x105F3), (0x10940, 0x10959),
    (0x10A01, 0x10A0F), (0x10D24, 0x10D27), (0x10D40, 0x10D85), (0x10EAB, 0x10EAC), (0x10EC2, 0x10EFC), (0x11000, 0x11002), (0x11038, 0x11045),
    (0x11073, 0x11074), (0x11080, 0x11082), (0x110B0, 0x110C2), (0x11100, 0x11102), (0x11127, 0x11132), (0x11145, 0x11146), (0x11180, 0x11182),
    (0x111B3, 0x111BF), (0x111CE, 0x111CF), (0x1122C, 0x1123E), (0x11241, 0x11241), (0x112DF, 0x112E8), (0x11300, 0x11303), (0x1133E, 0x1134C),
    (0x11357, 0x11357), (0x11362, 0x113D3), (0x11435, 0x11445), (0x114B0, 0x114C1), (0x115AF, 0x115BE), (0x115DC, 0x115DD), (0x11630, 0x11640),
    (0x116AB, 0x116B5), (0x116D0, 0x116E3), (0x1171D, 0x1172A), (0x1182C, 0x11838), (0x11930, 0x1193C), (0x11940, 0x11940), (0x11942, 0x11942),
    (0x119D1, 0x119DF), (0x119E4, 0x119E4), (0x11A01, 0x11A0A), (0x11A35, 0x11A39), (0x11A3B, 0x11A3E), (0x11A51, 0x11A5B), (0x11A8A, 0x11A97),
    (0x11B60, 0x11BF9), (0x11C2F, 0x11C3E), (0x11C92, 0x11CB6), (0x11D31, 0x11D43), (0x11D47, 0x11D47), (0x11D8A, 0x11D96), (0x11DB0, 0x11DE9),
    (0x11EF3, 0x11F01), (0x11F03, 0x11F03), (0x11F34, 0x11F40), (0x13460, 0x143FA), (0x16100, 0x16139), (0x16D40, 0x16D79), (0x16EA0, 0x16ED3),
    (0x16F4F, 0x16F4F), (0x16F51, 0x16F92), (0x16FF0, 0x16FF6), (0x187F8, 0x187FF), (0x18CFF, 0x18CFF), (0x18D09, 0x18DF2), (0x1BC9E, 0x1CCF9),
    (0x1E000, 0x1E02A), (0x1E08F, 0x1E08F), (0x1E5D0, 0x1E6FF), (0x1E947, 0x1E947), (0x1F130, 0x1F189), (0x2B73A, 0x2B73F), (0x2CEA2, 0x2CEAD),
    (0x2EBF0, 0x2EE5D), (0x323B0, 0x33479),
];

/// The letter numbers (Ⅷ, 〇): `char::is_alphabetic` takes them, and so does `\w`, but `str.isalpha()` does not.
const LETTER_NUMBERS: [(u32, u32); 11] = [
    (0x16EE, 0x16F0), (0x2160, 0x2182), (0x2185, 0x2188), (0x3007, 0x3029), (0x3038, 0x303A), (0xA6E6, 0xA6EF), (0x10140, 0x10174),
    (0x10341, 0x10341), (0x1034A, 0x1034A), (0x103D1, 0x103D5), (0x12400, 0x1246E),
];

/// The letters `char::to_lowercase` lowers that Python's Unicode 15.0 does not have yet: `str.lower()` leaves them.
const LOWER_LATER: [(u32, u32); 9] = [
    (0x1C89, 0x1C89), (0xA7CB, 0xA7CC), (0xA7CE, 0xA7CE), (0xA7D2, 0xA7D2), (0xA7D4, 0xA7D4), (0xA7DA, 0xA7DA), (0xA7DC, 0xA7DC),
    (0x10D50, 0x10D65), (0x16EA0, 0x16EB8),
];

/// `ch.isspace()`, a regex's `\s`.
pub fn py_isspace(c: char) -> bool {
    within(&SPACES, c)
}

/// `ch.isalpha()`: a letter (Unicode's categories L*).
pub fn py_isalpha(c: char) -> bool {
    c.is_alphabetic() && !within(&NOT_WORD, c) && !within(&LETTER_NUMBERS, c)
}

/// A regex's `\w`: `ch.isalnum() or ch == "_"`.
pub fn re_word(c: char) -> bool {
    c == '_' || (c.is_alphanumeric() && !within(&NOT_WORD, c))
}

/// A regex's `\d`.
pub fn re_digit(c: char) -> bool {
    within(&DIGITS, c)
}

/// `ch.isdigit()`: a decimal digit of any script or a digit written otherwise (²).
pub fn py_isdigit(c: char) -> bool {
    within(&DIGITS, c) || within(&OTHER_DIGITS, c)
}

/// What `int(ch)` reads a character as: the value of a decimal digit of any script (each run of DIGITS is whole sets
/// of ten, from a zero), None for anything else (a superscript is a digit to `isdigit()` and no number to `int()`).
pub fn py_decimal(c: char) -> Option<u32> {
    let c = c as u32;
    DIGITS.iter().find(|&&(lo, hi)| (lo..=hi).contains(&c)).map(|&(lo, _)| (c - lo) % 10)
}

/// What `ch.lower()` gives for one character: itself, its lowercase letter, or two characters ("İ": an i and a dot
/// above).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Lowered {
    chars: [char; 3],
    len: usize,
}

impl Lowered {
    pub fn as_slice(&self) -> &[char] {
        self.chars.get(..self.len).unwrap_or(&[])
    }

    /// The character, when the lowercase is one.
    pub fn one(&self) -> Option<char> {
        match self.as_slice() {
            [c] => Some(*c),
            _ => None,
        }
    }
}

/// `ch.lower()`: std's lowercase, but for the letters Python's Unicode does not have yet (LOWER_LATER).
pub fn py_lower(c: char) -> Lowered {
    let mut out = Lowered { chars: [c; 3], len: 1 };
    if !within(&LOWER_LATER, c) {
        out.len = 0;
        for (slot, l) in out.chars.iter_mut().zip(c.to_lowercase()) {
            *slot = l;
            out.len += 1;
        }
    }
    out
}

// ---------------------------------------------------------------- str's methods
fn count_while(text: &[char], from: usize, f: impl Fn(char) -> bool) -> usize {
    text.iter().skip(from).take_while(|c| f(**c)).count()
}

/// `text.strip()`.
pub fn strip(text: &[char]) -> &[char] {
    let text = rstrip(text);
    text.get(count_while(text, 0, py_isspace)..).unwrap_or(&[])
}

/// `text.lstrip()`.
pub fn lstrip(text: &[char]) -> &[char] {
    text.get(count_while(text, 0, py_isspace)..).unwrap_or(&[])
}

/// `text.rstrip()`.
pub fn rstrip(text: &[char]) -> &[char] {
    let spaces = text.iter().rev().take_while(|c| py_isspace(**c)).count();
    text.get(..text.len() - spaces).unwrap_or(&[])
}

/// `text.splitlines()`: the lines, cut at `\n`, `\r`, `\r\n`, `\v`, `\f`, U+001C to U+001E, U+0085, U+2028 and U+2029
/// (the breaks are not in the lines; a break at the very end does not make one more).
pub fn splitlines(text: &[char]) -> Vec<&[char]> {
    let mut lines = Vec::new();
    let (mut start, mut i) = (0, 0);
    while i < text.len() {
        if matches!(text[i], '\n' | '\r' | '\u{0b}' | '\u{0c}' | '\u{1c}'..='\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}') {
            lines.push(&text[start..i]);
            if text[i] == '\r' && text.get(i + 1) == Some(&'\n') {
                i += 1;
            }
            start = i + 1;
        }
        i += 1;
    }
    if start < text.len() {
        lines.push(&text[start..]);
    }
    lines
}

/// `text.split(sep)` at one character: every piece, the empty ones too (`"a,,b"` has three).
pub fn split_at_char(text: &[char], sep: char) -> Vec<&[char]> {
    text.split(|c| *c == sep).collect()
}

/// `text.isdigit()`: some characters, all of them digits.
pub fn isdigit(text: &[char]) -> bool {
    !text.is_empty() && text.iter().all(|c| py_isdigit(*c))
}

/// `text.split()`: the words between runs of spaces.
pub fn split(text: &[char]) -> Vec<&[char]> {
    text.split(|c| py_isspace(*c)).filter(|word| !word.is_empty()).collect()
}

/// `text.startswith(word)`.
pub fn starts_with(text: &[char], word: &str) -> bool {
    let mut text = text.iter();
    word.chars().all(|w| text.next() == Some(&w))
}

/// `text.endswith(word)`.
pub fn ends_with(text: &[char], word: &str) -> bool {
    let mut text = text.iter().rev();
    word.chars().rev().all(|w| text.next() == Some(&w))
}

/// `text.find(word)`: the index of the first place the word is at, or None (Python's -1).
pub fn find(text: &[char], word: &str) -> Option<usize> {
    (0..=text.len()).find(|&i| starts_with(text.get(i..).unwrap_or(&[]), word))
}

/// `text.find(word, start)`, the word given as its characters: the first place at or after `start` it is at.
pub fn find_from(text: &[char], word: &[char], start: usize) -> Option<usize> {
    (start..=text.len()).find(|&i| text.get(i..).is_some_and(|rest| rest.starts_with(word)))
}

/// `TAG.sub("", text)`: the text without its tags.
pub fn without_tags(text: &[char]) -> Vec<char> {
    tag_split(text).into_iter().step_by(2).flatten().copied().collect()
}

/// `word in text`.
pub fn contains(text: &[char], word: &str) -> bool {
    find(text, word).is_some()
}

/// `text.count(ch)`.
pub fn count(text: &[char], ch: char) -> usize {
    text.iter().filter(|c| **c == ch).count()
}

fn hangul(c: char) -> bool {
    ('가'..='힣').contains(&c)
}

/// acting.py: jamo (251). (initial, vowel, final) of a Hangul syllable, or None.
pub fn jamo(rules: &Rules, ch: char) -> Option<(char, char, &str)> {
    let code = (ch as u32).checked_sub(0xAC00).filter(|code| *code < 11172)? as usize;
    Some((rules.choseong.chars().nth(code / 588)?, rules.vowels.chars().nth((code % 588) / 28)?, rules.jongseong.get(code % 28)?.as_str()))
}

// ---------------------------------------------------------------- the tags and the sentences of a line
/// acting.py: TAG (259).
pub const TAG: &str = r"\[([^\]]+)\]";

/// `TAG.split(text)`: the text around the tags and what is inside each tag in turn: [text, tag, text, ..., text].
/// A tag is a "[", at least one character that is not "]", and the first "]" after.
pub fn tag_split(text: &[char]) -> Vec<&[char]> {
    let mut out = Vec::new();
    let (mut from, mut at) = (0, 0);
    while let Some(&c) = text.get(at) {
        at += 1;
        if c != '[' {
            continue;
        }
        match text.iter().skip(at).position(|c| *c == ']') {
            None => break, // (no "]" after this "[": none after a later one either)
            Some(0) => {}  // ("[]" is no tag)
            Some(n) => {
                out.push(text.get(from..at - 1).unwrap_or(&[]));
                out.push(text.get(at..at + n).unwrap_or(&[]));
                at += n + 1;
                from = at;
            }
        }
    }
    out.push(text.get(from..).unwrap_or(&[]));
    out
}

/// The characters that end a sentence: the class `[.?!…~\n。．！？]` of the two regexes written inline in parse_line.
const ENDS: [char; 10] = ['.', '?', '!', '…', '~', '\n', '。', '．', '！', '？'];

/// acting.py: parse_line (462), `re.findall(r"[^.?!…~\n。．！？]+[.?!…~\n。．！？]*|[.?!…~\n。．！？]+", text)`: the text cut
/// after each run of sentence ends (a run at the very start is a piece of its own). Written inline in Python: not
/// among the bundle's patterns.
pub fn pieces(text: &[char]) -> Vec<&[char]> {
    let mut out = Vec::new();
    let mut at = 0;
    while at < text.len() {
        let words = count_while(text, at, |c| !ENDS.contains(&c));
        let n = words + count_while(text, at + words, |c| ENDS.contains(&c));
        out.push(text.get(at..at + n).unwrap_or(&[]));
        at += n.max(1);
    }
    out
}

/// acting.py: parse_line (476), `re.match(r"(.*?)([.?!…~\n。．！？]*)$", text, re.S)`: (the words, the sentence ends
/// they finish with). Written inline in Python: not among the bundle's patterns.
pub fn body_and_end(text: &[char]) -> (&[char], &[char]) {
    let ends = text.iter().rev().take_while(|c| ENDS.contains(*c)).count();
    text.split_at(text.len() - ends)
}

/// acting.py: parse_line (478), `re.search(r"[\w가-힣]", text)`: is there anything to say in it (a letter, a digit)?
/// Written inline in Python: not among the bundle's patterns.
pub fn has_word(text: &[char]) -> bool {
    text.iter().any(|c| re_word(*c) || hangul(*c))
}

/// acting.py: first_word (1027), with its `re.findall(r"[가-힣A-Za-z]+", text)` (inline in Python). The sentence's first
/// word without its punctuation ("아니, 그게" -> "아니"; "안 돼" -> "안돼").
pub fn first_word(text: &[char]) -> String {
    let mut words = text.split(|c| !(hangul(*c) || c.is_ascii_alphabetic())).filter(|w| !w.is_empty());
    let first = words.next().unwrap_or(&[]);
    if first == ['안'] && words.next().is_some_and(|second| second.first() == Some(&'돼')) {
        return "안돼".into();
    }
    first.iter().collect()
}

// ---------------------------------------------------------------- the words that count only alone
/// acting.py: KEYWORD_GUARDS (294): the keywords that are said only as words of their own, each with its regex.
pub const KEYWORD_GUARDS: [(&str, &str); 4] = [
    ("사랑", "(?<![가-힣])사랑"),
    ("몰라", "(?<![가-힣])몰라(?![도서요])"),
    ("흥", "(?<![가-힣])흥(?![가-힣])"),
    ("응", "(?<![가-힣])응(?![가-힣])"),
];

/// acting.py: says (298). Is a keyword in a text (KEYWORD_GUARDS: some only as a word of their own)?
pub fn says(word: &str, text: &[char]) -> bool {
    // (?<![가-힣])word(?!...): somewhere the word stands with no Hangul syllable before it and none of `after` behind it
    let alone = |after: &dyn Fn(char) -> bool| {
        let n = word.chars().count();
        (0..text.len()).any(|i| {
            starts_with(text.get(i..).unwrap_or(&[]), word)
                && !i.checked_sub(1).and_then(|b| text.get(b)).is_some_and(|c| hangul(*c))
                && !text.get(i + n).is_some_and(|c| after(*c))
        })
    };
    match word {
        "사랑" => alone(&|_| false),
        "몰라" => alone(&|c| matches!(c, '도' | '서' | '요')),
        "흥" | "응" => alone(&hangul),
        _ => contains(text, word),
    }
}

// ---------------------------------------------------------------- laughs
/// acting.py: LAUGH_RUN (168).
pub const LAUGH_RUN: &str = "푸?[하허헤히호후흐]{2,}|[ㅋㅎ]{2,}";

/// The end of a LAUGH_RUN match starting at `at`, or None.
fn laugh_at(text: &[char], at: usize) -> Option<usize> {
    let said = |c: char| matches!(c, '하' | '허' | '헤' | '히' | '호' | '후' | '흐');
    // 푸?: with it first (the regex is greedy), then without
    if text.get(at) == Some(&'푸') {
        let n = count_while(text, at + 1, said);
        if n >= 2 {
            return Some(at + 1 + n);
        }
    }
    [count_while(text, at, said), count_while(text, at, |c| matches!(c, 'ㅋ' | 'ㅎ'))].into_iter().find(|n| *n >= 2).map(|n| at + n)
}

/// `LAUGH_RUN.finditer(text)`: the (start, end) of each laugh, left to right.
pub fn laugh_runs(text: &[char]) -> Vec<(usize, usize)> {
    matches(text, laugh_at)
}

/// acting.py: laugh_chars (519). The characters laughed, not said (하하, 히히히, 푸하하, ㅋㅋ, ㅎㅎ...): true at
/// their indices (Python: the set of the indices).
pub fn laugh_chars(text: &[char]) -> Vec<bool> {
    mask(text.len(), &laugh_runs(text))
}

/// A regex's finditer: from the left, the first place a match starts, then on from its end.
fn matches(text: &[char], match_at: impl Fn(&[char], usize) -> Option<usize>) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut at = 0;
    while at < text.len() {
        match match_at(text, at) {
            Some(end) if end > at => {
                out.push((at, end));
                at = end;
            }
            _ => at += 1,
        }
    }
    out
}

fn mask(len: usize, spans: &[(usize, usize)]) -> Vec<bool> {
    let mut out = vec![false; len];
    for &(a, b) in spans {
        out.iter_mut().take(b).skip(a).for_each(|m| *m = true);
    }
    out
}

// ---------------------------------------------------------------- links, and the dots that end nothing
/// acting.py: LINK (403). A link, an e-mail address or a bare domain, without the punctuation after it.
pub const LINK: &str = r"(?:https?://|www\.)\S+?(?=[.,!?…~)\]]*(?:\s|$))|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|io|kr|jp|co|me|app|dev)\b(?:/\S*?(?=[.,!?…~)\]]*(?:\s|$)))?";

/// LINK's `[.,!?…~)\]]`: what may close a sentence after a link and is not the link's.
const AFTER_LINK: [char; 8] = ['.', ',', '!', '?', '…', '~', ')', ']'];
/// LINK's `(?:com|net|org|io|kr|jp|co|me|app|dev)`, in the regex's order (the first that fits is taken).
const DOMAIN_ENDS: [&str; 10] = ["com", "net", "org", "io", "kr", "jp", "co", "me", "app", "dev"];

/// A regex's `\b` at an index: a word character on one side only (`word`: re_word of each character).
fn boundary(word: &[bool], at: usize) -> bool {
    let before = at.checked_sub(1).and_then(|b| word.get(b)).copied().unwrap_or(false);
    before != word.get(at).copied().unwrap_or(false)
}

/// LINK's `\S+?(?=[.,!?…~)\]]*(?:\s|$))` (at_least 1) and `\S*?(?=...)` (at_least 0) from `from`: the end of the
/// shortest run of non-spaces after which nothing but closing punctuation is left before a space or the end; None
/// when there are fewer non-spaces than at_least.
fn run_end(text: &[char], from: usize, at_least: usize) -> Option<usize> {
    let stop = from + count_while(text, from, |c| !py_isspace(c));
    if stop - from < at_least {
        return None;
    }
    let mut end = stop;
    while end > from + at_least && text.get(end - 1).is_some_and(|c| AFTER_LINK.contains(c)) {
        end -= 1;
    }
    Some(end)
}

/// LINK's first alternative, `(?:https?://|www\.)\S+?(?=...)`.
fn web_link_at(text: &[char], at: usize) -> Option<usize> {
    let rest = text.get(at..)?;
    let head = ["https://", "http://", "www."].into_iter().find(|head| starts_with(rest, head))?;
    run_end(text, at + head.len(), 1)
}

/// For each index, where the run of an address's name characters (`[\w.+-]`) it starts there ends (the index itself
/// where it is none; one more entry for the text's end): made in one pass, so a long word is not gone over again
/// from each of its characters.
fn name_ends(text: &[char], word: &[bool]) -> Vec<usize> {
    let mut ends = vec![text.len(); text.len() + 1];
    for i in (0..text.len()).rev() {
        let named = word.get(i).copied().unwrap_or(false) || matches!(text.get(i), Some('.' | '+' | '-'));
        ends[i] = if named { ends[i + 1] } else { i };
    }
    ends
}

/// LINK's second alternative, `[\w.+-]+@[\w-]+(?:\.[\w-]+)+`: each run as long as it goes (a shorter one would put
/// a character of the run where the "@" or the "." must be). `name_end`: where the name's run from `at` ends
/// (name_ends).
fn address_at(text: &[char], word: &[bool], name_end: usize, at: usize) -> Option<usize> {
    let is_word = |i: usize| word.get(i).copied().unwrap_or(false);
    let label = |from: usize| (from..text.len()).take_while(|&i| is_word(i) || text.get(i) == Some(&'-')).count();
    if name_end <= at || text.get(name_end) != Some(&'@') {
        return None;
    }
    let mut end = name_end + 1;
    end += Some(label(end)).filter(|n| *n > 0)?;
    let mut dots = 0;
    while text.get(end) == Some(&'.') {
        let n = label(end + 1);
        if n == 0 {
            break;
        }
        end += 1 + n;
        dots += 1;
    }
    (dots > 0).then_some(end)
}

/// LINK's third alternative, `\b[\w-]+(?:\.[\w-]+)*\.(?:com|...)\b(?:/\S*?(?=...))?`. The labels are each as long as
/// they go; the regex then gives the last ones back one by one until what follows is a dot, a domain ending (the
/// first of DOMAIN_ENDS that fits) and a word's end, and takes a path after it if there is a "/".
fn domain_at(text: &[char], word: &[bool], at: usize) -> Option<usize> {
    if !boundary(word, at) {
        return None;
    }
    let is_word = |i: usize| word.get(i).copied().unwrap_or(false);
    let label = |from: usize| (from..text.len()).take_while(|&i| is_word(i) || text.get(i) == Some(&'-')).count();
    let mut end = at + Some(label(at)).filter(|n| *n > 0)?;
    let mut dots = Vec::new();
    while text.get(end) == Some(&'.') {
        let n = label(end + 1);
        if n == 0 {
            break;
        }
        dots.push(end);
        end += 1 + n;
    }
    for dot in dots.into_iter().rev() {
        let rest = text.get(dot + 1..).unwrap_or(&[]);
        if let Some(ending) = DOMAIN_ENDS.into_iter().find(|e| starts_with(rest, e) && boundary(word, dot + 1 + e.len())) {
            let end = dot + 1 + ending.len();
            return Some(if text.get(end) == Some(&'/') { run_end(text, end + 1, 0).unwrap_or(end) } else { end });
        }
    }
    None
}

/// `LINK.finditer(text)`: the (start, end) of each link, left to right.
pub fn links(text: &[char]) -> Vec<(usize, usize)> {
    let word: Vec<bool> = text.iter().map(|c| re_word(*c)).collect();
    let name_end = name_ends(text, &word);
    // (an address from anywhere in one name's run ends at the same place, or is none: found once a run)
    let found: std::cell::Cell<Option<(usize, Option<usize>)>> = std::cell::Cell::new(None);
    let address = |text: &[char], at: usize| {
        let run = name_end.get(at).copied().unwrap_or(at);
        match found.get() {
            Some((of, end)) if of == run => end.filter(|_| run > at),
            _ => {
                let end = address_at(text, &word, run, at);
                found.set(Some((run, end)));
                end
            }
        }
    };
    matches(text, |text, at| web_link_at(text, at).or_else(|| address(text, at)).or_else(|| domain_at(text, &word, at)))
}

/// acting.py: link_chars (419). The characters of links, shown and not said: true at their indices (Python: the set
/// of the indices).
pub fn link_chars(text: &[char]) -> Vec<bool> {
    mask(text.len(), &links(text))
}

/// acting.py: NOT_AN_END (399). A "." that ends nothing: between digits ("3.5"), after a title or an abbreviation
/// before a space ("Dr. Kim").
pub const NOT_AN_END: &str = r"(?<=\d)\.(?=\d)|(?<=\b(?:Mr|Ms|Dr|St|vs))\.(?= )|(?<=\bMrs)\.(?= )";

/// Does NOT_AN_END match at an index (its matches are one "." each)?
fn not_an_end(text: &[char], word: &[bool], at: usize) -> bool {
    if text.get(at) != Some(&'.') {
        return false;
    }
    let before = text.get(..at).unwrap_or(&[]);
    let next = text.get(at + 1).copied();
    if before.last().is_some_and(|c| re_digit(*c)) && next.is_some_and(re_digit) {
        return true;
    }
    // (?<=\b<title>)\.(?= )
    let title = |title: &str| ends_with(before, title) && at.checked_sub(title.len()).is_some_and(|start| boundary(word, start));
    next == Some(' ') && ["Mr", "Ms", "Dr", "St", "vs", "Mrs"].into_iter().any(title)
}

/// acting.py: shield (409). The text with the sentence ends that end nothing put aside (a link's, a decimal's, a
/// title's): unshield().
pub fn shield(rules: &Rules, text: &[char]) -> Vec<char> {
    let mut out = text.to_vec();
    for (a, b) in links(text) {
        for c in out.iter_mut().take(b).skip(a) {
            *c = rules.shield.get(*c).copied().unwrap_or(*c);
        }
    }
    let word: Vec<bool> = out.iter().map(|c| re_word(*c)).collect();
    let kept: Vec<usize> = (0..out.len()).filter(|&i| not_an_end(&out, &word, i)).collect();
    for i in kept {
        if let Some(c) = out.get_mut(i) {
            *c = rules.kept_dot;
        }
    }
    out
}

/// acting.py: unshield (415).
pub fn unshield(rules: &Rules, text: &[char]) -> Vec<char> {
    text.iter().map(|c| rules.unshield.get_char(*c).copied().unwrap_or(*c)).collect()
}

// ---------------------------------------------------------------- a sentence that ends in liking or loving
/// acting.py: LOVE_END (1504).
pub const LOVE_END: &str = r"(?<!안 )(?<!못 )(?<!안)(좋아해|좋아한다|좋아합니다|좋아하고 있어|사랑해|사랑한다|사랑합니다)요?[\s~ㅎㅋ♡❤]*$";

/// `LOVE_END.search(text)`: does the text end in one of the words, not after "안" or "못", with nothing after it but
/// a "요" and spaces, "~", ㅎ, ㅋ and hearts?
pub fn love_end(text: &[char]) -> bool {
    const WORDS: [&str; 7] = ["좋아해", "좋아한다", "좋아합니다", "좋아하고 있어", "사랑해", "사랑한다", "사랑합니다"];
    let trails = |from: usize| text.iter().skip(from).all(|c| py_isspace(*c) || matches!(c, '~' | 'ㅎ' | 'ㅋ' | '♡' | '❤'));
    (0..text.len()).any(|at| {
        let before = text.get(..at).unwrap_or(&[]);
        if ends_with(before, "안 ") || ends_with(before, "못 ") || ends_with(before, "안") {
            return false;
        }
        let rest = text.get(at..).unwrap_or(&[]);
        WORDS.into_iter().filter(|w| starts_with(rest, w)).any(|w| {
            let end = at + w.chars().count();
            trails(end) || (text.get(end) == Some(&'요') && trails(end + 1))
        })
    })
}

// ---------------------------------------------------------------- the characters said
/// acting.py: syllable_chars (512). Indices of the characters syllable_mouths gives a syllable, in its order.
pub fn syllable_chars(rules: &Rules, text: &[char]) -> Vec<usize> {
    let (laughed, links) = (laugh_chars(text), link_chars(text));
    let said = |i: usize, ch: char| {
        laughed.get(i).copied().unwrap_or(false) || jamo(rules, ch).is_some() || py_lower(ch).one().is_some_and(|l| rules.latin_mouth.get(l).is_some())
    };
    text.iter().enumerate().filter(|(i, ch)| **ch != ',' && !links.get(*i).copied().unwrap_or(false) && said(*i, **ch)).map(|(i, _)| i).collect()
}
