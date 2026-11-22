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
