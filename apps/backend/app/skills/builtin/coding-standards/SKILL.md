---
name: coding-standards
description: House coding standards for scope of changes, JavaScript and TypeScript, security and testing. Load the file that fits your work.
---

# Coding standards

Follow these standards unless the project's own instructions say otherwise. Load only the file you need with `load_skill("coding-standards", file)`.

- `general.md`: scope of changes, naming and structure, errors, comments, which files not to touch. Read it before you edit anything.
- `javascript.md`: ES modules, no new dependencies, immutability, browser code, TypeScript. Read it for JavaScript or TypeScript work.
- `security.md`: untrusted input, secrets, authentication changes, dependencies and commands. Read it when the work handles input, secrets, login or dependencies.
- `testing.md`: Node tests, what to test, test style, running the checks. Read it when you write or run tests.

In short: change only what the task asks for, validate input at the boundary, never hard-code secrets, and run the `test` check and report its real result.
