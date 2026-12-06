# x-post-simulator

给一条还没发出的 X 草稿做发前审阅。它读草稿，用三个视角写批评，再给三种改写。

它**不**预测点赞、转发、曝光、触达或会不会火。每一条审阅都写着：simulated review, not a traffic forecast。草稿里如果许诺了反馈，审阅会让你把这句删掉。

默认适配器是 `mock`。新克隆下来的仓库不需要 API key，不需要联网，除了 Python 3.11+ 也不需要先安装依赖。

```bash
./examples/run_offline.sh
```

脚本会审阅 `examples/drafts/ship-note.txt`，然后跑测试。两者都远少于五分钟。

## 你会得到什么

| 视角 | 它在看什么 |
| --- | --- |
| 同圈怀疑者 | 同一个圈子里的人会相信这个说法吗？ |
| 匆匆扫过的读者 | 第一句能不能单独站住？ |
| 谨慎的编辑 | 哪些句子在宣称你还没写实的反应或结果？ |

| 改写 | 改了什么 |
| --- | --- |
| 更紧 | 去掉话题标签、道谢的喊声，以及许诺互动的句子。夸结果的那句可以故意留下。 |
| 更具体 | 草稿如果没写出做的是什么，空格留给你填。不会编造事实。 |
| 把说法放低 | 去掉夸结果或夸反应的句子。 |

离线审阅的词表是英文。草稿里如果有汉字，结构检查仍会做，并说明英文词表盖不住这部分措辞。在线适配器能读模型读得了的语言，但仍然不能预测互动。如果模型给出了预测，回复会被丢掉。这一次调用仍会计入花费上限，因为请求已经发出。

## 例子

`examples/drafts/ship-note.txt` 是一条虚构草稿：

```text
Just shipped a thing and it's going to change how everyone posts. You won't believe the engagement. Huge thanks to the community!!! #buildinpublic #AI #viral
```

```text
x-post-simulator
Critique and rewrites only. This does not predict likes, reposts, impressions, reach, or virality.

Adapter: mock — nothing is sent off this machine.

Skeptical peer
--------------
The draft never names the work. Delete the reaction claim. I am not scoring one.

Rewrites
--------
1. Tighter
Shipped a thing and it's going to change how everyone posts.

2. More specific
I shipped [name]. It [does this concrete thing] for [who it is for].

3. Lower claim
I shipped an update. Lines about reactions and about changing how everyone posts are gone. Name the update before you publish it.
```

命令还会打出完整的标注。加 `--json` 得到机器可读的审阅。`engagement_prediction` 永远是 `false`。

## 命令

在仓库根目录运行：

```bash
export PYTHONPATH=src
python3 -m x_post_simulator review --adapter mock examples/drafts/ship-note.txt
python3 -m x_post_simulator review --adapter mock --text "Released pond-skip 0.3. It exports a CSV of your local notes."
python3 -m x_post_simulator review --adapter mock --json examples/drafts/ship-note.txt
python3 -m unittest discover -s tests -q
```

也可以安装，仍然没有第三方依赖：

```bash
pip install -e .
xpost review --adapter mock examples/drafts/ship-note.txt
```

程序只读进程环境变量，不会加载 `.env` 文件。`.env.example` 只列出变量名。

## 适配器

| 名称 | 何时使用 |
| --- | --- |
| `mock` | 默认。留在本机。不需要密钥。 |
| `grok_cli` | 一次无界面的 `grok -p` 评估。 |
| `xai_api` | 一次 `POST https://api.x.ai/v1/chat/completions`。 |

用 `--adapter` 或 `XPOST_ADAPTER` 选择。在线适配器会先打印每一个即将发出的字段，然后停住，除非你同时加上 `--yes`。

```bash
export XAI_API_KEY="xai-..."   # 只有在线适配器才需要
python3 -m x_post_simulator review --adapter xai_api examples/drafts/ship-note.txt
python3 -m x_post_simulator review --adapter xai_api --yes examples/drafts/ship-note.txt
```

`xai_api` 不发送 `tools`、`web_search` 或 `x_search`。离开 `api.x.ai` 的重定向会被拒绝。模型默认是 `grok-4.7`（可用 `XPOST_MODEL` 或 `--model` 改）。

### 评估时的 grok -p

`grok_cli` 运行的是：

```text
grok -p "<prompt>"
  --verbatim
  --output-format json
  --disable-web-search
  --no-subagents
  --no-plan
  --max-turns 1
  --no-auto-update
  --cwd <空目录>
  --disallowed-tools web_search,web_fetch,x_search,...
```

`--disable-web-search` 关掉网页搜索和网页抓取。在当前的 Grok Build 里，它**不会**关掉托管的 X 搜索，所以禁用列表里单独写了 `x_search`。同一条列表也去掉本地工具，以及 MCP 元工具 `search_tool` 和 `use_tool`。这里不用 `--tools` 允许列表：一个无法对应的允许列表会退回整套工具，收紧之后的允许列表仍会留下这两个 MCP 元工具。`--max-turns 1` 让漏网的工具不能打转。命令不会传 `--yolo`。

