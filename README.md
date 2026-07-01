# jedi-council

**Demo E** of the Anthropic Basecamp demo set — a specialist-swarm council, built
on the [starwars-viz-kit](https://github.com/) shared harness. Showcases **multi-agent
routing + real parallelism**: three specialist Messages-API calls reasoning
**simultaneously**, then a synthesizer that merges their findings.

Each session routes one Council matter — a Trade Federation blockade of Kuat's
shipyards — to three Jedi Masters, each with a distinct system prompt: Master
Kaelan (strategic/military), Master Vira (diplomatic/political), and Master Torr
(logistics/supply). They deliberate on separate threads at the same time, not in
sequence. Once all three report, a synthesizer weighs their (sometimes
conflicting) recommendations into one Council verdict.

## Try it

The committed replay needs no key and no backend — it's a real captured run, not
a scripted one:

```bash
python -m http.server 8080   # then open http://localhost:8080/viz.html
```

Press **▶ Convene the council**.

## Run it live

```bash
pip install -r requirements.txt
echo ANTHROPIC_API_KEY=sk-ant-... > .env    # git-ignored
python council_server.py capture            # one live session -> outputs/council.json
# review it, then:
cp outputs/council.json replays/council.json  # promote to the committed replay
```

`python council_server.py serve` starts a local dev server (`http://localhost:8767`)
that can also drive a **live** SSE run (`/run`) for local testing — useful groundwork
for the BYOK live proxy planned for a later pass. It is not what GitHub Pages serves;
Pages only ever plays the committed `replays/council.json`.

## Files

- `viz.css` / `viz.js` — the shared kit, copied in verbatim (no dependencies).
  This demo uses the kit's **council mode** (`config.council = {enabled: true}`)
  for the N-column parallel-specialist layout — see the kit's README.
- `viz.html` — this demo's config: title, the `route`/`specialist`/`synthesis`
  frame handlers, the council-findings snapshot, idle chatter.
- `council_driver.py` — the agent itself: the specialist roster and system
  prompts, the synthetic Council matter, and `run_council(emit)`, which routes,
  fans out to three threads, and synthesizes. Framework-agnostic — it just calls
  `emit(frame)` for each frame in the shared contract, same as
  `probe-droid-sentinel`'s driver.
- `council_server.py` — wraps the driver for a live SSE server and a one-shot
  local capture CLI. Unlike Demo D's server, `emit()` here is wrapped in a
  `threading.Lock` because N specialist threads call it concurrently.
- `replays/council.json` — the committed replay. **This is a real captured
  run**, not hand-authored — three Claude Sonnet 5 calls genuinely reasoned
  about the same scenario from different angles and reached different
  recommendations on force posture, which the synthesizer then reconciled
  into one verdict rather than just concatenating them.

## Frame contract

Base frames are handled by the kit (see `starwars-viz-kit/README.md`). This
demo adds three:

```
{type:"route", question, specialists:[{id,label,accent?}]}   // builds the N columns
{type:"specialist", id, text}                                 // streams into column `id`
{type:"synthesis", text}                                      // reuses the normal answer panel
```

All three are emitted by `council_driver.py`'s `run_council()` — `route` once
after routing, `specialist` once per thread as it completes, `synthesis` once
after the merge call.

## Model & cost

`claude-sonnet-5` for all three specialists **and** the synthesizer, adaptive
thinking (`display: "summarized"`), `effort: "medium"` — same choice as Demo D,
kept consistent rather than tiering down to a cheaper model for the specialists.
A captured session costs roughly 4x a single Demo-D-style call (3 specialist
calls + 1 synthesis call), a few thousand tokens each.

## Notes / invariants

- Same invariants as the kit: no backend needed for replay, never store a
  visitor's key once BYOK is wired, Windows/Python file I/O must pass
  `encoding="utf-8"`.
- **Real thread concurrency, not simulated** — the three specialist calls run
  on separate `threading.Thread`s and actually overlap in wall-clock time. The
  replay is a flat frame array like Demo D's; the interleaving you see is
  whatever order frames actually landed in during the live capture.
- Every new frame type must be handled in **both** `council_driver.py`
  (emitter) and `viz.html`'s `config.frames` (client) — see the kit's README
  for why.

---
Part of Handoff C for [jamisonducey.com](https://jamisonducey.com); shared
harness is [starwars-viz-kit](../starwars-viz-kit); reference template is
the live HOLOCRON-9 demo (`institutional-memory`); sibling demo is
[probe-droid-sentinel](../probe-droid-sentinel) (Demo D).
