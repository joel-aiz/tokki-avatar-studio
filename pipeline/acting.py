"""The actor: a script (dialogue lines, optional tags) -> face channel curves over time.

A script is {"lines": [{"speaker": "bot" | "user", "text": "...", "emotion"?: name, "intensity"?: 0..1}]}.
The character speaks the bot's lines and listens to the user's. Tags in a line's text set the
acting by hand and are not spoken: [기쁨], [슬픔 0.6], [생각], [시선:아래], [끄덕], [윙크]... (TAGS).

Layers, added up per channel (face_channels.py), each from its own rules (docs/face-acting.md):
  emotion  an expression per sentence (expressions.py: the emotion motions' faces x intensity), in a little
           before the words, settling if held long
  gaze     at the listener by default; away before a long or thoughtful answer and now and then between
           phrases; back to the listener to hand over the turn; small saccades all the time
  blink    every few seconds, with the big gaze shifts and at sentence ends
  mouth    one shape per Hangul syllable from its vowel, shut on ㅁ/ㅂ/ㅍ, closed in the pauses
  head     a tilt on questions, a small nod on stressed phrase ends; nods while listening
Randomness (blinks, saccades) is seeded by the script's text: the same script acts the same.
"""
import bisect
import hashlib
import math
import random
import re
from dataclasses import dataclass, field, replace

import face_channels as fc
import motions as motion_defs
from expressions import EXPRESSIONS
from expressions import motion as EXPRESSIONS_MOTION

FPS = 30
SYLLABLE = 1 / 7.0       # s per spoken syllable (Korean speech: ~7 syllables a second)
READ_SYLLABLE = 1 / 11.0  # s per syllable of the user's line while the character listens (reading)
PAUSE = {",": 0.25, ".": 0.45, "?": 0.5, "!": 0.45, "…": 0.6, "~": 0.3, "\n": 0.4}
LEAD = 0.15              # s the face changes before the words
EASE_IN = 0.45           # s an emotion takes to come on (a face changes over about half a second)
SETTLE_AFTER = 3.0       # s an emotion holds full before settling
SETTLE_TO = 0.75         # share of the intensity it settles to
SETTLE_OVER = 2.0        # s it takes to settle
GAZE_FOLLOW_LAG = 0.1    # s the head follows the eyes after
HEAD_FOLLOW = (0.35, 0.25)  # head turn per gaze x, head bow per gaze y
LID_FOLLOW = (0.3, 0.15)    # upper lids down per look down, eyes wider per look up
# a feeling comes over the face region by region, not all at once like a switch: the eyes first, the brows a
# frame after, then the mouth, the cheeks it pushes up, and the head last (whole frames after the eyes: each
# region shows the eyes' face of a few frames before, never a new in-between)
REGION_LAG = {"eyes": 0.0, "brows": 1 / FPS, "mouth": 2 / FPS, "cheeks": 3 / FPS, "head": 4 / FPS}
# alive: what a held face drifts by (channel, amplitude, only up from rest), over two slow waves each of
# ALIVE_PERIOD s: small enough never to read as a look of its own (the head half a degree, the brows a hair)
ALIVE = (("head_tilt", 0.08, False), ("head_nod", 0.1, False), ("brow_raise", 0.08, True),
         ("asym", 0.035, False), ("pupil_size", 0.06, False))
ALIVE_PERIOD = (2.6, 5.5)
ALIVE_EASE = 0.8   # s the drifts take to come in at the start and die out at the end
ASYM = (0.05, 0.12)  # how far a sentence's face leans to one side (face_channels asym), a side at random
START_REST = 0.4        # s of rest face before the first line
# ...and before the words of a performance that opens by speaking (or a chat: its first line is someone's words),
# room for the face to come in from rest: it did before the start, the first frame already half a feeling
END_REST = 0.8           # s after the last line

# emotions are the expressions of expressions.py: the faces of the emotion motions, extended where they lack
LABELS = {name: e.label for name, e in EXPRESSIONS.items()}
TAG_EMOTIONS = {v: k for k, v in LABELS.items()} | {"미소": "joy", "행복": "joy", "궁금": "curious",
                                                    "짜증": "sulky", "당황": "surprise", "민망": "shy"}

# rules: words that suggest an emotion (a sentence takes the strongest; weights add)
KEYWORDS = {
    "laugh": ["ㅋㅋ", "ㅎㅎ", "하하", "히히", "푸하", "웃겨"],  # laughing, not "재밌는" (fun to come: joy)
    "joy": ["재밌", "재미있", "좋아", "좋다", "좋은", "기뻐", "기쁘", "행복", "신나", "최고", "축하", "반가",
            "멋지", "멋진", "대박", "야호", "와아", "좋겠", "합격", "성공", "드디어"],
    "sad": ["슬퍼", "슬프", "속상", "우울", "힘들", "외로", "눈물", "ㅠ", "ㅜ", "아쉽", "그리워", "보고 싶"],
    "angry": ["화나", "화가", "짜증나", "열받", "싫어", "용서", "나빠"],
    "surprise": ["헉", "헐", "깜짝", "진짜?", "정말?", "놀라", "세상에", "어머", "와!", "대박!"],
    "fear": ["무서", "두려", "겁나", "불안", "떨려"],
    "shy": ["부끄", "쑥스", "민망", "창피", "수줍"],
    "love": ["사랑", "좋아해", "보고싶", "설레", "두근"],
    "think": ["음…", "음...", "글쎄", "생각해", "고민", "어디 보자", "그러니까", "흠"],
    "curious": ["궁금", "왜?", "뭐야", "어떻게", "무슨", "어때"],
    "worry": ["걱정", "괜찮아?", "괜찮을", "혹시", "조심", "아프"],
    "tease": ["메롱", "에이~", "놀리", "장난", "흥흥"],
    "sulky": ["흥", "치,", "몰라", "됐어", "삐졌"],
    "tired": ["피곤", "졸려", "졸리", "지쳐", "하암", "힘이 없"],
    "bored": ["지루", "심심", "재미없"],
    "proud": ["해냈", "역시", "당연하지", "자랑"],
    "touched": ["감동", "뭉클", "울컥", "감격"],
    "doubt": ["수상", "의심", "설마", "정말로?"],
    "expect": ["기대", "얼른", "빨리 보고"],
    "thanks": ["고마", "고맙", "감사"],
    "sorry": ["미안", "죄송", "잘못했"],
    "unamused": ["어이없", "어이가 없", "황당", "기가 막", "ㅡㅡ", "-_-", "할 말을 잃"],
    "awkward": ["머쓱", ";;", "아하하", "멋쩍", "그게 말이지"],
    "relief": ["다행", "휴…", "휴...", "휴,", "살았다", "안심", "한숨 돌"],
    "realize": ["아하", "아 맞다", "아, 맞다", "알았다!", "그거였구나", "깨달"],
    "calm": ["괜찮아", "천천히", "그렇구나", "그래", "응"],
}

# Hangul vowels (jungseong index) -> mouth pose while the syllable is said
VOWELS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
VOWEL_MOUTH = {
    "ㅏ": {"mouth_open": 0.8}, "ㅑ": {"mouth_open": 0.75}, "ㅘ": {"mouth_open": 0.7, "mouth_oh": 0.2},
    "ㅓ": {"mouth_open": 0.5, "mouth_oh": 0.25}, "ㅕ": {"mouth_open": 0.5, "mouth_oh": 0.2},
    "ㅝ": {"mouth_open": 0.4, "mouth_oh": 0.35},
    "ㅗ": {"mouth_oh": 0.8}, "ㅛ": {"mouth_oh": 0.75}, "ㅚ": {"mouth_oh": 0.5, "mouth_e": 0.3},
    "ㅜ": {"mouth_u": 0.6}, "ㅠ": {"mouth_u": 0.6}, "ㅟ": {"mouth_u": 0.35, "mouth_i": 0.3},
    "ㅡ": {"mouth_i": 0.35}, "ㅢ": {"mouth_i": 0.45},
    "ㅣ": {"mouth_i": 0.6},
    "ㅐ": {"mouth_e": 0.7, "mouth_open": 0.2}, "ㅔ": {"mouth_e": 0.7, "mouth_open": 0.2},
    "ㅒ": {"mouth_e": 0.65, "mouth_open": 0.2}, "ㅖ": {"mouth_e": 0.65, "mouth_open": 0.2},
    "ㅙ": {"mouth_e": 0.5, "mouth_oh": 0.3}, "ㅞ": {"mouth_e": 0.5, "mouth_oh": 0.3},
}
LATIN_MOUTH = {"a": {"mouth_open": 0.7}, "e": {"mouth_e": 0.6}, "i": {"mouth_i": 0.55}, "o": {"mouth_oh": 0.7},
               "u": {"mouth_u": 0.55}, "y": {"mouth_i": 0.4}}
LIPS_SHUT = set("ㅁㅂㅍ")  # consonants said with the lips shut
CHOSEONG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JONGSEONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ",
             "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
MOUTH_CHANNELS = ("mouth_open", "mouth_oh", "mouth_e", "mouth_o", "mouth_i", "mouth_u")
LAUGHTER = ("ㅋㅋ", "ㅎㅎ", "하하", "히히", "푸하", "호호")  # the eyes close into "^ ^" for a moment
# a laugh is not said but burst out, "ha! ha! ha!": each syllable of a run (LAUGH_RUN) a beat of its own, LAUGH_BEAT
# long at least, the mouth flung wide open fast (LAUGH_ATTACK of the beat) and falling back, never shut, the head
# tossed back and the body bouncing with each; the "^ ^" eyes and raised cheeks over the whole laugh
LAUGH_RUN = re.compile(r"푸?[하허헤히호후흐]{2,}|[ㅋㅎ]{2,}")
LAUGH = "_laugh"          # a syllable_mouths pose's mark: a laugh's burst
LAUGH_BEAT = 0.2          # s a burst takes at least (5 a second)
LAUGH_OPEN, GIGGLE_OPEN = 0.45, 0.35  # how wide a burst opens: a laugh said (하), a giggle typed (ㅋ, ㅎ); the
# face's smile keeps the rest of the mouth (at 0.9 it took all of it: a narrow "아", not a laughing grin)
LAUGH_ATTACK = 0.25       # share of a burst the mouth takes to fly open
LAUGH_TOSS = 0.22         # head_nod back with each burst (over LAUGH_TOSS_AT of it: a jolt any quicker)
LAUGH_TOSS_AT = 0.45
LAUGH_BOUNCE = (1.0, -1.5)  # % the body widens and squashes with each burst (the smile motion's giggle)
LAUGH_BOUNCE_AT = 0.5      # share of a burst the body takes to squash (at the mouth's LAUGH_ATTACK it snapped in a
                           # frame and a half: the studio's 점검 caught the whole body jumping)
RASPBERRY = ("메롱", "메에롱", "메롱롱")  # the tongue sticks out (only on these words: a tease otherwise smirks)
# the stressed word of a sentence: the face peaks on it (a little over, then settles back), the brows go up
EMPHASIS = ("대박", "진짜", "정말", "너무", "완전", "엄청", "최고", "제일", "진심")
EMPHASIS_PEAK = [(-0.12, 0.0), (0.08, 0.3), (0.35, 0.12), (0.6, 0.0)]  # extra weight of the feeling's expression
# ...in the eyes, the brows, the cheeks and the head, not the mouth, busy with the words: pushed with the rest,
# a curious face's small "o" crossed the drawn teeth's line and they hid and came back on "너무"
EMPHASIS_ON = ("eyes", "brows", "cheeks", "head")
# a strong good or scary surprise comes on through a beat of surprise first ("어?" then the grin)
TAKE_BEFORE = {"joy", "laugh", "fear"}
TAKE_FROM = 0.8
TAKE = [(0.0, 0.0), (0.1, 0.55), (0.28, 0.55), (0.45, 0.0)]  # the surprise's weight, before the feeling comes on

# a streamed answer ({"stream": {"cps": ...}} in the script: a chatbot's reply coming in as text): a sentence is
# said once all of it has come in, this long after its last character; waiting longer than STREAM_LOOK, the
# eyes look for the words. The face acts only on what has arrived: a later sentence never changes an earlier one.
STREAM_LATENCY = 0.15
STREAM_LOOK = 0.6

# the comic mark of a feeling (generated.py, as its emotion motion shows it): popped once, as the feeling
# comes on strongly, held about as long as the sentence, then shrunk away (motions.pop)
MARKS = {"angry": "anger", "surprise": "exclaim", "think": "question", "curious": "question", "worry": "sweat",
         "tired": "zzz", "bored": "swirl", "sulky": "sigh",
         "sorry": "sorry_drop", "unamused": "thought", "awkward": "sorry_drop", "relief": "sigh",
         "realize": "bulb"}  # no stars: they read as
