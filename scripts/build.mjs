#!/usr/bin/env node
// Builds site/ (gitignored) from kit/ (the source of truth) and web/ (template, assets, installer).
// Usage: node scripts/build.mjs
import { readFileSync, writeFileSync, mkdirSync, readdirSync, statSync, rmSync, cpSync, utimesSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { join, dirname, relative } from 'node:path';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { AGENTS, DEFAULTS, DEMANDS, KINDS, offered, setupPrompt } from '../web/assets/setup.js';

// A POSIX ustar archive written here rather than by tar(1): BSD and GNU tar take different flags for
// owner and time, and this makes the same bytes on macOS and Linux. Entries are files only, owned by
// uid/gid 0 with no names.
function ustar(files, mtime) {
  const blocks = [];
  const field = (buf, off, len, value) => buf.write(value, off, len, 'utf8');
  const octal = (n, len) => n.toString(8).padStart(len - 1, '0') + '\0';
  for (const { name, mode, data } of files) {
    let prefix = '';
    let base = name;
    if (Buffer.byteLength(name) > 100) {
      const cut = name.lastIndexOf('/', 155);
      prefix = name.slice(0, cut);
      base = name.slice(cut + 1);
      if (cut < 0 || Buffer.byteLength(base) > 100 || Buffer.byteLength(prefix) > 155) throw new Error(`path too long for ustar: ${name}`);
    }
    const h = Buffer.alloc(512);
    field(h, 0, 100, base);
    field(h, 100, 8, octal(mode, 8));
    field(h, 108, 8, octal(0, 8));
    field(h, 116, 8, octal(0, 8));
    field(h, 124, 12, octal(data.length, 12));
    field(h, 136, 12, octal(mtime, 12));
    field(h, 148, 8, '        ');
    field(h, 156, 1, '0');
    field(h, 257, 6, 'ustar\0');
    field(h, 263, 2, '00');
    field(h, 345, 155, prefix);
    let sum = 0;
    for (const b of h) sum += b;
    field(h, 148, 8, sum.toString(8).padStart(6, '0') + '\0 ');
    blocks.push(h, data, Buffer.alloc((512 - (data.length % 512)) % 512));
  }
  blocks.push(Buffer.alloc(1024));
  return Buffer.concat(blocks);
}

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const kit = join(root, 'kit');
const web = join(root, 'web');
const out = join(root, 'site');
const ORIGIN = 'https://invincible.run';

const read = (p) => readFileSync(join(kit, p), 'utf8');
const fail = (msg) => { console.error(`build: ${msg}`); process.exit(1); };
const IGNORED = new Set(['.DS_Store', '__pycache__', '.pytest_cache']);

function walk(dir) {
  return readdirSync(dir).filter((n) => !IGNORED.has(n)).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  }).sort();
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const inline = (s) => esc(s)
  .replace(/`([^`]+)`/g, '<code>$1</code>')
  .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2">$1</a>')
  .replace(/ -&gt; /g, ' → ');

// Minimal Markdown for the subset the kit uses: headings, paragraphs, - and 1. lists.
function md(src, { idPrefix = '' } = {}) {
  const html = [];
  let list = null;
  const close = () => { if (list) { html.push(`</${list}>`); list = null; } };
  for (const line of src.split('\n')) {
    let m;
    if ((m = line.match(/^(#{1,6}) (.*)$/))) {
      close();
      const level = Math.min(6, m[1].length + 1);
      const id = idPrefix + m[2].toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
      html.push(`<h${level} id="${id}">${inline(m[2])}</h${level}>`);
    } else if ((m = line.match(/^- (.*)$/))) {
      if (list !== 'ul') { close(); html.push('<ul>'); list = 'ul'; }
      html.push(`<li>${inline(m[1])}</li>`);
    } else if ((m = line.match(/^\d+\. (.*)$/))) {
      if (list !== 'ol') { close(); html.push('<ol>'); list = 'ol'; }
      html.push(`<li>${inline(m[1])}</li>`);
    } else if (line.trim() === '') {
      close();
    } else {
      close();
      html.push(`<p>${inline(line)}</p>`);
    }
  }
  close();
  return html.join('\n');
}

// Body of a "## Heading" section (up to the next "## " or end of file).
function section(src, heading) {
  const lines = src.split('\n');
  const start = lines.indexOf(`## ${heading}`);
  if (start < 0) fail(`section "${heading}" not found`);
  const rest = lines.slice(start + 1);
  const end = rest.findIndex((l) => l.startsWith('## '));
  return (end < 0 ? rest : rest.slice(0, end)).join('\n').trim();
}
const items = (body, re) => body.split('\n').map((l) => l.match(re)).filter(Boolean).map((m) => m[1]);
// Join Markdown list items that wrap onto indented continuation lines.
const unwrap = (body) => body.replace(/\n {2,}(?=\S)/g, ' ');

