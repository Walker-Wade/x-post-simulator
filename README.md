# x-post-simulator

A pre-post reviewer for a draft X post. It reads the draft, critiques it from three personas, and offers three rewrites.

It does **not** predict likes, reposts, impressions, reach, or virality. The line on every review is: simulated review, not a traffic forecast. If a draft promises a reaction, the review tells you to take that promise out.

The default adapter is `mock`. A fresh checkout runs the example with no API key, no network, and no install step beyond Python 3.11+.

```bash
./examples/run_offline.sh
```

That prints a review of `examples/drafts/ship-note.txt`, then runs the tests. Both finish well under five minutes.

## What you get

| Persona | What they are for |
| --- | --- |
| Skeptical peer | Would a builder in the same circle believe the claim? |
| Busy scanner | Can the first sentence stand on its own? |
| Careful editor | Which lines assert a reaction or an outcome you have not earned? |

| Rewrite | What changes |
| --- | --- |
| Tighter | Drops hashtags, a thanks shout, and lines that promise engagement. An outcome boast can remain, on purpose. |
| More specific | If the draft never names the work, the blanks are yours to fill. Nothing is invented. |
| Lower claim | Drops lines that boast about an outcome or a reaction. |

The offline reviewer uses English phrase lists. A draft with Chinese characters still gets the structural checks, and the review says the phrase lists did not cover that wording. A live adapter can read whatever language the model can read. It still must not forecast engagement. If it does, the reply is discarded. The probe is still counted against the spend stop, because the call already happened.

## Example

`examples/drafts/ship-note.txt` is a fictional draft:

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

The command prints the full notes as well. Add `--json` for a machine-readable review. `engagement_prediction` is always `false`.

## Commands

Run from the repository root:

```bash
export PYTHONPATH=src
python3 -m x_post_simulator review --adapter mock examples/drafts/ship-note.txt
python3 -m x_post_simulator review --adapter mock --text "Released pond-skip 0.3. It exports a CSV of your local notes."
python3 -m x_post_simulator review --adapter mock --json examples/drafts/ship-note.txt
python3 -m unittest discover -s tests -q
```

Optional install, still with no dependencies:

```bash
pip install -e .
xpost review --adapter mock examples/drafts/ship-note.txt
```

The program reads the process environment. It does not load a `.env` file. `.env.example` only lists the variable names.

## Adapters

| Name | When |
| --- | --- |
| `mock` | Default. On this machine. No key. |
| `grok_cli` | One headless `grok -p` evaluation probe. |
| `xai_api` | One `POST https://api.x.ai/v1/chat/completions` call. |

Set the adapter with `--adapter` or `XPOST_ADAPTER`. A live adapter prints every outbound field, then stops, unless you also pass `--yes`.

```bash
export XAI_API_KEY="xai-..."   # only for a live adapter
python3 -m x_post_simulator review --adapter xai_api examples/drafts/ship-note.txt
python3 -m x_post_simulator review --adapter xai_api --yes examples/drafts/ship-note.txt
```

`xai_api` does not send `tools`, `web_search`, or `x_search`. Redirects off `api.x.ai` are refused. The model defaults to `grok-4.7` (`XPOST_MODEL` or `--model`).

### grok -p, for evaluation

`grok_cli` runs:

```text
grok -p "<prompt>"
  --output-format json
  --model grok-4.7
  --disable-web-search
  --max-turns 1
  --cwd <empty directory>
  --disallowed-tools search_tool,use_tool,web_search,web_fetch,x_search
```

The floor always includes `search_tool` and `use_tool`. `--disable-web-search` does **not** turn off hosted X search in current Grok Build, so `x_search`, `web_search`, and `web_fetch` stay on that denylist too. A `.xpost/grok.json` file can add tool names and the optional flags `--verbatim`, `--no-subagents`, `--no-plan`, and `--no-auto-update`. It cannot pass `--always-approve`, `--yolo`, or a `--tools` allowlist. `--max-turns 1` stops a leftover tool from looping.

`GROK_HOME` is an empty directory created for the probe (`GROK_MEMORY=0`, `GROK_DISABLE_AUTOUPDATER=1`), so MCP servers, skills, and memory from `~/.grok` are not loaded. Sign-in is `XAI_API_KEY` only. `--cwd` is an empty directory that is not inside a git checkout, so this repository is not attached. The binary is `grok`, or `XPOST_GROK_BIN`.

The draft is the `-p` argument. It is visible in the process list. The preview prints it before the call.

## Spend guard

Live calls only. Mock mode records nothing.

| Limit | Amount |
| --- | --- |
| One probe | $0.25 |
| Cumulative stop | $3.00 |