# a sticker, not a feeling (the hop lost its star too); no lightning for fear nor strokes for shyness (their
# motions lost them too)
MARK_FROM = 0.65                # the intensity a feeling pops its mark from
# each mark plays as its emotion motion plays it (the sigh's puff blows away, the zZ drift up, the sweat runs
# down, the vein throbs): the motion's own tracks of these parts over the frames the mark shows there
MARK_CLIPS = {"anger": ("angry", ("anger",)), "exclaim": ("surprised", ("exclaim",)),
              "question": ("think", ("question",)), "sweat": ("nervous", ("sweat", "sweat_drops")),
              "zzz": ("tired", ("zzz",)),
              "swirl": ("bored", ("swirl",)), "sigh": ("sulky", ("sigh",)), "sorry_drop": ("sorry", ("sorry_drop",)),
              "thought": ("unamused", ("thought", "thought_dot1", "thought_dot2", "thought_dot3")),
              "bulb": ("realize", ("bulb", "bulb_rays"))}
MARK_AFTER = {"sigh"}           # breathed out once the words are said (sulky: a sigh after it)


def mark_clip(name):
    """(motion, parts, first frame, last frame) of a mark: the frames its first part shows in the motion,
    a frame of rest either side."""
    motion_name, parts = MARK_CLIPS[name]
    m = EXPRESSIONS_MOTION(motion_name)
    shown = [f for f in range(m.frames + 1) if float(m.opacity[parts[0]].value(f)) > 0]
    return m, parts, max(0, shown[0] - 1), min(m.frames, shown[-1] + 1)


def jamo(ch):
    """(initial, vowel, final) of a Hangul syllable, or None."""
    code = ord(ch) - 0xAC00
    if not 0 <= code < 11172:
        return None
    return CHOSEONG[code // 588], VOWELS[(code % 588) // 28], JONGSEONG[code % 28]


TAG = re.compile(r"\[([^\]]+)\]")


@dataclass
class Sentence:
    text: str             # spoken text (tags removed)
    end: str              # the punctuation that ends it ("" at the end of a line)
    emotion: dict         # {emotion: weight}
    intensity: float
    tags: list = field(default_factory=list)
    start: float = 0.0    # s
    stop: float = 0.0     # s, the last syllable's end
    syllables: list = field(default_factory=list)  # [(t0, t1, mouth pose)]
    tagged: bool = False  # its feeling set by an emotion tag in the text (over a classifier's)


@dataclass
class Beat:
    """A span of the performance for the studio: who acts, what, when."""
    speaker: str
    text: str
    start: float
    end: float
    emotion: str
    intensity: float


def classify(text):
    """({emotion: weight}, intensity 0..1) of a sentence by the rules (KEYWORDS, punctuation)."""
    scores = {}
    for emotion, words in KEYWORDS.items():
        for w in words:
            if w in text:
                scores[emotion] = scores.get(emotion, 0) + (1.5 if len(w) > 2 else 1.0)
    bangs = text.count("!")
    if "?!" in text or "!?" in text:
        scores["surprise"] = scores.get("surprise", 0) + 1.5
    if text.rstrip().endswith("?") and not scores:
        scores["curious"] = 0.6
    if text.strip().startswith(("음", "글쎄", "어…", "어...")):
        scores["think"] = scores.get("think", 0) + 1.2
    if not scores:
        return {"calm": 1.0}, 0.4
    top = sorted(scores.items(), key=lambda kv: -kv[1])[:2]
    total = sum(s for _, s in top)
    mix = {e: s / total for e, s in top if s / total >= 0.3}
    intensity = min(1.0, 0.45 + 0.15 * top[0][1] + 0.12 * bangs)
    return mix, intensity


def as_mix(emotion):
    """{name: weight} summing to 1 of an emotion name or a mix."""
    mix = emotion if isinstance(emotion, dict) else {emotion: 1.0}
    total = sum(mix.values())
    return {e: w / total for e, w in mix.items()}


# a classifier's cue (chat_classify, format v2) -> the direction or gesture tag it stands for
CUE_TAGS = {"wave": "손흔들기", "wink": "윙크", "nod": "끄덕", "tilt": "갸웃", "look_down": "시선:아래",
            "look_away": "시선:옆", "chin": "턱괴기", "hop": "깡충", "fist": "주먹", "cower": "움츠림",
            "arms_up": "팔올림", "cheer": "축하", "stagger": "비틀"}
TAGS_ONLY = "태그만"  # a line tag: its gestures are the tags' alone, no word or feeling rules (a classifier's line)


def rule_gestures(text):
    """The gesture the word and feeling rules would give each sentence of a line (GESTURE_WORDS, GESTURE_FEELINGS on
    the words' feeling), or None: to set beside a classifier's cues (the 채팅 labels)."""
    out = []
    for s in parse_line(text):
        top = max(s.emotion, key=s.emotion.get)
        worded = [g for g, words in GESTURE_WORDS.items() if any(w in s.text for w in words)]
        felt = [GESTURE_FEELINGS[top][0]] if top in GESTURE_FEELINGS and s.intensity >= GESTURE_FEELINGS[top][1] else []
        out.append((worded + felt or [None])[0])
    return out


def sentences_of(text):
    """The spoken sentences of a line, as the actor splits them (a classifier numbers them the same way)."""
    return [s.text + s.end for s in parse_line(text)]


def parse_line(text, emotion=None, intensity=None, beats=None, hidden=None):
    """[Sentence] of a line: split at . ? ! … ~ and line breaks; tags taken out.
    A tag sets the emotion of its sentence and after, until the next emotion tag.
    beats: a classifier's sentence by sentence [{"emotion", "intensity", "cue"} or None] (a sentence without one
    keeps the one before), under the tags written in the text; hidden: {"emotion", "n"}, a feeling the n-th
    (0-based) sentence holds back ([속마음:...])."""
    out, current_tags = [], []
    forced = (as_mix(emotion), intensity if intensity is not None else 0.7) if emotion else None
    tagged = False
    # tags first (a "." inside "[슬픔 0.5]" does not end a sentence): each piece carries the tags before it
    pieces, pending = [], []
    for k, chunk in enumerate(TAG.split(text)):
        if k % 2:
            pending.append(chunk)
            continue
        for piece in re.findall(r"[^.?!…~\n]+[.?!…~\n]*|[.?!…~\n]+", chunk):
            pieces.append((pending, piece))
            pending = []
    for tags, piece in pieces:
        spoken = piece.strip()
        for tag in tags:
            name, *rest = tag.replace(":", " ").split()
            if name in TAG_EMOTIONS:
                forced = ({TAG_EMOTIONS[name]: 1.0}, float(rest[0]) if rest else 0.75)
                tagged = True
            else:
                current_tags.append(tag)
        if not spoken:
            continue
        m = re.match(r"(.*?)([.?!…~\n]*)$", spoken, re.S)
        body, end = m.group(1).strip(), m.group(2)
        if not re.search(r"[\w가-힣]", body):
            continue
        mix, level = forced if forced else classify(spoken)
        out.append(Sentence(body, end, mix, level, current_tags, tagged=tagged))
        current_tags = []
    if out:  # tags after the last words ("비밀이야. [윙크]") go with the last sentence
        out[-1].tags += current_tags + [t for t in pending if t.replace(":", " ").split()[0] not in TAG_EMOTIONS]
    beat = None
    for k, s in enumerate(out):  # the classifier's, sentence by sentence
        own = beats[k] if beats and k < len(beats) and beats[k] else None
        beat = own or beat
        if not beat:
            continue
        if not s.tagged and beat.get("emotion"):
            s.emotion, s.intensity = as_mix(beat["emotion"]), beat.get("intensity", 0.7)
        cue = CUE_TAGS.get((own or {}).get("cue"))  # (a cue is its sentence's own: not carried on)
        if cue and cue not in s.tags:
            s.tags.append(cue)
    if hidden and hidden.get("emotion") in LABELS and 0 <= hidden.get("n", -1) < len(out):
        s = out[hidden["n"]]
        if not any(t.startswith("속마음") for t in s.tags):
            s.tags.append(f"속마음:{LABELS[hidden['emotion']]}")
    return out


def syllable_chars(text):
    """Indices of the characters syllable_mouths gives a syllable, in its order."""
    laughed = laugh_chars(text)
    return [i for i, ch in enumerate(text) if ch not in "," and (i in laughed or jamo(ch) or ch.lower() in LATIN_MOUTH)]


def laugh_chars(text):
    """Indices of the characters laughed, not said (LAUGH_RUN: 하하, 히히히, 푸하하, ㅋㅋ, ㅎㅎ...)."""
    return {i for m in LAUGH_RUN.finditer(text) for i in range(m.start(), m.end())}


def syllable_mouths(text, t0, rate=SYLLABLE):
    """[(t0, t1, mouth pose)] of the text said from t0, and the end time. Commas pause. A laugh's syllables
    (laugh_chars) are bursts of their own, LAUGH_BEAT long at least, wide open, marked LAUGH in their pose;
    a typed ㅋ or ㅎ too (a giggle)."""
    out, t = [], t0
    laughed = laugh_chars(text)
    for i, ch in enumerate(text):
        if ch in ",":
            t += PAUSE[","]
            continue
        j = jamo(ch)
        if i in laughed:
            d = max(rate, LAUGH_BEAT)
            wide = LAUGH_OPEN if j else GIGGLE_OPEN
            flavor = {k: 0.3 * v for k, v in VOWEL_MOUTH[j[1]].items() if k != "mouth_open"} if j else {}
            out.append((t, t + d, {"mouth_open": wide, **flavor, LAUGH: 1}, False, False))
            t += d
        elif j:
            initial, vowel, final = j
            pose = dict(VOWEL_MOUTH[vowel])
            out.append((t, t + rate, pose, initial in LIPS_SHUT, final in LIPS_SHUT))
            t += rate
        elif ch.lower() in LATIN_MOUTH:
            out.append((t, t + rate * 0.6, dict(LATIN_MOUTH[ch.lower()]), False, False))
            t += rate * 0.6
        elif ch.isalnum():
            t += rate * 0.4
        elif ch == " ":
            t += rate * 0.25
    return out, t


# the mouth moves as a jaw does, open and back up once a beat, at the pace of cartoon lip sync (3 to 5 beats a
# second): syllables share a beat until it is MOUTH_BEAT long (never past MOUTH_BEAT_MAX), opening to the widest
# of them; between beats it comes up to MOUTH_DIP of the way, shut over a pause of MOUTH_PAUSE. A beat a
# syllable (7 a second, 4 frames at 30 fps) chattered; a shape a syllable with no beat only trembled
MOUTH_BEAT = 0.25     # s: 4 beats a second at most (5 still trembled)
MOUTH_BEAT_MAX = 0.45
MOUTH_SWING = 0.3     # the least the jaw opens past where it comes up to, a beat: smaller and quick read as trembling
MOUTH_PEAK_MIN = 0.45  # the least a beat opens (a narrow vowel too)
MOUTH_RISE = 0.35      # share of a beat the jaw takes at least to open to its peak (and to close from it)
MOUTH_DIP = 0.3
MOUTH_PAUSE = 0.1


LIPS_HOLD = 0.05      # s the lips stay shut on ㅁㅂㅍ (a frame or two, not a flicker)
COARTICULATE = 0.5    # share of the next vowel's shape the mouth takes on between beats
INTONATION = (1.12, 0.82)  # the mouth's opening at a sentence's first beat and its last: it trails off
WORD_STRESS = 1.06    # a word's first beat, a little wider
# the mouth once a sentence is said, over the pause after it (channel, at full intensity): a glad face closes
# into a smile, a heavy one presses the lips, a startled one leaves them parted
SETTLE_MOUTH = {"joy": ("smile", 0.3), "laugh": ("smile", 0.3), "love": ("smile", 0.3), "proud": ("smile", 0.25),
                "calm": ("smile", 0.15), "tease": ("smile", 0.2), "sad": ("press_lips", 0.3),
                "sulky": ("press_lips", 0.35), "angry": ("press_lips", 0.3), "tired": ("press_lips", 0.2),
                "think": ("press_lips", 0.25), "surprise": ("mouth_open", 0.2), "fear": ("mouth_open", 0.18),
                "curious": ("mouth_open", 0.12), "touched": ("smile", 0.25), "expect": ("smile", 0.3),
                "doubt": ("press_lips", 0.35), "thanks": ("smile", 0.3), "sorry": ("press_lips", 0.3),
                "unamused": ("press_lips", 0.4), "awkward": ("smile", 0.15), "relief": ("smile", 0.25),
                "realize": ("smile", 0.3)}


def intonation(n, count, end):
    """How wide the n-th of a sentence's `count` beats opens: from INTONATION[0] down to INTONATION[1]; the
    last beat of a question stays up, of an exclamation opens wide."""
    k = n / max(1, count - 1)
    v = INTONATION[0] + (INTONATION[1] - INTONATION[0]) * k
    if n == count - 1 and "!" in end:
        return INTONATION[0]
    if n == count - 1 and "?" in end:
        return max(v, 1.0)
    return v


def opening(pose):
    return sum(v for k, v in pose.items() if k != LAUGH)


def mouth_beats(sylls):
    """[(start, end, peak time, pose, lips shut at the start, at the end)] of the syllables (syllable_mouths):
    syllables together until the beat is MOUTH_BEAT long (MOUTH_BEAT_MAX at most), peaking on the widest. The lips
    shut (ㅁㅂㅍ) where a beat starts or ends on them; one inside a beat goes by with the jaw coming up (a beat of
    its own for each made the mouth open and shut every 2-3 frames: it trembled). A short last beat joins the one
    before."""
    out = []

    def join(last, a, b, pose, shut_end):
        s0, _, peak, widest, ss, _ = last
        if opening(pose) > opening(widest):
            peak, widest = a + (b - a) * 0.45, pose
        return s0, b, peak, widest, ss, shut_end

    for a, b, pose, shut_start, shut_end in sylls:
        last = out[-1] if out else None
        if last and a - last[1] < MOUTH_PAUSE and last[1] - last[0] < MOUTH_BEAT and b - last[0] <= MOUTH_BEAT_MAX \
                and not (shut_start or last[5]) and not (LAUGH in pose or LAUGH in last[3]):  # a laugh's bursts: alone
            out[-1] = join(last, a, b, pose, shut_end)
        else:
            out.append((a, b, a + (b - a) * 0.45, pose, shut_start, shut_end))
    if len(out) > 1 and out[-1][1] - out[-1][0] < 0.6 * MOUTH_BEAT and out[-1][0] - out[-2][1] < MOUTH_PAUSE \
            and not (out[-1][4] or out[-2][5] or LAUGH in out[-1][3] or LAUGH in out[-2][3]):  # (never over the
        # lips shutting between them, never a laugh's burst)
        a, b, _, pose, _, shut_end = out.pop()
        out[-1] = join(out[-1], a, b, pose, shut_end)
    # the jaw takes a while to open and to close: the peak MOUTH_RISE of the beat from either end at least (on a
    # last syllable it had come a frame or two before the jaw came up: a snap); a laugh's burst flies open
    return [(a, b, a + LAUGH_ATTACK * (b - a), pose, ss, se) if LAUGH in pose else
            (a, b, min(max(peak, a + MOUTH_RISE * (b - a)), b - MOUTH_RISE * (b - a)), pose, ss, se)
            for a, b, peak, pose, ss, se in out]


def char_mouth(ch):
    """(mouth pose, lips shut at its start, at its end, length share) of a spoken character, or None."""
    j = jamo(ch)
    if j:
        initial, vowel, final = j
        return dict(VOWEL_MOUTH[vowel]), initial in LIPS_SHUT, final in LIPS_SHUT, 1.0
    if ch.lower() in LATIN_MOUTH:
        return dict(LATIN_MOUTH[ch.lower()]), False, False, 0.6
    return None


# a voice (TTS) for a bot line: {"words": [{"start", "end"} s from the line's voice start, in the order the
# words are said], "sentences": [{"start", "end"}] (a voice timed a sentence at a time, as a browser's that
# gives no word timings), "levels": {"fps", "values": 0..1 loudness}} (any of them; voice_levels makes the
# levels of a WAV file). With words, each word's syllables share its time; with sentences, each sentence's;
# with only levels, the syllables fill the voiced stretches. With levels, a syllable opens as loud as it is
# said and a silence shuts the mouth.
VOICED = 0.08      # loudness below this is silence
LEVEL_FULL = 0.6   # loudness of a syllable said at its full opening


def voice_level(levels, t):
    """Loudness 0..1 at t s of the voice (levels: {"fps", "values"}), 0 outside."""
    values, fps = levels.get("values") or [], float(levels.get("fps") or 60)
    k = int(t * fps)
    return float(values[k]) if 0 <= k < len(values) else 0.0


def voiced_spans(levels):
    """[(start, end)] s of the stretches the voice is heard (loudness over VOICED)."""
    values, fps = levels.get("values") or [], float(levels.get("fps") or 60)
    spans, start = [], None
    for k, v in enumerate(list(values) + [0.0]):
        if v >= VOICED and start is None:
            start = k / fps
        elif v < VOICED and start is not None:
            spans.append((start, k / fps))
            start = None
    return spans


def voice_plan(sentences, voice):
    """Per sentence: (start, stop, [(t0, t1, mouth pose, shut at start, shut at end)]), times from the line's
    voice start: the syllables timed by the voice (voice words, else its voiced stretches), None if the
    voice gives no timing."""
    words, levels = voice.get("words") or [], voice.get("levels")
    tokens = [[w for w in s.text.split() if any(char_mouth(c) for c in w)] for s in sentences]
    chars = [[[m for m in (char_mouth(c) for c in w) if m] for w in ws] for ws in tokens]
    flat = [w for ws in chars for w in ws]
    said = voice.get("sentences") or []
    if said and len(said) == len(chars):  # sentence by sentence (a voice timed a sentence at a time): its
        spans = []                        # words share its time by their syllables
        for (a, b), ws in zip(((float(x["start"]), float(x["end"])) for x in said), chars):
            whole = sum(m[3] for w in ws for m in w) or 1.0
            at = a
            for w in ws:
                d = (b - a) * sum(m[3] for m in w) / whole
                spans.append((at, at + d))
                at += d
    elif words and len(words) == len(flat):  # word by word: each word's syllables share its time
        spans = [(float(w["start"]), float(w["end"])) for w in words]
    else:  # the whole voice: its words' span, or its voiced stretches, shared out by the syllables
        if words:
            stretch = [(float(words[0]["start"]), float(words[-1]["end"]))]
        elif levels:
            stretch = voiced_spans(levels)
        else:
            return None
        if not stretch:
            return None
        total = sum(b - a for a, b in stretch)
        lengths = [sum(m[3] for m in w) for w in flat]
        whole = sum(lengths) or 1.0
        spans, done = [], 0.0
        for n in lengths:  # walk the voiced time: each word as long as its syllables' share
            spans.append((_along(stretch, done / whole * total), _along(stretch, (done + n) / whole * total)))
            done += n
    plan, k = [], 0
    for ws in chars:
        sylls = []
        for w in ws:
            a, b = spans[k]
            k += 1
            share = sum(m[3] for m in w) or 1.0
            at = a
            for pose, shut_start, shut_end, n in w:
                d = (b - a) * n / share
                sylls.append((at, at + d, pose, shut_start, shut_end))
                at += d
        plan.append((sylls[0][0], sylls[-1][1], sylls) if sylls else None)
    return plan


def _along(stretch, x):
    """The time x s into the voiced stretches [(start, end)]."""
    for a, b in stretch:
        if x <= b - a:
            return a + x
        x -= b - a
    return stretch[-1][1]


def voice_levels(wav_path, fps=60):
    """{"fps", "values": 0..1} loudness of a WAV file (a TTS's audio), for a line's "voice"."""
    import wave

    import numpy as np
    with wave.open(str(wav_path)) as w:
        rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype={1: np.uint8, 2: np.int16, 4: np.int32}[width])
    data = data.reshape(-1, channels).mean(axis=1).astype(float)
    if width == 1:
        data -= 128
    step = max(1, int(rate / fps))
    rms = np.sqrt([np.mean(data[i:i + step] ** 2) for i in range(0, len(data), step)] or [0.0])
    peak = np.percentile(rms, 95) or 1.0
    return {"fps": fps, "values": [round(float(min(1.0, v / peak)), 3) for v in rms]}