这次调用的 `GROK_HOME` 是一个空目录（同时设置 `GROK_MEMORY=0` 和 `GROK_DISABLE_AUTOUPDATER=1`），因此不会加载 `~/.grok` 里的 MCP、技能或记忆。登录只用 `XAI_API_KEY`。`--cwd` 是一个不在任何 git 仓库里的空目录，所以不会把本仓库附带进去。可执行文件是 `grok`，也可以用 `XPOST_GROK_BIN` 指定。

草稿放在 `-p` 的参数里，进程列表能看到它。预览会在调用前把它打出来。

## 花费护栏

只对在线调用生效。mock 不计费。

| 限制 | 金额 |
| --- | --- |
| 单次探测 | $0.25 |
| 累计停止 | $3.00 |

估算用的是 grok-4.7 已公布的长上下文高档价格：输入每百万 token $4，输出每百万 token $12，避免把短提示估低。`grok_cli` 会把这个估算再乘二，因为 CLI 可能不只做一次补全。调用结束后，如果报告了大于零的费用，就改记实际费用。费用缺失或为零视为“未报告”，账本记的是估算。

`XPOST_PROBE_CAP_USD` 和 `XPOST_STOP_USD` 只能把上限调低，不能调高。账本在 `.xpost/spend.json`（可用 `XPOST_SPEND_PATH` 改），并且已被 git 忽略。

```bash
python3 -m x_post_simulator spend
```

账本如果读不出来，在线调用会被拒绝，避免绕过 $3 的停止线。mock 仍然可以运行。

## 可选的回测

不加 `--accept-data-terms` 就不会运行。命令会先打印数据条款。这是一个标明为实验的检查，不是预测：比较离线审阅的标签和文件里已经写好的笔记。帖子不会从 X 拉取，也不会发给模型。

```bash
python3 -m x_post_simulator terms
python3 -m x_post_simulator backtest --fixture fixtures/synthetic_circle.json --accept-data-terms
```

`fixtures/synthetic_circle.json` 是虚构的。里面的账号都以 `_example` 结尾。放在本仓库里的夹具必须写 `"synthetic": true`。仓库以外的文件，在你接受条款之后，可以写真实的公开账号，最多 25 条、200 KB。给 `backtest` 传 `--adapter grok_cli` 或 `--adapter xai_api` 会报错。这个脚手架不会把这些帖子发到任何地方。

平均 Jaccard 是和文件里的笔记有多一致。随仓库附带的帖子里有一条是故意对不上的。这个数字不是触达。

## 这个脚手架还不做的事

留给第 4 天及以后，不在这棵树里：

- 网页界面。
- 发帖、付款或注册账号。没有这类客户端。
- 从 X 下载帖子。
- 把回测语料发给模型。
- 复用 `~/.grok` 的登录，或把本 git 仓库交给 `grok`。
- 提高 $0.25 / $3 的上限。
- 给离线标注器加中文词表。
- 流式输出、批量审阅，或按作者校准。

## 这个脚手架里的决定

写这棵树的时候，第 1–3 天的简报和 `plan-v3` 并不在磁盘上。行为依据的是当时能读到的任务说明，以及公开的 Grok Build 无界面文档和 agent builder。

- 用 Python 标准库，而不是网页应用，因为这一阶段的完成线是干净检出后的离线例子和测试。
- 按名字禁用 `x_search`，因为 `--disable-web-search` 不会关掉托管的 X 搜索。
- 不用 `--tools` 允许列表，因为写错的允许列表会恢复整套工具。
- 使用空的 `GROK_HOME` 和不在 git 仓库里的空 `--cwd`，避免评估时悄悄带上你的 MCP 或本仓库。这比包一层已登录的 `grok` 更严。
- 回测留在本机。把别人的帖子发给 API 是以后的决定，不是 `--yes` 的默认行为。
- 环境变量不能把花费上限调高。

## 本地网页

默认只有 mock。`--yes` 也只是让页面给出命令，页面本身不调用 xAI，也不发帖。

```bash
python3 -m x_post_simulator serve --host 127.0.0.1 --port 47231
```

打开 `http://127.0.0.1:47231/`，贴上草稿。页面上写着 simulated review, not a traffic forecast。

## 一次在线审阅

在有密钥或已登录 `grok` 的机器上。这里的环境不会替你发出。

```bash
export XAI_API_KEY="xai-..."
python3 -m x_post_simulator review --adapter xai_api --text "你的草稿"
python3 -m x_post_simulator review --adapter xai_api --yes --text "你的草稿"
```

第一条只打印即将发出的字段。第二条才发送一次补全，不带工具、不带搜索。或者：

```bash
export XAI_API_KEY="xai-..."
python3 -m x_post_simulator review --adapter grok_cli --yes --text "你的草稿"
```

那是 `grok -p`，加上 `--output-format json`、`--model grok-4.7`、`--disable-web-search`，以及至少包含 `search_tool` 和 `use_tool` 的禁用列表（另外还有 `web_search`、`web_fetch`、`x_search`）。永远不会传 `--always-approve`。上限仍是每次 $0.25、累计 $3。

中文草稿会走中文词表：话题、夸大词，以及需要人核对的说法。工具不判真假。

`docs/xpost-v1.md` 是和 grok-radar 共用的事实格式。`fixtures/grok-radar/example-w01.json` 是第 01 周的例子。同圈统计默认关闭，除非 `--accept-data-terms`。

```bash
./scripts/verify.sh
```

## 许可证

[MIT](LICENSE)。
