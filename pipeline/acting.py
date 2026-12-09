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
import functools
import hashlib
import json
import math
import random
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import face_channels as fc
import motions as motion_defs
from expressions import EXPRESSIONS
from expressions import motion as EXPRESSIONS_MOTION
from rig_model import LINEAR, Track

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
# how far the head follows the eyes: head_turn per gaze x, head_pitch (a bow, as the rig tab's "시선 따라 머리도":
# motions.LOOK_HEAD) per gaze y. Chosen in the chat tab's comparison over (0.35, 0.25), when the head moved down whole
# (head_nod) with a look down
HEAD_FOLLOW = (0.6, 0.8)
# ...over these many moments this far apart (0.3 s): the head comes round more softly than the eyes; following them
# as they went, this far, it moved more than 0.2 a frame (over 0.2 s, still where a nod went the same way). Over
# 0.4 s the head stood so still as the eyes swept that a blink with them stood out as a jump (인상 2, 점검)
FOLLOW_SAMPLES, FOLLOW_STEP = 7, 0.05
LID_FOLLOW = (0.3, 0.15)    # upper lids down per look down, eyes wider per look up
# × the actor's own small looks (a glance between sentences, a listener's eyes on the other avatar, a quiet peak's look
# down, the eyes away while saying, a micro expression's): chosen in the chat tab's comparison. Not the looks already
# as far as the rig tab's (a direction's places, the waiting's, a 시선 tag's, a question's, a large move's): taken this
# far besides, they went past the eyes' end and the waiting's moved 0.4 a frame. Not the small darts
GAZE_GAIN = 1.5
# × the actor's own small moves of the head (a sentence's close, a lift on a stressed word, the nod of a feeling coming
# on, a listener's nods and tilt, a feeling's held turn, tilt or bow, the bob on a glad voice): chosen in the chat
# tab's comparison. Not the moves already large (a question's tilt, a direction's, a bow, a shake, a nod of yes, the
# large moves of VARY_MOVES): taken twice as far they went past the channels' ends. Nor a close's lean (VARY_TILT): as
# far as a question's tilt, a statement read as asked. None goes past HEAD_MAX
HEAD_GAIN = 2.0
HEAD_MAX = 0.85
CLOSE_FROM = 0.35  # s before a sentence's end its close moves the head from (a lift on a stressed word ends before it)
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
# variation: the same judgement is not acted the same way twice. Each line draws on a stream of its own (the other
# draws stay as they were) which of a few moves a sentence makes, never how big: a little bigger or smaller (a gesture,
# a nod, how far the eyes go, how much later the face comes on) could not be told apart (docs/face-acting.md).
# The head: how a statement closes (a nod; a nod leaning to a side; two small nods), an exclamation (up; up leaning to a
# side), and a light beat on a word of a sentence with no stressed word (VARY_BEAT_*)
VARY_END = (("nod", 0.4), ("tilt", 0.35), ("double", 0.25))  # (how, its share)
VARY_TILT = 0.33         # head_tilt (× HEAD_TILT 6°) of the lean, × the head's move (well below a question's tilt, 0.6:
                         # leaning further, a statement read as asked)
VARY_BEAT = 0.5          # the chance of a beat
VARY_BEAT_MIN = 6        # syllables a sentence has at least for one
VARY_BEAT_NOD, VARY_BEAT_BROW = 0.16, 0.2  # the head lifted (× the head's move), the brows raised
# The eyes: a look aside (where the feeling looks nowhere of its own) goes straight aside, aside and up, or aside and down
VARY_LOOKS = (("aside", None), ("up", -0.3), ("down", 0.3))  # (where, its gaze_y; None: as ever, a hair up or down)
# A move of the head and the eyes as large as the rig tab's and the waiting presets' (the actor's own are small: a
# sentence's close nods 0.45, a glance goes 0.3): now and then one in place of the close (a statement's: a big nod, a
# tilt held; an exclamation's: the head thrown back) or of the look away between two sentences (the eyes far aside,
# the head turning with them; up and aside, thinking; down and back up)
VARY_MOVE = 0.5  # the chance a sentence makes one (of those its place allows)
VARY_MOVES = ("big_nod", "tilt_hold", "chin_up", "look_aside", "look_up", "look_down")
VARY_BIG_NOD = [(-0.3, 0.0), (0.05, 1.0), (0.34, 0.15), (0.63, 0.6), (1.0, 0.0)]  # head_pitch from the close (× the
                                                                                   # head's move, 1 at most)
VARY_TILT_HOLD = [(-0.25, 0.0), (0.1, 0.7), (0.7, 0.7), (1.15, 0.0)]  # head_tilt to a side from the close (likewise)
VARY_CHIN_UP = [(-0.35, 0.0), (-0.05, -0.6), (0.3, -0.6), (0.7, 0.0)]  # head_pitch from an exclamation's close (likewise)
VARY_LOOK_FAR = 0.8   # how far the eyes go aside (the feeling's own way, where it has one)
VARY_LOOK_HEAD = 0.15  # head_turn per gaze_x besides the head following the eyes (HEAD_FOLLOW): half the look in all
VARY_LOOK_UP = (0.5, -0.7, 0.3, -0.15)  # up and aside: gaze x (to a side), y; head_tilt (to that side), head_pitch
VARY_LOOK_DOWN = (0.25, 0.6, 0.0, 0.3)  # down and back up: likewise
START_REST = 0.4        # s of rest face before the first line
# ...and before the words of a performance that opens by speaking (or a chat: its first line is someone's words),
# room for the face to come in from rest: it did before the start, the first frame already half a feeling
END_REST = 0.8           # s after the last line
# s both avatars take to go over to waiting when a chat's acting is interrupted (the engine: Chat::interrupt, then
# play_blended over this; the studio's 채팅 「중단」: chat_interrupt.py). Longer: the arms come down slower and the
# mouth lingers; shorter: a raised arm drops
INTERRUPT_BLEND = 0.4
# a blend between two plans or motions whose eyes are of another shape (^ ^ arcs and open eyes, hearts and pupils)
# blinks: mixed, both eyes showed at once. The lids shut over the eyes shown before, the eyes change while they are
# shut, and the lids open on the eyes after (the engine: controls.rs cover; the studio: chat_interrupt.covered).
# SWAP_BLINK s (a blink's 9 frames at 30 fps: motions.blink), at the middle of the blend (no longer than the blend).
# The eyes are of another shape when a part of SWAP_EYE_SHAPES is shown at least half more in one than in the
# other; the blink takes the opacity and shapes of SWAP_EYE_PARTS and the moves of SWAP_EYE_BONES out of the mix. The
# ^ ^ arcs and open eyes have no blink: they change in one frame at the middle of the blend (blinked over, the lids
# stayed down too long; flattened and narrowed on the way, it still read as a blink)
SWAP_BLINK = 0.3
SWAP_EYE_SHAPES = ("eye", "eye_arcs", "heart_eyes", "spiral_eyes", "wink_lid")
SWAP_EYE_PARTS = SWAP_EYE_SHAPES + ("eye_pupil", "lids", "lower_lids", "eye_shine", "pupil_shine", "wink_arc")
SWAP_EYE_BONES = ("eyes", "eye_arcs")

# emotions are the expressions of expressions.py: the faces of the emotion motions, extended where they lack
LABELS = {name: e.label for name, e in EXPRESSIONS.items()}
TAG_EMOTIONS = {v: k for k, v in LABELS.items()} | {"미소": "joy", "행복": "joy", "궁금": "curious",
                                                    "짜증": "sulky", "당황": "surprise", "민망": "shy"}

# the recipes (catalog/recipes.json): what the actor does besides the face, by the face worn and what the words do.
# The acting model says a sentence in these two words and a level ("joy,thank,2": chat_classify, format v4); the 28
# emotions are each a face and an act (SPLIT: proud a glad face bragging, sorry a worried one apologizing). A
# sentence's recipe is its face's parts with its act's laid over them (recipe): a pair with no name of its own does
# both (a sad face thanking: the bowed head and the welling eyes of sadness, the bow and the hand on the chest of
# thanks). Three layers, the first always, the next only when they make the feeling plainer:
#   1. the face and the eyes (the expression, the gaze: BEHAVIORS, a face's "gaze")
#   2. marks, gestures, effects, what the head holds: as the feeling comes on strongly (ACCENT_FROM, MARK_FROM, each
#      gesture's and effect's level) or on the word that says it (MARK_POINT_FROM)
#   3. the emotion motion whole (its body: a recipe's "motion"), for a short line that says just this (WHOLE_*)
RECIPES = json.loads((Path(__file__).resolve().parent.parent / "catalog" / "recipes.json").read_text())
# (the acting model's words: a face or an act with "model": false is the tags' and the rules' alone for now)
FACES = [f for f, parts in RECIPES["faces"].items() if parts.get("model", True)]
ACTS = ["none", *[a for a, parts in RECIPES["acts"].items() if parts.get("model", True)]]
SPLIT = {feel: tuple(pair) for feel, pair in RECIPES["split"].items()}  # each emotion -> (face, act)
JOIN = {pair: feel for feel, pair in SPLIT.items() if feel != "neutral"}
ACT_FEEL = {act: feel for feel, (_, act) in SPLIT.items() if act != "none"}  # the emotion that acts an act
ACT_MUTES = ("mark", "gesture", "bob", "motion")  # the face's parts an act takes the place of, unless it says which
ACT_LABELS = {act: parts["label"] for act, parts in RECIPES["acts"].items()}  # (the studio's labels)
RECIPE_SHOWN = ("mark", "gesture", "effects", "held", "head", "glance", "bob", "wink", "quiet", "motion")


def recipe(face, act="none"):
    """The parts of a face with an act laid over it (catalog/recipes.json)."""
    over = RECIPES["acts"].get(act, {})
    mutes = over.get("mutes", ACT_MUTES) if act != "none" else ()
    return {**{k: v for k, v in RECIPES["faces"][face].items() if k not in mutes},
            **{k: v for k, v in over.items() if k not in ("mutes", "label")},
            **RECIPES.get("pairs", {}).get(f"{face},{act}", {})}  # (what the two together do beyond that: "pairs")


def matched(face, act):
    """The recipe a sentence was matched to, for the studio's labels: its face, its act and what the recipe has
    (RECIPE_SHOWN: all of it, done or not; what was done is the line's "acted")."""
    parts = recipe(face, act)
    return {"face": face, "act": act, "recipe": {k: parts[k] for k in RECIPE_SHOWN if parts.get(k)},
            "pair": f"{face},{act}" in RECIPES.get("pairs", {})}


def by_emotion(kind):
    """{emotion: its recipe's part of a kind}, for the emotions that have one."""
    return {feel: recipe(*pair)[kind] for feel, pair in SPLIT.items() if feel != "neutral" and kind in recipe(*pair)}

