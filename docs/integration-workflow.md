# Parallel development workflow

1. Read AGENTS.md, contracts, and the relevant owner guide.
2. Implement against contract examples and mocks before another service exists.
3. Raise contract changes first; update OpenAPI/schema/example in the same PR.
4. Preserve the typed, no-key demo path after every integration change.
5. Migrate the runtime only after the decision-log gates are met.

| Member | First deliverable | Definition of done |
| --- | --- | --- |
| Voice/AI | Two-host transport-spike report; typed session/events scaffold | Event schema tests pass; no-key typed route works |
| Frontend | Language/demo/typed-console shell using fixtures | Mock golden path works on mobile width |
| Backend | SQLite health/config/seed/ledger ambiguity slice | Tenant, ledger, ambiguity, and idempotency tests pass |

Integration checks: run each owner’s tests, validate examples against schemas,
run git diff --check, and only claim Compose works after target services have
actually been built and started.

## Windows PowerShell branch workflow

    git clone <repository-url> C:\Projects\retaivo
    Set-Location C:\Projects\retaivo
    git switch feature/ai-voice  # M1; M2 uses feature/frontend; M3 uses feature/backend
    git pull --ff-only origin feature/ai-voice
    # Install/run only the service you own; read contracts first.
    git status
    git add <owned-files>
    git commit -m "feat: describe the change"
    git push origin feature/ai-voice

Open a pull request for shared contract changes or integration. M3 syncs approved
contracts to feature/backend, performs clean-clone validation, and merges approved
work into main. No one commits directly to main.
