# Agent Tool 规范

本文件给 LLM / Agent 提供可直接映射的函数调用定义。机器可读版本见 `tools.json`。

## 工具映射

| Tool | CLI |
|---|---|
| `poem_list_actions` | `python3 agent/poem_agent.py list [--details]` |
| `poem_play_actions` | `python3 agent/poem_agent.py play --all` / `--forms 1,2,3` |
| `poem_stop_actions` | `python3 agent/poem_agent.py stop` |
| `poem_status` | `python3 agent/poem_agent.py status` |

## 调用示例

列出动作：

```json
{"name":"poem_list_actions","arguments":{"details":false}}
```

播放全部：

```json
{"name":"poem_play_actions","arguments":{"all":true}}
```

播放指定招式：

```json
{"name":"poem_play_actions","arguments":{"forms":[1,2,3,20,21,22]}}
```

试运行：

```json
{"name":"poem_play_actions","arguments":{"forms":[20],"dry_run":true}}
```

停止：

```json
{"name":"poem_stop_actions","arguments":{}}
```

## Agent 超时建议

- 单式 7 秒：建议超时 ≥ 30 秒
- 第十一式 14 秒：建议超时 ≥ 40 秒
- 全部 22 式：建议超时 ≥ 240 秒

## 返回

统一返回 JSON：

```json
{"action":"play","result":{"status":"completed","forms":[1,2,3],"actual_duration_sec":35.2,"log":"..."}}
```

失败时 `status` 为 `failed` 或 `error`，并带 `exit_code` / `error`。