# rules: words that suggest an emotion (a sentence takes the strongest; weights add)
KEYWORDS = {
    "laugh": ["ㅋㅋ", "ㅎㅎ", "하하", "히히", "푸하", "웃겨"],  # laughing, not "재밌는" (fun to come: joy)
    "joy": ["재밌", "재미있", "좋아", "좋다", "좋은", "기뻐", "기쁘", "행복", "신나", "최고", "축하", "반가",
            "멋지", "멋진", "대박", "야호", "와아", "좋겠", "합격", "성공", "드디어"],
    "sad": ["슬퍼", "슬프", "속상", "우울", "힘들", "외로", "외롭", "눈물", "ㅠ", "ㅜ", "아쉽", "그리워", "보고 싶",
            "엉망", "서운", "울었", "울고", "망쳤", "망했", "헤어지", "자존심 상"],
    "angry": ["화나", "화가", "짜증나", "열받", "싫어", "용서", "나빠", "죽여", "꺼져", "닥쳐"],
    "surprise": ["헉", "헐", "깜짝", "진짜?", "정말?", "놀라", "세상에", "어머", "와!", "대박!"],
    # (stems as they are conjugated: "무섭고" has 섭, not 서; "떨리는데" 리, not 려)
    "fear": ["무서", "무섭", "두려", "두렵", "겁나", "겁이 나", "겁먹", "불안", "떨려", "떨리", "떨린"],
    # (one's own pain: "아프" is a worry for another's, "강아지가 아프대")
    "pain": ["아파 죽", "너무 아파", "아야", "따가", "따끔", "쑤셔", "욱신", "삐었"],
    "disgust": ["역겨", "징그", "토할", "토 나", "구역질", "극혐", "더러워", "비위 상"],
    "shy": ["부끄", "쑥스", "민망", "창피", "수줍", "고백"],
    "love": ["사랑", "좋아해", "보고싶", "설레", "두근"],
    "think": ["음…", "음...", "글쎄", "생각해", "고민", "어디 보자", "흠"],  # (not "그러니까": a joining word, it
    # thought over "그러니까 제발 말 걸지 마")
    "curious": ["궁금", "왜?", "뭐야", "어떻게", "무슨", "어때"],
    "worry": ["걱정", "괜찮아?", "괜찮을", "괜찮겠", "혹시", "조심", "아프", "모르겠", "어떡해", "어떡하", "어쩌지",
              "후회", "될까?", "있을까?"],
    "tease": ["메롱", "에이~", "놀리", "장난", "흥흥"],
    "sulky": ["흥", "치,", "몰라", "됐어", "삐졌"],
    "tired": ["피곤", "졸려", "졸리", "지쳐", "하암", "힘이 없"],
    "bored": ["지루", "심심", "재미없"],
    "dizzy": ["어지러", "어지럽", "핑 돌", "핑돌", "빙글", "멀미", "현기증"],
    "proud": ["해냈", "역시", "당연하지", "자랑"],
    "touched": ["감동", "뭉클", "울컥", "감격"],
    "doubt": ["수상", "의심", "설마", "정말로?"],
    "expect": ["기대", "얼른", "빨리 보고"],
    "thanks": ["고마", "고맙", "감사"],
    "sorry": ["미안", "죄송", "잘못했"],
    "unamused": ["어이없", "어이가 없", "얼척", "황당", "기가 막", "ㅡㅡ", "-_-", "할 말을 잃"],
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
TAKE = [(0.0, 0.0), (0.15, 0.55), (0.28, 0.55), (0.45, 0.0)]  # the surprise's weight, before the feeling comes on
# (up in 0.15 s: in 0.1 s it jumped 0.26 in a frame, a jolt; a face moves less than 0.2 a frame)
# s the take starts before the feeling begins to come on: it fades under the change's blink (EASE_IN / 2 in) as the
# feeling rises. Over by the time the feeling began, a scared face's pupils shrank, grew back and shrank again
TAKE_LEAD = 0.07
# "웩": as a face with a recipe's "tongue" comes on (disgust) the mouth opens, the tongue comes all the way out, both
# held still, and the tongue goes back in; the words only after (YUCK_HOLD s later than they would be: s from the
# sentence's start). Held out the whole line it read as a face stuck that way; a mouth talking with it out, wrong.
# A voiced line keeps the voice's time: no tongue
YUCK_MOUTH = [(-0.05, 0.0), (0.1, 0.3), (0.8, 0.3), (0.95, 0.0)]
YUCK_TONGUE = [(0.0, 0.0), (0.2, 1.0), (0.65, 1.0), (0.85, 0.0)]
YUCK_HOLD = 0.95

# a streamed answer ({"stream": {"cps": ...}} in the script: a chatbot's reply coming in as text): a sentence is
# said once all of it has come in, this long after its last character; waiting longer than STREAM_LOOK, the
# eyes look for the words. The face acts only on what has arrived: a later sentence never changes an earlier one.
STREAM_LATENCY = 0.15
STREAM_LOOK = 0.6

# the comic mark of a feeling (generated.py, as its emotion motion shows it): popped once, as the feeling
# comes on strongly, held about as long as the sentence, then shrunk away (motions.pop)
MARKS = by_emotion("mark")  # (expect: the chest's glow of looking forward; fear: the lines of dread down the
# brow, the scared motion's) no stars: they read as
# a sticker, not a feeling (the hop lost its star too); no lightning for fear nor strokes for shyness (their
# motions lost them too)
MARK_FROM = 0.65                # the intensity a feeling pops its mark from
# a sentence's point: the word that says its feeling ("걱정돼", "짜증나": KEYWORDS of the feeling it wears). The mark
# pops on that word, not as the sentence starts, and from a milder feeling (the words say it outright), also while
# the feeling is held (not only as it comes on): the mark makes the point, the face had made it alone
MARK_POINT_FROM = 0.4
# each mark plays as its emotion motion plays it (the sigh's puff blows away, the zZ drift up, the sweat runs
# down, the vein throbs): the motion's own tracks of these parts over the frames the mark shows there
MARK_CLIPS = {"anger": ("angry", ("anger",)), "exclaim": ("surprised", ("exclaim",)),
              "question": ("think", ("question",)), "sweat": ("nervous", ("sweat", "sweat_drops")),
              "zzz": ("tired", ("zzz",)),
              "swirl": ("bored", ("swirl",)), "sigh": ("sulky", ("sigh",)), "sorry_drop": ("sorry", ("sorry_drop",)),
              "thought": ("unamused", ("thought", "thought_dot1", "thought_dot2", "thought_dot3")),
              "bulb": ("realize", ("bulb", "bulb_rays")), "heartbeat": ("expect", ("heartbeat",)),
              "gloom": ("scared", ("gloom",))}
MARK_AFTER = {"sigh"}           # breathed out once the words are said (sulky: a sigh after it)


def mark_clip(name):
    """(motion, parts, first frame, last frame) of a mark: the frames its first part shows in the motion,
    a frame of rest either side."""
    motion_name, parts = MARK_CLIPS[name]
    m = EXPRESSIONS_MOTION(motion_name)
    shown = [f for f in range(m.frames + 1) if float(m.opacity[parts[0]].value(f)) > 0]
    return m, parts, max(0, shown[0] - 1), min(m.frames, shown[-1] + 1)


# eye and face effects of a strong feeling, played as the 리깅 tab plays them (rig_pose.EFFECTS: the fullest stretch of
# their motion looping, the parts' shapes morphing, the pupils hidden under the hearts): on while the feeling is said
# this strongly, and through the next sentence if it still is. The water in a touched one's eyes, a tired one's dark
# circles and a scared one's shade come with their faces already (expressions); these did not come at all:
# hearts for eyes in love at its strongest, a sad one's eyes welling up and at its strongest tears running, a tired
# one drooling at its sleepiest
EFFECT_FEELINGS = {feel: tuple(tuple(e) for e in parts) for feel, parts in by_emotion("effects").items()}
EFFECT_EASE = 0.3    # s an effect fades in and out over; one that takes the pupils' place swaps half way, under a blink
EFFECT_AFTER = 0.5   # s it stays once the sentence is said
EFFECT_JOIN = 1.2    # s apart at most, the same effect is one
EFFECT_SWAPS = {"heart_eyes", "tears"}


def effect_clip(name):
    """(motion, parts shown, parts morphed, parts hidden, first frame, last frame) of an effect (rig_pose.EFFECTS)."""
    import rig_pose
    motion_name, parts, morphed, hidden = rig_pose.EFFECTS[name]
    m = motion_defs.__dict__[motion_name]()
    a, b = rig_pose._fullest(m, name, parts, morphed)
    return m, parts, morphed, hidden, a, b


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
    plain: bool = False   # no feeling of its own (a mild calm, a question's curious fallback): the mood may stand in
    face: str = None      # the acting model's face and act (format v4), when it said them: else the emotion's (SPLIT)
    act: str = None
    sure: float = None    # how sure the model was of them (0..1), when it said
    hold: bool = False    # the feeling is held in (the model's "hold"): worn low, nothing but the face, the eyes away
    cap: float = None     # s it is said for at most (a message shown all at once, acted in short: at_once)
    interjection: bool = False  # an interjection alone: its listed feeling, over a classifier's (INTERJECTIONS)


@dataclass
class Beat:
    """A span of the performance for the studio: who acts, what, when."""
    speaker: str
    text: str
    start: float
    end: float
    emotion: str
    intensity: float


# keywords that match only as words of their own, not inside others: "회사랑" is no love, "몰라도" no sulking,
# "흥미" no huff, "반응" no "응"
KEYWORD_GUARDS = {"사랑": re.compile(r"(?<![가-힣])사랑"), "몰라": re.compile(r"(?<![가-힣])몰라(?![도서요])"),
                  "흥": re.compile(r"(?<![가-힣])흥(?![가-힣])"), "응": re.compile(r"(?<![가-힣])응(?![가-힣])")}


def says(word, text):
    """Is a keyword in a text (KEYWORD_GUARDS: some only as a word of their own)?"""
    guard = KEYWORD_GUARDS.get(word)
    return bool(guard.search(text)) if guard else word in text


# words that make a feeling said stronger ("되게 무섭고": fear, more of it)
INTENSIFIERS = ("되게", "너무", "진짜", "정말", "완전", "엄청", "많이", "너무너무")


def at_once(sentences, unders, syllable):
    """(sentences, unders) of a message shown all at once, in short if it would take longer than AT_ONCE_SPAN: the
    strongest, the last, the first if it feels another way, each capped ("cap") to its share of the span."""
    # how long it would take as it is said: each sentence at its feeling's pace, the pauses its feeling's (a tired
    # line of three short sentences took 4.6 s where the plain count said 3.2: not cut short, 7.7 s with its ends)
    moods = [behavior(s.emotion, s.intensity) for s in sentences]
    said = lambda s, m: len([c for c in s.text if jamo(c) or c.isalpha()]) * syllable / m.speed  # noqa: E731
    rests = sum((PAUSE.get(s.end[:1], 0.3) if s.end else 0.35) * m.pause for s, m in zip(sentences[:-1], moods))
    if sum(said(s, m) for s, m in zip(sentences, moods)) + rests <= AT_ONCE_SPAN:
        return sentences, unders
    top = lambda s: max(s.emotion, key=s.emotion.get)  # noqa: E731
    said_out = lambda s: point_of(s.text, top(s)) is not None or ("?" not in s.end and LOVE_END.search(s.text))  # noqa: E731
    strongest = max(range(len(sentences)), key=lambda k: (  # (one that says its feeling outright: a little stronger)
        sentences[k].intensity + (AT_ONCE_SAID if said_out(sentences[k]) else 0.0), sentences[k].sure or 0.0, k))
    keep = {strongest, len(sentences) - 1}
    if top(sentences[0]) != top(sentences[strongest]):
        keep.add(0)
    keep = sorted(keep)
    for k in keep:
        sentences[k].cap = (AT_ONCE_SPAN - AT_ONCE_PAUSE * (len(keep) - 1)) / len(keep)
    return [sentences[k] for k in keep], [unders[k] for k in keep]


def point_of(text, feel):
    """Where a sentence says its feeling: the index of the first of the feeling's KEYWORDS in it, or None."""
    at = [text.find(w) for w in KEYWORDS.get(feel, ()) if says(w, text)]
    return min(at) if at else None


def plain(text):
    """Is a sentence without a feeling of its own by the rules (no KEYWORDS, no "?!", no thinking start)? Its face is
    the rules' fallback (calm, curious on a question): a conversation's mood may stand in (with_moods)."""
    return not any(says(w, text) for words in KEYWORDS.values() for w in words) and "?!" not in text and \
        "!?" not in text and not text.strip().startswith(("음", "글쎄", "어…", "어..."))


def classify(text):
    """({emotion: weight}, intensity 0..1) of a sentence by the rules (KEYWORDS, punctuation)."""
    scores = {}
    for emotion, words in KEYWORDS.items():
        for w in words:
            if says(w, text):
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
    stress = 0.1 if any(w in text for w in INTENSIFIERS) else 0.0
    intensity = min(1.0, 0.45 + 0.15 * top[0][1] + 0.12 * bangs + stress)
    return mix, intensity


def as_mix(emotion):
    """{name: weight} summing to 1 of an emotion name or a mix."""
    mix = emotion if isinstance(emotion, dict) else {emotion: 1.0}
    total = sum(mix.values())
    return {e: w / total for e, w in mix.items()}


# a classifier's cue (chat_classify, format v2) -> the direction or gesture tag it stands for
CUE_TAGS = {"wave": "손흔들기", "wink": "윙크", "nod": "끄덕", "tilt": "갸웃", "look_down": "시선:아래",
            "look_away": "시선:옆", "chin": "턱괴기", "hop": "깡충", "fist": "주먹", "cower": "움츠림",
            "arms_up": "팔올림", "cheer": "축하", "stagger": "비틀", "chest": "가슴에손"}
PLAIN_FACES, PLAIN_MAX = ("calm", "neutral", "curious"), 0.45  # a face given for want of a feeling (a classifier's
# mild calm, a question's curious): a sentence wearing one at this intensity or less is plain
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


# sentence ends in other scripts are the same ends (Japanese "。", "！", "？": a whole message was one sentence); a "."
# that ends nothing stays in its sentence: between digits ("3.5"), after a title or an abbreviation ("Dr. Kim")
WIDE_ENDS = str.maketrans({"。": ".", "．": ".", "！": "!", "？": "?"})
NOT_AN_END = re.compile(r"(?<=\d)\.(?=\d)|(?<=\b(?:Mr|Ms|Dr|St|vs))\.(?= )|(?<=\bMrs)\.(?= )")
KEPT_DOT = "\u2024"
# a link or an e-mail address is one piece: its dots and "?" end nothing ("https://a.b.com/x.y 이거 봐" was four
# sentences, a face each), and it is not said: no mouth, no time (LINK: without the punctuation after it)
LINK = re.compile(r"(?:https?://|www\.)\S+?(?=[.,!?…~)\]]*(?:\s|$))|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
                  r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|io|kr|jp|co|me|app|dev)\b(?:/\S*?(?=[.,!?…~)\]]*(?:\s|$)))?")
SHIELD = {".": "\ue000", "?": "\ue001", "!": "\ue002", "~": "\ue003", "…": "\ue004"}
UNSHIELD = str.maketrans({v: k for k, v in SHIELD.items()} | {KEPT_DOT: "."})


def shield(text):
    """The text with the sentence ends that end nothing put aside (a link's, a decimal's, a title's): unshield()."""
    text = LINK.sub(lambda m: m.group().translate(str.maketrans(SHIELD)), text)
    return NOT_AN_END.sub(KEPT_DOT, text)


def unshield(text):
    return text.translate(UNSHIELD)


def link_chars(text):
    """Indices of the characters of links: shown, not said."""
    return {i for m in LINK.finditer(text) for i in range(m.start(), m.end())}


# emoji (catalog/recipes.json "emoji"): a message of emoji alone says a feeling plainer than words, and was not acted
# at all (no words: no sentence). Its face is worn a moment, the mouth still; three or more of one: at its strongest.
# In a sentence, an emoji gives the face where the rules found no feeling or the model was unsure
EMOJI = {k: tuple(v) for k, v in RECIPES.get("emoji", {}).items()}
EMOJI_HOLD = 1.6      # s the face of a message of emoji alone is held
EMOJI_LEVELS = {1: 0.4, 2: 0.7, 3: 1.0}

# interjections (catalog/recipes.json "interjections"): a sentence that is an interjection alone ("아오!", "에휴…",
# "Ugh.") says its feeling plainer than the model reads it: the model took 아오, 쳇 and 에휴 for calm and 아하 for a
# surprise, and the talk before turned a plain one (docs/acting-judgment.md). It is acted as listed (EMOJI_LEVELS), over
# the rules and a classifier, whatever was said before; one is looked up as written, then written longer or doubled
# (interjection_keys)
INTERJECTION_MARKS = ".?!…~,、。．！？～〜'\" "  # (around one: not its own)
INTERJECTION_TAILS = "っッーぁぃぅぇぉァィゥェォ"  # (Japanese drawn out at the end: えーっ is えっ)
# a Hangul syllable of ㅇ and a vowel, after an open one whose vowel sounds the same, only draws it out (하아, 에휴우,
# 히이익): {the vowel before: the vowels that draw it out}
INTERJECTION_DRAWN = {"ㅏ": "ㅏ", "ㅑ": "ㅏ", "ㅘ": "ㅏ", "ㅐ": "ㅐㅔ", "ㅒ": "ㅐㅔ", "ㅙ": "ㅐㅔ", "ㅔ": "ㅔㅐ", "ㅖ": "ㅔㅐ",
                      "ㅚ": "ㅔㅐ", "ㅞ": "ㅔㅐ", "ㅓ": "ㅓ", "ㅕ": "ㅓ", "ㅝ": "ㅓ", "ㅗ": "ㅗ", "ㅛ": "ㅗ", "ㅜ": "ㅜ",
                      "ㅠ": "ㅜ", "ㅡ": "ㅡ", "ㅣ": "ㅣ", "ㅢ": "ㅣ", "ㅟ": "ㅣ"}


def undrawn(word):
    """A word without the Hangul syllables that only draw a vowel out (INTERJECTION_DRAWN): 하아 -> 하."""
    out = []
    for ch in word:
        before, now = (jamo(out[-1]) if out else None), jamo(ch)
        if before and now and not before[2] and now[0] == "ㅇ" and not now[2] and \
                now[1] in INTERJECTION_DRAWN.get(before[1], ""):
            continue
        out.append(ch)
    return "".join(out)


def interjection_keys(text):
    """The spellings an interjection is looked up by, in turn: as written (in lower case, its words one space apart,
    without the marks around it or a Japanese drawn-out end, a letter written three times or more twice), with each
    letter once, and that without the syllables that draw a vowel out (undrawn)."""
    word = " ".join(text.lower().split()).strip(INTERJECTION_MARKS).rstrip(INTERJECTION_TAILS)
    once = re.sub(r"(.)\1+", r"\1", word)
    keys = [re.sub(r"(.)\1{2,}", r"\1\1", word), once, undrawn(once)]
    return [k for k in dict.fromkeys(keys) if k]


INTERJECTIONS = {interjection_keys(word)[0]: tuple(v) for word, v in RECIPES.get("interjections", {}).items()}


def interjection_feeling(text):
    """(face, act, intensity) of a sentence that is an interjection alone (INTERJECTIONS), or None."""
    for key in interjection_keys(text):
        if key in INTERJECTIONS:
            face, act, lv = INTERJECTIONS[key]
            return face, act, EMOJI_LEVELS[lv]
    return None

# a direction (a line with "direct" and no text): what an app has an avatar act at an event of its screen, without a
# message: a feeling and where to look, put together (docs/face-acting.md 「연기 지시」). As a message of emoji alone
# is acted: the face comes on, is held and goes back to rest, the mouth still
DIRECT_LOOKS = {"front": (0.0, 0.0), "up": (0.0, -0.7), "down": (0.0, 0.7), "left": (-0.7, 0.0), "right": (0.7, 0.0),
                "up_left": (-0.5, -0.5), "up_right": (0.5, -0.5), "down_left": (-0.5, 0.5),
                "down_right": (0.5, 0.5)}  # a place to look by its name (gaze x, y: as far as LOOKS, the cue tags')
DIRECT_OTHER = "other"          # a place to look: the other avatar (a chat's "toward")
DIRECT_OPEN = "until released"  # a hold with no end of its own (an engine's app ends it; a script: as none given)
DIRECT_LEVEL = 0.6              # a feeling's level when none is given
DIRECT_EACH = 1.0               # s the eyes stay on a place when none is given
DIRECT_SHIFT = 0.25             # s the eyes take from one place to the next
DIRECT_VARY = (0.7, 1.3)        # natural: each stay this share of "each", drawn anew for every place
DIRECT_BLINK_FROM = 0.5         # natural: a move of the gaze this far or farther blinks
DIRECT_EACH_RANGE = (0.3, 60.0)
DIRECT_HOLD_RANGE = (0.3, 600.0)
DIRECT_PLACES = 12              # the most places a direction looks at
# what a direction has the head do, one after another from its start: the actor's own nod, shake and bow (NOD,
# SHAKE, BOW: as the cue tags' and the first words'), and a tilt held a moment (to a side at random, or the one named)
DIRECT_HEADS = ("nod", "shake", "bow", "tilt", "tilt_left", "tilt_right")
DIRECT_TILT, DIRECT_TILT_HOLD = 0.8, 1.0  # head_tilt of a tilt (the cue tag's), s it is held
DIRECT_HEAD_LENGTHS = {"nod": 1.2, "shake": 1.45, "bow": 1.2, "tilt": 0.35 + DIRECT_TILT_HOLD + 0.45}  # s each takes
DIRECT_HEAD_GAP = 0.2           # s between two moves of the head
DIRECT_HEAD_MOVES = 6           # the most a direction has
# the presets (catalog/direction_presets.json): [{"id", "group": "idle" | "event", "label", "direct"}]. idle: what an
# avatar does while it waits; event: what an app directs at an event of its screen that is no feeling. Eyes and
# head, no feelings: a feeling is acted from a message, as it is judged
DIRECT_PRESETS = json.loads((Path(__file__).resolve().parent.parent / "catalog" / "direction_presets.json")
                            .read_text())["presets"]


