/* ============================================================================
   council_live.js — client-side port of council_driver.py's run_council().

   Runs entirely in the visitor's browser. The three specialists run truly
   concurrently — Promise.all over three callProxy() calls — same spirit as
   council_driver.py's threading.Thread fan-out, but without needing a lock
   around emit(): JS has one thread, so each emit(frame) call (a DOM update)
   always runs to completion before the next queued callback fires, even
   though the underlying fetches are in flight simultaneously. Python's
   threading.Lock-around-emit has no equivalent problem to solve here.

   No tool use in this demo — each specialist and the synthesizer are single
   Messages API calls (no turn loop), so this is simpler than sentinel_live.js.
   ========================================================================== */
(function () {
  'use strict';

  var SPECIALIST_MAX_TOKENS = 1200;
  var SYNTH_MAX_TOKENS = 1500;

  var QUESTION =
    'URGENT COUNCIL MATTER — Kuat sector\n\n' +
    'The Trade Federation has moved a battle fleet — roughly twice the strength ' +
    'needed for a routine blockade — into the shipping lanes above Kuat, citing a ' +
    'tariff dispute with the Kuat Drive Yards consortium. They are demanding ' +
    'concessions within 72 standard hours or threaten to hold all outbound ' +
    'freighter traffic. Kuat\'s shipyards are a critical source of capital ships ' +
    'for the Republic\'s border fleets, and a prolonged blockade would delay three ' +
    'carriers already under construction.\n\n' +
    'The Council must decide: authorize a Jedi-escorted Republic relief fleet to ' +
    'break the blockade, pursue emergency diplomatic negotiation through the ' +
    'Senate, or some combination — and what should happen in the next 72 hours?';

  var SPECIALISTS = [
    {
      id: 'strategic',
      label: 'Master Kaelan · Strategic',
      accent: 'hostile',
      system:
        'You are Master Kaelan, a Jedi Master and the Council\'s senior strategic ' +
        'and military advisor. Assess Council matters purely through fleet ' +
        'readiness, force posture, and the military risks/costs of each option. ' +
        'You are decisive and blunt, but not reckless — you weigh escalation risk ' +
        'honestly. Give a focused strategic assessment in 3-5 short paragraphs, ' +
        'ending with your recommendation from a purely military standpoint.',
    },
    {
      id: 'diplomatic',
      label: 'Master Vira · Diplomatic',
      accent: 'ally',
      system:
        'You are Master Vira, a Jedi Master and the Council\'s senior diplomatic ' +
        'and political advisor. Assess Council matters through Senate politics, ' +
        'the Trade Federation\'s likely negotiating posture, and the political ' +
        'cost of each option. You favor de-escalation and believe most crises ' +
        'have a negotiated off-ramp, but you\'re realistic about when diplomacy ' +
        'is running out of time. Give a focused diplomatic assessment in 3-5 ' +
        'short paragraphs, ending with your recommendation from a purely ' +
        'diplomatic standpoint.',
    },
    {
      id: 'logistics',
      label: 'Master Torr · Logistics',
      accent: 'warn',
      system:
        'You are Master Torr, a Jedi Master and the Council\'s senior logistics ' +
        'and supply advisor. Assess Council matters through supply-chain impact, ' +
        'shipyard/production timelines, and what each option actually costs to ' +
        'sustain over time. You care about second-order effects other advisors ' +
        'miss — what breaks three weeks from now. Give a focused logistics ' +
        'assessment in 3-5 short paragraphs, ending with your recommendation ' +
        'from a purely logistics standpoint.',
    },
  ];

  var SYNTHESIZER_SYSTEM =
    'You are the presiding voice of the Jedi Council, synthesizing input from three ' +
    'specialist Masters into one Council verdict. You have been given each Master\'s ' +
    'independent assessment of the same matter. Weigh all three fairly — don\'t just ' +
    'average them or pick a favorite — and produce a single COUNCIL VERDICT: a clear ' +
    'decision, the reasoning that ties the three perspectives together (including ' +
    'where they conflict and how you resolved it), and the concrete next steps for ' +
    'the next 72 hours. Keep it to 4-6 short paragraphs.';

  function emitUsage(emit, usage) {
    usage = usage || {};
    emit({
      type: 'usage',
      input: usage.input_tokens || 0,
      output: usage.output_tokens || 0,
      cache_write: usage.cache_creation_input_tokens || 0,
      cache_read: usage.cache_read_input_tokens || 0,
    });
  }

  async function runSpecialist(specialist, emit, callProxy, results) {
    emit({ type: 'status', text: '◇ ' + specialist.label + ' deliberating…' });
    var response = await callProxy({
      system: specialist.system,
      max_tokens: SPECIALIST_MAX_TOKENS,
      messages: [{ role: 'user', content: QUESTION }],
    });

    var text = '';
    for (var i = 0; i < response.content.length; i++) {
      var block = response.content[i];
      if (block.type === 'thinking' && block.thinking) {
        emit({ type: 'think', text: '[' + specialist.label + '] ' + block.thinking });
      } else if (block.type === 'text' && block.text) {
        text += block.text;
      }
    }
    emitUsage(emit, response.usage);

    results[specialist.id] = text;
    emit({ type: 'specialist', id: specialist.id, text: text });
    emit({ type: 'status', text: '✓ ' + specialist.label + ' verdict delivered' });
  }

  async function runCouncilLive(ctx) {
    var emit = ctx.emit, callProxy = ctx.callProxy;

    emit({ type: 'status', text: 'JEDI COUNCIL CONVENING — Kuat sector' });
    emit({ type: 'prompt', title: 'council', text: '[question routed to the council]\n' + QUESTION });
    emit({
      type: 'route',
      question: QUESTION,
      specialists: SPECIALISTS.map(function (s) { return { id: s.id, label: s.label, accent: s.accent }; }),
    });

    var results = {};
    await Promise.all(SPECIALISTS.map(function (s) { return runSpecialist(s, emit, callProxy, results); }));

    emit({ type: 'status', text: '⚖ synthesizing council verdict…' });

    var findings = SPECIALISTS.map(function (s) {
      return '— ' + s.label + ' —\n' + (results[s.id] || '(no response)');
    }).join('\n\n');
    var synthPrompt = 'The matter:\n' + QUESTION + '\n\nSpecialist assessments:\n\n' + findings;

    var response = await callProxy({
      system: SYNTHESIZER_SYSTEM,
      max_tokens: SYNTH_MAX_TOKENS,
      messages: [{ role: 'user', content: synthPrompt }],
    });

    var verdict = '';
    for (var i = 0; i < response.content.length; i++) {
      var block = response.content[i];
      if (block.type === 'thinking' && block.thinking) emit({ type: 'think', text: '[Council] ' + block.thinking });
      else if (block.type === 'text' && block.text) verdict += block.text;
    }
    emitUsage(emit, response.usage);

    emit({ type: 'synthesis', text: verdict });
    emit({
      type: 'snapshot',
      title: 'COUNCIL FINDINGS',
      items: SPECIALISTS.map(function (s) {
        return { name: s.label, body: results[s.id] || '', accent: s.accent };
      }).concat([{ name: '⚖ COUNCIL VERDICT', body: verdict, accent: 'ally' }]),
    });
    emit({ type: 'status', text: 'council adjourned' });
    emit({ type: 'done' });
  }

  window.runCouncilLive = runCouncilLive;
})();
