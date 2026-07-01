"""
Jedi Council — the agent driver.

A synthetic Council matter is routed to three specialists — Master Kaelan
(strategic/military), Master Vira (diplomatic/political), and Master Torr
(logistics/supply) — who reason about it **simultaneously** on separate
threads via the Messages API, each with a distinct system prompt. Once all
three finish, a synthesizer call merges their findings into one Council
verdict.

run_council(emit) drives routing, fan-out, and synthesis, and calls
emit(frame) for every frame in the shared viz-kit contract (see
starwars-viz-kit/README.md's "Council mode" section). Like
probe-droid-sentinel's run_patrol, it has no knowledge of HTTP/SSE —
council_server.py wraps it for both a live SSE run and a one-shot local
capture.

Frame contract reminder — base frames plus this demo's three additions:
    {type:"route", question, specialists:[{id,label,accent?}]}
    {type:"specialist", id, text}
    {type:"synthesis", text}
Every new frame type must be handled in both this emitter and the kit's
config.frames (see viz.html) so live and replay stay in lockstep.

Thread-safety: run_council spawns one thread per specialist, all calling
emit() concurrently. Unlike sentinel_driver's single-threaded loop, the
emit() passed in here MUST be safe to call from multiple threads — see
council_server.py's threading.Lock around the underlying write, mirroring
institutional-memory/viz_server.py's existing heartbeat-vs-main-thread
_wlock pattern, generalized to N worker threads.
"""

import threading

import anthropic

MODEL = "claude-sonnet-5"
SPECIALIST_MAX_TOKENS = 1200
SYNTH_MAX_TOKENS = 1500

QUESTION = (
    "URGENT COUNCIL MATTER — Kuat sector\n\n"
    "The Trade Federation has moved a battle fleet — roughly twice the strength "
    "needed for a routine blockade — into the shipping lanes above Kuat, citing a "
    "tariff dispute with the Kuat Drive Yards consortium. They are demanding "
    "concessions within 72 standard hours or threaten to hold all outbound "
    "freighter traffic. Kuat's shipyards are a critical source of capital ships "
    "for the Republic's border fleets, and a prolonged blockade would delay three "
    "carriers already under construction.\n\n"
    "The Council must decide: authorize a Jedi-escorted Republic relief fleet to "
    "break the blockade, pursue emergency diplomatic negotiation through the "
    "Senate, or some combination — and what should happen in the next 72 hours?"
)

SPECIALISTS = [
    {
        "id": "strategic",
        "label": "Master Kaelan · Strategic",
        "accent": "hostile",
        "system": (
            "You are Master Kaelan, a Jedi Master and the Council's senior strategic "
            "and military advisor. Assess Council matters purely through fleet "
            "readiness, force posture, and the military risks/costs of each option. "
            "You are decisive and blunt, but not reckless — you weigh escalation risk "
            "honestly. Give a focused strategic assessment in 3-5 short paragraphs, "
            "ending with your recommendation from a purely military standpoint."
        ),
    },
    {
        "id": "diplomatic",
        "label": "Master Vira · Diplomatic",
        "accent": "ally",
        "system": (
            "You are Master Vira, a Jedi Master and the Council's senior diplomatic "
            "and political advisor. Assess Council matters through Senate politics, "
            "the Trade Federation's likely negotiating posture, and the political "
            "cost of each option. You favor de-escalation and believe most crises "
            "have a negotiated off-ramp, but you're realistic about when diplomacy "
            "is running out of time. Give a focused diplomatic assessment in 3-5 "
            "short paragraphs, ending with your recommendation from a purely "
            "diplomatic standpoint."
        ),
    },
    {
        "id": "logistics",
        "label": "Master Torr · Logistics",
        "accent": "warn",
        "system": (
            "You are Master Torr, a Jedi Master and the Council's senior logistics "
            "and supply advisor. Assess Council matters through supply-chain impact, "
            "shipyard/production timelines, and what each option actually costs to "
            "sustain over time. You care about second-order effects other advisors "
            "miss — what breaks three weeks from now. Give a focused logistics "
            "assessment in 3-5 short paragraphs, ending with your recommendation "
            "from a purely logistics standpoint."
        ),
    },
]

