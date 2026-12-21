// The whole film as data. Times inside a scene are seconds from its start. Screen coordinates are the app's 1440x810.
(function (root) {
  const FULL = [0, 0, 1440];
  const LEAD = 0.45;
  // pad: time after the voice ends. shots: [at, image]. cam: [at, x, y, width]. move: [at, x, y, click?]
  const S = [
    { id: 'hook', pad: 1.0, kind: 'hook' },
    { id: 'problem', pad: 0.9, kind: 'problem' },
    { id: 'meet', pad: 1.0, kind: 'meet' },
    { id: 'connect', pad: 0.8, cap: 'Connect GitHub and Jira once', shots: [[0, 'connect']], cam: [[0, ...FULL], [1.1, 120, 10, 1280]], enter: true },
    { id: 'library', pad: 1.1, cap: 'Bring the tests you already have', shots: [[0, 'library-empty'], [2.0, 'library-checked'], [6.3, 'library-saved']],
      cam: [[0, ...FULL], [2.3, 130, 180, 1120], [6.4, ...FULL]], move: [[0.2, 900, 300], [1.4, 720, 390, 1], [3.6, 900, 560], [5.4, 898, 776, 1]] },
    { id: 'arrive', pad: 1.2, cap: 'A pull request opens. The agents start', shots: [[0, 'prs'], [0.9, 'seq:pr-live']], seq: [0.9, 12.6],
      cam: [[0, ...FULL], [2.6, 130, 92, 1140]] },
    { id: 'risk', pad: 2.0, cap: 'High risk, and the reason why', shots: [[0, 'prs-scored'], [1.5, 'pr-open'], [5.4, 'pr-open2']],
      cam: [[0, 130, 300, 900], [1.9, 130, 322, 860], [5.4, 130, 322, 860]], move: [[0, 760, 500], [1.1, 330, 735, 1], [2.6, 620, 770]] },
    { id: 'graph', pad: 1.7, cap: 'Every file it touches, and how they connect', shots: [[0, 'graph']], cam: [[0, ...FULL], [1.2, 440, 350, 800]] },
    { id: 'overview', pad: 2.2, cap: 'Risk across the whole team', shots: [[0, 'overview'], [3.0, 'overview2']], cam: [[0, 130, 100, 1250], [1.0, ...FULL]] },
    { id: 'gate1', pad: 1.2, gate: 1, cap: 'Nothing runs until you press Run Now', shots: [[0, 'runs-before'], [2.3, 'runs-typed']],
      cam: [[0, ...FULL], [0.9, 130, 240, 860]], move: [[0.3, 800, 620], [1.9, 200, 410, 1], [3.9, 324, 410, 1]] },
    { id: 'run', pad: 1.6, cap: 'Browser and API tests run on staging', note: '3 minute run, shown faster', shots: [[0, 'seq:run-live']], seq: [0, 6.3], cam: [[0, 130, 190, 1000], [2.5, 130, 215, 1000]] },
    { id: 'results', pad: 1.0, cap: '51 tests. 7 fail on real bugs', shots: [[0, 'results']], cam: [[0, ...FULL], [1.2, 130, 225, 1240]], move: [[3.2, 900, 500], [6.2, 330, 607, 1]] },
    { id: 'evidence', pad: 1.0, cap: 'The proof is already attached', shots: [[0, 'evidence'], [8.2, 'evidence2']],
      cam: [[0, 130, 60, 1240], [1.4, 150, 150, 860], [7.9, 150, 190, 1000], [8.4, 130, 0, 1280]] },
    { id: 'gate2', pad: 2.0, gate: 2, cap: 'It drafts the missing test. You approve it', shots: [[0, 'drafts'], [2.1, 'draft-open2'], [7.0, 'draft-ok']],
      cam: [[0, 130, 180, 1120], [2.2, 130, 130, 1120], [4.2, 130, 290, 924], [7.1, 130, 130, 1209]], move: [[0.3, 900, 620], [1.7, 420, 410, 1], [4.2, 700, 640], [6.6, 256, 737, 1]] },
    { id: 'gate3', pad: 2.4, gate: 3, cap: 'One click, and the ticket is in Jira', shots: [[0, 'tickets'], [1.9, 'ticket-open'], [6.0, 'ticket-open2'], [8.2, 'ticket-filed']],
      cam: [[0, 130, 200, 1080], [2.0, 130, 90, 920], [3.8, 130, 215, 1100], [6.0, 130, 330, 760]], move: [[0.2, 900, 420], [1.5, 420, 706, 1], [4.0, 780, 560], [7.6, 245, 589, 1], [9.6, 420, 640]] },
    { id: 'loop', pad: 2.2, cap: 'One workflow. Four agents. Three human gates', shots: [[0, 'workflow']], cam: [[0, ...FULL], [0.9, 165, 140, 1180]] },
    { id: 'close', pad: 3.6, kind: 'close' },
  ];
  function build(voice) {
    let t = 0;
    const scenes = S.map(s => { const dur = LEAD + voice[s.id] + s.pad; const o = { ...s, start: t, dur, voiceAt: t + LEAD }; t += dur; return o; });
    return { scenes, total: t };
  }
  if (typeof module !== 'undefined') module.exports = { build }; else root.build = build;
})(this);