class Curves:
    """A layer's curves: per channel one track laid out in order (`add`: the mouth's syllables, the emotion
    poses) plus any number of gestures (`pulse`: a nod, a tilt, a glance), each a track of its own; they
    add up. Gestures in one track would cut each other off where they overlap (a question's tilt and a
    wink's: the head jumped 8° in a frame).

    Keys join with a monotone cubic (Fritsch-Carlson): the value flows through a key at the speed of the
    moves around it instead of stopping at every key, and never overshoots it (a pose held between two
    equal keys stays put)."""

    def __init__(self):
        self.keys = {}     # channel -> [(t s, value)]
        self.pulses = {}   # channel -> [[(t s, value)]]
        self._ready = {}   # id(track) -> (length when prepared, times, values, slopes)

    def add(self, channel, t, value):
        self.keys.setdefault(channel, []).append((t, value))

    def pulse(self, channel, t0, keys):
        """A gesture: keys [(dt s from t0, value)], 0 before and after unless its ends say otherwise."""
        self.pulses.setdefault(channel, []).append([(t0 + dt, v) for dt, v in keys])

    def channels(self):
        return set(self.keys) | set(self.pulses)

    def value(self, channel, t):
        out = 0.0
        base = self.keys.get(channel)
        if base:
            first_t, first_v = min(base, key=lambda kv: kv[0])
            if t <= first_t:  # before a layer's first key it rests (0), easing in over the last 0.1 s
                u = max(0.0, 1 - (first_t - t) / 0.1)
                out += first_v * u * u * (3 - 2 * u)
            else:
                out += self._at(base, t)
        for track in self.pulses.get(channel, ()):
            out += self._at(track, t)
        return out

    def _at(self, track, t):
        got = self._ready.get(id(track))
        if not got or got[0] != len(track):
            got = (len(track), *_monotone(track))
            self._ready[id(track)] = got
        _, ts, vs, ms = got
        if t <= ts[0]:
            return vs[0]
        if t >= ts[-1]:
            return vs[-1]
        i = bisect.bisect_right(ts, t) - 1
        h = ts[i + 1] - ts[i]
        u = (t - ts[i]) / h
        return ((2 * u ** 3 - 3 * u ** 2 + 1) * vs[i] + (u ** 3 - 2 * u ** 2 + u) * h * ms[i]
                + (-2 * u ** 3 + 3 * u ** 2) * vs[i + 1] + (u ** 3 - u ** 2) * h * ms[i + 1])


def _monotone(track):
    """(times, values, slopes) of a track for monotone cubic Hermite interpolation. Keys at the same time:
    the last one wins (a step). The ends have slope 0: a move starts and settles softly."""
    by_t = {}
    for t, v in sorted(track, key=lambda kv: kv[0]):
        by_t[round(t, 6)] = v
    ts, vs = list(by_t), list(by_t.values())
    n = len(ts)
    if n == 1:
        return ts, vs, [0.0]
    d = [(vs[i + 1] - vs[i]) / (ts[i + 1] - ts[i]) for i in range(n - 1)]
    ms = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0:  # a key between two moves the same way: pass through it
            h0, h1 = ts[i] - ts[i - 1], ts[i + 1] - ts[i]
            w0, w1 = 2 * h1 + h0, h1 + 2 * h0
            ms[i] = (w0 + w1) / (w0 / d[i - 1] + w1 / d[i])
    return ts, vs, ms


