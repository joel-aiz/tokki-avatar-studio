"""What the alternative tokens (alts.json) are worth: face distributions per sentence, an oracle bound, re-ranking
toward a close runner-up the word rules agree with, and the strong / whole gates on the new certainty vs raw fp."""
import json, sys, glob, math, collections, statistics
sys.path.insert(0, '/Users/joel/Workspace/projects/tokki-models/acting/contract')
sys.path.insert(0, '/Users/joel/Workspace/projects/avatar-studio/pipeline')
import contract as cc
import acting

ALTS = sys.argv[1] if len(sys.argv) > 1 else 'build/judgment_alts.json'
alts = json.load(open(ALTS))
preds = json.load(open('/Users/joel/Workspace/projects/tokki-models/acting/results/v5/preds_v5.json'))
FD = json.load(open('/Users/joel/Workspace/projects/tokki-models/acting/data/face_distance.json'))
FACES = cc.FACES
floor = statistics.median(FD['steps'].values())
CLOSE = {frozenset(p) for p in cc.SPEC['close']}
LADDER = cc.SPEC['ladder']


def face_of(n): return cc.SPLIT.get(n, (n, 'none'))[0] if '+' not in n else n.split('+')[0]
def ff(n): return cc.JOIN[face_of(n), 'none']
def diff(a, b):
    fa, fb = ff(a), ff(b)
    return 0.0 if fa == fb else FD['pairs'].get(f"{fa}|{fb}", FD['pairs'].get(f"{fb}|{fa}", 1.0))
def name(b):
    pair = (b['face'], b.get('act', 'none')); return cc.JOIN.get(pair) or (b['face'] if pair[1] == 'none' else f"{pair[0]}+{pair[1]}")
def near(a, b):  # faces (feel names of faces) the actor eases between, or a ladder step
    return a == b or frozenset((a, b)) in CLOSE or LADDER.get(a) == b or LADDER.get(b) == a


def face_dist(tokens, line_start):
    """{face: p} from the top alternatives at the first token of a beat line (renormalized over faces)."""
    t = tokens[line_start]
    out = collections.defaultdict(float)
    amb = 0.0
    for tok, lp in t['top']:
        s = tok.strip()
        if not s:
            continue
        p = math.exp(lp)
        exact = [f for f in FACES if f == s]
        pref = [f for f in FACES if f.startswith(s) and f != s]
        if exact:
            out[exact[0]] += p
        elif len(pref) == 1:
            out[pref[0]] += p
        elif pref:
            amb += p  # a prefix several faces share: not assignable
    z = sum(out.values())
    return ({f: p / z for f, p in out.items()} if z else {}), amb


rows = []
for f in sorted(glob.glob('/Users/joel/Workspace/projects/tokki-models/acting/data/eval_v4/*.jsonl')):
    part = f.split('/')[-1][:-6]
    for line in open(f):
        if not line.strip():
            continue
        c = json.loads(line)
        for mi, m in enumerate(c['messages']):
            key = f"{c['id']}/{mi}"
            got = alts.get(key)
            if not got:
                continue
            sents = cc.sentences_of(m['text'])[:cc.MAX_BEATS]
            parsed = cc.v4_parse(got['text'], len(sents))
            if not parsed:
                continue
            # token index where each line starts
            starts, pos, at = [], 0, 0
            text = ''
            for i, t in enumerate(got['tokens']):
                if at == len(text) and (text == '' or text.endswith('\n')):
                    starts.append(i)
                text += t['token']; at = len(text)
            lines = got['text'].split('\n')
            for k, (s, rb) in enumerate(zip(sents, m['beats'])):
                if k >= len(parsed['beats']) or k >= len(starts):
                    break
                pb = parsed['beats'][k]
                dist, amb = face_dist(got['tokens'], starts[k])
                old = preds.get(key, [None] * 9)[k] if key in preds and k < len(preds[key]) else None
                mix, _ = acting.classify(s); plain = acting.plain(s)
                emo = acting.emoji_feeling(s)
                rows.append(dict(part=part, s=s, ref=name(rb), pred=name(pb), old=old and name(old), fp_old=old and old.get('fp'),
                                 dist=dist, amb=amb, rule=None if plain else max(mix, key=mix.get), emoji=emo and emo[0],
                                 lv=rb['lv'], plv=pb['lv'], syll=len([ch for ch in s if '가' <= ch <= '힣'])))