const version = read('VERSION').trim();
const standard = read('STANDARD.md');
const manual = read('README.agents.md');
const gaps = read('docs/GAPS.md');
const contract = read('references/harness-contract.md');

const rules = items(section(standard, 'Non-negotiable rules'), /^- (.*)$/);
const lifecycle = items(section(standard, 'Task lifecycle'), /^\d+\. (.*)$/);
const commands = section(manual, 'Commands').split('\n')
  .filter((l) => l.startsWith('| `'))
  .map((l) => l.split(/(?<!\\)\|/).slice(1, -1).map((c) => c.trim()));
const limits = items(unwrap(section(gaps, 'Not implemented / not verified')), /^\d+\. \*\*(.+?)\*\*/);
const skills = readdirSync(join(kit, 'skills')).filter((n) => !IGNORED.has(n)).sort().map((dir) => {
  const src = read(`skills/${dir}/SKILL.md`);
  const name = src.match(/^name: (.*)$/m)?.[1];
  const description = src.match(/^description: (.*)$/m)?.[1];
  if (name !== dir || !description) fail(`skill ${dir} has bad frontmatter`);
  return { name, summary: description.split(/(?<=\.) /)[0], path: `skills/${dir}/SKILL.md` };
});

if (rules.length < 8 || lifecycle.length !== 10 || commands.length < 10 || skills.length < 17 || limits.length < 10) {
  fail(`unexpected kit shape: rules=${rules.length} lifecycle=${lifecycle.length} commands=${commands.length} skills=${skills.length} limits=${limits.length}`);
}

const agentRows = section(contract, 'Support today').split('\n')
  .filter((l) => l.startsWith('|') && !/^\|\s*-/.test(l))
  .map((l) => l.split('|').slice(1, -1).map((c) => c.trim()));
if (agentRows.length < 6) fail(`harness table has ${agentRows.length} rows`);

const kitFiles = walk(kit).map((p) => relative(kit, p));
const pick = (name, value, label, checked, attrs = '') => `<label${attrs}><input type="checkbox" name="${name}" value="${value}"${checked ? ' checked' : ''}><span>${esc(label)}</span></label>`;

// The page offers exactly the agents the installer can wire.
const wired = readFileSync(join(web, 'install.sh'), 'utf8').match(/takes agent names: ([a-z,]+)/)?.[1].split(',').sort().join();
if (wired !== AGENTS.map(([id]) => id).sort().join()) fail(`setup.js and install.sh name different agents: ${wired}`);