@dataclass
class Performance:
    duration: float
    layers: dict          # layer name -> Curves
    beats: list           # [Beat]
    gestures: list = field(default_factory=list)  # [(start s, motion name)]: body gestures (GESTURE_TAGS)
    # [{"speaker", "text" (tags out), "t0": s it starts, "cps": chars a second it streams in, or None: at once,
    #   "line": its number in the script, "t1": s the next line may start, "ends": [s each sentence is said by],
    #   "chars": [[n, s]]: the first n characters of the text said from s on (a speech bubble colors them),
    #   "acted": [{"emotion", "intensity", "glance", "gesture", "tags"}]: each sentence as acted, after the budget}]
    lines: list = field(default_factory=list)
    marks: list = field(default_factory=list)  # [(start s, mark name)]: comic marks (MARK_CLIPS)
    alive: list = field(default_factory=list)  # [(channel, amplitude, periods, phases, lifted)]: ALIVE drifts

    def bodies(self, fps=FPS, motion_type="human"):
        """[{bone: (translate, rotate, scale)}] a frame: the breath and the lean of the feelings (layer "body"),
        the gestures' arm and body tracks (and their effects: the confetti) and the comic marks' tracks, sampled
        from their motions (a special item's version of the gestures); OPACITY: {part: 0..100} of the marks' and
        the effects' parts shown."""
        import motion_types
        body = self.layers["body"]
        frames = int(round(self.duration * fps)) + 1
        out = [{} for _ in range(frames)]

        def add(k, bone, t=(0.0, 0.0), r=0.0, s=(100.0, 100.0)):
            got = out[k].get(bone, ([0.0, 0.0], 0.0, [100.0, 100.0]))
            out[k][bone] = ([got[0][0] + t[0], got[0][1] + t[1]], got[1] + r,
                            [got[2][0] * s[0] / 100, got[2][1] * s[1] / 100])
        phase = 0.0
        for k in range(frames):  # breathing: its pace changes with the feeling, so its phase adds up
            t = k / fps
            phase += 2 * math.pi / (fps * max(0.5, body.value("breath", t)))
            ends = min(1.0, t / BREATH_EASE, ((frames - 1) / fps - t) / BREATH_EASE)  # (the last frame at rest)
            grow = body.value("breath_depth", t) * (1 - math.cos(phase)) / 2 * max(0.0, ends)
            lean = 100 + LEAN * body.value("lean", t)
            add(k, "root", s=(lean, lean + grow))
            # the head keeps a little of the breath (riding it, it swam with the looks), the arms show it
            held_y, held_s = motion_defs.breath_head(grow)
            add(k, "head", t=(0.0, held_y), s=(100.0, held_s))
            for bone, r in motion_defs.breath_arms(grow).items():
                add(k, bone, r=r)
            bounce = body.value("bounce", t)  # a laugh's bursts: widened and squashed a little, each
            if bounce:
                add(k, "root", s=(100 + LAUGH_BOUNCE[0] * bounce, 100 + LAUGH_BOUNCE[1] * bounce))
        for start, name in self.marks:  # the marks, as their motions play them, and their parts shown then
            m, parts, f0, f1 = mark_clip(name)
            k0 = int(round(start * fps))
            for f in range(f0, f1 + 1):
                k = k0 + f - f0
                if not 0 <= k < frames:
                    continue
                for part in parts:
                    bm = m.bones.get(part)
                    if bm:
                        add(k, part, t=list(bm.translate.value(f)) if bm.translate else (0.0, 0.0),
                            r=float(bm.rotate.value(f)) if bm.rotate else 0.0,
                            s=list(bm.scale.value(f)) if bm.scale else (100.0, 100.0))
                    if part in m.opacity:
                        shown = out[k].setdefault(OPACITY, {})
                        shown[part] = max(shown.get(part, 0.0), float(m.opacity[part].value(f)))
        for start, name in self.gestures:
            m = motion_types.variant(EXPRESSIONS_MOTION(name), motion_type)
            k0 = int(round(start * fps))
            for bone, bm in m.bones.items():
                if not (GESTURE_BONE.match(bone) or GESTURE_EFFECT.match(bone)):
                    continue
                for f in range(m.frames + 1):
                    if 0 <= k0 + f < frames:
                        add(k0 + f, bone, t=list(bm.translate.value(f)) if bm.translate else (0.0, 0.0),
                            r=float(bm.rotate.value(f)) if bm.rotate else 0.0,
                            s=list(bm.scale.value(f)) if bm.scale else (100.0, 100.0))
            for part, track in m.opacity.items():  # the effects' parts (the confetti) show as in the motion
                if GESTURE_EFFECT.match(part):
                    for f in range(m.frames + 1):
                        if 0 <= k0 + f < frames:
                            shown = out[k0 + f].setdefault(OPACITY, {})
                            shown[part] = max(shown.get(part, 0.0), float(track.value(f)))
                elif part in GESTURE_HIDES.get(name, ()):  # and the face parts they take the place of hide
                    for f in range(m.frames + 1):
                        if 0 <= k0 + f < frames:
                            hidden = out[k0 + f].setdefault(HIDDEN, {})
                            hidden[part] = min(hidden.get(part, 100.0), float(track.value(f)))
        return out

    def pose(self, t):
        pose = {}
        for name, curves in self.layers.items():
            if name == "body":  # bones, not face channels (bodies)
                continue
            for ch in curves.channels():
                if ch.startswith(fc.EXPR) and "@" in ch:  # a curve on some regions only (the stress: EMPHASIS_ON)
                    pose[ch] = pose.get(ch, 0.0) + curves.value(ch, t)
                    continue
                if ch.startswith(fc.EXPR):  # an expression comes over the face region by region (REGION_LAG);
                    for region, lag in REGION_LAG.items():  # every region has its own, so the plain key
                        key = f"{ch}@{region}"                # (the eyes', read by the tests and the studio) is
                        pose[key] = pose.get(key, 0.0) + curves.value(ch, t - lag)  # not applied again
                pose[ch] = pose.get(ch, 0.0) + curves.value(ch, t)
        # alive: the face held still drifts a very little (the head, the brows, the mouth's lean, the pupils),
        # slowly, never quite the same twice; none at the ends, so the acting starts and ends at rest
        ends = max(0.0, min(1.0, t / ALIVE_EASE, (self.duration - t) / ALIVE_EASE))
        for ch, amp, periods, phases, lifted in self.alive:
            wave = sum(math.sin(2 * math.pi * t / p + f) for p, f in zip(periods, phases)) / len(periods)
            v = amp * ends * ((1 + wave) / 2 if lifted else wave)
            if v:
                pose[ch] = pose.get(ch, 0.0) + v
        # the face follows the eyes a moment later: the head turns and bows a little after them, the
        # upper lids come down with a look down and open with a look up
        gx, gy = (sum(self.layers[n].value(ch, t - GAZE_FOLLOW_LAG) for n in ("gaze", "look", "saccade"))
                  for ch in ("gaze_x", "gaze_y"))
        for ch, v in (("head_turn", HEAD_FOLLOW[0] * gx), ("head_nod", HEAD_FOLLOW[1] * gy),
                      ("lid_heavy", LID_FOLLOW[0] * max(gy, 0.0)), ("eyes_wide", LID_FOLLOW[1] * max(-gy, 0.0))):
            if v:
                pose[ch] = pose.get(ch, 0.0) + v
        return pose

    def poses(self, fps=FPS):
        return [self.pose(k / fps) for k in range(int(round(self.duration * fps)) + 1)]


LOOKS = {"아래": (0.0, 0.7), "위": (0.0, -0.7), "옆": (0.7, 0.1), "왼쪽": (-0.7, 0.1), "오른쪽": (0.7, 0.1),
         "정면": (0.0, 0.0)}


WINK_SHUT, WINK_OPEN = 0.04, 0.07  # s the wink takes to shut and to open: a frame or two (a lid half way looks broken)


def wink(accent, head, at, hold, grin=True):
    """The "^" wink (motions.wink) from `at` for `hold` s, with a grin and the head toward the winking eye."""
    accent.pulse("wink", at, [(0.0, 0.0), (WINK_SHUT, 1.0), (WINK_SHUT + hold, 1.0), (WINK_SHUT + hold + WINK_OPEN, 0.0)])
    if grin:
        accent.pulse("smile", at, [(-0.1, 0.0), (0.15, 0.5), (hold, 0.5), (hold + 0.35, 0.0)])
    head.pulse("head_tilt", at, [(-0.15, 0.0), (0.2, 0.5), (hold, 0.5), (hold + 0.45, 0.0)])


# "메롱" as an actor plays it, one thing after another rather than all at once (s from the word's start):
# the tongue comes out, then the wink and the head's tilt, all held still; the eye opens, then the tongue
# goes back in; only then the next words and their face. The mouth keeps its shape the whole time.
RASPBERRY_TIMES = {"out": 0.18, "wink": 0.3, "hold": 1.3, "open_before_in": 0.2, "in": 0.25}


def raspberry(s, accent, head):
    """Play "메롱" from the sentence's start; returns when the tongue is back in."""
    r = RASPBERRY_TIMES
    held = max(r["hold"], s.stop - s.start + 0.4)  # the tongue out from r["out"] to held
    accent.pulse("tongue_out", s.start, [(-0.02, 0.0), (r["out"], 1.0), (held, 1.0), (held + r["in"], 0.0)])
    wink_hold = held - r["open_before_in"] - r["wink"] - WINK_SHUT - WINK_OPEN
    wink(accent, head, s.start + r["wink"], wink_hold, grin=False)  # the mouth is busy with the tongue
    s.tags = [tag for tag in s.tags if tag != "윙크"]  # it winks already
    return s.start + held + r["in"]


# a head shake (motions.shake): head_turn swings, each smaller, the head tipping with them (s from its start).
# A little smaller and slower than the motion's (0.6, 0.23 s apart): the face moves no more than 0.2 a frame
SHAKE = [(0.0, 0.0), (0.25, -0.5), (0.55, 0.5), (0.85, -0.35), (1.15, 0.2), (1.45, 0.0)]
SHAKE_TIP = 0.5  # head_tilt per head_turn of a shake (motions.SHAKE_TIP: 3 of HEAD_TILT's 6 degrees)
NOD = [(0.0, 0.0), (0.22, 0.65), (0.42, 0.1), (0.62, 0.5), (0.9, 0.0)]
# an answer's first word says yes or no with the head as well: a nod, a shake (unless a tag already says it)
YES_WORDS = {"응", "응응", "네", "넵", "예", "맞아", "맞아요", "맞지", "그럼", "그럼요", "물론", "물론이지", "당연하지"}
NO_WORDS = {"아니", "아니야", "아니요", "아뇨", "아냐", "안돼", "싫어"}
# a bow (as the thanks motion's): the head bows (head_pitch) and comes up, a blink with it; slower than the motion's so the face
# moves no more than 0.2 a frame. A line beginning with thanks or sorry bows (BOW_WORDS: the first word's start)
BOW = [(0.0, 0.0), (0.4, 1.2), (0.65, 1.2), (1.2, 0.0)]
BOW_WORDS = ("고마", "고맙", "감사", "미안", "죄송")
HEAD_TAGS = ("끄덕", "도리도리", "꾸벅")  # tags moving the head that an answer's own nod, shake or bow gives way to


def first_word(text):
    """The sentence's first word, without its punctuation ("아니, 그게" -> "아니"; "안 돼" -> "안돼")."""
    words = re.findall(r"[가-힣A-Za-z]+", text)
    if len(words) > 1 and words[0] == "안" and words[1].startswith("돼"):
        return "안돼"
    return words[0] if words else ""


def direct(s, rng, accent, head, look, gaze_shifts, answer=False):
    """The direction tags of a sentence (not emotions): [윙크] [끄덕] [도리도리] [갸웃] [시선:아래|위|옆|왼쪽|오른쪽].
    `answer`: the first sentence of a line with no nod or shake tag, which nods or shakes its head by its first word
    (YES_WORDS, NO_WORDS). A tag later in the line nodding too had doubled the nod: the head jolted."""
    if answer:
        word = first_word(s.text)
        if word in YES_WORDS:
            head.pulse("head_nod", s.start, NOD)
        elif word in NO_WORDS:
            shake_head(head, s.start)
        elif word.startswith(BOW_WORDS):
            bow_head(head, s.start, gaze_shifts)
    for tag in s.tags:
        name, *arg = tag.replace(":", " ").split()
        if name == "윙크":  # at the end of the sentence
            wink(accent, head, s.stop, 0.55)
        elif name == "끄덕":
            head.pulse("head_nod", s.start, NOD)
        elif name == "도리도리":
            shake_head(head, s.start)
        elif name == "꾸벅":
            bow_head(head, s.start, gaze_shifts)
        elif name == "갸웃":
            side = rng.choice((-1, 1))
            hold = max(0.6, s.stop - s.start)
            head.pulse("head_tilt", s.start, [(0.0, 0.0), (0.35, 0.8 * side), (hold, 0.8 * side), (hold + 0.45, 0.0)])
        elif name == "시선" and arg and arg[0] in LOOKS:  # held over the sentence, back to the listener after
            x, y = LOOKS[arg[0]]
            for ch, v in (("gaze_x", x), ("gaze_y", y)):
                look.pulse(ch, s.start, [(-0.2, 0.0), (0.0, v), (s.stop - s.start, v), (s.stop - s.start + 0.25, 0.0)])
            gaze_shifts += [s.start - 0.1, s.stop + 0.1]
        elif name == "속마음" and arg and arg[0] in TAG_EMOTIONS:  # [속마음:슬픔]: what the face hides shows
            micro(s, TAG_EMOTIONS[arg[0]], accent, look)


def bow_head(head, at, gaze_shifts):
    """A bow from `at` (BOW): the head bows and comes up; the actor blinks as it goes down (a gaze shift's blink:
    no second blink of its own on top)."""
    head.pulse("head_pitch", at, BOW)
    gaze_shifts.append(at + 0.1)


