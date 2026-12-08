# 经验库格式 1.0

本规范是程序与通用 agent 共同遵守的数据契约。首版一个经验库为一个 UTF-8 JSON 文件；多个库分别保存。原始资料不放入此文件。所有示例均为虚构的结构示例，不是可用于回答的真实贡献者资料。

## 顶层字段

| 字段 | 类型 | 规则 |
| --- | --- | --- |
| `format` | string | 固定为 `distillr-study-library` |
| `schema_version` | string | 固定为 `1.0`；不兼容结构升级主版本 |
| `library_id` | string | 首次创建时生成 UUID，后续修订不变 |
| `revision` | integer | 从 1 开始，成功修改库内容时加 1 |
| `title` | string | 脱敏后的库名 |
| `created_at`、`updated_at` | string | 带时区的 ISO 8601 时间；创建时间不变 |
| `contributors` | array | 贡献者记录，允许空数组 |
| `experiences` | array | 经验记录，允许空数组 |

JSON 使用严格语法，禁止注释、重复键和非标准数字。未定义字段不进入公开库；不把未知字段静默丢弃后宣称完成兼容。解析未知结构时报告问题，保留原文件。

## 贡献者

必需字段为 `id`、`alias`、`province`、`graduation_year`、`subjects`、`background`。

- `id`：库内稳定的 ASCII 小写标识，如 `contributor-a`，不使用真实姓名或账号。
- `alias`：化名。不同库可能重名，不以化名作为唯一身份。
- `province`：首批为 `广东`。
- `graduation_year`：四位整数年份或 `null`，未知不能按当前日期推断。
- `subjects`：选科名称的字符串数组，未知为 `[]`。
- `background`：已脱敏、与理解经验有关的简短背景；无信息为 `null`。避免学校、班级、精确排名等组合导致身份识别。

## 经验条目

必需字段如下；未知用 `null` 或空数组表示，不省略必需字段，不写“暂无”冒充实际值。

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `id` | string | 库内稳定标识，如 `experience-001` |
| `revision` | integer | 从 1 开始，该条目内容改变时加 1 |
| `contributor_id` | string | 真实存在的贡献者 ID，一条经验对应一位贡献者 |
| `topic` | string | `study-method` / `study-planning` / `time-management` / `mindset` / `subject-selection` / `college-application` |
| `subjects` | array[string] | 涉及的学科；通用经验可为空 |
| `title`、`problem` | string | 标题与要解决的场景问题 |
| `context` | object | `stage`、`baseline`、`goal` 为 string 或 null；`constraints` 为字符串数组 |
| `steps` | array[string] | 有资料支持的具体做法，至少一项 |
| `rationale` | string 或 null | 贡献者提供的选择依据，不伪造动机 |
| `observed_outcome` | string 或 null | 实际报告的结果，不把主观印象当测量结论 |
| `limitations` | array[string] | 失败情况、适用边界或证据不足 |
| `evidence` | array[object] | 至少一条已脱敏的来源摘要，结构见下 |
| `open_questions` | array[string] | 尚未确认的具体问题，不包括聊天全文 |
| `relations` | array[object] | 与其他经验的关系，结构见下 |
| `review` | object | `status` 为 `draft` 或 `reviewed`；`reviewed_at` 为带时区时间或 null |

`evidence` 每项只有这些字段：

- `source_id`：库内稳定且不暴露身份的来源标识，如 `source-001`。多个条目可指向同一来源；不包含原文件名、账号、路径或可还原身份的信息。
- `source_type`：`text`、`chat-text`、`chat-image` 或 `interview`。
- `basis`：`first-person`、`second-hand` 或 `uncertain`。
- `summary`：脱敏后的证据概述，禁止附原始聊天片段或逐字访谈记录。

`second-hand` 和 `uncertain` 不能改写成贡献者的亲身实践。没有可归属经验时不创建已审核经验，可在私有工作区保存分析问题。模型新推导不写成贡献者经验；贡献者后续明确确认的内容可以作为新访谈证据记录。

`relations` 每项只有 `type` 与 `experience_id`。类型为 `supports`、`complements`、`conflicts` 或 `supersedes`，只引用同一库内存在的其他条目，不允许自引用。跨库比较在回答中完成，不维护容易失效的跨库写入关系。

