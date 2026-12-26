// The choices on invincible.run and the prompt they make. scripts/build.mjs renders the form and the
// default prompt from this file, so the page is the same before and without this script.

export const AGENTS = [
  ['claude', 'Claude Code'],
  ['codex', 'Codex'],
  ['gemini', 'Gemini CLI'],
  ['cursor', 'Cursor'],
  ['goose', 'Goose'],
  ['opencode', 'OpenCode'],
  ['agy', 'Antigravity'],
];

export const KINDS = [
  ['web', 'Website or web app', 'a website or web app'],
  ['apple', 'iPhone, iPad or Mac app', 'an iPhone, iPad or Mac app'],
  ['android', 'Android app', 'an Android app'],
  ['server', 'Server or API', 'a server or API'],
  ['tool', 'Command line tool or library', 'a command line tool or library'],
];

const SCREENS = ['web', 'apple', 'android'];

// `on`: chosen until the visitor changes it. `kinds`: only offered for these.
export const DEMANDS = [
  { topic: 'Quality', items: [
    { id: 'regression', on: true, text: 'Every bug fix comes with a test that fails without it.' },
    { id: 'security', on: true, text: 'No leaked keys and no known security holes.' },
    { id: 'mutation', text: 'The tests notice when the code is broken on purpose.' },
  ] },
  { topic: 'Speed', items: [
    { id: 'slower', on: true, text: 'No change makes it more than 10% slower.' },
    { id: 'page', on: true, kinds: ['web'], text: 'The main page shows its content within 2.5 seconds on a phone.' },
    { id: 'open', on: true, kinds: ['apple', 'android'], text: 'The app is ready to use within a second of opening.' },
    { id: 'answer', on: true, kinds: ['server'], text: 'Typical requests are answered within 200 ms.' },
  ] },
  { topic: 'Look', items: [
    { id: 'sizes', on: true, kinds: SCREENS, text: 'Every screen works at its smallest and largest size, in light and dark.' },
    { id: 'access', on: true, kinds: SCREENS, text: 'Everything can be used with a keyboard and with a screen reader.' },
    { id: 'shots', on: true, kinds: SCREENS, text: 'Show me every changed screen before and after.' },
    { id: 'system', kinds: SCREENS, text: 'Use my colors, fonts and components. Never invent new ones.' },
    { id: 'words', on: true, kinds: ['server', 'tool'], text: 'Every error says in plain words what went wrong and what to do.' },
  ] },
  { topic: 'Rules', items: [
    { id: 'scope', on: true, text: 'Change only what I asked for.' },
    { id: 'dependency', on: true, text: 'Ask me before adding a dependency.' },
    { id: 'live', on: true, text: 'Ask me before anything goes live or gets deleted.' },
    { id: 'plain', text: 'Explain your work in plain words.' },
  ] },
];

export const DEFAULTS = {
  agents: [],
  kinds: ['web'],
  demands: DEMANDS.flatMap((group) => group.items.filter((item) => item.on).map((item) => item.id)),
  own: '',
  several: false,
};

export const offered = (item, kinds) => !item.kinds || item.kinds.some((kind) => kinds.includes(kind));

const listed = (words) => (words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`);

export function setupPrompt({ agents, kinds, demands, own, several }) {
  const flags = agents.length ? ` -s -- --agents ${agents.join(',')} --stop-gate --hooks` : '';
  const groups = DEMANDS.map(({ topic, items }) => [
    topic,
    items.filter((item) => demands.includes(item.id) && offered(item, kinds)).map((item) => item.text),
  ]);
  groups.push(['In my own words', own.split('\n').map((line) => line.replace(/^\s*[-*]\s+/, '').trim()).filter(Boolean)]);
  const wanted = groups.filter(([, lines]) => lines.length);
  const building = listed(KINDS.filter(([id]) => kinds.includes(id)).map(([, , phrase]) => phrase));
  return [
    several
      ? `Set up Invincible in my repositories.${building ? ` I am building ${building}.` : ''} Ask me which ones, then do this in each, one at a time:`
      : `Set up Invincible in this repository${building ? `, ${building}` : ''}:`,
    '',
    `1. Run: curl -fsSL https://invincible.run/install | sh${flags}`,
    '2. Follow .agents/BOOTSTRAP.md.',
    wanted.length
      ? '3. Put my demands below in .agents/DEMANDS.md, each with a check that can fail or what I should look at.'
      : '3. Ask me what I expect about quality, speed, look and rules, and write it into .agents/DEMANDS.md.',
    '4. Tell me what passed, what failed and what you could not check.',
    ...wanted.flatMap(([topic, lines]) => ['', `${topic}:`, ...lines.map((line) => `- ${line}`)]),
  ].join('\n');
}

function start() {
  const form = document.querySelector('#setup');
  const prompt = document.querySelector('#prompt');
  const status = document.querySelector('#prompt-status');
  const chosen = (name) => [...form.querySelectorAll(`input[name="${name}"]:checked`)].map((input) => input.value);

  const update = () => {
    const kinds = chosen('kind');
    for (const row of form.querySelectorAll('[data-kinds]')) {
      row.hidden = !row.dataset.kinds.split(' ').some((kind) => kinds.includes(kind));
    }
    for (const group of form.querySelectorAll('.demands')) {
      group.hidden = ![...group.querySelectorAll('label')].some((row) => !row.hidden);
    }
    prompt.textContent = setupPrompt({
      agents: chosen('agent').filter((agent) => agent !== 'all'),
      kinds,
      demands: chosen('demand'),
      own: form.elements.own.value,
      several: form.elements.where.value === 'several',
    });
  };

  form.addEventListener('submit', (event) => event.preventDefault());
  form.addEventListener('input', (event) => {
    // "Every agent I have" and naming some are one choice: picking either clears the other.
    if (event.target.name === 'agent') {
      const all = form.querySelector('input[value="all"]');
      const named = [...form.querySelectorAll('input[name="agent"]')].filter((input) => input !== all);
      if (event.target === all && all.checked) for (const input of named) input.checked = false;
      else all.checked = !named.some((input) => input.checked);
    }
    update();
  });
  update(); // a reload can bring back the visitor's earlier choices

  if (!navigator.clipboard) return;
  for (const button of document.querySelectorAll('[data-copy]')) {
    const label = button.textContent;
    let reset;
    button.hidden = false;
    button.addEventListener('click', async () => {
      const done = await navigator.clipboard
        .writeText(document.querySelector(button.dataset.copy).textContent)
        .then(() => true, () => false);
      button.textContent = done ? 'Copied' : 'Select the text to copy it';
      status.textContent = done ? 'Copied' : 'Copying was refused by the browser';
      clearTimeout(reset);
      reset = setTimeout(() => { button.textContent = label; status.textContent = ''; }, 2000);
    });
  }
}

if (typeof document !== 'undefined') start();
