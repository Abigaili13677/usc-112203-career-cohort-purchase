# 退役选手转岗课程的结果归因与下一期席位采购

地区岗位和实习采购分别由岗位台账和采购台账登记。申请者的各项目安排用相同 person 串联。

records 保存可离线使用的合成业务记录。每行一个 UTF-8 JSON 对象，id 在各数据表内唯一，跨表键沿用业务记录中的标识。catalog.json 保存行数及原始文件校验值。

| 记录 | 业务含义 |
| --- | --- |
| applications.jsonl | 每人一个当期申请，时间是项目中心使用的整数日。 |
| offers.jsonl | 队列号越小越靠前，release 是开放补位的日子，offered_on 是该人实际获得机会的日期。 |
| enrollments.jsonl | 到课或实习正式开始，complete 是机构当期是否实质完成。 |
| job_checks.jsonl | date 是真实工作起始，known 是其进入当次统计的日期。observed=false 是确未取得有效随访。 |
| markets.jsonl | 各地区当期发布、真实可竞聘的岗位容量。 |
| policy.jsonl | 转岗认定从首次批准邀约起算观察期。未邀约的人以同批可比课程的候补开放观察，不同窗口应保留。 |
| procurement.jsonl | 下一期候选分区、最低开班量、导师占用和实际承诺。相同导师不能在相同日期被两班使用。 |

## 核对资料

运行环境为 Python 3.11，使用标准库，无需下载依赖。用 `python3 -m unittest discover -s tests -v` 核对发行资料的完整性与约定的输入关系。

## 结果核对与续买分析

`python3 -I analysis.py` 只读 records/，输出：

- `out/person_outcomes.csv`：每人一行的转岗判定，含观察起点/窗口、课程邀约与到课、结果类别、就业日与来源。
- `out/procurement_trace.csv`：每个采购候选的依据（有效观察、候选区间、供给区间、判定）。

记账口径（与 policy.jsonl 一致）：

- 观察起点：首次批准邀约日；未获邀者用其目标课程的候补开放日。观察期 50 天，不同课程窗口分别保留。
- `event`：约定岗位（coach/operator/placement）、observed=true、窗口内开始。
- `pre`：约定岗位、observed=true，但就业早于本人首次培训开始（培训前已落实，单列，不计转岗）。
- `other_role`：已观察但岗位不在约定类别。
- `lost` / `lost_other_role` / `no_record`：失访或完全没有记录（未知，不得计为未转岗）。

分析同时给出：同一队列位次内的处理差异、候补区组与截止名次的分配来源、地区供给与获邀/转岗的相关性、以及按采购日可见资料 （`renewal_cutoff=800`） 回查每项结论的台账。`tests/test_analysis.py` 锁定上述口径与关键结论。

## 续买建议（本期）

| 候选 | 地区/课程 | 判定 |
| --- | --- | --- |
| K3 | central operator | 已承诺不可撤回；按最低 9 席执行，先补随访或同期合并，不扩量 |
| K2 | west placement | 有条件按最低 8 席买；与 K3 不同导师可并行；下界差 1 名随访 |
| K1 | east coach | 不买：候选上下界均缺量，且与 K2 同一导师 AZ、925 同日 |
| K4 | east placement | 押后：与已承诺的 K3 同一导师 GU、925 同日，需改期或换导师 |

效果不明的组合（本数据中全部课程组合）只按最低可行席位采购并保留候补对照；确实缺量的地区（coach 与 operator）不得用预计报名凑数，合并时同一导师与同一批候选只计一次。