def shake_head(head, at):
    """A head shake from `at` (SHAKE): the head turns from side to side, tipping a little with each swing."""
    head.pulse("head_turn", at, SHAKE)
    head.pulse("head_tilt", at, [(t, SHAKE_TIP * v) for t, v in SHAKE])


# a micro-expression: the feeling a face holds back shows for a moment in the middle of a sentence (a glad
# "괜찮아" through which a flicker of worry shows), then the face covers it again
MICRO = [(0.0, 0.0), (0.12, 0.5), (0.28, 0.5), (0.45, 0.0)]  # the hidden feeling's weight: brief, not a jolt
MICRO_AT = 0.6  # share of the way through the sentence
MASKS = ("괜찮아", "괜찮을", "괜찮다", "별거 아니", "아무렇지", "신경 쓰지 마")  # words that often cover a feeling
MASKED = {"sad": "sad", "fear": "worry", "worry": "worry", "angry": "sulky"}  # what the listener heard -> shows


def micro(s, feeling, accent, look):
    """Flash `feeling` for a moment MICRO_AT through the sentence: the shown feeling dips, the eyes drop."""
    at = s.syllables[int(len(s.syllables) * MICRO_AT)][0] if s.syllables else s.start + 0.3
    shown = max(s.emotion, key=s.emotion.get)
    accent.pulse(fc.EXPR + feeling, at, MICRO)
    if shown != feeling and shown != "neutral":
        accent.pulse(fc.EXPR + shown, at, [(t, -0.6 * v) for t, v in MICRO])  # the cover slips
    look.pulse("gaze_y", at, [(0.0, 0.0), (0.1, 0.3), (0.3, 0.3), (0.45, 0.0)])


# a feeling held back wears a milder face, not a faded strong one: a little joy is a calm smile, a little
# anger sulks, a little fear or sadness worries. Between these intensities the face goes from the milder
# expression to the feeling's own.
LADDER = {"joy": "calm", "laugh": "joy", "angry": "sulky", "fear": "worry", "sad": "worry", "surprise": "curious",
          "touched": "joy", "expect": "curious"}
LADDER_SPAN = (0.35, 0.8)


def ladder(mix, intensity):
    """{emotion: weight} of a mix at an intensity, the milder expressions standing in at low intensity."""
    out = {}
    lo, hi = LADDER_SPAN
    for emotion, w in mix.items():
        if emotion == "neutral":
            continue
        x = min(1.0, max(0.0, (intensity - lo) / (hi - lo))) if emotion in LADDER else 1.0
        x = x * x * (3 - 2 * x)
        out[emotion] = out.get(emotion, 0.0) + w * intensity * x
        if x < 1:
            mild = LADDER[emotion]
            out[mild] = out.get(mild, 0.0) + w * intensity * (1 - x)
    return out


# the directing budget: a face changing at every sentence reads as a slot machine, not a person. Within a line a
# face holds HOLD_MIN at least; a feeling said in less passes over the face held as a glance (GLANCE, as the take);
# to a near face (CLOSE) the face only eases over, no blink and nod; at most MAX_CHANGES new faces a line, the
# line's last and its strongest kept (people remember how it ended)
HOLD_MIN = 1.2      # s
MAX_CHANGES = 2
GLANCE = [(0.0, 0.0), (0.12, 0.5), (0.3, 0.5), (0.45, 0.0)]  # x the passing feeling's weights
CLOSE = {frozenset(p) for p in (("calm", "joy"), ("joy", "laugh"), ("joy", "proud"), ("calm", "neutral"),
                                ("worry", "fear"), ("worry", "sad"), ("sulky", "bored"), ("bored", "tired"),
                                ("surprise", "curious"), ("think", "curious"))}


def close(a, b):
    return a == b or frozenset((a, b)) in CLOSE


def budget(sentences, syllable=SYLLABLE):
    """The directing budget of a line's sentences: those whose feeling is too brief (HOLD_MIN) or one change too
    many (MAX_CHANGES) wear the face around them instead, changed in place. -> {sentence index: (mix, intensity)}
    of the feelings they had: passing glances (GLANCE)."""
    passing = {}

    def spans():  # [[first, last, top, s said, strength]]: runs of sentences with one face
        out = []
        for k, s in enumerate(sentences):
            secs = len(syllable_chars(s.text)) * syllable / behavior(s.emotion, s.intensity).speed + \
                PAUSE.get(s.end[:1], 0.3)
            top = max(s.emotion, key=s.emotion.get)
            if out and out[-1][2] == top:
                out[-1][1], out[-1][3], out[-1][4] = k, out[-1][3] + secs, max(out[-1][4], s.intensity)
            else:
                out.append([k, k, top, secs, s.intensity])
        return out

    while True:
        runs = spans()
        if len(runs) < 2:
            return passing
        brief = [i for i in range(len(runs) - 1) if runs[i][3] < HOLD_MIN]  # (the last: how the line ends, kept)
        changes = sum(not close(a[2], b[2]) for a, b in zip(runs, runs[1:]))
        if brief:
            i = min(brief, key=lambda i: runs[i][3])
        elif changes > MAX_CHANGES:
            i = min(range(len(runs) - 1), key=lambda i: runs[i][3] * runs[i][4])  # the weakest, the last kept
        else:
            return passing
        face = sentences[runs[i - 1][1] if i else runs[i + 1][0]]  # the face before it (at the start: after it)
        near = close(runs[i][2], max(face.emotion, key=face.emotion.get))  # (a near feeling: just the face, no glance)
        for k in range(runs[i][0], runs[i][1] + 1):
            s = sentences[k]
            if not near:
                passing.setdefault(k, (dict(s.emotion), s.intensity))
            s.emotion, s.intensity = dict(face.emotion), face.intensity


def blend(mix, intensity):
    """The pose of a mix of emotions: each its expression's weight (face_channels "expr:<name>")."""
    return {fc.EXPR + emotion: w for emotion, w in ladder(mix, intensity).items()}


@dataclass(frozen=True)
class Behavior:
    """How a feeling moves, besides the face it wears: people read a feeling from the rhythm of the eyes,
    the head and the voice as much as from the face (a glare barely blinks, sadness looks down and speaks
    slowly, fear darts its eyes). Numbers are x the neutral's, but for the chances and offsets."""
    blink_every: tuple = (2.5, 5.0)  # s between blinks
    blink_len: float = 1.0           # x a blink's length (slow, heavy blinks > 1)
    dart_every: tuple = (0.4, 1.0)   # s between the eyes' small darts
    dart_size: float = 1.0
    look_away: float = 0.4           # chance of a glance away before an answer and between sentences
    look_to: tuple = None            # where the glances go (gaze x, y; x's side at random), None: to a side
    speed: float = 1.0               # speaking rate
    mouth: float = 1.0               # how wide the syllables open
    pause: float = 1.0               # pauses between sentences
    head: float = 1.0                # nods and tilts
    tremble: float = 0.0             # the head trembling while speaking (tilt)
    bob: float = 0.0                 # the head bobbing with the words (nod)
    breath: float = 3.0              # s a breath takes (excited or scared: quick; calm, sad, tired: slow)
    breath_depth: float = 1.2        # % the body grows with it (motions.idle: 1.5)
    lean: float = 0.0                # toward the listener (+: interest, anger) or away (-: fear, surprise, sulking)


BEHAVIORS = {
    "neutral": Behavior(),
    "calm": Behavior(blink_every=(3.0, 5.5), speed=0.95, head=0.9, breath=3.6),
    "joy": Behavior(speed=1.1, mouth=1.15, head=1.3, bob=0.12, look_away=0.3, breath=2.2, breath_depth=1.5, lean=0.3),
    "laugh": Behavior(speed=1.15, mouth=1.2, head=1.4, bob=0.2, look_away=0.3, breath=1.8, breath_depth=1.8, lean=0.2),
    "sad": Behavior(blink_every=(4.0, 7.0), blink_len=1.8, dart_every=(1.0, 2.0), dart_size=0.6, look_away=0.6,
                    look_to=(0.15, 0.5), speed=0.8, mouth=0.75, pause=1.5, head=0.5, breath=4.0, breath_depth=1.8,
                    lean=-0.4),
    "angry": Behavior(blink_every=(6.0, 9.0), dart_every=(1.2, 2.4), dart_size=0.4, look_away=0.05, speed=1.1,
                      mouth=1.1, pause=0.8, head=1.2, tremble=0.05, breath=1.8, breath_depth=1.6, lean=0.6),
    "surprise": Behavior(blink_every=(3.5, 6.0), dart_size=0.5, look_away=0.1, speed=1.15, mouth=1.1, head=1.1,
                         breath=2.0, lean=-0.6),
    "fear": Behavior(blink_every=(0.8, 1.5), dart_every=(0.25, 0.55), dart_size=1.8, look_away=0.7, look_to=(0.55, 0.0),
                     speed=1.05, mouth=0.85, pause=1.2, head=0.6, tremble=0.07, breath=1.3, breath_depth=0.8, lean=-0.8),
    "shy": Behavior(blink_every=(1.2, 2.4), look_away=0.8, look_to=(0.4, 0.45), speed=0.9, mouth=0.8, head=0.8,
                    breath=2.6, lean=-0.3),
    "love": Behavior(blink_every=(3.0, 5.0), blink_len=1.3, dart_size=0.5, look_away=0.15, speed=0.9, head=0.9,
                     breath=3.2, breath_depth=1.4, lean=0.4),
    "think": Behavior(blink_every=(4.0, 6.0), dart_every=(0.8, 1.6), look_away=0.9, look_to=(0.5, -0.5), speed=0.85,
                      pause=1.4, breath=3.4),
    "curious": Behavior(look_away=0.2, head=1.2, speed=1.05, lean=0.6),
    "worry": Behavior(blink_every=(1.5, 2.6), dart_every=(0.4, 0.8), dart_size=1.3, look_away=0.5, speed=0.95,
                      mouth=0.85, pause=1.2, breath=2.0, lean=-0.2),
    "tease": Behavior(head=1.3, look_away=0.3, dart_size=0.8, lean=0.3),
    "sulky": Behavior(blink_every=(3.0, 5.0), blink_len=1.3, look_away=0.8, look_to=(0.6, 0.1), speed=0.9, mouth=0.8,
                      head=0.6, breath=3.2, breath_depth=1.5, lean=-0.4),
    "tired": Behavior(blink_every=(2.0, 3.5), blink_len=2.2, dart_every=(1.4, 2.6), dart_size=0.5, look_away=0.4,
                      look_to=(0.2, 0.35), speed=0.75, mouth=0.7, pause=1.6, head=0.5, breath=4.2, breath_depth=2.0,
                      lean=-0.4),
    "bored": Behavior(blink_every=(3.0, 5.0), blink_len=1.6, dart_every=(1.5, 3.0), dart_size=0.4, look_away=0.7,
                      look_to=(0.5, 0.1), speed=0.8, mouth=0.7, pause=1.5, head=0.5, breath=4.0, breath_depth=1.8,
                      lean=-0.3),
    "proud": Behavior(head=1.2, look_away=0.1, breath=2.8, breath_depth=1.6, lean=-0.2),
    # moved: slow, soft blinks, the eyes now and then down and back, speaking a little slower
    "touched": Behavior(blink_every=(3.5, 6.0), blink_len=1.5, look_away=0.4, look_to=(0.1, 0.4), speed=0.85,
                        mouth=0.85, pause=1.3, head=0.8, breath=3.4, breath_depth=1.5),
    # doubting: hardly a blink, the eyes held on the one talking, the head still, leaning back a little
    "doubt": Behavior(blink_every=(5.0, 8.0), dart_every=(1.5, 3.0), dart_size=0.5, look_away=0.15, speed=0.9,
                      head=0.7, lean=-0.3),
    # looking forward to it: lively, the head bobbing, leaning in
    "expect": Behavior(speed=1.1, mouth=1.1, head=1.3, bob=0.15, look_away=0.1, breath=2.2, lean=0.7),
    # thankful: warm, the eyes on the one thanked, leaning in a little
    "thanks": Behavior(blink_every=(3.0, 5.0), look_away=0.2, head=1.1, speed=0.95, lean=0.3),
    # sorry: frequent blinks, the eyes down and away, speaking slower and softer, drawing back a little
    "sorry": Behavior(blink_every=(2.0, 3.5), look_away=0.6, look_to=(0.1, 0.5), speed=0.85, mouth=0.8, pause=1.3,
                      head=0.7, lean=-0.3),
    # 😑: slow heavy blinks, the eyes held steady on the one talking (a stare, not darting), the head still, flat speech
    "unamused": Behavior(blink_every=(4.0, 7.0), blink_len=1.4, dart_every=(1.5, 3.0), dart_size=0.3, look_away=0.1,
                         speed=0.85, mouth=0.8, head=0.5, lean=-0.3),
    # 😅: blinking often, the eyes slipping aside, a little quicker, drawing back a little
    "awkward": Behavior(blink_every=(1.5, 3.0), look_away=0.6, look_to=(0.5, 0.2), speed=1.05, head=0.9, lean=-0.2),
    # phew: slow soft blinks, a long slow breath, speaking a little slower
    "relief": Behavior(blink_every=(3.0, 5.0), blink_len=1.4, look_away=0.2, speed=0.9, pause=1.2, head=0.8,
                       breath=3.6, breath_depth=1.6),
    # aha: lively, the eyes on the one talking, the head up and nodding, leaning in
    "realize": Behavior(blink_every=(3.5, 6.0), look_away=0.1, speed=1.1, mouth=1.1, head=1.2, lean=0.3),
}

