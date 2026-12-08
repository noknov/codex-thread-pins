---
name: thread-pins
description: Save, find, and revise important findings in the current Codex conversation. Use when the user asks to pin or revisit a finding, or when a substantial conclusion is likely to guide later turns.
---

# Thread Pins

- Use `create_pin` when the user asks to pin something or when a substantial finding, decision, or synthesis is likely to guide later work in this thread. Keep interim status, routine discoveries, and sensitive data out of pins. Distinguish hypotheses from verified findings in the conclusion.
- Give each pin a descriptive title and a self-contained current conclusion. Use a short verbatim excerpt from the relevant conversation as `source_excerpt`. If the conclusion is about to appear in your reply, include the exact excerpt in that reply.
- When a new finding changes an existing conclusion, look it up with `list_pins`. Call `update_pin` with the pin ID, its current revision number, the revised conclusion, and a short explanation of what changed. If there is a revision conflict, read the pin again and reconcile the existing update before retrying.
- Use `list_pins` when the user refers to a past pin or needs the latest version. Use its optional `pin_id` to retrieve a single card with recent revision history.
- If a tool reports that the host omitted the thread ID, use the current shell's `CODEX_THREAD_ID` only if it is available. Retry with its exact value as `thread_id`. Avoid guessing or using a workspace path as the ID.
