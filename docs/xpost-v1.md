# xpost.v1

Shared reviewed-facts contract between x-post-simulator and grok-radar.

`fixtures/grok-radar/example-w01.json` is the example for week `2026-W01`. The sibling grok-radar tree was not available here, so this file is the shape that project should emit for `example-w01`. It is not a copy of anyone's posts.

## Required fields

| Field | Value |
| --- | --- |
| `schema` | `"xpost.v1"` |
| `kind` | `"reviewed_facts"` |
| `id` | Bundle id, such as `example-w01` |
| `week` | ISO week label, such as `2026-W01` |
| `producer` | `"grok-radar"` when that project wrote it |
| `engagement_prediction` | `false` always. A `true` value is rejected. |
| `same_circle_stats` | `false` on the bundle. Circle stats are a separate, opted-in path. |
| `facts` | Non-empty array |

Each fact:

| Field | Rule |
| --- | --- |
| `id` | Stable string |
| `topic` | Short topic key. A review attaches the fact when this string appears in the draft. |
| `statement` | One public observation. No private post text. |
| `status` | `reviewed` or `needs_human_check` |
| `needs_human_check` | Boolean. This tool does not turn it into a truth verdict. |
| `evidence` | Where the observation came from, in one sentence. |

Forbidden anywhere in the bundle: `likes`, `reposts`, `impressions`, `predicted_likes`, `virality`, `engagement_score`, and the other prediction keys in `schema.FORBIDDEN_KEYS`.

## How x-post-simulator reads it

By default it reads `fixtures/grok-radar/example-w01.json` from the current directory or from the repo next to the package.

Optional stdio MCP, off unless you set it. One JSON-RPC request and then the process should exit. No xAI call.

```json
{"jsonrpc":"2.0","id":1,"method":"facts/list","params":{"schema":"xpost.v1","id":"example-w01"}}
```

The response `result` is a bundle in the shape above. Point `XPOST_RADAR_MCP` at a local command if you want that path. The offline example does not set it.