# how the listener takes what the speaker feels: (its own feeling, x the weight). A feeling it shares a little (glad,
# shy, in love, teasing along); sadness and fear it worries over; a state it does not catch: sleepy, bored or dizzy
# talk and anger and sulking concern it a little, a question in thought makes it curious (the listener had yawned
# along, lolled and glared back)
LISTEN_AS = {"sad": ("worry", 1.0), "fear": ("worry", 1.0), "laugh": ("joy", 1.0), "think": ("curious", 1.0),
             "tired": ("worry", 0.6), "bored": ("worry", 0.6), "dizzy": ("worry", 0.6), "angry": ("worry", 0.8),
             "sulky": ("worry", 0.6)}


# body gestures: the emotion motions' arms and body (their own tracks, rest to rest, so they join the acting
# anywhere), played at a moment of the script; the face and the head stay the actor's. Once a line.
GESTURE_BONE = re.compile(r"(upperarm|forearm|thigh|shin)_[LR]$|prop\d*_[LR]$|root$|tail\d$|headitem$|thanks_heart(_chest)?$")
GESTURE_TAGS = {"손흔들기": "wave", "턱괴기": "think", "고민": "think", "깡충": "hop", "팔올림": "surprised", "주먹": "angry",
                "움츠림": "scared", "축하": "celebrate", "만세": "celebrate", "감사": "thanks", "가슴에손": "thanks",
                "비틀": "dizzy"}
GESTURE_WORDS = {"wave": ("안녕", "반가워", "반갑", "잘 가", "잘가", "또 봐", "또봐", "바이바이"),
                 "hop": ("야호", "신난다", "신나!"),
                 "celebrate": ("축하", "만세", "생일", "우승"),
                 "thanks": ("고마", "고맙", "감사")}  # the hand on the chest and its heart (the bow: the head's, BOW_WORDS)
# a gesture's effects (not bones of the body): replayed with it, the parts shown as the motion shows them
GESTURE_EFFECT = re.compile(r"confetti\d+$|arm_front(_line|_edge)?_[RL]$|held_(R|L|LR|all)$|thanks_heart(_chest)?$|spiral_[LR]$|star_[ab]$")  # (the arm drawn in front: think, thanks; what the hand holds, gone while it gestures: motions.with_held; dizzy's spirals and stars)
# face parts a gesture hides as its motion does, frame for frame with its effects (the dizzy spirals take the pupils'
# place: hidden by the face instead, the pupils could be gone with no spiral yet)
GESTURE_HIDES = {"dizzy": {"eye_pupil"}}
HIDDEN = "_hidden"  # a bodies() frame's key for the parts it hides
# a gesture whose body is a feeling: this much of the feeling's face is added while its motion's face is on
# (arms up under the confetti with a calm face read as two things)
GESTURE_FACES = {"celebrate": ("joy", 0.3)}
GESTURE_FEELINGS = {"think": ("think", 0.7), "surprise": ("surprised", 0.75), "fear": ("scared", 0.75),
                    "angry": ("angry", 0.75),  # a feeling this strong shows in the body too
                    "dizzy": ("dizzy", 0.4)}   # (dizziness is the body's: the spinning eyes come with it)
GESTURE_LEAD = 0.2  # s the body moves before the words
OPACITY = "_opacity"  # a bodies() frame's key for the parts it shows
LEAN = 1.5          # % the body grows toward the listener at full lean (away: smaller)
BREATH_EASE = 0.6   # s the breath takes to start and to settle at the ends


def behavior(mix, intensity):
    """The Behavior of a mix of emotions at an intensity: each field moved from the neutral's toward the
    emotions' by their weights, the milder ones standing in as for the face (ladder; look_to: the strongest
    emotion's that has one)."""
    base = BEHAVIORS["neutral"]
    weights = {e: w for e, w in ladder(mix, intensity).items() if e in BEHAVIORS}
    out = {}
    for name in base.__dataclass_fields__:
        b = getattr(base, name)
        if name == "look_to":
            with_to = [(w, BEHAVIORS[e].look_to) for e, w in weights.items() if BEHAVIORS[e].look_to]
            out[name] = max(with_to)[1] if with_to and max(with_to)[0] >= 0.3 else None
        elif isinstance(b, tuple):
            out[name] = tuple(x + sum(w * (getattr(BEHAVIORS[e], name)[i] - x) for e, w in weights.items())
                              for i, x in enumerate(b))
        else:
            out[name] = b + sum(w * (getattr(BEHAVIORS[e], name) - b) for e, w in weights.items())
    return Behavior(**out)


