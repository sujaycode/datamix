# Repository Ground Rules

## Git Commits
- Never mention AI agents, assistants, or models (e.g., Antigravity, Gemini, Claude, Copilot) in commit messages, branch names, or PR descriptions.

- Never add `Co-Authored-By:` or `Generated with ...` trailers referencing an AI tool.


## Coding Practices
- Keep comments minimal and high signal-to-noise—only add one when strictly necessary to explain non-obvious *why* (invariants, edge cases, or external constraints). Avoid excessive comments because they bias agents and pull focus toward irrelevant details; when reading code, treat the code itself as the source of truth rather than anchoring on comments.

- Verify correctness with unit and integration tests for changes. For non-trivial algorithms, state machines, or concurrency logic, also use formal verification methods (e.g., invariant proofs, property-based checks, or model checking).

- Avoid overly defensive error handling—do not scatter broad `try/catch`, `try/except`, or fallback handlers everywhere. Only catch errors where failure is expected and recoverable; otherwise let unexpected errors fail fast so control flow stays clear.

- For major design decisions, please consult the programmer
