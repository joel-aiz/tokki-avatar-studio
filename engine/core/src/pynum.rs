//! Python's numbers where Rust's own differ: `round(x, n)`, `sum()` of floats, `max`/`min` of two, `float(text)`. The
//! planner's values are compared with Python's to the last bit, so the actor's port uses these wherever acting.py
//! uses the built-ins (engine/fixtures/out/planner/numbers.json holds Python's answers).
use crate::EngineError;

/// `round(x, ndigits)`: the nearest decimal of that many digits to the exact binary value, a half going to the even
/// digit, read back as a float (CPython prints with dtoa and parses; Rust's `{:.n}` and `parse` round the same way).
pub fn py_round(x: f64, ndigits: u32) -> f64 {
    if !x.is_finite() {
        return x;
    }
    format!("{x:.prec$}", prec = ndigits as usize).parse().unwrap_or(x)
}

/// `f"{x:.{digits}f}"`: the number written with that many digits after the point, the nearest such decimal to the
/// exact binary value, a half going to the even digit (Rust's `{:.n}` writes the same; "inf" and "nan" as Python
/// spells them).
pub fn py_fixed(x: f64, digits: usize) -> String {
    if x.is_nan() {
        return "nan".to_string();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf" } else { "-inf" }.to_string();
    }
    format!("{x:.digits$}")
}

/// `repr(x)` of a float (as `json.dumps` writes one): the shortest digits that read back as `x`, written plainly when
/// the point falls from 4 places before the first digit to 16 after it ("0.0001", "1e-05", "600.0", "1e+16").
pub fn py_repr(x: f64) -> String {
    if x.is_nan() {
        return "nan".to_string();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf" } else { "-inf" }.to_string();
    }
    // (Rust's `{:e}` writes the shortest digits that read back: "1.5e-5", "-6e2", "0e0")
    let written = format!("{:e}", x.abs());
    let (mantissa, exp) = written.split_once('e').unwrap_or((&written, "0"));
    let exp: i32 = exp.parse().unwrap_or(0);
    let digits: String = mantissa.chars().filter(char::is_ascii_digit).collect();
    let sign = if x.is_sign_negative() { "-" } else { "" };
    let point = exp + 1; // the digits are 0.<digits> x 10^point
    let n = digits.len() as i32;
    if -4 < point && point <= 16 {
        let plain = if point <= 0 {
            format!("0.{}{digits}", "0".repeat((-point) as usize))
        } else if point >= n {
            format!("{digits}{}.0", "0".repeat((point - n) as usize))
        } else {
            format!("{}.{}", &digits[..point as usize], &digits[point as usize..])
        };
        return format!("{sign}{plain}");
    }
    let rest = if n > 1 { format!(".{}", &digits[1..]) } else { String::new() };
    let e = exp;
    format!("{sign}{}{rest}e{}{:02}", &digits[..1], if e < 0 { '-' } else { '+' }, e.abs())
}

/// `sum(values)` of floats as Python 3.12 adds them: Neumaier's compensated sum, not one by one ([0.1] * 10 sums to
/// 1.0). The first value is added to the int 0 plainly; nothing sums to 0.
pub fn py_sum(values: impl IntoIterator<Item = f64>) -> f64 {
    let mut values = values.into_iter();
    let Some(first) = values.next() else { return 0.0 };
    let mut total = 0.0 + first;
    let mut lost = 0.0;
    for x in values {
        let t = total + x;
        if total.abs() >= x.abs() {
            lost += (total - t) + x;
        } else {
            lost += (x - t) + total;
        }
        total = t;
    }
    // (CPython: the compensation is not added to an infinite sum, where it would make a NaN)
    if lost != 0.0 && lost.is_finite() {
        total += lost;
    }
    total
}

/// `max(a, b)`: the first unless the second is greater (so of equals, and beside a NaN, the first).
pub fn py_max(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}

/// `min(a, b)`: the first unless the second is less.
pub fn py_min(a: f64, b: f64) -> f64 {
    if b < a { b } else { a }
}

