# Notes for working on InfoboxSweep

- `docs/wikipedia-page.wiki` is the bot's documentation page on Wikipedia,
  written for editors (wikitext). Whenever a change alters what the bot does,
  how it decides (infobox or photograph rules, review cases),
  its edit summaries, report pages or safeguards, update that page in the
  same commit, as well as README.md. Then remind the operator to paste the
  new version onto the wiki.
- The operator deliberately keeps these out of that page; don't add them back:
  the operator/source/Toolforge/emergency-stop/false-positive bullet list at
  the top, a strict mode section, and the report pages' False positives
  bullet.