def perform(script):
    """The Performance of a script."""
    # randomness seeded by what has been said so far, never by what comes later: a streamed answer's later
    # sentences leave the acting of the earlier ones as it was (each line its own seed, the eyes' rhythm one
    # drawn in time order)
    seed_of = lambda text: int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)
    first_text = (script.get("lines") or [{}])[0].get("text", "")
    rng = random.Random(seed_of(first_text))
    names = ("emotion", "accent", "gaze", "look", "blink", "mouth", "head", "saccade")
    layers = {name: Curves() for name in names}
    emo, accent, gaze, look, blinks, mouth, head, sacc = (layers[n] for n in names)
    body = Curves()  # the breath and the lean (Performance.bodies: bones, not face channels)
    rest = BEHAVIORS["neutral"]
    for ch, v in (("breath", rest.breath), ("breath_depth", rest.breath_depth), ("lean", 0.0)):
        body.add(ch, 0.0, v)
    gestures = []  # [(start s, motion name)]
    lines = []     # Performance.lines
    marks = []     # [(start s, mark name)]: Performance.marks
    cps = (script.get("stream") or {}).get("cps")  # the answer streams in, this many chars a second
    rate = script.get("rate")  # syllables a second the character speaks at (a chat's pace); else SYLLABLE's
    syllable = 1 / rate if rate else SYLLABLE
    me = script.get("me")  # a chat (CHAT_*): whose avatar acts; it listens to the others as they say their lines
    beats = []
    opens_speaking = me is not None or (script.get("lines") or [{}])[0].get("speaker", "bot") == "bot"
    # (room for the take too, the surprise just before a strong joy: TAKE)
    t, first_no = script.get("_from", (START_REST + (LEAD + EASE_IN + 0.1 if opens_speaking else 0.0), 0))
    # (speak_span: one line, from where it starts)
    targets = []  # [(time, emotion pose)]: laid out as curves once all times are known
    moods = [(0.0, BEHAVIORS["neutral"])]  # [(from time, Behavior)]: how the eyes and the head move then
    gaze_shifts = []  # times the gaze moves a lot (a blink goes with them)
    onsets = []  # times a new feeling comes on (a blink goes with them first of all)
    sentence_ends = []
    feeling = [None]  # the strongest emotion of the last sentence: a change of it is an onset
    marked = [None]   # the line a comic mark popped on (one a line at most)
    gestured = [None]  # the line a gesture played on (one a line at most)
    covered = []  # [(from, to) s]: a gesture's effects in place of face parts (GESTURE_HIDES)
    heard = [None]     # the feeling of the user's last line (MASKED)
    line_no = 0

    def emotion_to(pose, at):
        targets.append((max(at, 0.0), pose))

    def mood_from(mix, intensity, at):
        was = moods[-1][1]
        moods.append((max(at, 0.0), behavior(mix, intensity)))
        now = moods[-1][1]
        for ch in ("breath", "breath_depth", "lean"):  # the body eases into the feeling as the face does
            body.add(ch, max(at, 0.0), getattr(was, ch))
            body.add(ch, max(at, 0.0) + EASE_IN + 0.3, getattr(now, ch))
        return now

    def gesture(name, at):
        """The body gesture of a motion from `at`, once a line and never over another (they start and end at
        rest, so one after another join up)."""
        if gestured[0] == line_no or (gestures and at < gestures[-1][0] + EXPRESSIONS_MOTION(gestures[-1][1]).frames
                                       / FPS + 0.2):
            return
        gestured[0] = line_no
        gestures.append((max(at, 0.0), name))
        if name in GESTURE_FACES:  # the face stays with the body while it celebrates, whatever the next line says
            feel, w = GESTURE_FACES[name]
            on, off = (f / FPS for f in EXPRESSIONS_MOTION(name).face_span)
            accent.pulse(fc.EXPR + feel, max(at, 0.0), [(0.0, 0.0), (on, w), (off, w), (off + 0.4, 0.0)])
        if name in GESTURE_HIDES:  # its effects in place of face parts (dizzy spirals): no blink over them, and the
            on, off = (f / FPS for f in EXPRESSIONS_MOTION(name).face_span)  # face that goes with them (round eyes)
            covered.append((max(at, 0.0) + on - 0.1, max(at, 0.0) + off + 0.1))  # held till they are gone

    def onset(mix, intensity, at):
        """A new feeling comes on with the eyes and the head together: a blink as the face changes and the
        head settling into it, so the eyes, the mouth and the head read as one move (not one after another)."""
        top = max(mix, key=mix.get)
        # (to a near face, a calm smile into joy: the face only eases over, no blink and nod: CLOSE)
        new = top != feeling[0] and top != "neutral" and intensity >= 0.4 and not close(top, feeling[0])
        if new:
            onsets.append(at - EASE_IN * 0.5)
            head.pulse("head_nod", at - EASE_IN, [(0.0, 0.0), (EASE_IN * 0.6, 0.12), (EASE_IN + 0.3, 0.0)])
        feeling[0] = top
        return new

    def mark(mix, intensity, at, after):
        """The feeling's comic mark shows as it comes on strongly, once a line, as its motion shows it
        (MARK_CLIPS; a sigh once the words are said)."""
        top = max(mix, key=mix.get)
        if top not in MARKS or intensity < MARK_FROM or marked[0] == line_no:
            return
        marked[0] = line_no
        marks.append((after if MARKS[top] in MARK_AFTER else at, MARKS[top]))

    def glance(at, hold, mood, size):
        """A look away and back: toward where the feeling looks (down when sad, up when thinking), else aside."""
        side = rng.choice((-1, 1))
        x, y = mood.look_to if mood.look_to else (size, 0.1 * rng.choice((-1, 1)))
        for ch, v in (("gaze_x", x * side), ("gaze_y", y)):
            gaze.pulse(ch, at, [(0.0, 0.0), (0.15, v), (hold, v), (hold + 0.2, 0.0)])
        gaze_shifts.extend([at + 0.1, at + hold + 0.15])

    for line_no, line in enumerate(script.get("lines", []), first_no):
        speaker = line.get("speaker", "bot") if me is None else "bot" if line.get("who") == me else "user"
        text = line.get("text", "")
        rng = random.Random(seed_of(f"{line_no}:{speaker}:{text}"))
        if speaker != "bot":  # listening: eyes on the speaker, a soft attentive look, nods at the phrase ends
            # in a chat, over the times the other avatar says the line (its own acting times them the same)
            span = speak_span(line, t, line_no, rate) if me is not None else None
            if me is not None and not span:
                continue
            sentences = parse_line(text, line.get("emotion"), line.get("intensity"), line.get("beats"))
            start = span["t0"] if span else t
            listen = {"calm": 1.0}
            if sentences:
                mix, level = sentences[-1].emotion, sentences[-1].intensity
                heard[0] = max(mix, key=mix.get)  # what the character heard: a glad "괜찮아" may not hide it
                # the listener mirrors the speaker a little (sad news -> a worried face; LISTEN_AS)
                listen = {}
                for e, w in mix.items():
                    as_, k = LISTEN_AS.get(e, (e, 1.0))
                    listen[as_] = listen.get(as_, 0.0) + w * k  # (laugh and joy both glad: added, not one lost)
                emotion_to(blend(listen, 0.45 * level + 0.1), t + 0.3)
                onset(listen, 0.45 * level + 0.1, t + 0.3)
            mood = mood_from(listen, 0.3, t)
            if span:  # a nod as each sentence is said
                for end in span["ends"]:
                    head.pulse("head_nod", end + 0.25, [(-0.4, 0.0), (-0.15, 0.35 * mood.head), (0.2, 0.0)])
                t = span["t1"]
                heard_until = span["ends"][-1]
            else:
                for s in sentences:
                    _, end = syllable_mouths(s.text, t, READ_SYLLABLE)
                    t = end + 0.25
                    head.pulse("head_nod", t, [(-0.4, 0.0), (-0.15, 0.35 * mood.head), (0.2, 0.0)])
                t = max(t, start + 1.2) + 0.3
                heard_until = t - 0.3
            head.pulse("head_tilt", start, [(0.0, 0.0), (0.6, 0.25), (t - start, 0.25), (t - start + 0.6, 0.0)])
            toward = script.get("toward")  # a chat: the eyes on the other avatar while it speaks (its side, gaze x)
            if span and toward:
                look.pulse("gaze_x", start, [(0.0, 0.0), (0.3, toward), (heard_until - start, toward),
                                             (heard_until - start + 0.3, 0.0)])
                gaze_shifts.extend([start + 0.1, heard_until + 0.15])
            reaction = line.get("reaction")  # a chat: how the listener takes what it heard, as it ends (CHAT_REACTIONS)
            if reaction and sentences:
                felt = reaction["emotion"] if isinstance(reaction["emotion"], dict) else {reaction["emotion"]: 1.0}
                level = reaction.get("intensity", 0.7)
                listen = felt
                emotion_to(blend(felt, level), heard_until)
                onset(felt, level, heard_until)
                mood_from(felt, level, heard_until)
            beats.append(Beat("user", TAG.sub("", text).strip(), start, t, max(listen, key=listen.get), 0.5))
            lines.append({"speaker": "user", "text": TAG.sub("", text).strip(), "t0": start, "cps": None, "line": line_no,
                          **({k: span[k] for k in ("t1", "ends", "chars")} if span else {})})
            continue

        sentences = parse_line(text, line.get("emotion"), line.get("intensity"), line.get("beats"), line.get("hidden"))
        if not sentences:
            continue
        # a classifier's line (beats) or one tagged so: the gestures are its cues' and tags' alone, the word and
        # feeling rules off (they matched "생일" in "생일 까먹었어")
        ruled = not line.get("beats") and not any(TAGS_ONLY in s.tags for s in sentences)
        passing = budget(sentences, syllable)  # feelings too brief or too many for a face of their own: glances
        clean = TAG.sub("", text)
        line_t0 = t  # a streamed answer starts arriving now (STREAM)
        lines.append({"speaker": "bot", "text": clean.strip(), "t0": line_t0, "cps": cps, "line": line_no})
        chars, found = [], 0  # Performance.lines "chars": a sentence's place in the line's text
        acted = []
        lead = len(clean) - len(clean.lstrip())
        syll_total = sum(len([c for c in s.text if jamo(c) or c.isalpha()]) for s in sentences)
        thoughtful = any("think" in s.emotion for s in sentences[:1]) or syll_total > 30
        first = behavior(sentences[0].emotion, sentences[0].intensity)
        # before answering: a glance away to find the words (up when thinking), then back to the listener
        if thoughtful or (line_no > 0 and rng.random() < max(0.5, first.look_away)):
            mood = replace(first, look_to=(0.55, -0.45)) if thoughtful and not first.look_to else first
            pause = 0.7 if thoughtful else 0.35
            glance(t, pause, mood, 0.4)
            t += pause
        cursor = 0
        voice = line.get("voice") or {}
        plan = voice_plan(sentences, voice) if voice else None  # the line's voice times its words (TTS)
        voice_t0 = t
        levels = voice.get("levels")
        if plan:
            lines[-1]["voice_t0"] = voice_t0  # the voice starts playing here
        for k, s in enumerate(sentences):
            said = plan[k] if plan and k < len(plan) else None
            if said:  # voiced: the sentence is said when the voice says it
                t = voice_t0 + said[0]
            elif cps:  # streamed: a sentence is said once it has all come in; meanwhile the mouth rests
                at = clean.find(s.text, cursor)
                cursor = (at if at >= 0 else cursor) + len(s.text) + len(s.end)
                ready = line_t0 + len(clean[:cursor].strip()) / cps + STREAM_LATENCY
                if ready - t > STREAM_LOOK:  # a long wait: the eyes look for the words, and come back
                    glance(t, min(ready - t - 0.25, 1.2), moods[-1][1], 0.35)
                t = max(t, ready)
            s.start = t
            # a face never quite the same on both sides: each sentence's leans a little, to a side at random
            emotion_to({**blend(s.emotion, s.intensity), "asym": rng.choice((-1, 1)) * rng.uniform(*ASYM)}, t - LEAD)
            if k in passing:  # a feeling passing over the face held (budget), as the take does
                for ch, w in blend(*passing[k]).items():
                    accent.pulse(ch, t - LEAD, [(a, v * w) for a, v in GLANCE])
            came_on = onset(s.emotion, s.intensity, t - LEAD)
            mood = mood_from(s.emotion, s.intensity, t - LEAD)
            if said:
                sylls = [(voice_t0 + a, voice_t0 + b, pose, ss, se) for a, b, pose, ss, se in said[2]]
                s.stop = voice_t0 + said[1]
            else:
                sylls, s.stop = syllable_mouths(s.text, t, syllable / mood.speed)
            s.syllables = sylls
            at = clean.find(s.text, found)
            if at >= 0:  # each character said as its syllable starts; the end mark with the last
                found = at + len(s.text)
                chars += [[at - lead + i + 1, round(syl[0], 3)] for i, syl in zip(syllable_chars(s.text), sylls)]
                chars.append([found + len(s.end) - lead, round(s.stop, 3)])
            if came_on:  # with the face at its fullest
                mark(s.emotion, s.intensity, t + 0.05, s.stop + 0.1)
            top = max(s.emotion, key=s.emotion.get)
            if came_on and top in TAKE_BEFORE and s.intensity >= TAKE_FROM and \
                    t - LEAD - EASE_IN - TAKE[-1][0] >= 0:  # the take, just before the face turns (after the start)
                accent.pulse(fc.EXPR + "surprise", t - LEAD - EASE_IN - TAKE[-1][0], TAKE)
            merong = any(w in s.text for w in RASPBERRY)
            stressed = next(((s.text.index(w), w) for w in EMPHASIS if w in s.text), None)
            if stressed and top != "neutral" and not merong:  # the face peaks on the stressed word
                n = sum(1 for ch in s.text[:stressed[0]] if jamo(ch) or ch.lower() in LATIN_MOUTH)
                if n < len(sylls):
                    at = sylls[n][0]
                    for region in EMPHASIS_ON:  # (lagging as a feeling comes over the face, REGION_LAG)
                        accent.pulse(f"{fc.EXPR}{top}@{region}", at + REGION_LAG[region], EMPHASIS_PEAK)
                    accent.pulse("brow_raise", at, [(-0.12, 0.0), (0.08, 0.35), (0.5, 0.0)])
                    head.pulse("head_nod", at, [(-0.12, 0.0), (0.08, -0.2 * mood.head), (0.45, 0.0)])
            # a body gesture: asked for by a tag, by a word (a greeting waves), or by a strong new feeling
            asked = [GESTURE_TAGS[tag] for tag in s.tags if tag in GESTURE_TAGS]
            worded = [g for g, words in GESTURE_WORDS.items() if any(w in s.text for w in words)] if ruled else []
            top = max(s.emotion, key=s.emotion.get)
            felt = [GESTURE_FEELINGS[top][0]] if ruled and came_on and top in GESTURE_FEELINGS and \
                s.intensity >= GESTURE_FEELINGS[top][1] else []
            had = len(gestures)
            for g in (asked + worded + felt)[:1] if not merong else ():
                gesture(g, t - GESTURE_LEAD)
            glanced = passing.get(k)
            acted.append({"emotion": top, "intensity": round(s.intensity, 2),  # (Performance.lines "acted")
                          "glance": max(glanced[0], key=glanced[0].get) if glanced else None,
                          "gesture": gestures[-1][1] if len(gestures) > had else None,
                          "tags": [tag for tag in s.tags if tag != TAGS_ONLY]})
            if merong:  # one gesture, held still: nothing else of the face moves meanwhile (RASPBERRY_TIMES)
                sylls = []
                end = raspberry(s, accent, head)
                for ch in MOUTH_CHANNELS:
                    mouth.add(ch, s.start, 0.0)
                    mouth.add(ch, end, 0.0)
                beats.append(Beat("bot", s.text + s.end, s.start, s.stop, max(s.emotion, key=s.emotion.get),
                                  round(s.intensity, 2)))
                sentence_ends.append(end)
                t = end + LEAD + EASE_IN  # the next face starts changing once the tongue is back in
                continue
            # the mouth: each syllable opens to its vowel, lips shut on ㅁㅂㅍ, closed at the end; as wide as
            # the feeling speaks (a sad voice barely opens, a glad one opens wide)
            for ch in MOUTH_CHANNELS:  # shut until the first syllable (not opening across the pause before)
                mouth.add(ch, s.start, 0.0)
            beats_of = mouth_beats(sylls)
            for n, (a, b, peak, pose, shut_start, shut_end) in enumerate(beats_of):
                scale = (0.85 + 0.3 * rng.random()) * mood.mouth
                if levels:  # as loud as the voice says it; shut in its silences
                    loud = voice_level(levels, peak - voice_t0)
                    scale = 0.0 if loud < VOICED else mood.mouth * min(1.35, max(0.25, loud / LEVEL_FULL))
                else:  # as a sentence is said: louder at the start, trailing off, each word stressed on its start
                    new_word = not n or a - beats_of[n - 1][1] > 0.005
                    scale *= intonation(n, len(beats_of), s.end) * (WORD_STRESS if new_word else 1.0)
                if LAUGH in pose and scale:  # a laugh's bursts all alike (on the laughing face's own open mouth: more
                    scale = 1.0              # filled the mouth with a narrow "아", no grin left)
                peak_open = opening(pose) * scale
                if 0 < peak_open < MOUTH_PEAK_MIN:  # a narrow vowel (ㅣ, ㅡ) still opens enough to be a beat
                    scale *= MOUTH_PEAK_MIN / peak_open
                    peak_open = MOUTH_PEAK_MIN
                after_pause = n and a - beats_of[n - 1][1] > MOUTH_PAUSE  # shut through the pause, not opening across it
                if shut_start:  # lips pressed for the consonant, a couple of frames, then open
                    for ch in MOUTH_CHANNELS:
                        mouth.add(ch, a - 0.02, 0.0)
                        mouth.add(ch, a + LIPS_HOLD, 0.0)
                    peak = max(peak, a + LIPS_HOLD + 0.05)
                elif after_pause:
                    for ch in MOUTH_CHANNELS:
                        mouth.add(ch, a - 0.02, 0.0)
                for ch in MOUTH_CHANNELS:
                    mouth.add(ch, peak, pose.get(ch, 0.0) * scale)
                nxt = beats_of[n + 1] if n + 1 < len(beats_of) else None
                if shut_end:  # the lips close on the consonant and hold a moment
                    for ch in MOUTH_CHANNELS:
                        mouth.add(ch, b - LIPS_HOLD, 0.0)
                        mouth.add(ch, b, 0.0)
                elif nxt and not nxt[4]:  # the jaw comes up between beats: closed on a pause, half way else,
                    # already shaped toward the next vowel (the lips round before "오" and "우")
                    dip = 0.0 if nxt[0] - b > MOUTH_PAUSE else MOUTH_DIP
                    toward = {ch: (1 - COARTICULATE) * pose.get(ch, 0.0) + COARTICULATE * nxt[3].get(ch, 0.0)
                              for ch in MOUTH_CHANNELS}
                    # never less than MOUTH_SWING below this beat's peak and the next one's (as wide as this one's,
                    # a narrow vowel's lifted: MOUTH_PEAK_MIN): a jaw coming up half way and opening again at
                    # once trembled
                    next_open = max(MOUTH_PEAK_MIN, opening(nxt[3]) * scale)
                    up = sum(toward.values()) * scale * dip
                    k_up = min(1.0, max(0.0, min(peak_open, next_open) - MOUTH_SWING) / up) if up else 1.0
                    for ch in MOUTH_CHANNELS:
                        mouth.add(ch, b if dip else b + 0.03, toward[ch] * scale * dip * k_up)
            for ch in MOUTH_CHANNELS:
                mouth.add(ch, s.stop + 0.08, 0.0)
            # the words said, the mouth settles as the feeling does (a smile, lips pressed, lips left parted)
            # over the pause after them
            settle = SETTLE_MOUTH.get(max(s.emotion, key=s.emotion.get))
            pause_after = (PAUSE.get(s.end[:1], 0.3) if s.end else 0.35) * mood.pause
            merong_next = k + 1 < len(sentences) and any(w in sentences[k + 1].text for w in RASPBERRY)
            if settle and pause_after >= 0.3 and not merong_next:  # (the mouth holds still for a 메롱)
                ch, v = settle
                hold = min(0.9, pause_after + 0.3)
                accent.pulse(ch, s.stop, [(0.0, 0.0), (0.2, v * s.intensity), (hold, v * s.intensity), (hold + 0.4, 0.0)])
            # the head with the words: bobbing on a glad voice, trembling on an angry or scared one
            if mood.bob > 0.02:
                for i in range(0, len(sylls) - 1, 3):
                    head.pulse("head_nod", sylls[i][0], [(0.0, 0.0), (0.12, mood.bob), (0.3, 0.0)])
            if mood.tremble > 0.01 and s.stop - s.start > 0.3:
                n = int((s.stop - s.start) / 0.1)
                head.pulse("head_tilt", s.start, [(0.0, 0.0)] + [((i + 1) * 0.1, mood.tremble * (1 if i % 2 else -1))
                                                                for i in range(n)] + [((n + 1) * 0.1, 0.0)])
            # the head: a tilt on a question, a small nod to close a statement, up on an exclamation
            h = mood.head
            # (a laugh tosses the head with its bursts: no nod of the sentence's end over them; added, the head
            # jumped on "하하하하하!")
            laughing = any(LAUGH in x[3] for x in beats_of)
            if "?" in s.end:
                head.pulse("head_tilt", s.stop, [(-0.6, 0.0), (0.0, 0.5 * h * rng.choice((-1, 1))), (0.8, 0.0)])
                accent.pulse("brow_raise", s.stop, [(-0.5, 0.0), (0.0, 0.45), (0.6, 0.0)])
            elif "!" in s.end:
                if not laughing:
                    head.pulse("head_nod", s.stop, [(-0.35, 0.0), (-0.1, -0.35 * h), (0.35, 0.0)])
                accent.pulse("brow_raise", s.stop, [(-0.4, 0.0), (-0.1, 0.35), (0.45, 0.0)])
            elif not laughing:
                head.pulse("head_nod", s.stop, [(-0.25, 0.0), (0.0, 0.3 * h), (0.4, 0.0)])
            # between sentences of a long line: now and then a look away, back before speaking on
            pause = (PAUSE.get(s.end[:1], 0.3) if s.end else 0.35) * mood.pause
            if k < len(sentences) - 1 and rng.random() < mood.look_away:
                glance(s.stop, max(pause, 0.3), mood, 0.3)
            bursts = [x for x in beats_of if LAUGH in x[3]]
            if bursts:  # a laugh: each burst tosses the head back and bounces the body, the "^ ^" eyes and raised
                # cheeks come a moment before the first and stay to the end of the last (one look, not by bursts)
                for a, b, *_ in bursts:
                    d = b - a
                    head.pulse("head_nod", a, [(0.0, 0.0), (LAUGH_TOSS_AT * d, -LAUGH_TOSS * mood.head), (d, 0.0)])
                    body.pulse("bounce", a, [(0.0, 0.0), (LAUGH_BOUNCE_AT * d, 1.0), (d, 0.0)])
                a0, b1 = bursts[0][0], bursts[-1][1]
                for ch, v in (("eye_smile", 0.75), ("cheek_raise", 0.6)):
                    accent.pulse(ch, a0, [(-0.3, 0.0), (0.0, v), (b1 - a0, v), (b1 - a0 + 0.4, 0.0)])
            elif any(w in s.text for w in LAUGHTER):  # a laugh said by a voice (its own timing): "^ ^" a moment
                accent.pulse("eye_smile", s.start, [(-0.1, 0.0), (0.15, 0.75), (0.9, 0.75), (1.2, 0.0)])
            # the line's first word answers yes or no with the head, unless a tag in the line moves it already
            answer = k == 0 and not any(t.split(":")[0].strip() in HEAD_TAGS for x in sentences for t in x.tags)
            direct(s, rng, accent, head, look, gaze_shifts, answer)
            shown = max(s.emotion, key=s.emotion.get)
            if (heard[0] in MASKED and shown in ("calm", "joy", "neutral") and any(w in s.text for w in MASKS)
                    and not any(tag.startswith("속마음") for tag in s.tags)
                    and k not in passing):  # (not over a glance: one flicker at a time, budget)
                micro(s, MASKED[heard[0]], accent, look)  # "괜찮아" after sad news: the worry shows through
                heard[0] = None
            sentence_ends.append(s.stop + 0.05)
            t = s.stop + pause
            emotion_key = max(s.emotion, key=s.emotion.get)
            beats.append(Beat("bot", s.text + s.end, s.start, s.stop, emotion_key, round(s.intensity, 2)))
        if marks and marked[0] == line_no and marks[-1][1] in MARK_AFTER:  # breathed out once the line is said,
            _, name = marks[-1]                                            # the next words after it
            said = max(b.end for b in beats if b.speaker == "bot") + 0.1
            m, _, f0, f1 = mark_clip(name)
            marks[-1] = (said, name)
            if me is None:  # (a chat goes on: whether a sigh pops hangs on the line before, which the other
                t = max(t, said + 0.7 * (f1 - f0) / m.fps)  # avatar's acting does not know)
        t += 0.2
        lines[-1].update(t1=t, ends=[s.stop for s in sentences], chars=chars, acted=acted)
    if script.get("_timing"):
        return lines
    # back to the rest face (once a gesture's effects on the face are gone: the lids came down over dizzy spirals)
    rest_at = max([t + 0.3] + [b + EASE_IN for _, b in covered])
    emotion_to({}, rest_at)
    mood_from({}, 0.0, rest_at)
    duration = max(t + END_REST + 0.3, rest_at + END_REST, script.get("until", 0.0))  # (a chat: as long as the
    # other avatar's)
    if gestures:  # a gesture plays to its end, back at rest
        last_start, last = gestures[-1]
        duration = max(duration, last_start + EXPRESSIONS_MOTION(last).frames / FPS + 0.3)
    for start, name in marks:  # and a mark to its end
        m, _, f0, f1 = mark_clip(name)
        duration = max(duration, start + (f1 - f0) / m.fps + 0.2)

    # the emotion curves: ease from one pose into the next; a pose held long settles a little
    targets.sort(key=lambda tp: tp[0])
    prev = {}
    for i, (at, pose) in enumerate(targets):
        nxt = targets[i + 1][0] if i + 1 < len(targets) else duration
        start = at - EASE_IN if not i else max(at - EASE_IN, targets[i - 1][0] + 0.01)
        for ch in set(pose) | set(prev):
            emo.add(ch, start, prev.get(ch, 0.0))
            emo.add(ch, at, pose.get(ch, 0.0))
        prev = dict(pose)
        if nxt - EASE_IN - at > SETTLE_AFTER + SETTLE_OVER:  # settling on its own clock, not the next pose's
            for ch in pose:
                emo.add(ch, at + SETTLE_AFTER, pose[ch])
                emo.add(ch, at + SETTLE_AFTER + SETTLE_OVER, pose[ch] * SETTLE_TO)
            prev = {ch: v * SETTLE_TO for ch, v in pose.items()}

    moods.sort(key=lambda m: m[0])
    mood_at = lambda at: moods[max(0, bisect.bisect_right([m[0] for m in moods], at) - 1)][1]
    # blinks: as often and as slow as the feeling blinks, and with the big gaze shifts and the sentence
    # ends (not twice in 0.8 s, not over a wink's lid)
    # (a sentence end blinks as often as the feeling blinks: half the time at the neutral's pace, never in a glare)
    pace = lambda at: sum(BEHAVIORS["neutral"].blink_every) / sum(mood_at(at).blink_every)  # >1: blinks more
    end_chance = lambda at: min(0.9, 0.5 * pace(at) ** 1.5)
    ends_blink = [e for e in sentence_ends if random.Random(seed_of(f"end {e:.2f}")).random() < end_chance(e)]
    wanted = sorted(set(gaze_shifts + ends_blink))
    rng = random.Random(seed_of(first_text) + 1)  # in time order: what comes later changes nothing before it
    k = 1.2 + rng.random()
    while k < duration - 0.5:
        wanted.append(k)
        lo, hi = mood_at(k).blink_every
        k += lo + (hi - lo) * rng.random()
    placed = []  # the onsets' blinks first, then the others where there is room (0.8 s apart)
    for at in sorted(onsets) + sorted(wanted):
        if any(abs(at - p) < 0.8 for p in placed) or not 0.2 < at < duration - 0.3:
            continue
        if any(accent.value("wink", at + dt) > 0.01 for dt in (0.0, 0.1, 0.2)) or \
                any(a - 0.3 < at < b for a, b in covered):
            continue
        placed.append(at)
    for at in placed:
        slow = mood_at(at).blink_len
        for dt, v in ((0, 0.0), (0.05, 0.5), (0.08, 1.0), (0.12, 1.0), (0.16, 0.5), (0.22, 0.0)):  # shut a frame or more
            blinks.add("blink", at + dt * slow, v)
    # saccades: small darts of the eyes, held a while (the gaze is never quite still); frequent and wide
    # when scared, slow and small when staring or tired
    rng = random.Random(seed_of(first_text) + 2)
    k = 0.6
    while k < duration:
        m = mood_at(k)
        dx, dy = rng.uniform(-0.08, 0.08) * m.dart_size, rng.uniform(-0.06, 0.06) * m.dart_size
        sacc.add("gaze_x", k, dx)
        sacc.add("gaze_y", k, dy)
        k += 0.03
        sacc.add("gaze_x", k, dx)
        sacc.add("gaze_y", k, dy)
        k += rng.uniform(*m.dart_every)
    for ch in ("gaze_x", "gaze_y"):
        sacc.add(ch, duration, 0.0)
    layers["body"] = body
    rng = random.Random(seed_of(first_text) + 3)  # the drifts: two slow waves each, at periods of their own
    alive = [(ch, amp, tuple(rng.uniform(*ALIVE_PERIOD) for _ in range(2)),
              tuple(rng.uniform(0, 2 * math.pi) for _ in range(2)), lifted) for ch, amp, lifted in ALIVE]
    return Performance(duration, layers, beats, gestures, lines, marks, alive)