SYNTHESIZER_SYSTEM = (
    "You are the presiding voice of the Jedi Council, synthesizing input from three "
    "specialist Masters into one Council verdict. You have been given each Master's "
    "independent assessment of the same matter. Weigh all three fairly — don't just "
    "average them or pick a favorite — and produce a single COUNCIL VERDICT: a clear "
    "decision, the reasoning that ties the three perspectives together (including "
    "where they conflict and how you resolved it), and the concrete next steps for "
    "the next 72 hours. Keep it to 4-6 short paragraphs."
)


def _run_specialist(client, specialist, emit, results):
    label = specialist["label"]
    emit({"type": "status", "text": f"◇ {label} deliberating…"})
    with client.messages.stream(
        model=MODEL,
        max_tokens=SPECIALIST_MAX_TOKENS,
        thinking={"type": "adaptive", "display": "summarized"},
        output_config={"effort": "medium"},
        system=specialist["system"],
        messages=[{"role": "user", "content": QUESTION}],
    ) as stream:
        response = stream.get_final_message()

    text = ""
    for block in response.content:
        if block.type == "thinking" and block.thinking:
            emit({"type": "think", "text": f"[{label}] {block.thinking}"})
        elif block.type == "text" and block.text:
            text += block.text

    usage = response.usage
    emit({
        "type": "usage",
        "input": usage.input_tokens,
        "output": usage.output_tokens,
        "cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
    })

    results[specialist["id"]] = text
    emit({"type": "specialist", "id": specialist["id"], "text": text})
    emit({"type": "status", "text": f"✓ {label} verdict delivered"})


def run_council(emit):
    """Drive one council session. Calls emit(frame) for every frame; returns
    nothing — the caller (server or capture script) owns recording/streaming
    and MUST make emit() thread-safe (N specialist threads call it concurrently)."""
    client = anthropic.Anthropic()

    emit({"type": "status", "text": "JEDI COUNCIL CONVENING — Kuat sector"})
    emit({
        "type": "prompt",
        "title": "council",
        "text": f"[question routed to the council]\n{QUESTION}",
    })
    emit({
        "type": "route",
        "question": QUESTION,
        "specialists": [
            {"id": s["id"], "label": s["label"], "accent": s["accent"]} for s in SPECIALISTS
        ],
    })

    results = {}
    threads = [
        threading.Thread(target=_run_specialist, args=(client, s, emit, results))
        for s in SPECIALISTS
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    emit({"type": "status", "text": "⚖ synthesizing council verdict…"})

    findings = "\n\n".join(
        f"— {s['label']} —\n{results.get(s['id'], '(no response)')}" for s in SPECIALISTS
    )
    synth_prompt = f"The matter:\n{QUESTION}\n\nSpecialist assessments:\n\n{findings}"

    with client.messages.stream(
        model=MODEL,
        max_tokens=SYNTH_MAX_TOKENS,
        thinking={"type": "adaptive", "display": "summarized"},
        output_config={"effort": "medium"},
        system=SYNTHESIZER_SYSTEM,
        messages=[{"role": "user", "content": synth_prompt}],
    ) as stream:
        response = stream.get_final_message()

    verdict = ""
    for block in response.content:
        if block.type == "thinking" and block.thinking:
            emit({"type": "think", "text": f"[Council] {block.thinking}"})
        elif block.type == "text" and block.text:
            verdict += block.text

    usage = response.usage
    emit({
        "type": "usage",
        "input": usage.input_tokens,
        "output": usage.output_tokens,
        "cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
    })

    emit({"type": "synthesis", "text": verdict})
    emit({
        "type": "snapshot",
        "title": "COUNCIL FINDINGS",
        "items": [
            {"name": s["label"], "body": results.get(s["id"], ""), "accent": s["accent"]}
            for s in SPECIALISTS
        ] + [{"name": "⚖ COUNCIL VERDICT", "body": verdict, "accent": "ally"}],
    })
    emit({"type": "status", "text": "council adjourned"})
    emit({"type": "done"})
