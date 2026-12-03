# AI Agent Instructions — tts

Independent project under `~/dev/`. See `~/dev/AGENTS.md` for shared rules.

## On Start
1. Read this file and any project docs (README, `.ai-sync/HANDOFF.md` if present).
2. Match existing code patterns in this project.
- Read `GUIDELINES.md` and `PREFERENCES.md` (when present in the project) to align on standards, coding conventions, and preferences.

## Rules
1. This project is NOT synced to the phone (huge file count/storage) — keep it that way; don't add large binaries unless asked.
2. Run verification (build + typecheck) before stopping.
3. Document decisions; the next agent has zero context.
4. **Update `CHANGELOG.md` before each commit**: Never commit code changes without updating the project's `CHANGELOG.md` first.
- Maintain `GUIDELINES.md` and `PREFERENCES.md`: Keep them updated whenever new standards, guidelines, conventions, or user preferences are introduced or modified in the project.

## .ai-sync
If `.ai-sync/` is missing in this project, create it (HANDOFF.md, PROGRESS.md, PLAN.md, sessions/) before starting work, using the scaffold from `~/dev/AGENTS.md`. Keep it updated on stop.


## Post-Implementation Suggestions
After each implementation, give the user up to 9 NEW potential improvements or next-step suggestions for this project, each with a priority percentage (how critical it is) and a plain-English what/why/how so a non-expert can judge them. Must not repeat already-done/suggested items; mention each for reference. See `~/dev/AGENTS.md` § Post-Implementation Suggestions.

### SUGGESTIONS.md Ledger Requirement (Mandatory on Every Prompt/Turn)
Whenever post-implementation suggestions are generated or mentioned after completing an implementation:
1. **Always Update `SUGGESTIONS.md` Immediately**: Every single suggestion provided in your response MUST simultaneously be written to `SUGGESTIONS.md` under `### Post-Implementation Suggestions`. Never mention suggestions to the user without adding them to the ledger.
2. **Document Unimplemented Items & Reasons**: For every unimplemented suggestion, record its Title, Priority, Category, What/Why/How, Status (`⏳ Unimplemented`), and an explicit **Reason Deferred** explaining why it hasn't been implemented yet (e.g., pending user approval/prioritization, environment/hardware dependencies, performance trade-offs, or scheduled for future scope).
3. **Delete Implemented Items**: When an item from the suggestions ledger is implemented, **delete its entry from `SUGGESTIONS.md`** (do not mark it as done and do not keep an archive section — git commits and `CHANGELOG.md` already record completed work).
4. **Commit with Implementation**: Always stage and commit `SUGGESTIONS.md` alongside code changes and `CHANGELOG.md` before reporting back.


## Agent Documentation Rules

When creating, finding, or updating Markdown docs for this project, follow `~/AGENTS.md` § Agent Documentation Rules: keep this file short, put topic detail in its own file with a `read_when` trigger, keep one owner per fact, search before creating a new file, and fix or delete stale docs.
