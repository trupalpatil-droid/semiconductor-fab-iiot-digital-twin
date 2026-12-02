# Publishing to GitHub

1. Extract the repository bundle into a new directory; do not overwrite the currently running factory installation.
2. Review the source, group ownership, university submission rules and third-party licenses. The bundle does not assign a project-wide license. Agree on public distribution and attribution before publishing. A private repository is appropriate until those decisions are made.
3. Create an empty repository on GitHub, for example `semiconductor-fab-iiot-digital-twin`. Do not initialize it with a separate README if using the commands below.
4. From the extracted repository root, run the following in macOS Terminal or Windows Command Prompt (Git installed). Replace the placeholder URL with your actual repository URL.

```sh
git init -b main
git add .
git status --short
git diff --cached --stat
git commit -m "Initial release of semiconductor fab IIoT digital twin"
git remote add origin https://github.com/YOUR-ACCOUNT/semiconductor-fab-iiot-digital-twin.git
git push -u origin main
```

Inspect `git status` and the staged files before committing. Never stage local private keys, passwords, API tokens, databases, environment files, screenshots with secrets or virtual environments. If local configs are modified later, inspect their diffs before committing; the tracked configuration files are safe defaults, not secret storage. Authenticate with GitHub's supported credential flow; do not put access tokens in remote URLs. The included GitHub Actions workflow runs independent regression checks. It does not deploy Azure or launch the factory automatically.
