# Demands

What the owner asks of every change in this repository, in the owner's words. Agents read this
before a task and meet all of it. Only the owner adds, changes or drops a demand.

One line each, ending in how it is judged:

- `verify:` and a command that fails when the demand is broken. `eng demands --run` runs it.
- `review:` and what a person has to look at, for what no command can judge. It never counts as met.

A demand can have both: it is met when the command passes and a person has looked. Add headings as
needed.

<!-- Examples. Copy what fits under a heading and put this repository's real commands in.

- Every bug fix has a test that fails without it — review: the `eng redgreen` result in the report of each fix
- No leaked keys and no known security holes — verify: `./.agents/bin/eng security --require`
- The main page shows its content within 2.5 s on a phone — verify: `npm run check:speed`
- Every changed screen works on a phone and a desktop, light and dark — review: screenshots of each, before and after
- No new dependency without asking — review: the diff of package.json
-->

## Quality

## Speed

## Look

## Rules