def clean_direction(d):
    """A direction as the actor reads it, what it leaves out filled in: {"feel": (name, level) or None, "parts":
    {"gesture", "mark", "effects": what takes the place of the feeling's own, each only if given}, "gaze": {"to":
    [a name of DIRECT_LOOKS, DIRECT_OTHER or (x, y)], "each", "order", "natural", "repeat"} or None, "hold": s or
    None (its own length), "open": held till it is released}. ValueError when it is not one; the message names the
    member, never what was written in it."""
    import rig_pose
    # (a whole number is finite, however large: math.isfinite cannot take one no float holds)
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and \
        (isinstance(v, int) or math.isfinite(v))  # noqa: E731

    def within(what, v, lo, hi):
        if not (number(v) and lo <= v <= hi):
            raise ValueError(f"direct.{what}: {lo:g} to {hi:g}")
        return float(v)

    def members(what, got, known):
        if not isinstance(got, dict) or set(got) - set(known):
            raise ValueError(f"direct{what}: an object of {', '.join(known)}")

    members("", d, ("feel", "parts", "gaze", "head", "hold"))
    feel, parts, gaze, head, hold = (d.get(k) for k in ("feel", "parts", "gaze", "head", "hold"))
    if feel is None and gaze is None and head is None:
        raise ValueError("direct: a feel, a gaze or a head")
    out = {"feel": None, "parts": {}, "gaze": None, "head": None, "hold": None, "open": hold == DIRECT_OPEN}
    if head is not None:
        if not isinstance(head, list) or not 0 < len(head) <= DIRECT_HEAD_MOVES or \
                any(not isinstance(m, str) or m not in DIRECT_HEADS for m in head):
            raise ValueError(f"direct.head: 1 to {DIRECT_HEAD_MOVES} of {', '.join(DIRECT_HEADS)}")
        out["head"] = list(head)
    if feel is not None:
        members(".feel", feel, ("name", "level"))
        name = feel.get("name")
        if not isinstance(name, str) or name not in SPLIT or name == "neutral":
            raise ValueError("direct.feel.name: a feeling the actor has")
        out["feel"] = (name, within("feel.level", feel.get("level", DIRECT_LEVEL), 0.0, 1.0))
    if parts is not None:
        members(".parts", parts, ("gesture", "mark", "effects"))
        if feel is None:
            raise ValueError("direct.parts: the parts of a feel")
        for key, known in (("gesture", set(DIRECT_GESTURES)), ("mark", set(MARK_CLIPS))):
            if key in parts:
                if not isinstance(parts[key], str) or (parts[key] != "none" and parts[key] not in known):
                    raise ValueError(f'direct.parts.{key}: one the actor has, or "none"')
                out["parts"][key] = parts[key]
        if "effects" in parts:
            names = parts["effects"]
            if not isinstance(names, list) or any(not isinstance(n, str) or n not in rig_pose.EFFECTS for n in names) \
                    or any(sum(e in names for e in group) > 1 for group in rig_pose.EFFECT_EXCLUSIVE):
                raise ValueError("direct.parts.effects: a list of effects the actor has, one of a kind")
            out["parts"]["effects"] = list(dict.fromkeys(names))
    if gaze is not None:
        members(".gaze", gaze, ("to", "each", "order", "natural", "repeat"))
        to = gaze.get("to")
        if not isinstance(to, list) or not 0 < len(to) <= DIRECT_PLACES:
            raise ValueError(f"direct.gaze.to: 1 to {DIRECT_PLACES} places")
        places = []
        for p in to:
            if isinstance(p, str) and (p in DIRECT_LOOKS or p == DIRECT_OTHER):
                places.append(p)
            elif isinstance(p, (list, tuple)) and len(p) == 2 and all(number(v) and -1 <= v <= 1 for v in p):
                places.append((float(p[0]), float(p[1])))
            else:
                raise ValueError(f'direct.gaze.to: a direction\'s name, "{DIRECT_OTHER}" or [x, y] within -1 to 1')
        if gaze.get("order", "listed") not in ("listed", "random"):
            raise ValueError('direct.gaze.order: "listed" or "random"')
        for flag in ("natural", "repeat"):
            if not isinstance(gaze.get(flag, False), bool):
                raise ValueError(f"direct.gaze.{flag}: true or false")
        out["gaze"] = {"to": places, "each": within("gaze.each", gaze.get("each", DIRECT_EACH), *DIRECT_EACH_RANGE),
                       "order": gaze.get("order", "listed"), "natural": gaze.get("natural", True),
                       "repeat": gaze.get("repeat", False)}
    if hold is not None and not out["open"]:
        out["hold"] = within("hold", hold, *DIRECT_HOLD_RANGE)
    return out


# waiting (a line {"wait": s} of a script: no message for that long). An avatar that waits does, by itself and now and
# then, one of the idle presets (DIRECT_PRESETS of the group "idle": the eyes and the head), and blinks more often
# and quicker than while it acts: it stood too still, a blink every 2.5 to 5 s and nothing else
WAIT_RANGE = (0.5, 120.0)      # s a wait may last
IDLE_FIRST = (1.0, 3.0)        # s it waits before the first thing it does
IDLE_GAP = (2.0, 5.0)          # s between the end of one and the start of the next
IDLE_RECENT = 5                # not one of its last so many again
IDLE_END = 0.6                 # s before the waiting is over by which what it does is over
IDLE_BLINK_EVERY = (1.8, 3.6)  # s between blinks while it waits (the neutral's: 2.5 to 5)
# x a blink's length while it waits. 1: as long as any blink. Shorter (0.85) was tried, for a quicker blink: at 30
# frames a second the lids were then shut for less than a frame and went from half to shut in one, and the drawn
# checks found a pop or a jump at one blink in three (the blink's keys are "shut a frame or more" as they are)
IDLE_BLINK_LEN = 1.0