def performance_motion(script, name="acting", fps=FPS, motion_type="human"):
    """(Motion, Performance) of a script: every frame the pose the actor holds then, and the body's breath,
    lean and gestures (a special item's motion type: its versions of the gestures, no arms)."""
    perf = perform(script)
    return _motion(perf, name, fps, motion_type), perf


def _motion(perf, name, fps, motion_type):
    import motion_types
    m = fc.pose_motion(perf.poses(fps), name=name, fps=fps, bodies=perf.bodies(fps, motion_type))
    import joint_rules
    return joint_rules.conform(motion_types.stripped(m, motion_type))  # (within the joints' rules)


# a chat: two avatars side by side, each saying its own lines ({"who": "me" | "other", "text", "emotion"?,
# "intensity"?, "reaction"?}) and listening to the other's as it says them, on one timeline
CHAT_SIDES = {"me": -1, "other": 1}  # me on the right as in a messenger, the other on the left: the side (gaze x)
# each looks to
CHAT_LOOK = 0.35  # how far the listener's eyes go to the other avatar


def speak_span(line, t, line_no, rate=None):
    """The times of a chat line as its speaker says it from t (a Performance.lines entry: t0, t1, ends, chars),
    or None if it says nothing. They hang only on where it starts, its number and the line itself, so the
    listening avatar times it as the speaking one does."""
    said = perform({"lines": [{**line, "who": "_"}], "me": "_", "rate": rate, "_from": (t, line_no), "_timing": True})
    return said[0] if said else None


def chat_script(chat, me):
    """The script of one avatar of a chat: its own lines said, the other's heard."""
    return {"lines": chat.get("lines", []), "me": me, "rate": chat.get("rate"), "toward": CHAT_SIDES[me] * CHAT_LOOK}


def chat_motions(chat, fps=FPS, motion_types=None):
    """{who: (Motion, Performance)} of both avatars of a chat, as long as each other (motion_types: {who: its
    motion type})."""
    perfs = {who: perform(chat_script(chat, who)) for who in CHAT_SIDES}
    until = max(p.duration for p in perfs.values())
    perfs = {who: p if p.duration == until else perform({**chat_script(chat, who), "until": until})
             for who, p in perfs.items()}
    return {who: (_motion(p, f"chat_{who}", fps, (motion_types or {}).get(who, "human")), p)
            for who, p in perfs.items()}