const blocks = {
  VERSION: esc(version),
  FILECOUNT: String(kitFiles.length),
  SKILLCOUNT: String(skills.length),
  LIMITCOUNT: String(limits.length),
  PROMPT: esc(setupPrompt(DEFAULTS)),
  AGENTPICKS: [['all', 'Every agent I have'], ...AGENTS].map(([id, label]) => pick('agent', id, label, id === 'all')).join('\n'),
  KINDPICKS: KINDS.map(([id, label]) => pick('kind', id, label, DEFAULTS.kinds.includes(id))).join('\n'),
  DEMANDPICKS: DEMANDS.map(({ topic, items: rows }) => `<div class="demands" role="group" aria-labelledby="topic-${topic.toLowerCase()}"><h3 id="topic-${topic.toLowerCase()}">${topic}</h3>\n`
    + `${rows.map((d) => pick('demand', d.id, d.text, Boolean(d.on), `${d.kinds ? ` data-kinds="${d.kinds.join(' ')}"` : ''}${offered(d, DEFAULTS.kinds) ? '' : ' hidden'}`)).join('\n')}\n</div>`).join('\n'),
  COMMANDS: commands.map(([cmd, purpose]) => `<div><dt>${inline(cmd)}</dt><dd>${inline(purpose)}</dd></div>`).join('\n'),
  SKILLS: skills.map((s) => `<div><dt><a href="/kit/${s.path}">${esc(s.name)}</a></dt><dd>${inline(s.summary)}</dd></div>`).join('\n'),
  // The contract's table in a reader's words; its own page keeps the hook names and versions.
  AGENTS: (() => {
    const [head, ...rows] = agentRows;
    const at = (name) => (head.includes(name) ? head.indexOf(name) : fail(`harness table has no ${name} column`));
    const has = (cell) => (/^(—|no )/.test(cell) ? 'No' : 'Yes');
    const body = rows.filter((r) => !r[at('Instructions')].startsWith('implement')).map((r) => [
      r[0].replace(/ \(.*\)$/, ''),
      r[at('Instructions')].includes('not verified') ? 'Not confirmed' : 'Yes',
      has(r[at('Guard')]),
      has(r[at('Stop gate')]),
      r[at('Live check')].match(/\d{4}-\d{2}-\d{2}/)?.[0] ?? 'Not yet',
    ]);
    return `<table><thead><tr>${['Agent', 'Reads your rules', 'Stopped from risky commands', "Can't finish unchecked", 'Tested in the real app'].map((h) => `<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>`
      + body.map((r) => `<tr>${r.map((c, i) => (i === 0 ? `<th scope="row">${inline(c)}</th>` : `<td${/^No/.test(c) ? ' class="no"' : ''}>${inline(c)}</td>`)).join('')}</tr>`).join('')
      + '</tbody></table>';
  })(),
  LIMITS: limits.map((l) => `<li>${inline(l.replace(/\.$/, ''))}</li>`).join('\n'),
  STANDARD: md(standard.split('\n').slice(1).join('\n'), { idPrefix: 'std-' }),
  TREE: kitFiles.map((p) => `<li><a href="/kit/${p}">${esc(p)}</a></li>`).join('\n'),
};

let page = readFileSync(join(web, 'index.html'), 'utf8');
page = page.replace(/\{\{([A-Z]+)\}\}/g, (_, k) => (k in blocks ? blocks[k] : fail(`unknown placeholder ${k}`)));

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
cpSync(join(web, 'assets'), join(out, 'assets'), { recursive: true });
writeFileSync(join(out, 'index.html'), page);
cpSync(join(web, '404.html'), join(out, '404.html'));
cpSync(join(web, 'install.sh'), join(out, 'install'));
for (const p of kitFiles) cpSync(join(kit, p), join(out, 'kit', p));
writeFileSync(join(out, 'AGENTS.md'), standard);
writeFileSync(join(out, 'STANDARD.md'), standard);

// Archives: one staged tree, fixed mtimes, sorted entries, no owner names, gzip without a timestamp,
// so the same kit produces the same bytes and the published checksum stays stable.
const stageRoot = join(out, '.stage');
const stage = join(stageRoot, 'invincible-kit');
for (const p of kitFiles) cpSync(join(kit, p), join(stage, p));
const staged = walk(stageRoot);
const FIXED_TIME = new Date('2026-01-01T00:00:00Z'); // UTC, so the build machine's zone doesn't matter
for (const p of staged) utimesSync(p, FIXED_TIME, FIXED_TIME);
const entries = staged.map((p) => relative(stageRoot, p));
const tar = ustar(entries.map((name) => {
  const path = join(stageRoot, name);
  return { name, mode: statSync(path).mode & 0o755, data: readFileSync(path) };
}), FIXED_TIME.getTime() / 1000);
const tgz = gzipSync(tar, { level: 9 }); // Node writes no timestamp or file name into the header
writeFileSync(join(out, 'invincible-kit.tar.gz'), tgz);
const digest = createHash('sha256').update(tgz).digest('hex');
writeFileSync(join(out, 'invincible-kit.tar.gz.sha256'), `${digest}  invincible-kit.tar.gz\n`);
execFileSync('zip', ['-X', '-q', join(out, 'invincible-kit.zip'), ...entries], { cwd: stageRoot });
rmSync(stageRoot, { recursive: true, force: true });

writeFileSync(join(out, 'llms.txt'), [
  '# Invincible',
  '',
  `> The engineering standard and control kit for coding agents (version ${version}): a standard every agent follows, the \`eng\` CLI that records hash-chained evidence, the owner's demands in the gate, ${skills.length} task skills, git and Claude Code guard hooks, and a pinned CI gate.`,
  '',
  `Install into the current repository: \`curl -fsSL ${ORIGIN}/install | sh\`, then follow \`.agents/BOOTSTRAP.md\` to finish setup and report what you verified. Its step 4 writes what the user wants (quality, speed, look, rules) into \`.agents/DEMANDS.md\`, which \`eng demands --run\` checks.`,
  '',
  '## Start here',
  '',
  `- [STANDARD.md](${ORIGIN}/STANDARD.md): the standard; installed at .agents/STANDARD.md`,
  `- [Operation manual](${ORIGIN}/kit/README.agents.md): commands, evidence, worktrees, release checks`,
  `- [Demands template](${ORIGIN}/kit/templates/DEMANDS.md): what the owner asks of every change, and how each is judged`,
  `- [Change lifecycle](${ORIGIN}/kit/references/change-lifecycle.md)`,
  `- [Known gaps](${ORIGIN}/kit/docs/GAPS.md): what the kit does not verify`,
  '',
  '## Skills',
  '',
  ...skills.map((s) => `- [${s.name}](${ORIGIN}/kit/${s.path}): ${s.summary}`),
  '',
  '## Downloads',
  '',
  `- [invincible-kit.tar.gz](${ORIGIN}/invincible-kit.tar.gz) (sha256 ${digest})`,
  `- [invincible-kit.zip](${ORIGIN}/invincible-kit.zip)`,
  '',
  '## All kit files',
  '',
  ...kitFiles.map((p) => `- [${p}](${ORIGIN}/kit/${p})`),
  '',
].join('\n'));

console.log(`build: wrote site/ (kit ${version}, ${kitFiles.length} files, sha256 ${digest.slice(0, 12)})`);