ko = [r for r in rows if r['part'] not in ('en', 'ja')]
print('sentences', len(rows), 'korean', len(ko))
same = sum(r['old'] == r['pred'] for r in ko if r['old']); print('label same as preds_v5 (server 0.4.0 -> 0.7.0):', same, '/', sum(1 for r in ko if r['old']))
print('ambiguous prefix mass: mean %.4f, >0.05 in %d' % (statistics.mean(r['amb'] for r in ko), sum(r['amb'] > 0.05 for r in ko)))
for r in ko:
    r['ok'] = ff(r['pred']) == ff(r['ref'])
    top = sorted(r['dist'].items(), key=lambda kv: -kv[1])
    r['top'] = top
    r['p1'] = top[0][1] if top else 0.0
    r['p2'] = top[1][1] if len(top) > 1 else 0.0
    r['face1'] = top[0][0] if top else face_of(r['pred'])
    r['group'] = sum(p for f, p in top if near(cc.JOIN[f, 'none'], cc.JOIN[r['face1'], 'none'])) if top else 0.0
n = len(ko)
print('top-1 of dist == greedy face:', sum(r['face1'] == face_of(r['pred']) for r in ko), '/', n)
print('face accuracy greedy %.3f' % (sum(r['ok'] for r in ko) / n))
# oracle
for k in (1, 2, 3):
    print(f'ref face within top-{k}:', sum(face_of(r['ref']) in [f for f, _ in r['top'][:k]] for r in ko) / n)
# re-ranking toward the runner-up the rules/emoji agree with
print('\nre-rank: switch to 2nd face when it equals the rule/emoji face and p1-p2 < m')
for m in (0.1, 0.2, 0.3, 0.4, 0.5, 1.0):
    gain = loss = sw = 0
    for r in ko:
        if len(r['top']) < 2:
            continue
        f2 = r['top'][1][0]
        ev = r['emoji'] or (face_of(r['rule']) if r['rule'] else None)
        if ev == f2 and (r['p1'] - r['p2']) < m:
            sw += 1
            was, now = r['ok'], f2 == face_of(r['ref'])
            gain += (now and not was); loss += (was and not now)
    print(f'  m={m}: switched {sw}, gained {gain}, lost {loss}, net {gain - loss}')
# certainty frontiers: strong gate (model lv>=2)
def frontier(label, cert):
    out = []
    for t in (0.5, 0.6, 0.7, 0.8, 0.9):
        strong = [r for r in ko if r['plv'] >= 2 and cert(r) >= t]
        if strong:
            out.append(f"{t}: {len(strong)}/{sum(r['ok'] for r in strong) / len(strong):.3f}/{sum(diff(r['pred'], r['ref']) > 0.05 for r in strong)}")
    print(f'{label}: ' + ' | '.join(out))
print('\nstrong gate: threshold: n/precision/big-wrong')
frontier('raw fp (old)', lambda r: r['fp_old'] if r['fp_old'] is not None else 1.0)
frontier('p1 (face dist)', lambda r: r['p1'])
frontier('group prob', lambda r: r['group'])
frontier('margin', lambda r: r['p1'] - r['p2'])
def matched(label, cert):
    base = sum(1 for r in ko if r['plv'] >= 2 and (r['fp_old'] or 1.0) >= 0.5)
    order = sorted([r for r in ko if r['plv'] >= 2], key=lambda r: -cert(r))[:base]
    print(f'  {label} at baseline n={base}: precision {sum(r["ok"] for r in order) / base:.3f}, big {sum(diff(r["pred"], r["ref"]) > 0.05 for r in order)}')
for label, cert in (('raw fp', lambda r: r['fp_old'] or 1.0), ('p1', lambda r: r['p1']), ('group', lambda r: r['group']), ('margin', lambda r: r['p1'] - r['p2'])):
    matched(label, cert)
