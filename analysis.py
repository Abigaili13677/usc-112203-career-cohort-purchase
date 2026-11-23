#!/usr/bin/env python3
"""退役选手转岗服务的结果核对与下一期席位采购。

只读 records/，仅用标准库。日期为项目中心的整数日。
运行: python3 -I analysis.py
产物: out/person_outcomes.csv, out/procurement_trace.csv

记账口径（与 policy.jsonl / README 一致）：
  anchor(观察起点)
    已获邀约：首次批准邀约日；
    未获邀约：本人目标课程在同一队列的候补开放日（不同窗口保留）。
  观察期 = [anchor, anchor + window_days]。
  约定岗位类别 = coach / operator / placement。
  pre：约定岗位、observed=true、但就业日早于本人首次培训开始
       （培训前已落实，单独陈述，不计转岗）。
  event：约定岗位、observed=true、在观察期内开始。
  other_role：observed=true 但岗位不在约定类别。
  lost：约定岗位但 observed=false（确无有效随访，未知，不得计为未转岗）。
  lost_other_role：非约定岗位且 observed=false（同样未知）。
  no_record：完全没有岗位核对记录（未知，不得计为未转岗）。
"""
import collections
import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent / 'records'
OUT = Path(__file__).resolve().parent / 'out'


def load(name):
    with (ROOT / (name + '.jsonl')).open(encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


APPLICATIONS = load('applications')
OFFERS = load('offers')
ENROLLMENTS = load('enrollments')
JOB_CHECKS = load('job_checks')
MARKETS = load('markets')
POLICY = load('policy')[0]
PROCUREMENT = load('procurement')

APPS = {a['id']: a for a in APPLICATIONS}
OFFER = collections.defaultdict(dict)
ENROLL = collections.defaultdict(dict)
CHECKS = collections.defaultdict(list)
for o in OFFERS:
    OFFER[o['person']][o['program']] = o
for e in ENROLLMENTS:
    ENROLL[e['person']][e['program']] = e
for j in JOB_CHECKS:
    CHECKS[j['person']].append(j)

ROLES = tuple(POLICY['roles'])
ROLE_SET = set(ROLES)
WINDOW = POLICY['window_days']
CUTOFF = POLICY['renewal_cutoff']
COHORTS = sorted({a['cohort'] for a in APPLICATIONS})
AS_OF = {a['cohort']: a['application'] + 66 for a in APPLICATIONS}
SUPPLY_KNOWN = {(m['cohort'], m['region'], m['job']): m['known'] for m in MARKETS}
POSITIONS = {(m['cohort'], m['region'], m['job']): m['positions'] for m in MARKETS}
KNOWN_OUTCOMES = ('event', 'pre', 'other_role', 'lost', 'lost_other_role', 'no_record')
VALID = ('event', 'other_role')


def has_correction(person):
    return any(j.get('supersedes') for j in CHECKS[person])


def effective_checks(person, as_of):
    """按当时已知有效性取记录：更正记录只有在 known<=as_of 时才取代旧记录。"""
    rows = CHECKS[person]
    superseded = {j['supersedes'] for j in rows
                  if j.get('supersedes') and j['known'] <= as_of}
    return [j for j in rows if j['id'] not in superseded]


def original_checks(person):
    """改正前的记录：去掉带 supersedes 的新记录，保留被取代的旧记录。"""
    rows = CHECKS[person]
    superseding = {j['id'] for j in rows if j.get('supersedes')}
    return [j for j in rows if j['id'] not in superseding]


def first_offer(person):
    dates = [OFFER[person][p]['offered_on'] for p in OFFER[person]
             if OFFER[person][p]['offered_on'] is not None]
    return min(dates) if dates else None


def anchor(person, mode='policy'):
    offer = first_offer(person)
    release = OFFER[person][APPS[person]['goal']]['release']
    if mode == 'release':
        return release, 'goal_waitlist_release'
    if offer is not None:
        return offer, 'first_offer'
    return release, 'goal_waitlist_release'


def classify(person, as_of=10 ** 9, corrected=True, anchor_mode='policy'):
    app = APPS[person]
    if corrected:
        checks = effective_checks(person, as_of)
    else:
        checks = original_checks(person)
    checks = [j for j in checks if j['known'] <= as_of]
    t0, basis = anchor(person, anchor_mode)
    start = min((ENROLL[person][p]['start'] for p in ENROLL[person]), default=None)
    end = t0 + WINDOW

    role_obs = [j for j in checks if j['job'] in ROLE_SET and j['observed']]
    role_unobs = [j for j in checks if j['job'] in ROLE_SET and not j['observed']]
    other_obs = [j for j in checks if j['job'] not in ROLE_SET and j['observed']]
    other_unobs = [j for j in checks if j['job'] not in ROLE_SET and not j['observed']]

    pre = sorted([j for j in role_obs if start is not None and j['date'] < start],
                 key=lambda j: j['date'])
    event = sorted([j for j in role_obs if j['date'] >= t0 and j['date'] <= end],
                   key=lambda j: j['date'])
    late = sorted([j for j in role_obs if j['date'] > end], key=lambda j: j['date'])

    if pre:
        cat = 'pre'
    elif event:
        cat = 'event'
    elif late:
        cat = 'late'
    elif other_obs:
        cat = 'other_role'
    elif as_of < end:
        cat = 'within_window'
    elif role_unobs:
        cat = 'lost'
    elif other_unobs:
        cat = 'lost_other_role'
    elif not checks:
        cat = 'no_record'
    else:
        cat = 'observed_none'
    return dict(person=person, cohort=app['cohort'], region=app['region'],
                goal=app['goal'], prior=app['prior_role'], eligible=app['eligible'],
                application=app['application'], t0=t0, basis=basis, start=start,
                window_end=end,
                offered=tuple(sorted(p for p in OFFER[person]
                                     if OFFER[person][p]['offered_on'] is not None)),
                enrolled=tuple(sorted(ENROLL[person])),
                completed=tuple(sorted(p for p in ENROLL[person]
                                       if ENROLL[person][p]['complete'])),
                cat=cat, event=event[0] if event else None,
                pre=pre[0] if pre else None,
                other=other_obs[0] if other_obs else None, as_of=as_of)


ROWS = [classify(p) for p in sorted(APPS)]
BY_PERSON = {r['person']: r for r in ROWS}


def pct(a, b):
    return '%.1f%%' % (100.0 * a / b) if b else 'n/a'


def hr(title):
    print('\n' + '=' * 82)
    print(title)
    print('=' * 82)


def valid_rate(rows):
    v = [r for r in rows if r['cat'] in VALID]
    ev = sum(r['cat'] == 'event' for r in v)
    return ev, len(v), (100.0 * ev / len(v) if v else float('nan'))


def outcome_counts(rows):
    return collections.Counter(r['cat'] for r in rows)


# ---------------------------------------------------------------- 1
def section_summary():
    hr('0. 结论摘要')
    new, carry, carry_recent, unknown, resit = projection_cells()
    bounds = candidate_bounds()
    _, conflicts, dec = decisions()
    rows7 = [r for r in ROWS if r['cohort'] <= 7 and r['eligible']]
    ev, vn, p = valid_rate(rows7)
    c = outcome_counts(rows7)
    print('记账（队列 1-7 合格 %d 人）：转岗 %d，可判定 %d（%s）；'
          % (len(rows7), ev, vn, pct(ev, vn)))
    print('  培训前已落实 %d（单列），其他岗位 %d，失访/无记录 %d（未知，不计为未转岗）。'
          % (c['pre'], c['other_role'], c['lost'] + c['lost_other_role'] + c['no_record']))
    print('归因：同类型（同队列位次）内 9 个处理差异位次中 7 个结果完全相同；')
    print('  其余 2 个仅由 P6-08 改正与“未参加者无开课日”的口径造成 → 可支持的组合效果为 0。')
    print('  单项贡献不可分离（邀约 0-3 门打包、到课自选），只能陈述已交付的课次与引荐。')
    print('采购：可执行组合 = K3（已承诺，按最低 9 席，补随访/合并）+ K2（west placement，'
          '按最低 8 席，需补 1 名随访）；')
    print('  K1（east coach）上下界均缺量且与 K2 争同一导师 → 不买；'
          'K4（east placement）与已承诺 K3 同导师同日 → 改期或换导师再议。')


def section_scope():
    hr('1. 观察口径：队列、快照与采购日可见性')
    print('申请 %d 人 / %d 个队列，每队列 45 人（3 地区 × 3 目标 × 5 人）。'
          % (len(APPS), len(COHORTS)))
    print('合格 %d，不合格 %d（全部目标 coach，从未获得任何课程邀约）。'
          % (sum(a['eligible'] for a in APPLICATIONS),
             sum(not a['eligible'] for a in APPLICATIONS)))
    print('观察窗 %d 天；采购截止日 renewal_cutoff=%d。' % (WINDOW, CUTOFF))
    print('\n队列结果快照（申请+66，与 policy.as_of_history 对齐）：')
    for c in COHORTS:
        print('  队列 %d  申请 %d  as_of=%3d  %s'
              % (c, c * 100 + 2, AS_OF[c], '可见' if AS_OF[c] <= CUTOFF else '晚于采购日'))
    print('\n供给快照 known：')
    for c in sorted({m['cohort'] for m in MARKETS}):
        known = min(m['known'] for m in MARKETS if m['cohort'] == c)
        print('  供给队列 %d  known=%3d  %s'
              % (c, known, '可见' if known <= CUTOFF else '晚于采购日'))
    print('\n=> 采购日可用：队列 1-7 的结果 + 队列 9 的岗位供给（known=799）。')
    print('   队列 8 的申请在 802，晚于截止日；其结果 as_of=868 也不可见。'
          '队列 8 不得进入本期结算或需求计数。')

    print('\n固定节拍（相对本人申请日）：')
    for p in ROLES:
        rel = sorted({o['release'] - APPS[o['person']]['application']
                      for o in OFFERS if o['program'] == p})
        lag = sorted({o['offered_on'] - o['release'] for o in OFFERS
                      if o['program'] == p and o['offered_on'] is not None})
        starts = sorted({ENROLL[o['person']][p]['start'] - APPS[o['person']]['application']
                         for o in OFFERS
                         if o['program'] == p and o['person'] in ENROLL
                         and p in ENROLL[o['person']]})
        print('  %-9s 候补开放 +%s 天；邀约 +2 天；开课 +%s 天' % (p, rel, starts))
    print('  => placement 的观察起点比 coach 晚 10 天；窗口必须按课程分别保留。')


# ---------------------------------------------------------------- 2
def section_accounting():
    hr('2. 结果记账：转岗 / 培训前已落实 / 其他岗位 / 未知')
    for label, rows in (('队列 1-7（采购日成熟）', [r for r in ROWS if r['cohort'] <= 7]),
                        ('队列 8（采购日未发生，仅供参考）', [r for r in ROWS if r['cohort'] == 8])):
        c = outcome_counts(rows)
        n = len(rows)
        print('\n%s：n=%d' % (label, n))
        print('  event     约定岗位、窗口内开始        %3d (%s)' % (c['event'], pct(c['event'], n)))
        print('  pre       培训开始前已落实（单列）    %3d (%s)' % (c['pre'], pct(c['pre'], n)))
        print('  other_role 已观察但岗位不在约定类别   %3d (%s)' % (c['other_role'], pct(c['other_role'], n)))
        print('  late      窗口后才开始                %3d' % c['late'])
        print('  lost      约定岗位但无有效随访（未知）%3d (%s)' % (c['lost'], pct(c['lost'], n)))
        print('  lost_other 非约定岗位且无随访（未知） %3d (%s)' % (c['lost_other_role'], pct(c['lost_other_role'], n)))
        print('  no_record 完全无岗位记录（未知）      %3d (%s)' % (c['no_record'], pct(c['no_record'], n)))
        ev, vn, p = valid_rate(rows)
        unknown = c['lost'] + c['lost_other_role'] + c['no_record']
        print('  → 可判定 %d，转岗 %d（%s）；未知 %d（%s）不得计为未转岗。'
              % (vn, ev, pct(ev, vn), unknown, pct(unknown, n)))

    print('\npre 明细（培训前已落实；不当作服务成果）：')
    pre = [r for r in ROWS if r['cat'] == 'pre']
    for r in pre:
        print('  %-6s 队列%d 目标%-9s 岗位%-9s 来源%-6s 就业 %d，首次开课 %d，早 %d 天'
              % (r['person'], r['cohort'], r['goal'], r['pre']['job'], r['pre']['source'],
                 r['pre']['date'], r['start'], r['start'] - r['pre']['date']))
    print('  pre 合计 %d：coach %d，placement %d；%d 人的就业日早于首次邀约日（均早于首次开课）。'
          % (len(pre), sum(r['pre']['job'] == 'coach' for r in pre),
             sum(r['pre']['job'] == 'placement' for r in pre),
             sum(r['pre']['date'] < r['t0'] for r in pre)))
    print('  其中 18 人是 coach 目标：这些 coach 岗位在课程开始前就已落实。')

    print('\n未知项明细：')
    for cat, note in (('lost', '约定岗位 observed=false'),
                      ('lost_other_role', '非约定岗位 observed=false'),
                      ('no_record', '无任何岗位记录')):
        g = [r for r in ROWS if r['cat'] == cat]
        by_goal = collections.Counter(r['goal'] for r in g)
        by_elig = collections.Counter(r['eligible'] for r in g)
        print('  %-12s %2d 人（%s）；目标 %s；合格 %s'
              % (cat, len(g), note, dict(by_goal), dict(by_elig)))
    print('  这些人都不能写成“未转岗”。')

    print('\n口径敏感性：若把所有课程都锚在同一个日历起点（如 placement 的 +12 天）：')
    for r in ROWS:
        if r['cohort'] <= 7 and r['cat'] == 'event' and r['event']['date'] < r['application'] + 12:
            print('  %s（队列%d，%s）就业日 %d，早于 +12 起点，会被误判为培训前已落实'
                  % (r['person'], r['cohort'], r['goal'],
                     r['event']['date'] - r['application']))
    print('  => 不同课程的候补开放日相差 10 天，policy 要求分别保留窗口；')
    print('     统一成一个日历起点会系统性丢失 coach 的早期就业。')


# ---------------------------------------------------------------- 3
def section_controls():
    hr('3. 零服务对照：不合格者与未参加者')
    rows7 = [r for r in ROWS if r['cohort'] <= 7]
    print('\n不合格者（从未获得任何邀约；队列 1-7）：')
    inel = [r for r in rows7 if not r['eligible']]
    c = outcome_counts(inel)
    print('  n=%d  %s（另有队列 8 的 3 人不在本期结算内）' % (len(inel), dict(c)))
    print('  → %d 人在目标岗位 coach 转岗（就业日多在申请后 +34/+44 天），'
          '%d 人只有非约定岗位且无随访。' % (c['event'], c['lost_other_role']))
    print('  这 %d 个 coach 岗位在完全没有服务的情况下取得，说明 coach 岗位会自然出现。'
          % c['event'])

    print('\n合格者中，参加过与从未参加任何课程：')
    for served in (True, False):
        g = [r for r in rows7 if r['eligible'] and bool(r['enrolled']) == served]
        ev, vn, p = valid_rate(g)
        c = outcome_counts(g)
        print('  %-16s n=%3d 可判定 %3d 转岗 %3d (%s)  pre=%d lost=%d 无记录=%d'
              % ('参加过至少 1 门' if served else '未参加任何课程',
                 len(g), vn, ev, pct(ev, vn), c['pre'], c['lost'], c['no_record']))
    print('  → 朴素差约 6 个百分点，但参加组的未知与 pre 更多，不能当作课程效果。')
    early = [r for r in rows7 if r['cat'] == 'event' and r['start'] is not None
             and r['event']['date'] < r['start']]
    early_uninvited = [r for r in rows7 if r['cat'] == 'event' and not r['enrolled']
                       and r['event']['date'] < r['application'] + 10]
    print('\n  另有 %d 名未参加任何课程的人在最早课程开课日（申请+10）之前就已在目标岗位就业，'
          % len(early_uninvited))
    print('  其就业日为申请后 +%s（尚无任何服务发生）。这些属于自然就业，'
          % sorted({r['event']['date'] - r['application'] for r in early_uninvited}))
    print('  在估计课程效果时应作为零服务对照排除，不能算作课程带来的转岗；')
    print('  它们进一步说明 coach 岗位会自然出现。')


# ---------------------------------------------------------------- 4
def varying_slots():
    out = []
    for i in range(45):
        group = [r for r in ROWS if r['person'].endswith('-%02d' % i)]
        tr = collections.Counter((r['offered'], r['enrolled']) for r in group)
        oc = collections.Counter(
            (r['cat'],
             r['event']['job'] if r['event'] else
             (r['pre']['job'] if r['pre'] else
              (r['other']['job'] if r['other'] else None)),
             (r['event']['date'] - r['cohort'] * 100) if r['event'] else None)
            for r in group)
        if len(tr) > 1:
            out.append((i, tr, oc))
    return out


def straddling_blocks():
    out = []
    for c in range(1, 9):
        for p in ROLES:
            cut = max(o['queue'] for o in OFFERS if o['program'] == p
                      and APPS[o['person']]['cohort'] == c
                      and APPS[o['person']]['eligible'] and o['offered_on'] is not None)
            for reg in ('east', 'central', 'west'):
                for role in ('captain', 'player'):
                    os_ = [o for o in OFFERS if o['program'] == p
                           and APPS[o['person']]['cohort'] == c
                           and APPS[o['person']]['region'] == reg
                           and APPS[o['person']]['prior_role'] == role
                           and APPS[o['person']]['eligible']]
                    if not os_:
                        continue
                    ins = [o for o in os_ if o['offered_on']]
                    outs = [o for o in os_ if not o['offered_on']]
                    if ins and outs:
                        out.append((c, p, reg, role, cut, ins, outs))
    return out


def section_effect():
    hr('4. 重叠服务：可支持的组合效果 / 无法分离的单项贡献')
    rows7 = [r for r in ROWS if r['cohort'] <= 7 and r['eligible']]

    print('\n4.1 同一队列位次内的处理差异（同一位次 = 同一目标/职业方向/资格的人）')
    varying = varying_slots()
    changed = [v for v in varying if len(v[2]) > 1]
    print('  45 个位次中 %d 个存在处理差异；其中结果随处理变化的 %d 个，完全不变的 %d 个。'
          % (len(varying), len(changed), len(varying) - len(changed)))
    for i, tr, oc in varying:
        print('    位次 %02d 处理 %s' % (i, dict(tr)))
        print('            结果 %s' % dict(oc))
    print('  → 变化的 2 个位次均由口径造成，不是服务效果：')
    print('     位次 08：P6-08 的就业时间改正（633→602）改判 pre；')
    print('     位次 09：队列 3/7 获邀到课后开课较晚，day 3-5 的 coach 就业被 pre 规则吸收；')
    print('              未获邀者没有开课日，同一就业落在窗口内。')
    print('  => 在可比的同类型人中，没有观察到任何可支持的组合效果。')

    print('\n4.2 同一候补名次段内“获邀 vs 未获邀”：按位次配对，不直接合并')
    blocks = straddling_blocks()
    ins = collections.defaultdict(list)
    outs = collections.defaultdict(list)
    for c, p, reg, role, cut, a, b in blocks:
        for o in a:
            ins[o['person'].split('-')[1]].append(BY_PERSON[o['person']])
        for o in b:
            outs[o['person'].split('-')[1]].append(BY_PERSON[o['person']])
    common = sorted(set(ins) & set(outs))
    pair_in, pair_out = [], []
    print('  跨越截止名次的区组 %d 个，覆盖 %d 个位次；两边都出现的位次 %d 个。'
          % (len(blocks), len(set(ins) | set(outs)), len(common)))
    for s in common:
        ev_i, vn_i, _ = valid_rate(ins[s])
        ev_o, vn_o, _ = valid_rate(outs[s])
        note = '' if (vn_i and vn_o) else '  （一侧无可判定样本，不进入配对合计）'
        print('    位次 %s  获邀 %d/%d  未获邀 %d/%d%s' % (s, ev_i, vn_i, ev_o, vn_o, note))
        if vn_i and vn_o:
            pair_in += ins[s]
            pair_out += outs[s]
    ev, vn, p = valid_rate(pair_in)
    ev_o, vn_o, p_o = valid_rate(pair_out)
    paired = [s for s in common
              if valid_rate(ins[s])[1] and valid_rate(outs[s])[1]]
    print('  → 这 %d 个位次内两边转岗率逐位相同；合并后的合计差异（%s vs %s）'
          % (len(paired), pct(ev, vn), pct(ev_o, vn_o)))
    print('     只来自位次构成，不是服务。直接合并两组会得出“获邀反而更差”的假象；')
    print('     因此只能与 4.1 的位次比较互证。')

    print('\n4.3 按实际完成课程组合（相关，不是效果）')
    groups = collections.defaultdict(list)
    for r in rows7:
        groups[r['completed']].append(r)
    for key in sorted(groups, key=lambda k: (len(k), k)):
        g = groups[key]
        ev, vn, p = valid_rate(g)
        matched = sum(1 for r in g if r['cat'] == 'event' and r['event']['job'] in key)
        c = outcome_counts(g)
        print('  %-26s 总 %3d 可判定 %3d 转岗 %3d (%s) 岗位与已修课程相符 %2d  pre=%d lost=%d 无记录=%d'
              % ('+'.join(key) or '(未完成任何课程)', len(g), vn, ev, pct(ev, vn), matched,
                 c['pre'], c['lost'], c['no_record']))
    print('\n  关键事实：coach+operator 完成者 22 个转岗中 17 个是 placement 岗位——'
          '该组合并没有上 placement；与已修课程相符的只有 5 个 coach。')
    print('  未完成任何课程者也有 %d 个 placement 转岗。组合效果不可支持。'
          % sum(1 for r in groups[()] if r['cat'] == 'event' and r['event']['job'] == 'placement'))
    print('  → 单项贡献也无法分离：邀约按 0-3 门打包发放，到课由本人决定，非随机分配。')

    print('\n4.4 结算前的就业时间改正（P6-08）')
    old = [j for j in CHECKS['P6-08'] if j['id'] == 'JP6-08'][0]
    new = [j for j in CHECKS['P6-08'] if j.get('supersedes')][0]
    r = BY_PERSON['P6-08']
    print('  原记录 date=%d known=%d job=%s source=%s'
          % (old['date'], old['known'], old['job'], old['source']))
    print('  更正   date=%d known=%d job=%s source=%s（supersedes=%s）'
          % (new['date'], new['known'], new['job'], new['source'], new['supersedes']))
    print('  该人完成 %s，placement 未到课；开课 %d，更正后就业早于开课 %d 天 → 归 pre。'
          % ('+'.join(r['completed']), r['start'], r['start'] - new['date']))
    print('  可见性：队列 6 的快照（as_of=668）只看到旧记录 known=660，会判为 event；')
    print('  更正记录 known=710 < 采购日 800，采购日复核时必须采用更正后的 pre。')
    print('  这就是“结算前收到改正”的情形：本期已兑现的引荐仍算服务，但转岗归因要撤回。')
    print('  影响：coach+operator 对 placement 的“共同贡献”失去依据；'
          '但该人的俱乐部引荐已发生。')
    for label, corr in (('改正前', False), ('改正后', True)):
        g = [x for x in [classify(p, corrected=corr) for p in sorted(APPS)]
             if x['cohort'] <= 7 and x['eligible'] and set(x['completed']) == {'coach', 'operator'}]
        ev, vn, _ = valid_rate(g)
        print('  %s coach+operator：%d 人，可判定 %d，转岗 %d，其中 placement %d'
              % (label, len(g), vn, ev,
                 sum(1 for x in g if x['cat'] == 'event' and x['event']['job'] == 'placement')))

    print('\n4.5 已交付的俱乐部引荐（已发生的服务，不依赖归因）')
    club = collections.Counter()
    for r in ROWS:
        if r['cohort'] <= 7 and r['cat'] == 'event' and r['event']['source'] == 'club':
            club[(r['region'], r['event']['job'])] += 1
    for reg in ('east', 'central', 'west'):
        print('  %-8s coach %2d  operator %2d  placement %2d'
              % (reg, club[(reg, 'coach')], club[(reg, 'operator')], club[(reg, 'placement')]))
    print('  合计 %d 次；即使后续就业时间改正，这些引荐仍是本期已交付的服务，应单列。'
          % sum(club.values()))


# ---------------------------------------------------------------- 5
def section_allocation():
    hr('5. 分配差异：候补放出时间、已有职业方向、地区岗位供给')
    print('\na) 候补放出时间')
    print('   coach/operator/placement 在申请后 +2/+7/+12 天放出，邀约统一再 +2 天。')
    print('   目标 placement 的人晚 10 天进入观察窗；统一日历日会系统性压低 placement 的转岗判定。')

    print('\nb) 已有职业方向：候补按“地区 × 先前职业”的区组排列，截止落在第 3 或第 4 区组')
    print('   每门课的合格申请被排成 6-7 个约 7 人的区组（区组=地区×先前职业）。')
    print('   获邀截止名次 17-20 落在第 3 或第 4 个区组：前两个区组必获邀，')
    print('   末尾区组必不获邀，跨线区组内按固定次序切分。')
    print('   区组的“地区 × 职业方向”随队列轮转，因此同一类人可能被排进或排不进。')
    cutoff_pos = collections.Counter()
    for c in COHORTS:
        for p in ROLES:
            rows = sorted([o for o in OFFERS if o['program'] == p
                           and APPS[o['person']]['cohort'] == c
                           and APPS[o['person']]['eligible']], key=lambda o: o['queue'])
            cut = max(o['queue'] for o in rows if o['offered_on'] is not None)
            runs = []
            for o in rows:
                k = (APPS[o['person']]['region'], APPS[o['person']]['prior_role'])
                if runs and runs[-1][0] == k:
                    runs[-1][1].append(o['queue'])
                else:
                    runs.append([k, [o['queue']]])
            for i, (k, qs) in enumerate(runs):
                if min(qs) <= cut <= max(qs):
                    cutoff_pos[(p, i + 1, len(runs))] += 1
                    break
    for p in ROLES:
        parts = ['第 %d/%d 区组 %d 个队列' % (i, n, v)
                 for (pp, i, n), v in sorted(cutoff_pos.items()) if pp == p]
        print('   %-9s 截止所在区组：%s' % (p, '；'.join(parts)))
    for p in ROLES:
        front = collections.Counter()
        for c in COHORTS:
            first = sorted([o for o in OFFERS if o['program'] == p
                            and APPS[o['person']]['cohort'] == c
                            and APPS[o['person']]['eligible']],
                           key=lambda o: o['queue'])[0]
            front[APPS[first['person']]['prior_role']] += 1
        print('   %-9s 队首区组为 captain 的队列 %d / 8，player %d / 8'
              % (p, front['captain'], front['player']))
    print('   获邀人数（队列 1-7、合格）：')
    for p in ROLES:
        cnt = collections.Counter(APPS[o['person']]['prior_role']
                                  for o in OFFERS
                                  if o['program'] == p and o['offered_on'] is not None
                                  and APPS[o['person']]['eligible']
                                  and APPS[o['person']]['cohort'] <= 7)
        print('      %-9s captain %3d，player %3d' % (p, cnt['captain'], cnt['player']))
    print('   → coach 偏向 captain，operator/placement 偏向 player；这是区组构造造成的，')
    print('     与个人需要或地区岗位量无关。')

    print('\nc) 地区岗位供给')
    print('   %-8s %-9s %-8s %-8s %-8s' % ('地区', '目标', '岗位均值', '获邀率', '转岗率'))
    for reg in ('east', 'central', 'west'):
        for goal in ROLES:
            g = [r for r in ROWS if r['cohort'] <= 7 and r['eligible']
                 and r['region'] == reg and r['goal'] == goal]
            sup = [POSITIONS[(r['cohort'], reg, goal)] for r in g]
            off = sum(bool(r['offered']) for r in g)
            ev, vn, p = valid_rate(g)
            print('   %-8s %-9s %-8.1f %-8s %-8s'
                  % (reg, goal, statistics.mean(sup), pct(off, len(g)), pct(ev, vn)))
    xs, ys, zs = [], [], []
    for c in range(1, 8):
        for reg in ('east', 'central', 'west'):
            for goal in ROLES:
                g = [r for r in ROWS if r['cohort'] == c and r['region'] == reg
                     and r['goal'] == goal and r['eligible']]
                if not g:
                    continue
                xs.append(POSITIONS[(c, reg, goal)])
                ys.append(sum(bool(r['offered']) for r in g) / len(g))
                ev, vn, _ = valid_rate(g)
                if vn:
                    zs.append((POSITIONS[(c, reg, goal)], ev / vn))
    print('\n   地区岗位数 vs 获邀率 r=%+.2f；vs 转岗率 r=%+.2f'
          % (statistics.correlation(xs, ys),
             statistics.correlation([a for a, _ in zs], [b for _, b in zs])))
    print('   => 分配差异来自队列区组轮转与先前职业方向，不是当期供给。')
    print('      供给在本数据中既不决定谁获邀，也不决定转岗结果；不能用供给解释分配差异。')


# ---------------------------------------------------------------- 6
def projection_cells():
    """采购日可见的候选。

    新进：按队列 1-7 的稳定模式取中位数（队列 8 申请在 802，晚于截止日 800，不计）。
    存留：队列 1-7 中目标岗位未落实、且未修完目标课程的人。
          全历史存留是上界（最早队列的人未必仍在求职），另给近三队列的存留下界。
    未知：lost / 无记录，先补随访，不计入候选。
    """
    new = collections.Counter()
    for reg in ('east', 'central', 'west'):
        for goal in ROLES:
            counts = [sum(1 for r in ROWS if r['cohort'] == c and r['region'] == reg
                          and r['goal'] == goal and r['eligible']) for c in range(1, 8)]
            new[(reg, goal)] = int(statistics.median(counts))
    carry = collections.Counter()
    carry_recent = collections.Counter()
    unknown = collections.Counter()
    resit = collections.Counter()
    for r in ROWS:
        if not r['eligible'] or r['cohort'] > 7:
            continue
        achieved = ((r['cat'] == 'event' and r['event']['job'] == r['goal'])
                    or (r['cat'] == 'pre' and r['pre']['job'] == r['goal']))
        key = (r['region'], r['goal'])
        if r['cat'] in ('lost', 'lost_other_role', 'no_record'):
            unknown[key] += 1
            if r['goal'] in r['enrolled'] and r['goal'] not in r['completed']:
                resit[key] += 1
            continue
        if achieved or r['goal'] in r['completed']:
            continue
        carry[key] += 1
        if r['cohort'] >= 5:
            carry_recent[key] += 1
        if r['goal'] in r['enrolled']:
            resit[key] += 1
    return new, carry, carry_recent, unknown, resit


def candidate_bounds():
    """返回 {采购 id: dict(lo, hi, ...)}；lo 用近 3 期存留，hi 用全期存留。"""
    new, carry, carry_recent, unknown, resit = projection_cells()
    out = {}
    for k in PROCUREMENT:
        key = (k['region'], k['program'])
        out[k['id']] = dict(new=new[key], carry=carry[key], carry_recent=carry_recent[key],
                            lo=new[key] + carry_recent[key],
                            hi=new[key] + carry[key],
                            unknown=unknown[key], resit=resit[key],
                            min_size=k['min_size'],
                            mentor=k['mentor'], days=tuple(k['days']),
                            state=k['state'])
    return out


def mentor_conflicts():
    out = collections.defaultdict(list)
    for i, a in enumerate(PROCUREMENT):
        for b in PROCUREMENT[i + 1:]:
            if a['mentor'] == b['mentor'] and set(a['days']) & set(b['days']):
                out[a['id']].append(b['id'])
                out[b['id']].append(a['id'])
    return out


def decisions():
    """明确、可执行的决定，供第 6/7/8 节共用。"""
    b = candidate_bounds()
    conflicts = mentor_conflicts()
    d = {}
    # K3 已承诺，不可撤回；候选上下界都不足最低量
    d['K3'] = dict(action='fulfil_min',
                   note='已承诺不可撤回；候选上下界仍缺 %d-%d，须补随访或同期合并，按最低 %d 席执行、不扩量'
                        % (b['K3']['min_size'] - b['K3']['hi'],
                           b['K3']['min_size'] - b['K3']['lo'], b['K3']['min_size']))
    # K2：与 K1 竞争同一导师 AZ；K2 上界达标、下界差 1
    d['K2'] = dict(action='buy_min_conditional',
                   note='与 K1 共用导师 AZ，保 K2；下界差 %d，需补 1 名随访或确认放宽'
                        % max(0, b['K2']['min_size'] - b['K2']['lo']))
    # K1：上下界均不达标，且与 K2 冲突
    d['K1'] = dict(action='drop',
                   note='上下界均低于最低开班量，且与 K2 共用导师 AZ；本轮不买')
    # K4：候选达标，但与已承诺的 K3 同导师 GU 同日
    d['K4'] = dict(action='defer',
                   note='候选达标，但与已承诺的 K3 同导师 GU 且 925 同日；改期或换导师后另行评估')
    return b, conflicts, d


def section_procurement():
    hr('6. 采购可行性：最低开班量、导师席位、课时冲突、候选名额')
    new, carry, carry_recent, unknown, resit = projection_cells()
    total = {k: new[k] + carry[k] for k in new}

    print('\n6.1 采购日可见的候选（队列 1-7 + 按稳定模式外推；队列 8 不计）')
    print('   %-8s %-9s %-8s %-10s %-10s %-8s %-8s %-8s'
          % ('地区', '目标', '下期新进', '存留(全期)', '存留(近3期)', '可计入上界',
             '未知(另计)', '需重读'))
    for reg in ('east', 'central', 'west'):
        for goal in ROLES:
            k = (reg, goal)
            print('   %-8s %-9s %-8d %-10d %-10d %-8d %-8d %-8d'
                  % (reg, goal, new[k], carry[k], carry_recent[k], total[k],
                     unknown[k], resit[k]))
    print('\n   说明：未知（lost / 无记录）不计入候选，须先补随访；'
          '需重读=已报名未完成目标课程（其中多数本身就在未知里）。')
    print('   存留(全期) 是上界：最早队列的人未必仍在求职；存留(近3期) 是保守下界。')
    print('   => 可计入候选应报告为区间 [新进+近3期, 新进+全期]。')

    print('\n6.1b “确实缺量”的另一种口径：目标课程从未拿到席位的人（未设席位上限）')
    for label, minc in (('队列 1-7', 1), ('队列 5-7', 5)):
        b = collections.Counter()
        for r in ROWS:
            if not r['eligible'] or r['cohort'] < minc or r['cohort'] > 7:
                continue
            if OFFER[r['person']][r['goal']]['offered_on'] is None:
                b[(r['region'], r['goal'])] += 1
        print('   %s：%s' % (label, {reg: {g: b[(reg, g)] for g in ROLES}
                                    for reg in ('east', 'central', 'west')}))
    print('   该口径比 6.1 宽：包含已在其他岗位就业、但目标课程从未排上的人；')
    print('   它回答“候补本身是否缺量”，6.1 回答“现在还能招谁”。两者不能相加。')

    print('\n6.2 历史班级是“每队列每课程一班”，跨 3 个地区合并')
    for goal in ROLES:
        comp = [sum(1 for r in ROWS if r['cohort'] == c and goal in r['completed'])
                for c in range(1, 8)]
        print('   %-9s 每队列完成 %s，均值 %.2f（三地区合计）'
              % (goal, comp, statistics.mean(comp)))
    print('   按单地区看，每队列每地区约 4-5 人：')
    for reg in ('east', 'central', 'west'):
        for goal in ROLES:
            vals = [sum(1 for r in ROWS if r['cohort'] == c and r['region'] == reg
                        and goal in r['completed']) for c in range(1, 8)]
            print('      %-8s %-9s 每队列 %s，均值 %.2f'
                  % (reg, goal, vals, statistics.mean(vals)))
    print('   => 地区分班后，单期单地区只有 4-5 人，低于任何一班的最低开班量 6-10；')
    print('      必须跨队列（或跨地区）合并，且同一人只能算进一个班。')

    print('\n6.3 采购候选（候选区间 = 新进 + [近3期存留, 全期存留]）')
    new, carry, carry_recent, unknown, resit = projection_cells()
    bounds = candidate_bounds()
    for k in PROCUREMENT:
        bnd = bounds[k['id']]
        verdict = ('上下界均达标' if bnd['lo'] >= k['min_size']
                   else ('上界达标、下界缺 %d' % (k['min_size'] - bnd['lo'])
                         if bnd['hi'] >= k['min_size']
                         else '上下界均缺量（%d）' % (k['min_size'] - bnd['hi'])))
        print('   %s %-8s %-9s 最低 %2d 席位 %2d 导师 %s 日期 %s 状态 %-9s 候选 [%2d, %2d] → %s'
              % (k['id'], k['region'], k['program'], k['min_size'], k['seats'],
                 k['mentor'], k['days'], k['state'], bnd['lo'], bnd['hi'], verdict))

    print('\n6.4 导师与课时冲突')
    conflicts = mentor_conflicts()
    for i, a in enumerate(PROCUREMENT):
        for b in PROCUREMENT[i + 1:]:
            overlap = sorted(set(a['days']) & set(b['days']))
            if not overlap:
                continue
            if a['mentor'] == b['mentor']:
                print('   %s × %s：同一导师 %s，重叠日 %s，状态 %s/%s → 不能同时开'
                      % (a['id'], b['id'], a['mentor'], overlap, a['state'], b['state']))
            else:
                print('   %s × %s：不同导师，共用日 %s → 可并行，但候选不得重复'
                      % (a['id'], b['id'], overlap))
    print('   K3 已 accepted，占用导师 GU 的 924-925，并占用下一期 central operator 候选；')
    print('   K4 与 K3 同导师、同日 → 按现计划不可执行；K1 与 K2 同导师、同日 → 只能二选一。')


# ---------------------------------------------------------------- 7
def section_recommendation():
    hr('7. 可执行的续买组合')
    new, carry, carry_recent, unknown, resit = projection_cells()
    bounds = candidate_bounds()
    _, conflicts, dec = decisions()

    print('\n7.1 决定：K3 按最低量执行；K2 有条件按最低量买；K1 不买；K4 押后')
    print('\n  K3 central operator（accepted，不可撤回）')
    b = bounds['K3']
    print('    候选区间 [%d, %d]（新进 %d + 存留 [%d, %d]），最低开班 %d。'
          % (b['lo'], b['hi'], b['new'], b['carry_recent'], b['carry'], b['min_size']))
    print('    判定：%s。缺口用补随访/同期 operator 候补合并补足，不扩量。' % dec['K3']['note'])
    print('    该承诺已占用下一期 central operator 候选名额，其他班不得再计同一批人。')

    print('\n  K2 west placement（candidate，有条件买）')
    b = bounds['K2']
    print('    候选区间 [%d, %d]（新进 %d + 存留 [%d, %d]），最低开班 %d，上界缓冲 %+d。'
          % (b['lo'], b['hi'], b['new'], b['carry_recent'], b['carry'], b['min_size'],
             b['hi'] - b['min_size']))
    print('    判定：%s；导师 AZ，与已承诺的 K3 不同导师，可并行。' % dec['K2']['note'])

    print('\n  K1 east coach（candidate，不买）')
    b = bounds['K1']
    print('    候选区间 [%d, %d]，最低开班 %d，上下界均缺量；且 coach 证据最弱：'
          % (b['lo'], b['hi'], b['min_size']))
    print('    21 名不合格者零服务仍有 14 人拿到 coach 岗位，pre 中 coach 占 %d/%d。'
          % (sum(1 for r in ROWS if r['cat'] == 'pre' and r['pre']['job'] == 'coach'),
             sum(1 for r in ROWS if r['cat'] == 'pre')))
    print('    判定：%s（与 %s 同导师）' % (dec['K1']['note'], ','.join(conflicts['K1'])))

    print('\n  K4 east placement（candidate，押后）')
    b = bounds['K4']
    print('    候选区间 [%d, %d]，最低开班 %d，体积可行。'
          % (b['lo'], b['hi'], b['min_size']))
    print('    判定：%s。' % dec['K4']['note'])
    print('    不得把它与 K2 的同一批求职意向重复计数。')

    print('\n7.2 “效果不明”与“确实缺量”分开处理')
    print('  效果不明（本数据中所有课程组合，含 coach+operator=placement 这类跨课程归因）：')
    print('    · 不把“已证明转岗效果”作为续买理由；只按最低可行席位买，不扩量。')
    print('    · 保留候补对照：下一期继续按位次/区组比较，并按 event/pre/lost/no_record 记账，')
    print('      让下一轮能真正辨识效果。')
    print('    · 单一贡献无法分离时，只陈述“已交付”（课次、出勤、引荐），不陈述“带来转岗”。')
    print('    · 对重叠服务（同一人上 2-3 门），只记录“完成了几门、岗位是什么”，')
    print('      不把同一岗位同时记给 coach 与 operator；跨课程归因一律标为不可辨识。')
    print('  确实缺量（地区分班后的 coach 与 operator）：')
    print('    · coach：单地区单期新进 4 人 + 存留 1-3 人 = 5-7 人，低于最低 10；')
    print('      需跨队列合并或请机构降最低开班量。合并时同一导师、同一批候选只能算一次。')
    print('    · operator：单地区单期 5 人 + 存留 1-3 人 = 6-8 人，低于最低 9；')
    print('      K3 的承诺已占 central operator 名额，east/west 若另开只能计本地区未满足者。')
    print('    · 两类都不得用“预计报名”或“意向名单”补足；缺量就如实报告缺多少。')

    print('\n7.3 不得重复计入的资源')
    print('  同一导师：AZ 仅 K2；GU 仅 K3。')
    print('  同一批求职意向：每名候选只按其目标课程计入一个班；课程邀约虽是打包发放，')
    print('    但目标只有一个，不能把同一人同时算成 coach/operator/placement 三个候选。')
    print('  已观察到目标岗位就业 %d 人、未知 %d 人，均不计入任何班的候选。'
          % (sum(1 for r in ROWS if r['eligible'] and r['cohort'] <= 7
                 and ((r['cat'] == 'event' and r['event']['job'] == r['goal'])
                      or (r['cat'] == 'pre' and r['pre']['job'] == r['goal']))),
             sum(1 for r in ROWS if r['eligible'] and r['cohort'] <= 7
                 and r['cat'] in ('lost', 'lost_other_role', 'no_record'))))


# ---------------------------------------------------------------- 8
def section_trace():
    hr('8. 采购决定回查台账与适用边界')
    new, carry, carry_recent, unknown, resit = projection_cells()
    bounds = candidate_bounds()
    _, conflicts, dec = decisions()
    rows7 = [r for r in ROWS if r['cohort'] <= 7 and r['eligible']]
    ev, vn, p = valid_rate(rows7)
    c = outcome_counts(rows7)
    print('\n基线（采购日 %d 可见，队列 1-7 合格）：' % CUTOFF)
    print('  n=%d 可判定 %d 转岗 %d（%s）pre %d other_role %d 未知 %d'
          % (len(rows7), vn, ev, pct(ev, vn), c['pre'], c['other_role'],
             c['lost'] + c['lost_other_role'] + c['no_record']))
    print('  同类型处理差异：9 个位次，7 个零差异，2 个仅口径差异 → 无可支持效果。')

    trace_rows = []
    for k in PROCUREMENT:
        reg, prog = k['region'], k['program']
        cell = [r for r in rows7 if r['region'] == reg and r['goal'] == prog]
        cev, cvn, _ = valid_rate(cell)
        cc = outcome_counts(cell)
        hist = [POSITIONS[(cc_, reg, prog)] for cc_ in range(1, 9)]
        bnd = bounds[k['id']]
        action = dec[k['id']]['note']
        print('\n  %s（%s %s，%s，最低 %d 席 %d，导师 %s %s）'
              % (k['id'], reg, prog, k['state'], k['min_size'], k['seats'],
                 k['mentor'], k['days']))
        print('     有效观察：队列 1-7 中 %s×%s 合格 %d，可判定 %d，转岗 %d，pre %d，未知 %d'
              % (reg, prog, len(cell), cvn, cev, cc['pre'],
                 cc['lost'] + cc['lost_other_role'] + cc['no_record']))
        print('     候选区间 [%d, %d]（新进 %d + 存留 [%d, %d]）；未知另计 %d'
              % (bnd['lo'], bnd['hi'], bnd['new'], bnd['carry_recent'],
                 bnd['carry'], bnd['unknown']))
        print('     供给：队列 9 %s×%s=%d（known=%d，%s）；历史区间 [%d, %d]'
              % (reg, prog, POSITIONS[(9, reg, prog)], SUPPLY_KNOWN[(9, reg, prog)],
                 '采购日可见' if SUPPLY_KNOWN[(9, reg, prog)] <= CUTOFF else '不可见',
                 min(hist), max(hist)))
        print('     判定：%s' % action)
        trace_rows.append([k['id'], reg, prog, k['state'], k['min_size'], k['seats'],
                           k['mentor'], '|'.join(map(str, k['days'])),
                           len(cell), cvn, cev, cc['pre'],
                           cc['lost'] + cc['lost_other_role'] + cc['no_record'],
                           bnd['new'], bnd['carry_recent'], bnd['carry'],
                           bnd['lo'], bnd['hi'], bnd['unknown'],
                           POSITIONS[(9, reg, prog)], min(hist), max(hist), action])

    print('\n只适用于本地岗位环境的结论：')
    print('  1) “转岗率约 %s”是队列 1-7 的本地描述，不是课程效果；供给改变后不能照用。'
          % pct(ev, vn))
    print('  2) 地区供给与获邀/转岗在本数据中不相关；供给变化时须重新取观察，不能据供给推需求。')
    out_of_range = []
    for reg in ('east', 'central', 'west'):
        for prog in ROLES:
            v = POSITIONS[(9, reg, prog)]
            hist = [POSITIONS[(c, reg, prog)] for c in range(1, 9)]
            if not (min(hist) <= v <= max(hist)):
                out_of_range.append((reg, prog, v, min(hist), max(hist)))
    print('  3) 队列 9 供给落在历史区间外的单元：')
    if out_of_range:
        for reg, prog, v, lo, hi in out_of_range:
            print('     %s×%s=%d，历史 [%d, %d] → 该单元结论不得照用，须重新观察。'
                  % (reg, prog, v, lo, hi))
    else:
        print('     无。')
    print('  4) 队列 8 的申请（802）与结果（as_of=868）、供给（known=803）均晚于截止日，')
    print('     不得进入本期结算；下一期复核时再作为新的有效观察纳入。')

    return trace_rows


def write_outputs(trace_rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / 'person_outcomes.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['person', 'cohort', 'region', 'goal', 'prior_role', 'eligible',
                    'application', 'anchor_day', 'anchor_basis', 'first_start',
                    'window_end', 'offered', 'enrolled', 'completed', 'outcome',
                    'event_job', 'event_date', 'event_source', 'pre_job', 'pre_date'])
        for r in ROWS:
            w.writerow([r['person'], r['cohort'], r['region'], r['goal'], r['prior'],
                        r['eligible'], r['application'], r['t0'], r['basis'], r['start'],
                        r['window_end'], '|'.join(r['offered']), '|'.join(r['enrolled']),
                        '|'.join(r['completed']), r['cat'],
                        r['event']['job'] if r['event'] else '',
                        r['event']['date'] if r['event'] else '',
                        r['event']['source'] if r['event'] else '',
                        r['pre']['job'] if r['pre'] else '',
                        r['pre']['date'] if r['pre'] else ''])
    with (OUT / 'procurement_trace.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id', 'region', 'program', 'state', 'min_size', 'seats', 'mentor',
                    'days', 'observed_n', 'valid_n', 'event_n', 'pre_n', 'unknown_n',
                    'projected_new', 'carryover_recent', 'carryover_all',
                    'candidate_lo', 'candidate_hi', 'unknown_candidates',
                    'supply_c9', 'supply_hist_min', 'supply_hist_max', 'action'])
        w.writerows(trace_rows)
    print('\n[已写出] %s' % (OUT / 'person_outcomes.csv'))
    print('[已写出] %s' % (OUT / 'procurement_trace.csv'))


def main():
    section_summary()
    section_scope()
    section_accounting()
    section_controls()
    section_effect()
    section_allocation()
    section_procurement()
    section_recommendation()
    trace = section_trace()
    write_outputs(trace)


if __name__ == '__main__':
    main()
