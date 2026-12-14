# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 1.x | yes |
| < 1.0 (original research scripts) | no |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report them privately through GitHub: **Security → Report a vulnerability** on this repository (<https://github.com/kemal-nl/geo-eval/security/advisories/new>).

Please include what you found, how to reproduce it, and the impact you expect. You can expect an acknowledgement within 7 days. Once a fix is available, we will credit you in the release notes unless you prefer otherwise.

## Scope

Relevant issues include, for example:

- API keys being written to result files, logs, reports or error messages
- config or dataset files that can trigger code execution or file writes outside the configured directories
- the HTML report rendering untrusted model output unescaped (XSS)

Model behaviour itself, such as a model following a prompt injection in a dataset, is what geo-eval *measures*. It is not a vulnerability in geo-eval.

## Handling API keys

- Keys are read only from environment variables (or a local `.env`, which is git-ignored). Configs that contain keys are rejected.
- If you accidentally commit a key, **revoke it at the provider immediately**. Removing it from git history does not make it safe again.
- When running studies on shared machines or in CI, use keys with spending limits.