def clean_wait(seconds):
    """s a line {"wait"} lasts; ValueError when it is no such time."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or \
            not (isinstance(seconds, int) or math.isfinite(seconds)) or not WAIT_RANGE[0] <= seconds <= WAIT_RANGE[1]:
        raise ValueError(f"wait: {WAIT_RANGE[0]:g} to {WAIT_RANGE[1]:g} s")
    return float(seconds)


def idle_picks(who, line_no, t0, t1, toward=None):
    """What an avatar does by itself while it waits from t0 to t1: [(s it starts, the idle preset, its
    direction_span)], in time order. A moment of waiting first (IDLE_FIRST), a rest after each (IDLE_GAP), not one of
    its last IDLE_RECENT again, all over IDLE_END s before the waiting is. Drawn from the avatar and the line's
    number: the same when the plan is made again, another for the other avatar (they are not seen to move as one)."""
    rng = random.Random(int(hashlib.sha1(f"{line_no}:wait:{who}".encode()).hexdigest()[:8], 16))
    idle = [p for p in DIRECT_PRESETS if p["group"] == "idle"]
    out, at = [], t0 + rng.uniform(*IDLE_FIRST)
    while idle:
        recent = [p["id"] for _, p, _ in out[-min(IDLE_RECENT, len(idle) - 1):]] if len(idle) > 1 else []
        preset = rng.choice([p for p in idle if p["id"] not in recent])
        span = direction_span(clean_direction(preset["direct"]), at, f"{line_no}.{who}.{len(out)}", toward)
        if span["end"] > t1 - IDLE_END:
            break
        out.append((at, preset, span))
        at = span["end"] + rng.uniform(*IDLE_GAP)
    return out


GAINS = {"gaze": (1.0, 3.0), "head": (1.0, 3.0)}  # how much larger the studio may try the looks and the head's moves


def clean_gains(g):
    """A script's "gains", for the studio to compare how far the eyes and the head go: {"gaze": x the looks the actor
    lays (within GAINS), "head": x the head's own moves, "follow": (the head's turn per gaze x, its bow per gaze y:
    HEAD_FOLLOW's place, each 0 to 1)}, each only if given. None when there is none or all are as they are: the
    acting is then as it was, to the last digit. ValueError when it is not one."""
    if g is None:
        return None
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and \
        (isinstance(v, int) or math.isfinite(v))  # noqa: E731
    if not isinstance(g, dict) or set(g) - {"gaze", "head", "follow"}:
        raise ValueError("gains: an object of gaze, head, follow")
    out = {}
    for key, (lo, hi) in GAINS.items():
        if key in g:
            if not (number(g[key]) and lo <= g[key] <= hi):
                raise ValueError(f"gains.{key}: {lo:g} to {hi:g}")
            if g[key] != 1:
                out[key] = float(g[key])
    if "follow" in g:
        follow = g["follow"]
        if not (isinstance(follow, (list, tuple)) and len(follow) == 2 and all(number(v) and 0 <= v <= 1 for v in follow)):
            raise ValueError("gains.follow: [the head's turn per gaze x, its bow per gaze y], each 0 to 1")
        if tuple(float(v) for v in follow) != tuple(HEAD_FOLLOW):
            out["follow"] = (float(follow[0]), float(follow[1]))
    return out or None


def direction_gesture(direct):
    """(gesture, size) a direction's feeling makes, or None: the one named in its place (made as asked, whatever the
    level), else the feeling's own as a sentence of that feeling and level makes it (a flinch a small one when the
    feeling is a little weaker: GESTURE_SMALL; a hop of joy, were a recipe to have one, the smaller one: JOY_HOP)."""
    if not direct["feel"]:
        return None
    top, level = direct["feel"]
    named = direct["parts"].get("gesture")
    if named is not None:
        return None if named == "none" else (named, 1.0)
    own = recipe(*SPLIT[top]).get("gesture")
    if own and level >= own[1]:
        return own[0], JOY_HOP if own[0] == "hop" and top == "joy" else 1.0
    if own and own[0] in GESTURE_SMALL and level >= GESTURE_SMALL_FROM:
        return own[0], GESTURE_SMALL_SIZE
    return None


def direction_span(direct, t, line_no, toward=None):
    """When a direction (clean_direction) laid from t is acted: {"on": s its feeling is on (None: it has none),
    "stops": [(x, y, s the eyes come to it, s they leave it)], "stop": s it is held to, "end": s the avatar is at rest
    again, looking ahead, "next": s the next line may start}. From the direction, where it starts and its line's
    number alone (its random order and its stays' lengths are drawn from those), so both avatars of a chat time it
    the same and a plan made again is the same; `toward`: the gaze x of the other avatar (DIRECT_OTHER), which
    changes no time.

    The eyes go first, from t; a feeling is on EASE_IN later and held from then. With no hold given: as long as a
    message of emoji alone holds its face, or as one round of the places takes, whichever is longer. A gesture whose
    effects take the place of face parts (dizzy spirals: GESTURE_HIDES) keeps the face till they are gone, whatever
    the hold: the rest face's lids came down over them. The next line starts with room for its face to come in from
    rest (its lead and its ease), as a script's first line does."""
    what = json.dumps({k: v for k, v in direct.items() if k != "open"}, sort_keys=True, ensure_ascii=False)
    rng = random.Random(int(hashlib.sha1(f"{line_no}:direct:{what}".encode()).hexdigest()[:8], 16))
    feel, gaze = direct["feel"], direct["gaze"]
    on = t + EASE_IN if feel else None
    held_from = on if feel else t

    def round_of(last):  # the places of one round, with how long each is stayed on
        places = list(gaze["to"])
        if gaze["order"] == "random":
            rng.shuffle(places)
            if last is not None and len(places) > 1 and places[0] == last:
                places.append(places.pop(0))  # (never the place just left)
        return [(p, gaze["each"] * (rng.uniform(*DIRECT_VARY) if gaze["natural"] else 1.0)) for p in places]

    head, at = [], t  # [(nod | shake | bow | tilt, the side a tilt goes to, s it starts)]: one after another
    for name in direct["head"] or ():
        kind = name.split("_")[0]
        side = {"tilt_left": -1, "tilt_right": 1}.get(name) or (rng.choice((-1, 1)) if kind == "tilt" else 0)
        head.append((kind, side, at))
        at += DIRECT_HEAD_LENGTHS[kind] + DIRECT_HEAD_GAP
    moved = at - DIRECT_HEAD_GAP - t if head else 0.0
    first = round_of(None) if gaze else []
    once, was = 0.0, None
    for p, stay in first:  # (how long one round takes: a place listed twice in a row is not moved to again)
        once += (DIRECT_SHIFT if was is None or was != p else 0.0) + stay
        was = p
    hold = direct["hold"] if direct["hold"] is not None else \
        max(EMOJI_HOLD if feel else 0.0, t + once - held_from, t + moved - held_from)
    stop = held_from + hold
    move = direction_gesture(direct)
    if move and move[0] in GESTURE_HIDES:  # (made from on - GESTURE_LEAD: its cover ends 0.1 s after its face span)
        stop = max(stop, on - GESTURE_LEAD + gesture_motion(move[0]).face_span[1] / FPS + 0.1)
    stops, at, was, todo = [], t, None, first
    while todo:
        for p, stay in todo:
            arrive = at + (DIRECT_SHIFT if was is None or was != p else 0.0)
            if arrive >= stop - 1e-9:
                todo = None
                break
            x, y = (toward or 0.0, 0.0) if p == DIRECT_OTHER else DIRECT_LOOKS[p] if isinstance(p, str) else p
            stops.append((x, y, arrive, min(arrive + stay, stop)))
            at, was = stops[-1][3], p
        else:
            todo = round_of(was) if gaze["repeat"] else None
    end = stop + (EASE_IN if feel else DIRECT_SHIFT)
    return {"on": on, "stops": stops, "head": head, "stop": stop, "end": end, "next": end + LEAD + EASE_IN + 0.1}


def emoji_feeling(text):
    """(face, act, intensity) of the emoji of a text (the one written most, the first of those), or None."""
    found = [ch for ch in text if ch in EMOJI]
    if not found:
        return None
    best = max(dict.fromkeys(found), key=found.count)
    face, act, lv = EMOJI[best]
    return face, act, EMOJI_LEVELS[3 if found.count(best) >= 3 else lv]


def sentences_of(text):
    """The spoken sentences of a line, as the actor splits them (a classifier numbers them the same way)."""
    return [s.text + s.end for s in parse_line(text)]


def parse_line(text, emotion=None, intensity=None, beats=None, hidden=None):
    """[Sentence] of a line: split at . ? ! … ~ and line breaks; tags taken out.
    A tag sets the emotion of its sentence and after, until the next emotion tag.
    beats: a classifier's sentence by sentence [{"emotion", "intensity", "cue"} or None] (a sentence without one
    keeps the one before), under the tags written in the text; hidden: {"emotion", "n"}, a feeling the n-th
    (0-based) sentence holds back ([속마음:...])."""
    out, current_tags, saids = [], [], []
    forced = (as_mix(emotion), intensity if intensity is not None else 0.7) if emotion else None
    tagged = False
    # tags first (a "." inside "[슬픔 0.5]" does not end a sentence): each piece carries the tags before it
    pieces, pending = [], []
    for k, chunk in enumerate(TAG.split(text)):
        if k % 2:
            pending.append(chunk)
            continue
        for piece in re.findall(r"[^.?!…~\n。．！？]+[.?!…~\n。．！？]*|[.?!…~\n。．！？]+", shield(chunk)):
            pieces.append((pending, unshield(piece)))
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
        m = re.match(r"(.*?)([.?!…~\n。．！？]*)$", shield(spoken), re.S)
        body, end = unshield(m.group(1).strip()), m.group(2).translate(WIDE_ENDS)
        if not re.search(r"[\w가-힣]", body):
            continue
        mix, level = forced if forced else classify(spoken)
        bland = (not tagged and level <= PLAIN_MAX and max(mix, key=mix.get) in PLAIN_FACES) if forced else plain(spoken)
        felt = emoji_feeling(spoken) if bland and not forced else None  # (the rules found no feeling: its emoji's)
        if felt and felt[1] != "nod":
            mix, level, bland = {JOIN.get(felt[:2]) or JOIN[felt[0], "none"]: 1.0}, felt[2], False
        said = None if forced else interjection_feeling(spoken)  # (an interjection: its listed feeling, the rules')
        if said:
            mix, level, bland = {JOIN.get(said[:2]) or JOIN[said[0], "none"]: 1.0}, said[2], False
        out.append(Sentence(body, end, mix, level, current_tags, tagged=tagged, plain=bland))
        saids.append(said)
        current_tags = []
    if out and all(saids):  # a line of interjections alone: as listed, over a classifier, whatever was said before.
        # With other words the model reads them together ("wow. so much faith in me" is not surprised)
        for s, said in zip(out, saids):
            s.face, s.act, s.sure, s.interjection = said[0], said[1], 1.0, True
    if out:  # tags after the last words ("비밀이야. [윙크]") go with the last sentence
        out[-1].tags += current_tags + [t for t in pending if t.replace(":", " ").split()[0] not in TAG_EMOTIONS]
    beat = None
    for k, s in enumerate(out):  # the classifier's, sentence by sentence
        own = beats[k] if beats and k < len(beats) and beats[k] else None
        beat = own or beat
        if not beat:
            continue
        if not s.tagged and not s.interjection and beat.get("emotion"):
            s.emotion, s.intensity = as_mix(beat["emotion"]), beat.get("intensity", 0.7)
            s.plain = max(s.emotion, key=s.emotion.get) in PLAIN_FACES and s.intensity <= PLAIN_MAX
            if beat.get("face") in RECIPES["faces"]:
                s.face, s.act, s.sure = beat["face"], beat.get("act") or "none", beat.get("sure")
            if own and own.get("hold"):  # held in: the face low (HOLD_FACE), its marks and gestures left out
                s.hold, s.intensity = True, max(PLAIN_MAX, s.intensity * HOLD_FACE)
        # (a cue is its sentence's own: not carried on; an interjection's feeling is the list's, the model's gesture
        # for what it read there is not taken)
        cue = None if s.interjection else CUE_TAGS.get((own or {}).get("cue"))
        if cue and cue not in s.tags:
            s.tags.append(cue)
    if hidden and hidden.get("emotion") in LABELS and 0 <= hidden.get("n", -1) < len(out):
        s = out[hidden["n"]]
        if not any(t.startswith("속마음") for t in s.tags):
            s.tags.append(f"속마음:{LABELS[hidden['emotion']]}")
    return out


def syllable_chars(text):
    """Indices of the characters syllable_mouths gives a syllable, in its order."""
    laughed, links = laugh_chars(text), link_chars(text)
    return [i for i, ch in enumerate(text) if ch not in "," and i not in links
            and (i in laughed or jamo(ch) or ch.lower() in LATIN_MOUTH)]


def laugh_chars(text):
    """Indices of the characters laughed, not said (LAUGH_RUN: 하하, 히히히, 푸하하, ㅋㅋ, ㅎㅎ...)."""
    return {i for m in LAUGH_RUN.finditer(text) for i in range(m.start(), m.end())}


def syllable_mouths(text, t0, rate=SYLLABLE):
    """[(t0, t1, mouth pose)] of the text said from t0, and the end time. Commas pause. A laugh's syllables
    (laugh_chars) are bursts of their own, LAUGH_BEAT long at least, wide open, marked LAUGH in their pose;
    a typed ㅋ or ㅎ too (a giggle)."""
    out, t = [], t0
    laughed, links = laugh_chars(text), link_chars(text)
    for i, ch in enumerate(text):
        if i in links:  # (a link is shown, not said)
            continue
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
    #   "acted": [{"emotion", "intensity", "glance", "gesture", "mark", "effects", "tags", "face", "act", "recipe": the recipe matched (matched)}]: each sentence as acted, after the budget}]
    lines: list = field(default_factory=list)
    marks: list = field(default_factory=list)  # [(start s, mark name)]: comic marks (MARK_CLIPS)
    alive: list = field(default_factory=list)  # [(channel, amplitude, periods, phases, lifted)]: ALIVE drifts
    gesture_sizes: dict = field(default_factory=dict)  # {index in gestures: x how far it moves} (a small one: < 1)
    effects: list = field(default_factory=list)  # [(start s, end s, effect name)]: eye and face effects (EFFECT_FEELINGS)
    gains: dict = None  # clean_gains: larger looks and moves of the head, for the studio to compare (None: as acted)
    wholes: dict = field(default_factory=dict)  # {index in gestures: s the next face comes on, or None}: the emotion
    # motions played whole, their face over the acting's (whole_face) till then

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
        for start, end, name in self.effects:  # the effects: their fullest stretch looping while they are on
            m, parts, _, hide, a, b = effect_clip(name)
            k0 = int(round(start * fps))
            for k in range(max(0, k0), min(frames, int(round(end * fps)) + 1)):
                w = min(1.0, (k / fps - start) / EFFECT_EASE, (end - k / fps) / EFFECT_EASE)
                w = (1.0 if w >= 0.5 else 0.0) if name in EFFECT_SWAPS else max(0.0, w)
                if not w:
                    continue
                f = a + (k - k0) % (b - a + 1)
                shown = out[k].setdefault(OPACITY, {})
                for part in parts:
                    if part in m.opacity:
                        shown[part] = max(shown.get(part, 0.0), w * float(m.opacity[part].value(f)))
                    bm = m.bones.get(part)
                    if bm:
                        add(k, part, t=list(bm.translate.value(f)) if bm.translate else (0.0, 0.0),
                            r=float(bm.rotate.value(f)) if bm.rotate else 0.0,
                            s=list(bm.scale.value(f)) if bm.scale else (100.0, 100.0))
                for part in hide:
                    if part in m.opacity:
                        hidden = out[k].setdefault(HIDDEN, {})
                        hidden[part] = min(hidden.get(part, 100.0), float(m.opacity[part].value(f)))
        for i, (start, name) in enumerate(self.gestures):
            m = motion_types.variant(gesture_motion(name), motion_type)
            k0 = int(round(start * fps))
            size, skip = self.gesture_sizes.get(i, 1.0), GESTURE_SKIP.get(name, set())
            for bone, bm in m.bones.items():
                if not (GESTURE_BONE.match(bone) or GESTURE_EFFECT.match(bone)) or bone in skip:
                    continue
                for f in range(m.frames + 1):
                    if 0 <= k0 + f < frames:
                        t = list(bm.translate.value(f)) if bm.translate else (0.0, 0.0)
                        s = list(bm.scale.value(f)) if bm.scale else (100.0, 100.0)
                        add(k0 + f, bone, t=[v * size for v in t],
                            r=(float(bm.rotate.value(f)) if bm.rotate else 0.0) * size,
                            s=[100 + (v - 100) * size for v in s])
            for part, track in m.opacity.items():  # the effects' parts (the confetti) show as in the motion
                if part in skip:
                    continue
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
        for i, until in self.wholes.items():  # a motion whole: its head, eyes and ears move as it moves them, from its
            start, name = self.gestures[i]     # rest, over the acting's (whole_weight)
            face = whole_face(name, motion_type)
            if face is None:
                continue
            k0, ease = int(round(start * fps)), whole_ease(fps)
            end = None if until is None else until * fps - k0
            for bone, bm in face["bones"].items():
                t0 = list(bm.translate.value(0)) if bm.translate else (0.0, 0.0)
                r0 = float(bm.rotate.value(0)) if bm.rotate else 0.0
                s0 = list(bm.scale.value(0)) if bm.scale else (100.0, 100.0)
                for k in range(max(k0, 0), frames):
                    w = whole_weight(k - k0, face["span"], ease, end)
                    if w == 0.0:
                        continue
                    f = min(k - k0, face["frames"])
                    tv = list(bm.translate.value(f)) if bm.translate else (0.0, 0.0)
                    sv = list(bm.scale.value(f)) if bm.scale else (100.0, 100.0)
                    add(k, bone, t=[(v - v0) * w for v, v0 in zip(tv, t0)],
                        r=((float(bm.rotate.value(f)) if bm.rotate else 0.0) - r0) * w,
                        s=[100 * (1 + (v / v0 - 1) * w) for v, v0 in zip(sv, s0)])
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
                    # the skin's color is the held face's, as the cheeks take it (fc.SKIN): what the accents pass over
                    # the face (a hidden feeling, a gesture's face) leaves it as it is
                    key = f"{ch}@{fc.SKIN}"
                    held = curves.value(ch, t - REGION_LAG["cheeks"]) if name == "emotion" else 0.0
                    pose[key] = pose.get(key, 0.0) + held
                pose[ch] = pose.get(ch, 0.0) + curves.value(ch, t)
        # alive: the face held still drifts a very little (the head, the brows, the mouth's lean, the pupils),
        # slowly, never quite the same twice; none at the ends, so the acting starts and ends at rest
        ends = max(0.0, min(1.0, t / ALIVE_EASE, (self.duration - t) / ALIVE_EASE))
        for ch, amp, periods, phases, lifted in self.alive:
            wave = sum(math.sin(2 * math.pi * t / p + f) for p, f in zip(periods, phases)) / len(periods)
            v = amp * ends * ((1 + wave) / 2 if lifted else wave)
            if v:
                pose[ch] = pose.get(ch, 0.0) + v
        # the studio's comparison (clean_gains; none by default): the looks the actor lays (a glance, the eyes on the
        # other avatar, a direction's places: not the small darts) larger, the head's own moves larger, the head
        # following the eyes farther
        gains = self.gains or {}
        wide, big, follow = gains.get("gaze", 1.0), gains.get("head", 1.0), gains.get("follow", HEAD_FOLLOW)
        if wide != 1.0:
            for ch in ("gaze_x", "gaze_y"):
                pose[ch] = pose.get(ch, 0.0) + (wide - 1.0) * sum(self.layers[n].value(ch, t) for n in ("gaze", "look"))
        if big != 1.0:
            for ch in ("head_turn", "head_tilt", "head_nod", "head_pitch"):
                pose[ch] = pose.get(ch, 0.0) + (big - 1.0) * self.layers["head"].value(ch, t)
        # the face follows the eyes a moment later: the head turns and bows a little after them, the
        # upper lids come down with a look down and open with a look up
        looked = lambda ch, at, darts=True: sum(  # noqa: E731
            self.layers[n].value(ch, at) * (1.0 if n == "saccade" else wide) for n in ("gaze", "look", "saccade")
            if darts or n != "saccade")
        gy = looked("gaze_y", t - GAZE_FOLLOW_LAG)  # (the lids after every move of the eyes, the small darts too)
        # (the head over a moment, FOLLOW_SAMPLES, after the looks: not the small darts. Bowed as far as the rig tab's,
        # it went on nodding to them, and was not at rest when a wait was over)
        hx, hy = (sum(looked(ch, t - GAZE_FOLLOW_LAG - j * FOLLOW_STEP, False) for j in range(FOLLOW_SAMPLES)) / FOLLOW_SAMPLES
                  for ch in ("gaze_x", "gaze_y"))
        for ch, v in (("head_turn", follow[0] * hx), ("head_pitch", follow[1] * hy),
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
# a nod's two dips (× NOD_GAIN on head_pitch). A little slower than they were as head_nod (0.9 s): bowed as far, the
# face moved more than 0.2 a frame (with the head following the eyes besides: 1.1 s was not enough)
NOD = [(0.0, 0.0), (0.3, 0.65), (0.57, 0.1), (0.84, 0.5), (1.2, 0.0)]
# an answer's first word says yes or no with the head as well: a nod, a shake (unless a tag already says it)
YES_WORDS = {"응", "응응", "네", "넵", "예", "맞아", "맞아요", "맞지", "그럼", "그럼요", "물론", "물론이지", "당연하지"}
NO_WORDS = {"아니", "아니야", "아니요", "아뇨", "아냐", "안돼", "싫어"}
# a bow (as the thanks motion's): the head bows (head_pitch) and comes up, a blink with it; slower than the motion's so the face
# moves no more than 0.2 a frame. A line beginning with thanks or sorry bows (BOW_WORDS: the first word's start)
BOW = [(0.0, 0.0), (0.4, 1.2), (0.65, 1.2), (1.2, 0.0)]
BOW_WORDS = ("고마", "고맙", "감사", "미안", "죄송")
HEAD_TAGS = ("끄덕", "도리도리", "꾸벅")  # tags moving the head that an answer's own nod, shake or bow gives way to
# a nod (and the chin lifted: below 0) bows the head in its outline (head_pitch, as motions.nod does and the rig tab's
# head stick), NOD_GAIN as far as its keys say. Moved down whole (head_nod: 1.2 px at a sentence's close) a nod was not
# seen, and nor were the ways a sentence closes (VARY_END). The head's bob on a glad voice, a laugh's toss and the
# drifts stay moves of the whole head
NOD_GAIN = 1.5


def grown(keys):
    """A small move of the head's keys HEAD_GAIN as far, HEAD_MAX at most."""
    peak = max(abs(v) for _, v in keys)
    k = min(HEAD_GAIN, HEAD_MAX / peak) if peak else HEAD_GAIN
    return [(a, v * k) for a, v in keys]


def bowing(head, a, b):
    """Is a move of the head laid already bowing it (head_pitch) between a and b s?"""
    return any(on[0][0] < b and a < on[-1][0] for on in head.pulses.get("head_pitch", []))


def nod_head(head, at, keys, small=False):
    """A nod at `at` (keys: (s, how far), below 0 the chin up), on the head layer; `small`: one of the actor's own small
    moves (grown), made only while no other bows the head: one at a time (a feeling's nod coming on and a lift on the
    first word, grown, added up to more than 0.2 a frame)."""
    keys = [(a, v * NOD_GAIN) for a, v in keys]
    if small:
        if bowing(head, at + keys[0][0], at + keys[-1][0]):
            return
        keys = grown(keys)
    head.pulse("head_pitch", at, keys)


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
            nod_head(head, s.start, NOD)
        elif word in NO_WORDS:
            shake_head(head, s.start)
        elif word.startswith(BOW_WORDS):
            bow_head(head, s.start, gaze_shifts)
    for tag in s.tags:
        name, *arg = tag.replace(":", " ").split()
        if name == "윙크":  # at the end of the sentence
            wink(accent, head, s.stop, 0.55)
        elif name == "끄덕":
            nod_head(head, s.start, NOD)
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


def bowed_until(s, answer):
    """When the head's own nod or bow at a sentence's start is over (direct: the first word of an answer, a 끄덕 or 꾸벅
    tag), or None: the sentence's close does not nod over it (both bow the head, head_pitch: added, the face jumped)."""
    ends = []
    if answer:
        word = first_word(s.text)
        ends += [NOD[-1][0]] if word in YES_WORDS else [BOW[-1][0]] if word.startswith(BOW_WORDS) else []
    for tag in s.tags:
        name = tag.replace(":", " ").split()[0]
        ends += [NOD[-1][0]] if name == "끄덕" else [BOW[-1][0]] if name == "꾸벅" else []
    return s.start + max(ends) if ends else None


def shake_head(head, at):
    """A head shake from `at` (SHAKE): the head turns from side to side, tipping a little with each swing."""
    head.pulse("head_turn", at, SHAKE)
    head.pulse("head_tilt", at, [(t, SHAKE_TIP * v) for t, v in SHAKE])


# a question is asked with the face, as the "?" is read, and held until an answer may come: how it is asked by its
# words, else by its feeling (QUESTION_WORDS, QUESTION_FEELS). The face rises over the last words to the "?" and
# stays through the pause (QUESTION_HOLD, the line's last question: the other's answer starts in it; a question with
# more words after it, until they start). Before, a tilt and raised brows came and went in 0.8 s whatever was asked
QUESTION_WORDS = {"surprise": ("진짜?", "정말?", "헐", "대박"),
                  "challenge": ("말이 돼", "뭐라고", "장난해", "제정신", "그걸 왜", "왜 그랬", "어떻게 그럴"),
                  "plead": ("괜찮아?", "괜찮겠", "될까", "줄래", "줄 수 있", "해도 돼", "안 될까", "싫어?", "미워?",
                            "좋아해?")}
QUESTION_FEELS = {"worry": "plead", "fear": "plead", "sad": "plead", "shy": "plead", "sorry": "plead", "love": "plead",
                  "touched": "plead", "pain": "plead", "angry": "challenge", "unamused": "challenge", "doubt": "challenge",
                  "sulky": "challenge", "disgust": "challenge", "surprise": "surprise"}
# (the face's channels, the head's: tilt, pitch (+: bowed), nod (-: up), the eyes' y (-: up), the body's lean)
QUESTION_FACES = {"curious": ({"brow_raise": 0.5, "eyes_wide": 0.2}, 0.6, 0.0, 0.0, 0.0, 0.5),
                  # asking from under: worried brows, the head down a little and the eyes up, lips pressed after
                  "plead": ({"brow_sad": 0.55}, 0.35, 0.25, 0.0, -0.15, 0.3),
                  "challenge": ({"brow_low": 0.35, "lid_heavy": 0.3}, 0.0, -0.35, 0.0, 0.0, -0.4),
                  "surprise": ({"brow_raise": 0.8, "eyes_wide": 0.45}, 0.0, 0.0, -0.25, 0.0, -0.4)}
QUESTION_RISE = 0.45  # s the face takes to rise to the "?"
QUESTION_HOLD = 1.2   # s it is held after the line's last question
QUESTION_FALL = 0.45  # s it takes to let go


def question_kind(s):
    """How a question is asked: "curious", "plead", "challenge" or "surprise" (QUESTION_WORDS, QUESTION_FEELS)."""
    if "!" in s.end:
        return "surprise"
    said = s.text + s.end
    for kind, words in QUESTION_WORDS.items():
        if any(w in said for w in words):
            return kind
    return QUESTION_FEELS.get(max(s.emotion, key=s.emotion.get), "curious")


def ask(s, kind, until, rng, h, accent, head, look, body):
    """Act a question from its last words to `until` (then let go): the face, the head, the eyes and the body."""
    face, tilt, pitch, nod, eyes_y, lean = QUESTION_FACES[kind]
    t0 = s.stop - QUESTION_RISE  # (from before a short question's words: risen over its few frames, it jumped)
    held = [(0.0, 0.0), (s.stop - t0 + 0.05, 1.0), (until - t0, 1.0), (until - t0 + QUESTION_FALL, 0.0)]
    for ch, v in face.items():
        accent.pulse(ch, t0, [(dt, v * k) for dt, k in held])
    if kind == "plead":  # the words said, the lips press (not while saying them)
        accent.pulse("press_lips", s.stop, [(0.0, 0.0), (0.2, 0.2), (until - s.stop, 0.2), (until - s.stop + QUESTION_FALL, 0.0)])
    side = rng.choice((-1, 1))
    for ch, v in (("head_tilt", tilt * side * h), ("head_pitch", pitch * h), ("head_nod", nod * h)):
        if v:
            head.pulse(ch, t0, [(dt, v * k) for dt, k in held])
    if eyes_y:
        look.pulse("gaze_y", t0, [(dt, eyes_y * k) for dt, k in held])
    if lean:
        body.pulse("lean", t0, [(dt, lean * k) for dt, k in held])


# the eyes while speaking: a feeling that looks away (shy, sorry, sad, scared, sulky: Behavior.look_to) says its words
# looking down or aside and comes back to the listener for the last of them (a confession to the floor, then the eyes
# up on "괜찮아?"). Before, the eyes left only between sentences: the words themselves were all said eye to eye
SPEAK_AWAY_FROM = 0.5   # the least look_away that does
SPEAK_AWAY_SIZE = 0.7   # x its look_to
SPEAK_AWAY_MIN = 0.9    # s a sentence takes at least
SPEAK_BACK = 0.35       # s before its end the eyes are back


# what a feeling does besides its face, as it comes on at ACCENT_FROM or more (once: a feeling held does not repeat
# it): half the sentences of everyday talk wore a feeling with no mark and four in five one with no gesture of its
# own, so the commonest feelings (glad, looking forward, teasing, sad, shy) moved only the face. From what there is:
# joy bobs the body twice (at its strongest a small hop: GESTURE_FEELINGS), expect glows on the chest (MARKS:
# heartbeat), tease winks as its words end, sadness bows the head while it speaks, shyness turns the head a little
# away and flushes
# ...and the rest alike: love tilts the head and flushes a little (a touched one's eyes well up with its face), pride lifts the chin,
# an awkward one tilts the head and glances aside, a worried one glances aside, a sulky one turns away, a tired head
# droops, an unamused one tilts
ACCENT_FROM = 0.65
JOY_BOB = 0.8     # x the laugh's bounce (LAUGH_BOUNCE)
# held while the sentence is said: feel -> [(layer, channel, value, to a side at random)]
ACCENT_HELD = {feel: [tuple(h) for h in parts] for feel, parts in by_emotion("held").items()}
SAD_BOW = ACCENT_HELD["sad"][0][2]                                  # head_pitch
SHY_TURN, SHY_BLUSH = (h[2] for h in ACCENT_HELD["shy"])           # head_turn, to a side at random; blush
ACCENT_GLANCE = by_emotion("glance")  # a glance aside as it starts (unless it speaks looking away: SPEAK_AWAY)
# the same gesture, the same mark: not again for a while (a rule's; a tag's is asked for). "고백" four lines running put
# the hand on the chest four times, every angry line popped a vein
GESTURE_REST = 15.0
MARK_REST = 10.0
# the emotion motion whole (a recipe's "motion": its body as a gesture, its mark with it): a short sentence that says
# just this ("고마워!", "졸려…", "헐"), anywhere in a line, strongly, the model sure of it (format v4: WHOLE_MIN_P);
# without its sureness (the rules, the older formats), one with the feeling's word in it. Once a line, as any
# gesture. The motion outlasts the words and plays to its end; the same one rests like any gesture. (Only a line of
# one sentence, it opened on 41 sentences of the evaluation set's 1,531; any short sentence: 324)
# a message shown all at once (a script's "at_once": its text is on the screen whole, not said as it comes): three
# drama lines sent as one took 17 s to act sentence by sentence, the confession's heart 11 s in, the text long read.
# One that would take longer than AT_ONCE_SPAN is acted in short, within it: its strongest sentence (the marks and
# gestures are its), its last (the face the talk is left on: a question asks), and its first if that feels another
# way (the turn of the feeling shows); each said for its share of the time at most (the mouth says its start), the
# rest skipped. With the rest face after it: about 5 s. A shorter message is acted as it is said
AT_ONCE_SPAN = 3.9    # s from the line's start to its last word (with the face back at rest after: 5 to 6 s)
AT_ONCE_PAUSE = 0.3   # s between its sentences
AT_ONCE_SAID = 0.15   # a sentence that says its feeling in a word ("좋아해요", "걱정돼") counts this much stronger
# a quiet peak (a recipe's "quiet": sad, love, touched, shy, worried, resigned): the strongest line of a scene is as
# often its quietest ("내 생일은 어제야.", "많이 좋아해요.": of 34 monologues' peaks a third burst out, the rest are
# confessions, things held in, breaking down). The line's strongest sentence, at its fullest (QUIET_FROM) or turned to
# ("근데", "사실", after a "…"): no mark and no gesture of the feeling; a pause before it, the eyes down and then on
# the listener and kept there, said slowly, the face held a little after. The effects stay (the welling eyes)
# a feeling held in (the acting model's "hold": said flatly over it, "됐어, 괜찮아."): its face at HOLD_FACE of its
# level (so under the marks', gestures' and effects' levels), no mark on its word, no motion whole, and the eyes down
# and aside while it is said, back for the last words
HOLD_FACE = 0.6
HOLD_LOOK = (0.35, 0.3)
QUIET_FROM = 0.95
QUIET_PAUSE = 0.5     # s before it
QUIET_SLOW = 1.15     # x as long a syllable
QUIET_HOLD = 0.3      # s more after it
TURN_WORDS = ("근데", "그런데", "사실", "솔직히", "그래도", "실은")
# a bitter smile: a laugh over a face that is not glad ("망했다 ㅋㅋ", a sad face with the act of laughing: a recipe's
# "bitter_faces"). The face stays, the mouth smiles to one side, the body bobs once and small; the laugh's own
# "^ ^" eyes, tossed head and bounces are left out. The smile to one side comes as the laugh does (its first burst: ㅎㅎ,
# 하하; the end of the words for the act of laughing alone) and lasts as long as the laugh, BITTER_HOLD s at least: held
# through every word of the sentence it crooked the mouth of a worried comfort ("푹 자렴 ㅎㅎ") from its first word
BITTER_SMILE = (("smile_L", 0.45), ("smirk", 0.3))
BITTER_BOB = 0.4
BITTER_HOLD = 0.6
WHOLE_MAX = 8        # syllables at most
WHOLE_MIN_P = 0.9    # the model's sureness of the face and act (a short sentence anywhere in a line: 93% of 324
# sentences of the evaluation set wore the right face from 0.9, 90% of 411 from 0.8; docs/judgment-design.md §6-1)
# ...and its face as the motion moves it (whole_face): the motion's head, eyes, pupils and ears (WHOLE_FACE_BONES: their
# moves added to the acting's, as a gesture's arms) and its shapes and the parts it shows but the mouth's
# (WHOLE_FACE_SKIP: the words keep it) and its marks' and effects' (their own clips play them) over the acting's, in
# over WHOLE_EASE before its face span and out after it, or as the next face comes on. The body alone showed nothing
# of most motions and the face held one frame of them: a dizzy head's wobble, a tired nod-off, a surprised face's
# pupils (docs/judgment-design.md §5). The motions it is done for so far (WHOLE_FACE_MOTIONS: a few first, the rest
# once they are seen to look right)
WHOLE_EASE = 0.2
WHOLE_FACE_MOTIONS = ("dizzy", "surprised", "tired")
WHOLE_FACE_BONES = ("acc_ear_L", "acc_ear_R", "eyes", "head", "headitem", "pupils")
WHOLE_FACE_SKIP = ("mouth", "teeth", "tongue")
# a motion this big is played whole only this strong: the arms thrown up for "헐", "엥?", "아!" said with a surprise of
# 0.7 was too much (docs/acting-judgment.md); below it the face alone says it
WHOLE_FROM = {"surprised": 1.0}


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
    look.pulse("gaze_y", at, [(0.0, 0.0), (0.1, 0.3 * GAZE_GAIN), (0.3, 0.3 * GAZE_GAIN), (0.45, 0.0)])  # (small: GAZE_GAIN)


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
GLANCE = [(0.0, 0.0), (0.15, 0.5), (0.3, 0.5), (0.45, 0.0)]  # x the passing feeling's weights
# (up in 0.15 s, as the take: a strong one up in 0.12 s jumped 0.2 in a frame)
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
    "firm": Behavior(blink_every=(5.0, 8.0), dart_every=(1.2, 2.4), dart_size=0.4, look_away=0.05, speed=0.95,
                     pause=1.1, head=0.8, lean=0.2),
    "resigned": Behavior(blink_every=(3.0, 5.0), blink_len=1.5, dart_every=(1.2, 2.4), dart_size=0.5, look_away=0.6,
                         look_to=(0.4, 0.35), speed=0.85, mouth=0.75, pause=1.3, head=0.6, breath=4.0,
                         breath_depth=1.8, lean=-0.3),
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
    # hurting: squeezed blinks, the eyes down and aside, words pushed out slower, a shudder, drawing in
    "pain": Behavior(blink_every=(1.2, 2.2), blink_len=1.6, dart_every=(0.8, 1.6), dart_size=0.6, look_away=0.6,
                     look_to=(0.3, 0.45), speed=0.85, mouth=0.8, pause=1.3, head=0.7, tremble=0.04, breath=1.6,
                     breath_depth=1.4, lean=-0.5),
    # yuck: the eyes off the thing and away, drawing back, quick clipped words
    "disgust": Behavior(blink_every=(2.0, 3.5), dart_every=(0.8, 1.6), dart_size=0.5, look_away=0.7,
                        look_to=(0.6, 0.05), speed=1.0, mouth=0.85, head=0.9, lean=-0.7),
    # 😅: blinking often, the eyes slipping aside, a little quicker, drawing back a little
    "awkward": Behavior(blink_every=(1.5, 3.0), look_away=0.6, look_to=(0.5, 0.2), speed=1.05, head=0.9, lean=-0.2),
    # phew: slow soft blinks, a long slow breath, speaking a little slower
    "relief": Behavior(blink_every=(3.0, 5.0), blink_len=1.4, look_away=0.2, speed=0.9, pause=1.2, head=0.8,
                       breath=3.6, breath_depth=1.6),
    # aha: lively, the eyes on the one talking, the head up and nodding, leaning in
    "realize": Behavior(blink_every=(3.5, 6.0), look_away=0.1, speed=1.1, mouth=1.1, head=1.2, lean=0.3),
}
# where each face's eyes go comes from its recipe (a face's "gaze": every face has one, on the listener or away)
for _face, _parts in RECIPES["faces"].items():
    _gaze = _parts["gaze"]
    if JOIN[_face, "none"] not in BEHAVIORS:  # (dizzy: the neutral's rhythm, its eyes are the spirals)
        continue
    BEHAVIORS[JOIN[_face, "none"]] = replace(BEHAVIORS[JOIN[_face, "none"]],
                                             look_to=tuple(_gaze["to"]) if _gaze["to"] else None,
                                             look_away=_gaze["away"])

# how the listener takes what the speaker feels: (its own feeling, x the weight). A feeling it shares a little (glad,
# shy, in love, teasing along); sadness and fear it worries over; a state it does not catch: sleepy, bored or dizzy
# talk and anger and sulking concern it a little, a question in thought makes it curious (the listener had yawned
# along, lolled and glared back)
LISTEN_AS = {"sad": ("worry", 1.0), "fear": ("worry", 1.0), "laugh": ("joy", 1.0), "think": ("curious", 1.0),
             "tired": ("worry", 0.6), "bored": ("worry", 0.6), "dizzy": ("worry", 0.6), "angry": ("worry", 0.8),
             "sulky": ("worry", 0.6)}

# the mood of a conversation: what each one has felt lately, lingering from sentence to sentence (MOOD_KEEP), worn by
# a sentence with no feeling of its own (Sentence.plain) instead of a calm face, and under every feeling in the eyes',
# the head's and the breath's rhythm (behavior's `under`). What it hears counts too, as the listener takes it
# (LISTEN_AS). A confession said mostly in plain words was acted calm from end to end (a line had its own face or none)
MOOD_SHARE = 0.6        # of a sentence's feeling that stays as mood
MOOD_HEARD = 0.5        # x for the feelings heard
MOOD_KEEP = 0.7         # of the mood kept from one sentence (or line heard) to the next
MOOD_MIN = 0.2          # the least mood a plain sentence wears
MOOD_FACE = (0.3, 0.55)  # the intensity a mood is worn at (a plain sentence stays mild: no mark, no gesture)
MOOD_UNDER = 0.5        # x the mood's weights under a feeling's behavior


def mood_step(mood, mix=None, intensity=0.0, k=1.0):
    """The mood after a sentence felt (mix at intensity, x k; None: a plain one, the mood only fading)."""
    out = {e: v * MOOD_KEEP for e, v in mood.items() if v * MOOD_KEEP >= 0.02}
    for e, w in (mix or {}).items():
        if e not in ("calm", "neutral"):
            out[e] = round(max(out.get(e, 0.0), MOOD_SHARE * k * w * intensity), 4)
    return out


def mood_worn(mood):
    """(mix, intensity) of a mood as a plain sentence wears it (its two strongest feelings), or None if too faint."""
    if sum(mood.values()) < MOOD_MIN:
        return None
    top = sorted(mood.items(), key=lambda kv: (-kv[1], kv[0]))[:2]
    total = sum(v for _, v in top)
    mix = as_mix({e: v / total for e, v in top if v / total >= 0.3})
    return mix, min(MOOD_FACE[1], max(MOOD_FACE[0], total))


def heard_as(mix):
    """{feeling: weight} a listener takes a mix as (LISTEN_AS)."""
    out = {}
    for e, w in mix.items():
        as_, k = LISTEN_AS.get(e, (e, 1.0))
        out[as_] = out.get(as_, 0.0) + w * k
    return out


MOOD_RULED = 0.5  # x the word rules' feeling of a sentence a classifier found plain: a little of it lingers as mood
# (the face stays the classifier's: the rules found feelings it had not, "좋아하는 음식이 뭐야?" glad)


def felt_step(mood, s):
    """The mood after a sentence said: its feeling; a plain one's words by the rules, a little (MOOD_RULED)."""
    if not s.plain:
        return mood_step(mood, s.emotion, s.intensity)
    said = s.text + s.end
    return mood_step(mood) if plain(said) else mood_step(mood, *classify(said), MOOD_RULED)


def heard_of(sentences):
    """(mix, intensity) a listener takes from a line: its last feeling (by the rules, a little: MOOD_RULED), or None."""
    for s in reversed(sentences):
        if not s.plain:
            return heard_as(s.emotion), s.intensity
    for s in reversed(sentences):
        said = s.text + s.end
        if not plain(said):
            mix, level = classify(said)
            return heard_as(mix), level * MOOD_RULED
    return None


def with_moods(lines, who_of):
    """The lines, each with "mood" (its speaker's mood before it), "moods" ({who: mood before it}) and "asked" (the
    line before, another's, ended on a question: this one answers it): what came before, so a line acted on its own
    (a chat's other avatar timing it: speak_span) acts as in the whole."""
    moods, out, asked_by = {}, [], None
    # (who says a line: one that is only directed says nothing, and is not counted: how it listened would change)
    silent = lambda line: line.get("direct") is not None or line.get("wait") is not None  # noqa: E731
    everyone = {who_of(line) for line in lines if not silent(line)}
    for line in lines:
        who = who_of(line)
        if silent(line):  # a direction, a wait: nothing is said, the moods and who asked stay as they are
            out.append({**line, "mood": dict(moods.get(who, {})), "moods": {w: dict(m) for w, m in moods.items()},
                        "asked": False})
            continue
        out.append({**line, "mood": dict(moods.get(who, {})), "moods": {w: dict(m) for w, m in moods.items()},
                    "asked": asked_by is not None and asked_by != who})
        sentences = parse_line(line.get("text", ""), line.get("emotion"), line.get("intensity"), line.get("beats"))
        asked_by = who if sentences and "?" in sentences[-1].end else None
        own = moods.get(who, {})
        for s in sentences:
            own = felt_step(own, s)
        moods[who] = own
        heard = heard_of(sentences)
        for other in everyone - {who}:
            m = moods.get(other, {})
            moods[other] = mood_step(m, *heard, MOOD_HEARD) if heard else mood_step(m)
    return out


# body gestures: the emotion motions' arms and body (their own tracks, rest to rest, so they join the acting
# anywhere), played at a moment of the script; the face and the head stay the actor's. Once a line.
GESTURE_BONE = re.compile(r"(upperarm|forearm|thigh|shin)_[LR]$|prop\d*_[LR]$|root$|tail\d$|headitem$|thanks_heart(_chest)?$")
GESTURE_TAGS = {"손흔들기": "wave", "턱괴기": "think", "고민": "think", "깡충": "hop", "팔올림": "surprised", "주먹": "angry",
                "움츠림": "scared", "축하": "celebrate", "만세": "celebrate", "감사": "thanks", "가슴에손": "chest",
                "비틀": "dizzy"}
# what a direction may name as its gesture (clean_direction's parts): a tag's gesture, or a recipe's emotion motion
# played whole, for an event of an app's screen that wants a clear move (a message that could not be sent, an answer
# waited for)
DIRECT_GESTURES = sorted(set(GESTURE_TAGS.values()) | {parts["motion"] for kind in ("faces", "acts")
                                                        for parts in RECIPES[kind].values() if "motion" in parts})
GESTURE_WORDS = {"wave": ("안녕", "반가워", "반갑", "잘 가", "잘가", "또 봐", "또봐", "바이바이"),
                 "hop": ("야호", "신난다", "신나!"),
                 "celebrate": ("축하", "만세", "생일", "우승"),
                 "chest": ("고마", "고맙", "감사", "진심", "좋아해", "사랑해", "믿어 줘", "믿어줘", "약속할게")}  # (no
# heart: sincere, thankful; the bow is the head's, BOW_WORDS. Not "고백": talking of one is not making it)
# the hand on the chest sending its heart ("thanks", the motion whole): only a sentence that ends in liking or loving,
# said and not asked ("좋아해.", not "좋아해?", "안 좋아해", "좋아해서 그랬어"); thanks and sincere words keep the hand, no heart
LOVE_END = re.compile(r"(?<!안 )(?<!못 )(?<!안)(좋아해|좋아한다|좋아합니다|좋아하고 있어|사랑해|사랑한다|사랑합니다)요?[\s~ㅎㅋ♡❤]*$")
# the feelings a word's gesture goes with, on a classifier's line: the word and the model's feeling must agree
GESTURE_AGREE = {"wave": {"joy", "calm", "neutral", "love", "laugh", "expect", "thanks", "shy", "relief", "touched"},
                 "hop": {"joy", "laugh", "expect", "proud"},
                 "celebrate": {"joy", "laugh", "proud", "expect", "touched", "love"},
                 "thanks": {"love", "shy", "touched", "joy", "thanks"},
                 "chest": {"love", "touched", "shy", "sorry", "thanks", "worry", "sad", "fear"}}
# a gesture made of a motion without some of its parts: the hand on the chest of the thanks, without its heart (said
# from the heart, a confession or a promise: a heart popping read as thanks)
GESTURE_MOTIONS = {"chest": "thanks"}
GESTURE_SKIP = {"chest": {"thanks_heart", "thanks_heart_chest"}}
# a gesture's effects (not bones of the body): replayed with it, the parts shown as the motion shows them
GESTURE_EFFECT = re.compile(r"confetti\d+$|arm_front(_line|_edge)?_[RL]$|held_(R|L|LR|all)$|thanks_heart(_chest)?$|spiral_[LR]$|star_[ab]$")  # (the arm drawn in front: think, thanks; what the hand holds, gone while it gestures: motions.with_held; dizzy's spirals and stars)
# face parts a gesture hides as its motion does, frame for frame with its effects (the dizzy spirals take the pupils'
# place: hidden by the face instead, the pupils could be gone with no spiral yet)
GESTURE_HIDES = {"dizzy": {"eye_pupil"}}
HIDDEN = "_hidden"  # a bodies() frame's key for the parts it hides
# a gesture whose body is a feeling: this much of the feeling's face is added while its motion's face is on
# (arms up under the confetti with a calm face read as two things)
GESTURE_FACES = {"celebrate": ("joy", 0.3)}
GESTURE_FEELINGS = {feel: tuple(g) for feel, g in by_emotion("gesture").items()}  # a feeling this strong shows in
# the body too (dizziness is the body's: the spinning eyes come with it; love and a touched one: the hand to the
# heart; overjoyed: a hop, a small one, JOY_HOP)
# ...and a little weaker, a small one: the arms half way (a flinch), for the gestures that read at half (the chin's
# hand stopped half way to the chin, the chest's in the air). Not a surprise's arms: a mild one is the face's alone
# (WHOLE_FROM); nor a fist, which no recipe has (catalog/recipes.json)
GESTURE_SMALL = {"scared"}
# the gestures people rated awkward (the v6 gesture rating), by the face they were made with: as the model's are left
# out (chat_classify.CUE_SKIP_FACES, CUE_ALLOW), no rule gives them, by a word ("사랑해" said lovingly, "신난다!") or a
# feeling; a tag written in the script still asks for one. {gesture: the faces it is not made with}, and never these
GESTURE_SKIP_FACES = {"chest": ("love", "firm"), "angry": ("angry",)}
GESTURE_LEFT_OUT = ("hop",)
GESTURE_SMALL_FROM, GESTURE_SMALL_SIZE = 0.55, 0.55
JOY_HOP = 0.6  # the size of the hop of joy at its strongest


def gesture_motion(name):
    """The motion a gesture plays (GESTURE_MOTIONS: the chest's is the thanks')."""
    return EXPRESSIONS_MOTION(GESTURE_MOTIONS.get(name, name))
GESTURE_LEAD = 0.2  # s the body moves before the words
OPACITY = "_opacity"  # a bodies() frame's key for the parts it shows
LEAN = 1.5          # % the body grows toward the listener at full lean (away: smaller)
BREATH_EASE = 0.6   # s the breath takes to start and to settle at the ends


@functools.lru_cache(maxsize=None)
def whole_face(name, motion_type="human"):
    """The face of an emotion motion played whole (WHOLE_FACE_*), for a motion type: {"frames": its last frame,
    "span": its face span (on, off), "bones": {bone: BoneMotion}, "morphs": {part: {target: Track}}, "opacity":
    {part: Track}}; None for a motion whose face does not go over (WHOLE_FACE_MOTIONS)."""
    if name not in WHOLE_FACE_MOTIONS:
        return None
    import motion_types
    import rig_pose
    m = motion_types.variant(gesture_motion(name), motion_type)
    played = {p for _, parts in MARK_CLIPS.values() for p in parts} | \
        {p for effect in rig_pose.EFFECTS.values() for p in effect[1]} | set(GESTURE_HIDES.get(name, ()))
    return {"frames": m.frames, "span": tuple(m.face_span),
            "bones": {b: bm for b, bm in sorted(m.bones.items()) if b in WHOLE_FACE_BONES},
            "morphs": {p: dict(sorted(ts.items())) for p, ts in sorted(m.morphs.items()) if p not in WHOLE_FACE_SKIP},
            "opacity": {p: t for p, t in sorted(m.opacity.items())
                        if p not in WHOLE_FACE_SKIP and p not in played and not GESTURE_EFFECT.match(p)}}


def whole_ease(fps=FPS):
    """Frames a whole motion's face takes in and out (WHOLE_EASE)."""
    return max(1, int(round(WHOLE_EASE * fps)))


def whole_weight(j, span, ease, end=None):
    """The share of a whole motion's face over the acting's at its frame j (a number): in over `ease` frames before its
    face span (on, off; from its first frame at the soonest), out over them after it; and gone by `end` (its frame the
    next face comes on at), if any."""
    on, off = span
    start = max(on - ease, 0)
    if j <= start or j >= off + ease:
        w = 0.0
    elif j < on:
        w = (j - start) / (on - start)
    elif j > off:
        w = 1.0 - (j - off) / ease
    else:
        w = 1.0
    return w if end is None else max(0.0, min(w, (end - j) / ease))


def behavior(mix, intensity, under=None):
    """The Behavior of a mix of emotions at an intensity: each field moved from the neutral's toward the
    emotions' by their weights, the milder ones standing in as for the face (ladder; look_to: the strongest
    emotion's that has one). under: (mix, intensity) of a mood beneath (mood_worn), MOOD_UNDER of its weights."""
    base = BEHAVIORS["neutral"]
    weights = {e: w for e, w in ladder(mix, intensity).items() if e in BEHAVIORS}
    if under:
        for e, w in ladder(*under).items():
            if e in BEHAVIORS:
                weights[e] = weights.get(e, 0.0) + MOOD_UNDER * w
        total = sum(weights.values())
        if total > 1:
            weights = {e: w / total for e, w in weights.items()}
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


def share_of(shares, x):
    """The name whose share x (0 to 1) falls in, of [(name, share)] laid end to end (the last past their sum)."""
    for name, share in shares:
        if x < share:
            return name
        x -= share
    return shares[-1][0]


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
    wholes = {}  # Performance.wholes
    gesture_sizes = {}  # Performance.gesture_sizes
    lines = []     # Performance.lines
    marks = []     # [(start s, mark name)]: Performance.marks
    cps = (script.get("stream") or {}).get("cps")  # the answer streams in, this many chars a second
    rate = script.get("rate")  # syllables a second the character speaks at (a chat's pace); else SYLLABLE's
    syllable = 1 / rate if rate else SYLLABLE
    me = script.get("me")  # a chat (CHAT_*): whose avatar acts; it listens to the others as they say their lines
    who_of = (lambda line: line.get("who")) if me is not None else (lambda line: line.get("speaker", "bot"))
    script_lines = script.get("lines", [])
    if script.get("at_once"):  # (on each line: a chat's other avatar times a line by the line alone, speak_span)
        script_lines = [{**line, "at_once": True} for line in script_lines]
    if not all("mood" in line for line in script_lines):  # (a chat's line timed alone carries its own: speak_span)
        script_lines = with_moods(script_lines, who_of)
    beats = []
    opens_speaking = me is not None or (script.get("lines") or [{}])[0].get("speaker", "bot") == "bot"
    # (room for the take too, the surprise just before a strong joy: TAKE)
    t, first_no = script.get("_from", (START_REST + (LEAD + EASE_IN + 0.1 if opens_speaking else 0.0), 0))
    # (speak_span: one line, from where it starts)
    targets = []  # [(time, emotion pose)]: laid out as curves once all times are known
    moods = [(0.0, BEHAVIORS["neutral"])]  # [(from time, Behavior)]: how the eyes and the head move then
    gaze_shifts = []  # times the gaze moves a lot (a blink goes with them)
    waits = []  # [(from, to) s]: the avatar waits (a line {"wait"}): it blinks more often then
    onsets = []  # times a new feeling comes on (a blink goes with them first of all)
    sentence_ends = []
    feeling = [None, 0.0]  # the strongest emotion of the last sentence and its level: a change of it is an onset
    marked = [None]   # the line a comic mark popped on (one a line at most)
    gestured = [None]  # the line a gesture played on (one a line at most)
    covered = []  # [(from, to) s]: a gesture's effects in place of face parts (GESTURE_HIDES)
    effects = []  # [[start s, end s, name]]: Performance.effects
    heard = [None]     # the feeling of the user's last line (MASKED)
    line_no = 0

    def emotion_to(pose, at, last=False):
        targets.append((max(at, 0.0), pose))
        if not last:  # a motion played whole gives its face up as this one comes on (the rest at the end: it plays out)
            for i, until in wholes.items():
                if until is None and gestures[i][0] < at:
                    wholes[i] = max(at, 0.0) - EASE_IN

    def mood_from(mix, intensity, at, under=None):
        was = moods[-1][1]
        moods.append((max(at, 0.0), behavior(mix, intensity, under)))
        now = moods[-1][1]
        for ch in ("breath", "breath_depth", "lean"):  # the body eases into the feeling as the face does
            body.add(ch, max(at, 0.0), getattr(was, ch))
            body.add(ch, max(at, 0.0) + EASE_IN + 0.3, getattr(now, ch))
        return now

    def gesture(name, at, size=1.0):
        """The body gesture of a motion from `at`, once a line and never over another (they start and end at
        rest, so one after another join up); size < 1: a small one (GESTURE_SMALL)."""
        if gestured[0] == line_no or (gestures and at < gestures[-1][0] + gesture_motion(gestures[-1][1]).frames
                                       / FPS + 0.2):
            return
        gestured[0] = line_no
        gestures.append((max(at, 0.0), name))
        if size != 1.0:
            gesture_sizes[len(gestures) - 1] = size
        if name in GESTURE_FACES:  # the face stays with the body while it celebrates, whatever the next line says
            feel, w = GESTURE_FACES[name]
            on, off = (f / FPS for f in gesture_motion(name).face_span)
            accent.pulse(fc.EXPR + feel, max(at, 0.0), [(0.0, 0.0), (on, w), (off, w), (off + 0.4, 0.0)])
        if name in GESTURE_HIDES:  # its effects in place of face parts (dizzy spirals): no blink over them, and the
            on, off = (f / FPS for f in gesture_motion(name).face_span)  # face that goes with them (round eyes)
            covered.append((max(at, 0.0) + on - 0.1, max(at, 0.0) + off + 0.1))  # held till they are gone

    def onset(mix, intensity, at):
        """A new feeling comes on with the eyes and the head together: a blink as the face changes and the
        head settling into it, so the eyes, the mouth and the head read as one move (not one after another)."""
        top = max(mix, key=mix.get)
        # (to a near face, a calm smile into joy: the face only eases over, no blink and nod: CLOSE)
        new = top != feeling[0] and top != "neutral" and intensity >= 0.4 and not close(top, feeling[0])
        # ...and the same feeling rising from mild to strong ("아. 오늘 진짜 너무 힘드네.": the sigh wore it mildly, the
        # words say it): it comes on again, with its mark and what it does besides the face
        new = new or (top == feeling[0] and top != "neutral" and feeling[1] < ACCENT_FROM <= intensity)
        feeling[1] = intensity
        if new:
            onsets.append(at - EASE_IN * 0.5)
            nod_head(head, at - EASE_IN, [(0.0, 0.0), (EASE_IN * 0.6, 0.12), (EASE_IN + 0.3, 0.0)], small=True)
        feeling[0] = top
        return new

    def mark(name, intensity, at, after, need=MARK_FROM):
        """A recipe's comic mark shows as the feeling comes on strongly (or on the word that says it:
        MARK_POINT_FROM), once a line, as its motion shows it (MARK_CLIPS; a sigh once the words are said)."""
        if not name or intensity < need or marked[0] == line_no or \
                any(n == name and at - was < MARK_REST for was, n in marks):
            return
        marked[0] = line_no
        marks.append((after if name in MARK_AFTER else at, name))

    def glance(at, hold, mood, size):
        """A look away and back: toward where the feeling looks (down when sad, up when thinking), else aside."""
        side = rng.choice((-1, 1))
        x, y = mood.look_to if mood.look_to else (size, 0.1 * rng.choice((-1, 1)))
        if not mood.look_to:  # (aside, aside and up, aside and down: VARY_LOOKS, on the line's own stream)
            where, high = vary.choice(VARY_LOOKS)
            y = y if high is None else high
            varied["looks"].append(where)
        for ch, v in (("gaze_x", x * side * GAZE_GAIN), ("gaze_y", y * GAZE_GAIN)):  # (a small look: GAZE_GAIN)
            gaze.pulse(ch, at, [(0.0, 0.0), (0.15, v), (hold, v), (hold + 0.2, 0.0)])
        gaze_shifts.extend([at + 0.1, at + hold + 0.15])

    def look_and_move(given, span, start):
        """A direction's head and eyes (clean_direction, direction_span), from `start`: the actor's own nod, shake
        and bow or a tilt held; the eyes from place to place, never in a frame (DIRECT_SHIFT), then ahead again."""
        for kind, side, at in span["head"]:
            if kind == "nod":
                nod_head(head, at, NOD)
            elif kind == "shake":
                shake_head(head, at)
            elif kind == "bow":
                bow_head(head, at, gaze_shifts)
            else:
                head.pulse("head_tilt", at, [(0.0, 0.0), (0.35, DIRECT_TILT * side),
                                             (0.35 + DIRECT_TILT_HOLD, DIRECT_TILT * side),
                                             (DIRECT_HEAD_LENGTHS["tilt"], 0.0)])
        if span["stops"]:
            last = span["stops"][-1][3]
            for i, ch in enumerate(("gaze_x", "gaze_y")):
                keys = [(start, 0.0)]
                for stay in span["stops"]:
                    keys += [(stay[2], stay[i]), (stay[3], stay[i])]
                look.pulse(ch, 0.0, keys + [(last + DIRECT_SHIFT, 0.0)])
            if given["gaze"]["natural"]:  # a blink goes with a far move, the last one back ahead too
                path = [(0.0, 0.0, start, start)] + span["stops"] + [(0.0, 0.0, last + DIRECT_SHIFT, 0.0)]
                for a, b in zip(path, path[1:]):
                    if math.hypot(b[0] - a[0], b[1] - a[1]) >= DIRECT_BLINK_FROM:
                        gaze_shifts.append(a[3] + 0.1)

    for line_no, line in enumerate(script_lines, first_no):
        speaker = line.get("speaker", "bot") if me is None else "bot" if line.get("who") == me else "user"
        text = line.get("text", "")
        rng = random.Random(seed_of(f"{line_no}:{speaker}:{text}"))
        vary = random.Random(seed_of(f"{line_no}:vary:{speaker}:{text}"))  # (VARY_*: a sentence's draws, a look away's)
        varied = {"looks": []}  # (what a sentence's variation drew: Performance.lines "acted" "vary")
        if line.get("wait") is not None:
            # no message for a while (clean_wait): every avatar waits, at rest, and does by itself now and then one of
            # the idle presets (idle_picks: its own, so two avatars are not seen to move as one); it blinks more
            # often meanwhile (IDLE_BLINK_*, below). The line after starts when the waiting is over
            until = t + clean_wait(line["wait"])
            emotion_to({}, t + EASE_IN)
            feeling[0], feeling[1] = None, 0.0
            picks = idle_picks(me if me is not None else "bot", line_no, t, until, script.get("toward"))
            for start, preset, span in picks:
                look_and_move(clean_direction(preset["direct"]), span, start)
            waits.append((t, until))
            lines.append({"speaker": "bot", "text": "", "t0": t, "t1": until, "cps": None, "line": line_no, "ends": [],
                          "chars": [], "wait": True, "idle": [[round(start, 3), preset["id"]] for start, preset, _ in picks]})
            t = until
            continue
        if line.get("direct") is not None:
            # a direction (clean_direction): no words. Its avatar wears the feeling a while, with what the feeling does
            # besides its face (or the parts named instead), and looks where it is told; the others wait. The times
            # are direction_span's, so every avatar of a chat goes on from the same moment
            # (`given`: perform calls the function `direct`, the cue tags', further down)
            given = clean_direction(line["direct"])
            span = direction_span(given, t, line_no, script.get("toward"))
            if speaker == "bot":
                if given["feel"]:
                    top, level = given["feel"]
                    parts, over = recipe(*SPLIT[top]), given["parts"]
                    at, stop = span["on"], span["stop"]
                    emotion_to(blend({top: 1.0}, level), at)
                    onset({top: 1.0}, level, at)
                    name = over.get("mark", parts.get("mark"))
                    if name and name != "none":  # (one named is shown whatever the level)
                        mark(name, level, at + 0.05, stop, 0.0 if "mark" in over else MARK_FROM)
                    move = direction_gesture(given)
                    # (its own gesture: not the same again for a while, as a sentence's; one named: as asked)
                    if move and ("gesture" in over or not any(n == move[0] and at - was < GESTURE_REST
                                                              for was, n in gestures)):
                        gesture(move[0], at - GESTURE_LEAD, move[1])
                    shown = over["effects"] if "effects" in over else \
                        [n for n, need in parts.get("effects", ()) if level >= need]
                    effects.extend([max(0.3, at - LEAD), stop + EFFECT_AFTER, n] for n in shown)
                    emotion_to({}, span["end"])  # ...and back to the rest face: what comes next comes on anew
                    feeling[0], feeling[1] = None, 0.0
                    beats.append(Beat("bot", "", at, stop, top, round(level, 2)))
                else:  # a look alone: from the rest face (an engine's avatars are directed while they wait: at rest),
                    emotion_to({}, t + EASE_IN)  # the face of the line before going as the eyes go
                    feeling[0], feeling[1] = None, 0.0
                look_and_move(given, span, t)
            lines.append({"speaker": speaker, "text": "", "t0": t, "t1": span["end"], "cps": None, "line": line_no,
                          "ends": [], "chars": [], "direct": True, "direction": line["direct"]})
            t = span["next"]  # (after the rest it went back to: a face laid sooner lay before that rest and was wiped)
            continue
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
            mood = mood_from(listen, 0.3, t, mood_worn(line.get("moods", {}).get(me if me is not None else "bot", {})))
            if span:  # a nod as each sentence is said
                for end in span["ends"]:
                    nod_head(head, end + 0.25, [(-0.4, 0.0), (-0.15, 0.35 * mood.head), (0.2, 0.0)], small=True)
                t = span["t1"]
                heard_until = span["ends"][-1]
            else:
                for s in sentences:
                    _, end = syllable_mouths(s.text, t, READ_SYLLABLE)
                    t = end + 0.25
                    nod_head(head, t, [(-0.4, 0.0), (-0.15, 0.35 * mood.head), (0.2, 0.0)], small=True)
                t = max(t, start + 1.2) + 0.3
                heard_until = t - 0.3
            head.pulse("head_tilt", start, grown([(0.0, 0.0), (0.6, 0.25), (t - start, 0.25), (t - start + 0.6, 0.0)]))
            toward = script.get("toward")  # a chat: the eyes on the other avatar while it speaks (its side, gaze x)
            if span and toward:  # (a small look: GAZE_GAIN)
                toward *= GAZE_GAIN
                look.pulse("gaze_x", start, [(0.0, 0.0), (0.3, toward), (heard_until - start, toward),
                                             (heard_until - start + 0.3, 0.0)])
                gaze_shifts.extend([start + 0.1, heard_until + 0.15])
            if sentences and "?" in sentences[-1].end:  # asked: the brows go up as the question ends, a blink with it
                accent.pulse("brow_raise", heard_until, [(-0.3, 0.0), (0.1, 0.3), (0.5, 0.3), (0.9, 0.0)])
                gaze_shifts.append(heard_until + 0.05)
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
            felt = emoji_feeling(text)
            if not felt:
                continue
            # a message of emoji alone: its face worn a moment, the mouth still (EMOJI_*); a laugh bounces, 👍 nods
            face, act, level = felt
            nod, act = act == "nod", "none" if act == "nod" else act
            top = JOIN.get((face, act)) or JOIN[face, "none"]
            parts, shown = recipe(face, act), TAG.sub("", text).strip()
            at = t + EASE_IN
            stop = at + EMOJI_HOLD
            emotion_to(blend({top: 1.0}, level), at)
            came_on = onset({top: 1.0}, level, at)
            mood_from({top: 1.0}, level, t)
            had = len(marks)
            if came_on or level >= ACCENT_FROM:
                mark(parts.get("mark"), level, at + 0.05, stop)
            if act == "laugh":
                for n in range(3):
                    body.pulse("bounce", at + 0.35 * n, [(0.0, 0.0), (0.15, 1.0), (0.32, 0.0)])
                accent.pulse("eye_smile", at, [(-0.1, 0.0), (0.15, 0.75), (1.0, 0.75), (1.3, 0.0)])
            elif parts.get("bob"):
                body.pulse("bounce", at, [(0.0, 0.0), (0.18, JOY_BOB), (0.4, 0.0), (0.6, 0.7 * JOY_BOB), (0.85, 0.0)])
            if nod:
                nod_head(head, at, NOD)
            if parts.get("head") == "bow":
                bow_head(head, at, gaze_shifts)
            felt_effects = [name for name, need in parts.get("effects", ()) if level >= need]
            effects.extend([max(0.3, at - LEAD), stop + EFFECT_AFTER, name] for name in felt_effects)
            lines.append({"speaker": "bot", "text": shown, "t0": t, "cps": cps, "line": line_no, "t1": stop,
                          "ends": [stop], "chars": [[len(shown), round(at, 3)]],
                          "acted": [{"emotion": top, "intensity": round(level, 2), "glance": None, "gesture": None,
                                     "mark": marks[-1][1] if len(marks) > had else None, "effects": felt_effects,
                                     "tags": [], "emoji": True, **matched(face, act)}]})
            beats.append(Beat("bot", shown, at, stop, top, round(level, 2)))
            sentence_ends.append(stop)
            t = stop + 0.4
            continue
        # the mood (with_moods): a plain sentence wears it, the others feel over it; felt sentences feed it
        felt_mood, unders = dict(line.get("mood") or {}), []
        for s in sentences:
            worn = mood_worn(felt_mood)
            if s.plain and worn:
                s.emotion, s.intensity = worn
            unders.append(None if s.plain else worn)
            felt_mood = felt_step(felt_mood, s)
        if line.get("at_once") and not line.get("voice"):  # shown whole: acted in short (AT_ONCE_*)
            sentences, unders = at_once(sentences, unders, syllable)
        # a classifier's line (beats) or one tagged so: the gestures are its cues' and tags' alone, the word and
        # feeling rules off (they matched "생일" in "생일 까먹었어")
        ruled = not line.get("beats") and not any(TAGS_ONLY in s.tags for s in sentences)
        # a classifier's line (not one of tags only): its feelings are the model's, so a strong one gestures as the
        # rules' would, and a word's gesture comes when the model's feeling agrees with it (GESTURE_AGREE: no cheer
        # for a sorry "생일 까먹었어", no wave for an unamused "안 반갑거든"). The model cues seldom (a tenth of the
        # gestures its data has): with the rules all off its lines hardly moved the body
        modeled = bool(line.get("beats")) and not any(TAGS_ONLY in s.tags for s in sentences)
        passing = budget(sentences, syllable)  # feelings too brief or too many for a face of their own: glances
        clean = TAG.sub("", text)
        line_t0 = t  # a streamed answer starts arriving now (STREAM)
        lines.append({"speaker": "bot", "text": clean.strip(), "t0": line_t0, "cps": cps, "line": line_no})
        chars, found = [], 0  # Performance.lines "chars": a sentence's place in the line's text
        acted = []
        lead = len(clean) - len(clean.lstrip())
        syll_total = sum(len([c for c in s.text if jamo(c) or c.isalpha()]) for s in sentences)
        # (an answer to a question that is not a plain yes or no: a moment to think first, the eyes up)
        answering = line.get("asked") and first_word(sentences[0].text) not in YES_WORDS | NO_WORDS and syll_total > 8
        thoughtful = (any("think" in s.emotion for s in sentences[:1]) or syll_total > 30 or answering) and \
            not any(s.cap for s in sentences)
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
            varied = {"looks": []}  # (its looks away from here on, until the next sentence's)
            if said:  # voiced: the sentence is said when the voice says it
                t = voice_t0 + said[0]
            elif cps:  # streamed: a sentence is said once it has all come in; meanwhile the mouth rests
                at = clean.find(s.text, cursor)
                cursor = (at if at >= 0 else cursor) + len(s.text) + len(s.end)
                ready = line_t0 + len(clean[:cursor].strip()) / cps + STREAM_LATENCY
                if ready - t > STREAM_LOOK:  # a long wait: the eyes look for the words, and come back
                    glance(t, min(ready - t - 0.25, 1.2), moods[-1][1], 0.35)
                t = max(t, ready)
            top = max(s.emotion, key=s.emotion.get)
            face, act = (s.face, s.act) if s.face else SPLIT[top]
            parts = recipe(face, act)  # what this face does, with what its words do laid over (catalog/recipes.json)
            peak = max(x.intensity for x in sentences)
            quiet = bool(parts.get("quiet")) and s.intensity >= ACCENT_FROM and s.intensity == peak and \
                not any(x.intensity == peak for x in sentences[:k]) and \
                (s.intensity >= QUIET_FROM or (k > 0 and (sentences[k - 1].end.startswith("…")
                                                          or first_word(s.text) in TURN_WORDS)))
            if quiet and not said and not s.cap:  # a quiet peak: a pause, the eyes down, then up to the listener
                for ch, v in (("gaze_y", 0.35 * GAZE_GAIN),):  # (a small look: GAZE_GAIN)
                    gaze.pulse(ch, t, [(0.0, 0.0), (0.15, v), (QUIET_PAUSE - 0.15, v), (QUIET_PAUSE + 0.05, 0.0)])
                gaze_shifts.extend([t + 0.1, t + QUIET_PAUSE])
                t += QUIET_PAUSE
            bitter = face in RECIPES.get("bitter_faces", ()) and \
                (act in ("laugh", "laugh_off") or bool(LAUGH_RUN.search(s.text)))
            s.start = t
            # (how the head closes it, to which side; whether a word takes a beat, which: drawn every time)
            end_move, end_side = share_of(VARY_END, vary.random()), vary.choice((-1, 1))
            beat_draw, beat_at = vary.random(), vary.random()
            move_draw, move_at = vary.random(), vary.random()  # (whether a large move, which: VARY_MOVES)
            # a face never quite the same on both sides: each sentence's leans a little, to a side at random
            emotion_to({**blend(s.emotion, s.intensity), "asym": rng.choice((-1, 1)) * rng.uniform(*ASYM)}, t - LEAD)
            if k in passing:  # a feeling passing over the face held (budget), as the take does: region by region
                for ch, w in blend(*passing[k]).items():  # (REGION_LAG), its mouth's weight on the lips (fc.LIPS: a
                    passed = [(a, v * w) for a, v in GLANCE]  # shut one does not hide the teeth for a moment)
                    if not ch.startswith(fc.EXPR):
                        accent.pulse(ch, t - LEAD, passed)
                        continue
                    for region, lag in REGION_LAG.items():
                        accent.pulse(f"{ch}@{fc.LIPS if region == 'mouth' else region}", t - LEAD + lag, passed)
            came_on = onset(s.emotion, s.intensity, t - LEAD)
            mood = mood_from(s.emotion, s.intensity, t - LEAD, unders[k])
            if parts.get("tongue") and came_on and s.intensity >= parts["tongue"] and not quiet and not bitter and \
                    not s.hold and not said:  # the tongue out and back in as the feeling comes on, then the words
                accent.pulse("mouth_open", t, YUCK_MOUTH)
                accent.pulse("tongue_out", t, YUCK_TONGUE)
                for ch in MOUTH_CHANNELS:  # (the words' mouth at rest meanwhile: their first eased in under the tongue)
                    mouth.add(ch, t, 0.0)
                    mouth.add(ch, t + YUCK_TONGUE[-1][0], 0.0)
                t += YUCK_HOLD
            if said:
                sylls = [(voice_t0 + a, voice_t0 + b, pose, ss, se) for a, b, pose, ss, se in said[2]]
                s.stop = voice_t0 + said[1]
            else:
                sylls, s.stop = syllable_mouths(s.text, t, syllable / mood.speed * (QUIET_SLOW if quiet else 1.0))
            spoken = len(sylls)  # (the sentence's syllables, acted in short or not: how short it is, WHOLE_MAX)
            if not said:
                if s.cap and s.stop - t > s.cap:  # (acted in short: its start said, for its share of the time)
                    kept = [x for x in sylls if x[1] <= t + s.cap]
                    sylls = kept if len(kept) >= 2 else sylls[:2]
                    s.stop = sylls[-1][1]
            s.syllables = sylls
            at = clean.find(s.text, found)
            if at >= 0:  # each character said as its syllable starts; the end mark with the last
                found = at + len(s.text)
                chars += [[at - lead + i + 1, round(syl[0], 3)] for i, syl in zip(syllable_chars(s.text), sylls)]
                chars.append([found + len(s.end) - lead, round(s.stop, 3)])
            marks_before = len(marks)
            point = point_of(s.text, top)
            # the emotion motion whole: a short line that says just this, strongly, the model sure of it (or the
            # rules by its word): WHOLE_*
            whole = bool(parts.get("motion")) and (ruled or modeled) and spoken <= WHOLE_MAX and \
                s.intensity >= max(ACCENT_FROM, WHOLE_FROM.get(parts.get("motion"), 0.0)) and \
                (s.sure >= WHOLE_MIN_P if s.sure is not None else point is not None) and not quiet and not bitter and \
                not s.hold
            if quiet or bitter or s.hold:  # (a quiet peak, a bitter smile, a feeling held in: no mark)
                pass
            elif parts.get("mark") and (point is not None or whole):  # on the word that says the feeling
                n = sum(1 for ch in s.text[:point or 0] if jamo(ch) or ch.lower() in LATIN_MOUTH)
                mark(parts["mark"], s.intensity, sylls[min(n, len(sylls) - 1)][0] if sylls else t + 0.05,
                     s.stop + 0.1, MARK_POINT_FROM)
            elif came_on:  # with the face at its fullest
                mark(parts.get("mark"), s.intensity, t + 0.05, s.stop + 0.1)
            if came_on and s.intensity >= ACCENT_FROM:  # what the feeling does besides its face (the recipe's parts)
                span = s.stop - s.start
                held = lambda v: [(-0.2, 0.0), (0.35, v), (max(0.6, span), v), (max(0.6, span) + 0.5, 0.0)]  # noqa: E731
                if parts.get("bob") and not whole and not bitter:  # the body bobs twice (the laugh's bounce, smaller)
                    body.pulse("bounce", s.start, [(0.0, 0.0), (0.18, JOY_BOB), (0.4, 0.0), (0.6, 0.7 * JOY_BOB), (0.85, 0.0)])
                if parts.get("wink") and not bitter and "윙크" not in s.tags and \
                        not any(w in x.text for x in sentences for w in RASPBERRY):  # (a 메롱 in the line winks itself)
                    s.tags.append("윙크")  # a wink as the words end (direct)
                if parts.get("head") == "bow" and "꾸벅" not in s.tags and \
                        not first_word(sentences[0].text).startswith(BOW_WORDS):  # (thanks, sorry said first bow: direct)
                    s.tags.append("꾸벅")
                side = rng.choice((-1, 1))
                for layer, ch, v, sided in parts.get("held", ()):
                    keys = held(v * side if sided else v)  # (the head's: one of its small moves, grown)
                    (head if layer == "head" else accent).pulse(ch, s.start, grown(keys) if layer == "head" else keys)
                if parts.get("glance") and mood.look_away < SPEAK_AWAY_FROM:
                    glance(s.start + 0.15, 0.45, replace(mood, look_to=None), parts["glance"])
            if bitter and s.intensity >= MARK_POINT_FROM:  # the mouth smiles to one side as the laugh comes, one small bob
                laughed = [x for x in sylls if x[2].get(LAUGH)]  # (the laugh's bursts; none for the act alone)
                at = laughed[0][0] if laughed else (sylls[-1][1] if sylls else s.stop)
                lasts = max(laughed[-1][1] - at if laughed else 0.0, BITTER_HOLD)
                for ch, v in BITTER_SMILE:
                    accent.pulse(ch, at, [(-0.2, 0.0), (0.1, v), (lasts, v), (lasts + 0.5, 0.0)])
                body.pulse("bounce", s.stop - 0.3, [(0.0, 0.0), (0.18, BITTER_BOB), (0.45, 0.0)])
            for name, need in parts.get("effects", ()):  # the feeling this strong: its effect
                if s.intensity >= need:
                    on = next((e for e in effects if e[2] == name and s.start - LEAD - e[1] <= EFFECT_JOIN), None)
                    if on:
                        on[1] = s.stop + EFFECT_AFTER
                    else:
                        effects.append([max(0.3, s.start - LEAD), s.stop + EFFECT_AFTER, name])
            if came_on and top in TAKE_BEFORE and s.intensity >= TAKE_FROM and \
                    t - LEAD - EASE_IN - TAKE_LEAD >= 0:  # the take, just before the face turns (after the start):
                for region, lag in REGION_LAG.items():  # region by region, its mouth on the lips (fc.LIPS: the "o"
                    # shut over a face showing its teeth hid them a moment, as a glance's did)
                    accent.pulse(f"{fc.EXPR}surprise@{fc.LIPS if region == 'mouth' else region}",
                                 t - LEAD - EASE_IN - TAKE_LEAD + lag, TAKE)
            merong = any(w in s.text for w in RASPBERRY)
            # the line's first word answers yes or no with the head, unless a tag in the line moves it already (below,
            # direct): until that nod or bow at the start is over (bowed), no other move of the head bows it
            answer = k == 0 and not any(t.split(":")[0].strip() in HEAD_TAGS for x in sentences for t in x.tags)
            bowed = bowed_until(s, answer)
            stressed = next(((s.text.index(w), w) for w in EMPHASIS if w in s.text), None)
            if stressed and top != "neutral" and not merong:  # the face peaks on the stressed word
                n = sum(1 for ch in s.text[:stressed[0]] if jamo(ch) or ch.lower() in LATIN_MOUTH)
                if n < len(sylls):
                    at = sylls[n][0]
                    for region in EMPHASIS_ON:  # (lagging as a feeling comes over the face, REGION_LAG)
                        accent.pulse(f"{fc.EXPR}{top}@{region}", at + REGION_LAG[region], EMPHASIS_PEAK)
                    accent.pulse("brow_raise", at, [(-0.12, 0.0), (0.08, 0.35), (0.5, 0.0)])
                    # (the head: not over the sentence's close, 대박!, nor over its start's nod, 응 진짜!)
                    if at + 0.45 <= s.stop - CLOSE_FROM and (bowed is None or at - 0.12 >= bowed):
                        nod_head(head, at, [(-0.12, 0.0), (0.08, -0.2 * mood.head), (0.45, 0.0)], small=True)
            elif not merong and not quiet and not s.hold and beat_draw < VARY_BEAT and len(sylls) >= VARY_BEAT_MIN \
                    and mood.bob <= 0.02 and mood.tremble <= 0.01:  # (VARY_BEAT: not over a head already bobbing)
                # no stressed word: now and then a light beat on one, a word in the middle (not the first, nor the last:
                # the sentence's close nods on it)
                words = [i for i in range(1, len(s.text)) if s.text[i - 1] == " " and s.text[i] != " "][:-1]
                at_syll = [(i, n) for i, n in ((i, sum(1 for ch in s.text[:i] if jamo(ch) or ch.lower() in LATIN_MOUTH))
                                               for i in words) if 1 <= n <= len(sylls) - 3]
                if at_syll:
                    i, n = at_syll[min(int(beat_at * len(at_syll)), len(at_syll) - 1)]
                    at = sylls[n][0]
                    accent.pulse("brow_raise", at, [(-0.12, 0.0), (0.08, VARY_BEAT_BROW), (0.45, 0.0)])
                    if at + 0.4 <= s.stop - CLOSE_FROM and (bowed is None or at - 0.12 >= bowed):
                        nod_head(head, at, [(-0.12, 0.0), (0.08, -VARY_BEAT_NOD * mood.head), (0.4, 0.0)], small=True)
                    varied["beat"] = s.text[i:].split(" ")[0]
            # a body gesture: asked for by a tag, by a word (a greeting waves), or by a strong new feeling
            asked = [GESTURE_TAGS[tag] for tag in s.tags if tag in GESTURE_TAGS]
            top = max(s.emotion, key=s.emotion.get)
            worded = [g for g, words in GESTURE_WORDS.items() if any(w in s.text for w in words)
                      and (ruled or (modeled and top in GESTURE_AGREE.get(g, ())))] if ruled or modeled else []
            if (ruled or modeled) and "?" not in s.end and LOVE_END.search(s.text) and \
                    (ruled or top in GESTURE_AGREE["thanks"]):
                worded.insert(0, "thanks")  # the heart sent
            if whole:  # (after a word's own gesture: a greeting waves, a congratulation celebrates)
                worded.append(parts["motion"])
            felt, size = [], 1.0
            if (ruled or modeled) and came_on and parts.get("gesture") and not quiet and not bitter and not s.hold:
                g, need = parts["gesture"]
                if s.intensity >= need:
                    felt = [g]
                elif g in GESTURE_SMALL and s.intensity >= GESTURE_SMALL_FROM:  # a little weaker: a small one
                    felt, size = [g], GESTURE_SMALL_SIZE
            if felt == ["hop"] and top == "joy":
                size = JOY_HOP
            had = len(gestures)
            rested = [g for g in worded + felt  # (a rule's gesture: not the same again for a while, nor one rated
                      if not any(n == g and t - at < GESTURE_REST for at, n in gestures)  # awkward with the face)
                      and g not in GESTURE_LEFT_OUT and face not in GESTURE_SKIP_FACES.get(g, ())]
            for g in (asked + rested)[:1] if not merong else ():
                gesture(g, t - GESTURE_LEAD, size if g in felt and not (asked + worded) else 1.0)
            if whole and len(gestures) > had and gestures[-1][1] == parts["motion"]:
                wholes[len(gestures) - 1] = None
            glanced = passing.get(k)
            acted.append({"emotion": top, "intensity": round(s.intensity, 2),  # (Performance.lines "acted")
                          "glance": max(glanced[0], key=glanced[0].get) if glanced else None,
                          "gesture": gestures[-1][1] if len(gestures) > had else None,
                          "mark": marks[-1][1] if len(marks) > marks_before else None,
                          "effects": [n for n, need in parts.get("effects", ()) if s.intensity >= need],
                          "quiet": quiet, "bitter": bitter, "hold": s.hold,
                          "whole": whole and len(gestures) > had and gestures[-1][1] == parts["motion"],
                          "tags": [tag for tag in s.tags if tag != TAGS_ONLY],
                          "vary": varied, **matched(face, act)})  # (VARY_*: filled in as the sentence goes on)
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
                ch, v = settle  # (on the lips, fc.LIPS: the lips pressed over a face shut already hid the teeth a moment)
                hold = min(0.9, pause_after + 0.3)
                accent.pulse(f"{ch}@{fc.LIPS}", s.stop,
                             [(0.0, 0.0), (0.2, v * s.intensity), (hold, v * s.intensity), (hold + 0.4, 0.0)])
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
            # (the close does not nod over the head's own nod or bow from the start still going on: bowed, above)
            closes = not laughing and (bowed is None or s.stop - CLOSE_FROM >= bowed)
            pause = (PAUSE.get(s.end[:1], 0.3) if s.end else 0.35) * mood.pause + (QUIET_HOLD if quiet else 0.0)
            # now and then a large move (VARY_MOVES), of those this place allows: a big nod or a tilt held closing a
            # statement, the eyes far aside between two sentences
            stated = closes and "?" not in s.end and "!" not in s.end
            # (a big nod says yes: not where the head says no, an answer's first word or a 도리도리)
            shaken = (answer and first_word(s.text) in NO_WORDS) or any(t.split(":")[0].strip() == "도리도리" for t in s.tags)
            between = k < len(sentences) - 1 and not quiet and not s.hold
            # (a big nod, the head thrown back: not while another move bows it, a look down before a short sentence)
            free = not bowing(head, s.stop + VARY_BIG_NOD[0][0], s.stop + VARY_BIG_NOD[-1][0])
            allowed = [m for m, ok in zip(VARY_MOVES, (
                stated and not shaken and free, stated and mood.tremble <= 0.01,  # (a big nod, a tilt held)
                closes and "!" in s.end and "?" not in s.end and mood.tremble <= 0.01 and free,  # (the head thrown back)
                between, between and not mood.look_to, between and not mood.look_to)) if ok]  # (the eyes away: a
            # feeling that looks its own way looks there, far)
            move = allowed[min(int(move_at * len(allowed)), len(allowed) - 1)] if allowed and move_draw < VARY_MOVE else None
            size = min(1.0, h)
            if move:
                varied["move"] = move
            if "?" in s.end:  # asked with the face as the "?" is read, held until an answer may come (QUESTION_*)
                last = k == len(sentences) - 1
                ask(s, question_kind(s), s.stop + (QUESTION_HOLD if last else max(0.3, pause)), rng, h, accent, head,
                    look, body)
            elif move == "chin_up":  # (the head thrown back on an exclamation, the brows with it)
                head.pulse("head_pitch", s.stop, [(a, v * size) for a, v in VARY_CHIN_UP])
                accent.pulse("brow_raise", s.stop, [(-0.4, 0.0), (-0.1, 0.35), (0.45, 0.0)])
            elif "!" in s.end:
                if closes:  # (up, or up leaning to a side: VARY_END)
                    nod_head(head, s.stop, [(-0.35, 0.0), (-0.1, -0.35 * h), (0.35, 0.0)], small=True)
                    lean = end_move == "tilt" and mood.tremble <= 0.01
                    if lean:
                        v = VARY_TILT * end_side * h
                        head.pulse("head_tilt", s.stop, [(-0.35, 0.0), (-0.05, v), (0.35, v), (0.75, 0.0)])
                    varied["end"] = "up_tilt" if lean else "up"
                accent.pulse("brow_raise", s.stop, [(-0.4, 0.0), (-0.1, 0.35), (0.45, 0.0)])
            elif move == "big_nod":  # (the rig tab's nod: VARY_BIG_NOD)
                head.pulse("head_pitch", s.stop, [(a, v * size) for a, v in VARY_BIG_NOD])
            elif move == "tilt_hold":  # (a tilt held, to a side)
                head.pulse("head_tilt", s.stop, [(a, v * size * end_side) for a, v in VARY_TILT_HOLD])
                varied["side"] = end_side
            elif closes and end_move == "double":  # (a statement closed with two small nods: VARY_END)
                v = 0.2 * h
                nod_head(head, s.stop, [(-0.35, 0.0), (-0.12, v), (0.06, 0.2 * v), (0.24, v), (0.55, 0.0)], small=True)
                varied["end"] = "double"
            elif closes:  # (a nod, or a nod leaning to a side)
                lean = end_move == "tilt" and mood.tremble <= 0.01
                nod_head(head, s.stop, [(-0.3, 0.0), (0.0, (0.2 if lean else 0.3) * h), (0.4, 0.0)], small=True)
                if lean:
                    v = VARY_TILT * end_side * h
                    # (not grown: a lean, below a question's tilt, HEAD_GAIN)
                    head.pulse("head_tilt", s.stop, [(-0.25, 0.0), (0.05, v), (0.45, v), (0.85, 0.0)])
                varied["end"] = "tilt" if lean else "nod"
            if varied.get("end", "").endswith("tilt"):
                varied["side"] = end_side
            # between sentences of a long line: now and then a look away, back before speaking on
            looking = move in ("look_aside", "look_up", "look_down")
            if k < len(sentences) - 1 and rng.random() < mood.look_away and not looking:
                glance(s.stop, max(pause, 0.3), mood, 0.3)
            if looking:  # (the eyes far away and back, the head with them)
                if move == "look_aside":  # (aside, the feeling's own way where it has one; the head turning with them)
                    x, y = mood.look_to or (1.0, 0.05)
                    far = VARY_LOOK_FAR / max(abs(x), abs(y))
                    x, y, tilt, pitch = x * far * end_side, y * far, 0.0, 0.0
                else:  # (up and aside, thinking; down and back up)
                    x, y, tilt, pitch = VARY_LOOK_UP if move == "look_up" else VARY_LOOK_DOWN
                    x, tilt = x * end_side, tilt * end_side
                hold = max(pause, 0.5)
                for ch, v in (("gaze_x", x), ("gaze_y", y)):
                    gaze.pulse(ch, s.stop, [(0.0, 0.0), (0.15, v), (hold, v), (hold + 0.2, 0.0)])
                for ch, v in (("head_turn", VARY_LOOK_HEAD * x), ("head_tilt", tilt * size), ("head_pitch", pitch * size)):
                    if v:
                        head.pulse(ch, s.stop + GAZE_FOLLOW_LAG, [(0.0, 0.0), (0.3, v), (hold, v), (hold + 0.35, 0.0)])
                gaze_shifts.extend([s.stop + 0.1, s.stop + hold + 0.15])
                varied["side"] = end_side
            bursts = [x for x in beats_of if LAUGH in x[3]] if not bitter else []
            if bursts:  # a laugh: each burst tosses the head back and bounces the body, the "^ ^" eyes and raised
                # cheeks come a moment before the first and stay to the end of the last (one look, not by bursts)
                for a, b, *_ in bursts:
                    d = b - a
                    head.pulse("head_nod", a, [(0.0, 0.0), (LAUGH_TOSS_AT * d, -LAUGH_TOSS * mood.head), (d, 0.0)])
                    body.pulse("bounce", a, [(0.0, 0.0), (LAUGH_BOUNCE_AT * d, 1.0), (d, 0.0)])
                a0, b1 = bursts[0][0], bursts[-1][1]
                for ch, v in (("eye_smile", 0.75), ("cheek_raise", 0.6)):
                    accent.pulse(ch, a0, [(-0.3, 0.0), (0.0, v), (b1 - a0, v), (b1 - a0 + 0.4, 0.0)])
            elif any(w in s.text for w in LAUGHTER) and not bitter:  # a laugh said by a voice (its own timing): "^ ^" a moment
                accent.pulse("eye_smile", s.start, [(-0.1, 0.0), (0.15, 0.75), (0.9, 0.75), (1.2, 0.0)])
            if s.hold and not quiet and s.stop - s.start >= 0.6:  # held in: said looking down and aside
                side, a, b = rng.choice((-1, 1)), s.start + 0.05, max(s.start + 0.4, s.stop - SPEAK_BACK)
                for ch, v in (("gaze_x", HOLD_LOOK[0] * side * GAZE_GAIN), ("gaze_y", HOLD_LOOK[1] * GAZE_GAIN)):
                    look.pulse(ch, a, [(0.0, 0.0), (0.25, v), (b - a, v), (b - a + 0.25, 0.0)])  # (small: GAZE_GAIN)
                gaze_shifts.extend([a + 0.1, b + 0.1])
            elif (mood.look_to and mood.look_away >= SPEAK_AWAY_FROM and s.stop - s.start >= SPEAK_AWAY_MIN
                    and not quiet and not parts.get("eye_contact")  # (a quiet peak, a plea: the eyes on the listener)
                    and not any(tag.startswith("시선") for tag in s.tags) and rng.random() < mood.look_away):
                x, y = mood.look_to  # said looking away, back for the last words (SPEAK_AWAY_*)
                side, a, b = rng.choice((-1, 1)), s.start + 0.1, s.stop - SPEAK_BACK
                for ch, v in (("gaze_x", x * side * SPEAK_AWAY_SIZE * GAZE_GAIN), ("gaze_y", y * SPEAK_AWAY_SIZE * GAZE_GAIN)):
                    look.pulse(ch, a, [(0.0, 0.0), (0.25, v), (b - a, v), (b - a + 0.25, 0.0)])  # (small: GAZE_GAIN)
                gaze_shifts.extend([a + 0.1, b + 0.1])
            direct(s, rng, accent, head, look, gaze_shifts, answer)
            shown = max(s.emotion, key=s.emotion.get)
            if (heard[0] in MASKED and shown in ("calm", "joy", "neutral") and any(w in s.text for w in MASKS)
                    and not any(tag.startswith("속마음") for tag in s.tags)
                    and k not in passing):  # (not over a glance: one flicker at a time, budget)
                micro(s, MASKED[heard[0]], accent, look)  # "괜찮아" after sad news: the worry shows through
                heard[0] = None
            sentence_ends.append(s.stop + 0.05)
            t = s.stop + (min(pause, AT_ONCE_PAUSE) if s.cap else pause)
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
    swaps = []  # the pupils and what takes their place swap under a blink (hearts for eyes): the lids shut then
    for e in effects:
        if effect_clip(e[2])[3]:
            on, off = e[0] + EFFECT_EASE / 2, e[1] - EFFECT_EASE / 2
            swaps += [on - 0.1, off - 0.1]
            covered.append((on + 0.5, off - 0.3))  # and no blink over them meanwhile
    rest_at = max([t + 0.3] + [b + EASE_IN for _, b in covered] + [e[1] for e in effects])
    emotion_to({}, rest_at, last=True)
    mood_from({}, 0.0, rest_at)
    duration = max(t + END_REST + 0.3, rest_at + END_REST, script.get("until", 0.0))  # (a chat: as long as the
    # other avatar's)
    if gestures:  # a gesture plays to its end, back at rest
        last_start, last = gestures[-1]
        duration = max(duration, last_start + gesture_motion(last).frames / FPS + 0.3)
    for start, name in marks:  # and a mark to its end
        m, _, f0, f1 = mark_clip(name)
        duration = max(duration, start + (f1 - f0) / m.fps + 0.2)
    duration = max([duration] + [e[1] + 0.3 for e in effects])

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
    waiting = lambda at: any(a <= at < b for a, b in waits)  # noqa: E731
    while k < duration - 0.5:
        wanted.append(k)
        lo, hi = IDLE_BLINK_EVERY if waiting(k) else mood_at(k).blink_every  # (waiting: more often, it stood too still)
        k += lo + (hi - lo) * rng.random()
    placed = []  # the onsets' blinks first, then the others where there is room (0.8 s apart)
    placed = [at for at in swaps if 0.1 < at < duration - 0.3]
    for at in sorted(onsets) + sorted(wanted):
        if any(abs(at - p) < 0.8 for p in placed) or not 0.2 < at < duration - 0.3:
            continue
        if any(accent.value("wink", at + dt) > 0.01 for dt in (0.0, 0.1, 0.2)) or \
                any(a - 0.3 < at < b for a, b in covered):
            continue
        placed.append(at)
    for at in placed:
        slow = mood_at(at).blink_len * (IDLE_BLINK_LEN if waiting(at) else 1.0)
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
    return Performance(duration, layers, beats, gestures, lines, marks, alive, gesture_sizes,
                       [tuple(e) for e in effects], clean_gains(script.get("gains")), wholes=wholes)


def performance_motion(script, name="acting", fps=FPS, motion_type="human"):
    """(Motion, Performance) of a script: every frame the pose the actor holds then, and the body's breath,
    lean and gestures (a special item's motion type: its versions of the gestures, no arms)."""
    perf = perform(script)
    return _motion(perf, name, fps, motion_type), perf


def _motion(perf, name, fps, motion_type):
    import motion_types
    m = fc.pose_motion(perf.poses(fps), name=name, fps=fps, bodies=perf.bodies(fps, motion_type))
    frames = int(round(perf.duration * fps))
    for start, end, effect in perf.effects:  # the effects' shapes (a heart eye beating, the water welling), which no
        clip, _, morphed, _, a, b = effect_clip(effect)  # channel sets: as their motion morphs them, looping
        k0 = int(round(start * fps))
        for part in morphed:
            for target, track in clip.morphs.get(part, {}).items():
                was = m.morphs.get(part, {}).get(target)
                on = lambda k: start <= k / fps <= end  # noqa: E731
                m.morphs.setdefault(part, {})[target] = Track(
                    [(k, float(track.value(a + (k - k0) % (b - a + 1))) if on(k) else
                      float(was.value(k)) if was is not None else float(track.value(a))) for k in range(frames + 1)])
    for i, until in perf.wholes.items():  # an emotion motion whole: its face shapes over the acting's (its head: bodies)
        start, name = perf.gestures[i]
        face = whole_face(name, motion_type)
        if face is None:
            continue
        k0, ease = int(round(start * fps)), whole_ease(fps)
        end = None if until is None else until * fps - k0
        w = [whole_weight(k - k0, face["span"], ease, end) for k in range(frames + 1)]
        at = lambda k: max(0, min(face["frames"], k - k0))  # noqa: E731
        for part, targets in face["morphs"].items():
            for target, track in targets.items():
                was = m.morphs.get(part, {}).get(target)
                base = [float(was.value(k)) if was is not None else 0.0 for k in range(frames + 1)]
                m.morphs.setdefault(part, {})[target] = Track(
                    [(k, base[k] + (float(track.value(at(k))) - base[k]) * w[k]) for k in range(frames + 1)],
                    [LINEAR] * frames)
        for part, track in face["opacity"].items():
            was = m.opacity.get(part)
            base = [float(was.value(k)) if was is not None else fc.rest_opacity(part) for k in range(frames + 1)]
            m.opacity[part] = Track([(k, base[k] + (float(track.value(at(k))) - base[k]) * w[k])
                                     for k in range(frames + 1)], [LINEAR] * frames)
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
    return {"lines": chat.get("lines", []), "me": me, "rate": chat.get("rate"), "toward": CHAT_SIDES[me] * CHAT_LOOK,
            "at_once": chat.get("at_once"), **({"gains": chat["gains"]} if chat.get("gains") else {})}


def chat_motions(chat, fps=FPS, motion_types=None):
    """{who: (Motion, Performance)} of both avatars of a chat, as long as each other (motion_types: {who: its
    motion type})."""
    perfs = {who: perform(chat_script(chat, who)) for who in CHAT_SIDES}
    until = max(p.duration for p in perfs.values())
    perfs = {who: p if p.duration == until else perform({**chat_script(chat, who), "until": until})
             for who, p in perfs.items()}
    return {who: (_motion(p, f"chat_{who}", fps, (motion_types or {}).get(who, "human")), p)
            for who, p in perfs.items()}
