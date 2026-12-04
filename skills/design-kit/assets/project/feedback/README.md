Put exported "Wireframe feedback" .md files here.

3.2 shared review: while a project is opened through `_tools/serve.py`, the engine writes
`wireframes.json` / `mock.json` in this folder and reads them back. Those files are ignored by git
(`**/feedback/*.json` in .gitignore); delete that line if you want to commit review state.
Without a server (or from `file://`) comments stay in this browser, as in 3.1.
