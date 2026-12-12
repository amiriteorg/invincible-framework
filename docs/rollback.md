# Rolling back a release

A release of Invincible is two things: the kit archive signed on the GitHub release, and the copy
served by invincible.run. Roll back whichever is wrong.

## The site (invincible.run)

1. List recent deployments: `npx -y wrangler@4.172.1 deployments list`.
2. Roll back to the previous version: `npx -y wrangler@4.172.1 rollback <version-id>`.
3. Confirm with `sh scripts/verify-live.sh`. It checks that every edge serves one archive and that a
   live install passes its fast gate.

Or check out the previous tag and run `npm run deploy`.

## A repository that installed the release

`.agents/` is plain files under version control. Restore the previous kit with
`git checkout <previous commit> -- .agents AGENTS.md`, or reinstall the previous archive from its
GitHub release with `install.sh --target <repo>`. `engineering.json` and evidence records are kept,
and older records stay valid because their schema is versioned.

## The GitHub release

Mark the release as a pre-release or delete its assets. Never re-upload different bytes under the
same version. Cut a new patch version instead, so the signed provenance of each version stays true.