/// `sorted(items, key=...)`, which keeps the order of equals: `before(a, b)` is Python's `key(a) < key(b)`.
pub fn py_sorted<T>(mut items: Vec<T>, before: impl Fn(&T, &T) -> bool) -> Vec<T> {
    for i in 1..items.len() {
        let mut j = i;
        while j > 0 && before(&items[j], &items[j - 1]) {
            items.swap(j, j - 1);
            j -= 1;
        }
    }
    items
}

/// `min(items, key=...)` over (item, key) pairs: the first of the least.
pub fn first_least(items: impl Iterator<Item = (usize, f64)>) -> Option<usize> {
    let mut best: Option<(usize, f64)> = None;
    for (item, key) in items {
        if best.is_none_or(|(_, least)| key < least) {
            best = Some((item, key));
        }
    }
    best.map(|(item, _)| item)
}

/// `a / b`; Python raises ZeroDivisionError on a zero divisor, here an error.
pub fn py_div(a: f64, b: f64) -> Result<f64, EngineError> {
    if b == 0.0 {
        return Err(EngineError::Input("a number is divided by zero".to_string()));
    }
    Ok(a / b)
}

/// `float(text)` of a number written in ASCII: spaces around it, a sign, digits (single underscores between digits),
/// a fraction, an exponent ("0.5", " 1_000.5 ", ".5", "1.", "-2e-3"). Anything else is an error, as Python's
/// ValueError. On purpose not Python's: "inf", "nan" and a number too large to be finite are refused (Python reads
/// them and carries on with them), and so are digits of other scripts ("１.５", which Python reads as 1.5).
pub fn py_float(text: &str) -> Result<f64, EngineError> {
    let refuse = || EngineError::Input("a number cannot be read".to_string());
    // (float() cuts the spaces str.strip cuts, but for the separators U+001C to U+001F)
    let number = text.trim_matches(|c: char| crate::text::py_isspace(c) && !('\u{1c}'..='\u{1f}').contains(&c));
    let mut plain = String::with_capacity(number.len());
    let mut rest = number.chars().peekable();
    if let Some(sign) = rest.next_if(|c| matches!(c, '+' | '-')) {
        plain.push(sign);
    }
    // digit ("_"? digit)*: its digits pushed to `plain`, how many there were
    fn digits(rest: &mut std::iter::Peekable<std::str::Chars>, plain: &mut String) -> Option<usize> {
        let mut count = 0;
        loop {
            match rest.next() {
                Some(d) if d.is_ascii_digit() => plain.push(d),
                _ => return None,
            }
            count += 1;
            match rest.peek() {
                Some('_') => {
                    rest.next();
                }
                Some(d) if d.is_ascii_digit() => {}
                _ => return Some(count),
            }
        }
    }
    let starts_digit = |rest: &mut std::iter::Peekable<std::str::Chars>| rest.peek().is_some_and(char::is_ascii_digit);
    let whole = if starts_digit(&mut rest) { digits(&mut rest, &mut plain).ok_or_else(refuse)? } else { 0 };
    let mut fraction = 0;
    if rest.next_if_eq(&'.').is_some() {
        plain.push('.');
        if starts_digit(&mut rest) {
            fraction = digits(&mut rest, &mut plain).ok_or_else(refuse)?;
        }
    }
    if whole + fraction == 0 {
        return Err(refuse());
    }
    if rest.next_if(|c| matches!(c, 'e' | 'E')).is_some() {
        plain.push('e');
        if let Some(sign) = rest.next_if(|c| matches!(c, '+' | '-')) {
            plain.push(sign);
        }
        digits(&mut rest, &mut plain).ok_or_else(refuse)?;
    }
    if rest.next().is_some() {
        return Err(refuse());
    }
    match plain.parse::<f64>() {
        Ok(v) if v.is_finite() => Ok(v),
        _ => Err(refuse()),
    }
}