The estimate uses grok-4.7's higher published long-context rates, $4 / 1M input tokens and $12 / 1M output tokens, so a short prompt is not under-counted. `grok_cli` doubles that estimate because the CLI can do more than the single completion. After a call, a positive reported cost replaces the estimate. A missing or zero cost is treated as unreported, and the estimate is what gets recorded.

`XPOST_PROBE_CAP_USD` and `XPOST_STOP_USD` can lower the caps. They cannot raise them. The ledger is `.xpost/spend.json` (override with `XPOST_SPEND_PATH`). It is gitignored.

```bash
python3 -m x_post_simulator spend
```

If the ledger is unreadable, a live call is refused so the stop cannot be skipped. Mock mode still runs.

## Optional backtest

Off unless you pass `--accept-data-terms`. The command prints the terms first. It is an experiment label, not a forecast: tag overlap between the offline reviewer and notes already stored in a local JSON file. Posts are not fetched from X and are not sent to a model.

```bash
python3 -m x_post_simulator terms
python3 -m x_post_simulator backtest --fixture fixtures/synthetic_circle.json --accept-data-terms
```

`fixtures/synthetic_circle.json` is fictional. Handles in that file end in `_example`. A fixture inside this checkout must set `"synthetic": true`. A file outside the checkout may name real public handles, up to 25 posts and 200 KB, after you accept the terms. Passing `--adapter grok_cli` or `--adapter xai_api` to `backtest` is an error. This scaffold will not send those posts anywhere.

The mean Jaccard number is agreement with the notes in the file. One of the shipped posts disagrees on purpose. The number is not reach.

## What this scaffold does not do

Day 4 and after, not this tree:

- A web UI.
- Posting, paying, or creating an account. There is no client for that.
- Downloading posts from X.
- Sending a backtest corpus to a model.
- Reusing `~/.grok` login or attaching this git checkout to `grok`.
- Raising the $0.25 / $3 caps.
- Chinese phrase lists for the offline tagger.
- Streaming, batch review, or a per-author calibration.

## Decisions in this scaffold

The Day 1–3 brief file and `plan-v3` were not on disk when this tree was written. Behavior follows the task that was available, plus the current public Grok Build headless guide and agent builder.

- Python standard library, not a web app, because the bar for this slice is a clean-checkout offline example and tests.
- `x_search` is denied by name because `--disable-web-search` leaves hosted X search enabled.
- No `--tools` allowlist, because a bad allowlist restores the full toolset.
- Empty `GROK_HOME` and an empty non-git `--cwd`, so evaluation cannot quietly attach your MCP servers or this repo. That is stricter than a thin wrapper around a logged-in `grok`.
- The backtest stays on-machine. Sending other people's posts to an API is a later decision, not a default of `--yes`.
- Caps cannot be raised by environment variables.

## Local web UI

Mock only unless you start it with `--yes`. Even then the page does not call xAI itself. It prints the CLI command so the outbound preview stays in your terminal. Nothing is posted.

```bash
python3 -m x_post_simulator serve --host 127.0.0.1 --port 47231
```

Open `http://127.0.0.1:47231/`. Paste a draft. The page says simulated review, not a traffic forecast.

## One live review

On a machine that has a key or a signed-in `grok`. This environment does not run it.

```bash
export XAI_API_KEY="xai-..."
python3 -m x_post_simulator review --adapter xai_api --text "Your draft"
python3 -m x_post_simulator review --adapter xai_api --yes --text "Your draft"
```

The first command prints every outbound field and does not send. The second sends one chat completion with no tools and no search. Or, with the Grok CLI:

```bash
export XAI_API_KEY="xai-..."
python3 -m x_post_simulator review --adapter grok_cli --yes --text "Your draft"
```

That runs `grok -p` with `--output-format json`, `--model grok-4.7`, `--disable-web-search`, and a denylist that includes `search_tool` and `use_tool` (plus `web_search`, `web_fetch`, and `x_search`). It never passes `--always-approve`. Optional extras live in `.xpost/grok.json`. See `examples/grok.flags.json`. A minimal workflow example is `.grok/workflows/review-draft.js`. It does not post.

Caps stay $0.25 per probe and $3 cumulative.

## grok-radar facts

`docs/xpost-v1.md` is the contract. `fixtures/grok-radar/example-w01.json` is the week-01 bundle. A review attaches a fact when its topic string appears in the draft. Same-circle stats stay off unless `--accept-data-terms`.

## Check the tree

```bash
./scripts/verify.sh
```

That runs the offline example, the tests, and a privacy scan of the git history. No key. No call to api.x.ai.

## License

[MIT](LICENSE).