`reviewed` 代表贡献者或维护者确认提炼忠实；不代表方法被客观验证。`draft` 的 `reviewed_at` 必须为 null，`reviewed` 必须有真实确认时间。内容修订后回到 `draft`，除非本次修订已经明确获得审核。公开分发包仅包括已审核且通过导出检查的条目。

## 示例

```json
{
  "format": "distillr-study-library",
  "schema_version": "1.0",
  "library_id": "3ed680f9-c9dc-428e-a16e-3267ec5db875",
  "revision": 1,
  "title": "虚构结构示例，不是学习依据",
  "created_at": "2026-10-29T12:00:00+08:00",
  "updated_at": "2026-10-29T12:00:00+08:00",
  "contributors": [
    {
      "id": "contributor-a",
      "alias": "示例同学甲",
      "province": "广东",
      "graduation_year": 2025,
      "subjects": [],
      "background": null
    }
  ],
  "experiences": [
    {
      "id": "experience-001",
      "revision": 1,
      "contributor_id": "contributor-a",
      "topic": "time-management",
      "subjects": [],
      "title": "虚构示例：记录任务耗时",
      "problem": "无法估计晚间作业所需时间",
      "context": {
        "stage": "高三",
        "baseline": null,
        "goal": "了解任务时间分配",
        "constraints": []
      },
      "steps": ["记录几天中各项作业的开始与结束时间"],
      "rationale": null,
      "observed_outcome": null,
      "limitations": ["这是虚构的格式示例，不能作为经验引用"],
      "evidence": [
        {
          "source_id": "source-001",
          "source_type": "interview",
          "basis": "first-person",
          "summary": "虚构访谈用于展示来源字段，并非真实证据。"
        }
      ],
      "open_questions": ["实际执行后观察到了什么变化？"],
      "relations": [],
      "review": {"status": "draft", "reviewed_at": null}
    }
  ]
}
```

## 稳定引用与联合读取

内部定位使用 `(library_id, experience_id)`，贡献者定位使用 `(library_id, contributor_id)`。回答中展示 `化名｜高考年份（如有）｜库 ID / 经验 ID`，必要时展开完整 ID；维护记录还应记录使用的库 revision，以便复核当次回答。

只综合当前选择的库和贡献者；同一库的多个版本不能同时作为独立来源。相同资料的转述及重复图片不算独立证据。不同库的相似经验也不能仅凭文字相似就认定作者相同。

新 revision 的库可明确替代同 ID 的旧版；不同库保持独立。用户主动合并时保留旧库、分配新库 ID、重映射条目/贡献者/来源 ID 和关系，生成私有映射记录，不静默合并。

## 保存、删除和导出检查

1. 重新读取当前文件，检查 schema 版本、字段类型、枚举、ID 唯一性、贡献者和关系引用。
2. 分发导出仅选择已审核记录；处理对未导出条目的关系，移除失效关系并在导出报告中说明。
3. 检查所有字符串、库名、化名和 ID；自由文本即使结构合法，也可能泄露身份或原文。
4. 仅序列化上述允许的字段。原始文件、私有来源定位、内部修订日志和访谈状态通过独立工作区保存，不靠 `private_*` 字段混入公开 JSON。
5. 删除条目时移除指向它的关系；删除贡献者时处理其全部条目；删除证据后没有有效证据的条目移回私有草稿或删除，不能继续当作已审核经验。
6. 保存后复读并校验。结构、引用与已知私密内容检查通过后才能报告相应结果，不能把结构正确当隐私保证。
7. 索引、摘要和缓存失效后重新生成。备份保存在私有工作区，明确哪些删除范围未涵盖历史文件。

同目录 `library.schema.json` 是程序实际使用的 JSON Schema。它检查字段与类型；ID 唯一性、关系引用和审核一致性仍需程序语义校验。安装 Distillr 源码环境后可运行 `python scripts/validate_library.py <经验库路径>`；该命令不调用模型。

关键待确认项使用 `[归属]`、`[事实]`、`[隐私]` 前缀，导出时必须解决或取消该条目；一般效果、投入等非关键未知可明确保留。程序中所有新的提炼或修订自动回到草稿。