# whole gate at sentence level
cands = [r for r in ko if r['syll'] <= 8 and r['plv'] >= 2]
print('\nwhole gate (sentence level, <=8 syll, lv>=2):', len(cands))
for label, cert, ts in (('fp', lambda r: r['fp_old'] or 1.0, (0.8,)), ('p1', lambda r: r['p1'], (0.8, 0.9, 0.95)), ('group', lambda r: r['group'], (0.9, 0.95, 0.98))):
    for t in ts:
        sel = [r for r in cands if cert(r) >= t]
        print(f'  {label}>={t}: n {len(sel)} face right {sum(r["ok"] for r in sel)} ({sum(r["ok"] for r in sel) / max(1, len(sel)):.2f}) exact {sum(r["pred"] == r["ref"] for r in sel)}')
# low-fp sentences: how many are "split between near faces" (group high) vs truly unsure
low = [r for r in ko if (r['fp_old'] or 1.0) < 0.5]
print('\nfp<0.5 sentences', len(low), 'group>=0.8 among them', sum(r['group'] >= 0.8 for r in low), 'their face accuracy', sum(r['ok'] for r in low if r['group'] >= 0.8), '| rest accuracy', sum(r['ok'] for r in low if r['group'] < 0.8), '/', sum(r['group'] < 0.8 for r in low))

# flow as the prior for the runner-up: the same speaker's previous greedy face in the conversation
prev = {}
for r in ko:
    r['prev'] = None
import re
for f in sorted(glob.glob('/Users/joel/Workspace/projects/tokki-models/acting/data/eval_v4/*.jsonl')):
    if f.split('/')[-1][:-6] in ('en', 'ja'):
        continue
    for line in open(f):
        if not line.strip():
            continue
        c = json.loads(line); last = {}
        for mi, m in enumerate(c['messages']):
            key = f"{c['id']}/{mi}"
            mine = [r for r in ko if r['s'] in cc.sentences_of(m['text'])[:cc.MAX_BEATS]]
            for r in mine:
                if r['prev'] is None:
                    r['prev'] = last.get(m['who'], '-')
            if mine:
                last[m['who']] = mine[-1]['face1']
print('\nre-rank toward the 2nd face when it equals the previous face of the same speaker (flow)')
for m in (0.1, 0.2, 0.3, 0.5):
    gain = loss = sw = 0
    for r in ko:
        if len(r['top']) < 2 or not r['prev'] or r['prev'] == '-':
            continue
        f2 = r['top'][1][0]
        if r['prev'] == f2 and (r['p1'] - r['p2']) < m:
            sw += 1; was, now = r['ok'], f2 == face_of(r['ref']); gain += (now and not was); loss += (was and not now)
    print(f'  m={m}: switched {sw}, gained {gain}, lost {loss}, net {gain - loss}')
print('re-rank when BOTH rule and flow name the 2nd face')
for m in (0.3, 0.5, 1.0):
    gain = loss = sw = 0
    for r in ko:
        if len(r['top']) < 2 or not r['prev'] or r['prev'] == '-' or not r['rule']:
            continue
        f2 = r['top'][1][0]
        if r['prev'] == f2 and face_of(r['rule']) == f2 and (r['p1'] - r['p2']) < m:
            sw += 1; was, now = r['ok'], f2 == face_of(r['ref']); gain += (now and not was); loss += (was and not now)
    print(f'  m={m}: switched {sw}, gained {gain}, lost {loss}, net {gain - loss}')
# the near-pair case: when top-2 are near faces, how often is the ref one of the two?
pairs = [r for r in ko if len(r['top']) >= 2 and near(cc.JOIN[r['top'][0][0], 'none'], cc.JOIN[r['top'][1][0], 'none']) and r['p2'] >= 0.2]
print('top-2 near faces with p2>=0.2:', len(pairs), 'ref is 1st', sum(face_of(r['ref']) == r['top'][0][0] for r in pairs), '2nd', sum(face_of(r['ref']) == r['top'][1][0] for r in pairs))
