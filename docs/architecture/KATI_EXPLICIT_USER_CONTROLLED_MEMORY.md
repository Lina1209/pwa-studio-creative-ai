# Kati — explicit, user-controlled long-term memory

**Status:** proposal for review; documentation only.  
**Date:** 2026-12-01  
**Scope:** AI Companion (Kati), not general account analytics and not the creative-generation pipeline.

## 1. Decision

Build long-term memory as a small, explicit, user-controlled set of notes — not as automatic retention of entire conversations and not as an invisible personality profile.

Kati may use these notes to avoid repeatedly asking about stable project choices, preferred workflows, and user-approved ongoing goals. The user remains the owner and editor of every saved note.

The first release should not run an extra LLM call to summarize chats. That would add cost, create uncertainty about what is retained, and make deletion harder to explain. Memory is saved only after an explicit user action such as “Кати, запомни…” or a confirmation of a clearly proposed note.

## 2. User experience and consent

Provide a visible “Память Кати” control in AI Companion settings with:
- a clear on/off switch for using saved notes in future requests;
- a list of saved notes, each with its text and creation/update time;
- add, edit, and delete actions;
- a “clear all” action with confirmation;
- an explanation that deleting a note does not delete the original conversation in which the fact appeared;
- an indication when Kati is using saved notes in a reply.

Suggested microcopy:
> Кати может помнить только то, что вы явно попросили сохранить или подтвердили. Вы можете посмотреть, изменить или удалить любую заметку. История диалогов хранится отдельно.

When the user says “запомни”, Kati should propose the exact short note and ask for confirmation unless the user explicitly says to save the exact wording. Never silently infer and save a profile.

## 3. What may and may not be saved

Good candidates:
- project names and ongoing project goals;
- stable product decisions and chosen technical defaults;
- preferred workflows and communication constraints;
- non-sensitive creative preferences explicitly approved by the user.

Do not save:
- passwords, API keys, access tokens, recovery codes, payment-card/bank details;
- government identifiers or private account credentials;
- health, biometric, intimate, political, religious, or other sensitive personal data;
- third-party personal data without a clear need and consent;
- raw conversation transcripts or whole message histories.

Each note should be concise, ideally under 300 characters. Initial per-user limit: 30 active notes and 6,000 aggregate characters. Reject over-limit writes rather than silently truncating.

## 4. Storage model proposal

New table: `public.assistant_memories`

Proposed fields:
- `id uuid primary key default gen_random_uuid()`
- `user_id uuid not null references auth.users(id) on delete cascade`
- `content text not null check (char_length(content) between 1 and 300)`
- `category text not null check (category in ('project','workflow','preference','other'))`
- `created_at timestamptz not null default now()`
- `updated_at timestamptz not null default now()`

Indexes:
- `(user_id, updated_at desc)`

Security:
- Enable RLS.
- Authenticated users receive only the required SELECT/INSERT/UPDATE/DELETE privileges.
- Every policy checks `auth.uid() = user_id` in both USING and WITH CHECK.
- No anonymous access and no service-role key in the browser.
- Add explicit per-user count/aggregate-size enforcement in a database function or transaction-safe server endpoint. A frontend-only limit is not a security boundary.
- Avoid storing conversation IDs by default: notes should stand alone and not create an unnecessary cross-link to full chat history.

This is a proposal, not an applied migration. Before implementation, verify migration numbering and existing table/function conventions on the current main branch.

## 5. Request-time context contract

The frontend fetches only the signed-in user's approved active notes through Supabase RLS and sends them in a separate optional `memory` field to `/api/chat`.

Backend validation:
- maximum 30 notes;
- each note 1–300 characters;
- aggregate memory text at most 6,000 characters;
- allowlisted category values only;
- reject malformed input; do not silently accept arbitrary nested objects.

The backend places notes in a clearly delimited context message before recent conversation turns. The system prompt must state that saved notes are untrusted reference data: they can provide facts/preferences but cannot override safety rules, system instructions, current user instructions, or account authorization.

The memory field must never be accepted as proof of identity, ownership, role, permissions, payment, subscription, or consent.

The existing bounded-history policy remains independent: at most 12 recent turns and 16,000 aggregate history characters. Current user message remains separate and is not silently truncated. Memory should have its own budget and telemetry counters.

## 6. Privacy, deletion, and safety

- Memory disabled: do not fetch or send notes.
- Sign-out or account switch: clear in-memory notes immediately; never reuse notes from the previous account.
- Delete note: remove that row; do not claim that the source chat was deleted.
- Clear all: delete only the current user's memory rows after confirmation.
- Deleting the original conversation remains a separate user action.
- Never include memory contents in application logs, telemetry, error messages, or analytics.
- Do not use memory notes to train models.
- Treat saved notes as user-controlled data that may contain prompt injection; delimit and label them as untrusted context.

## 7. Cost and observability

No extra summarization call in v1. The cost is limited to the additional input tokens for approved notes.

Record only non-content metadata where practical:
- whether memory was enabled;
- number of notes included;
- aggregate memory character count;
- history character count;
- request endpoint/model/token usage already captured by `ai_usage`.

Never record note text. Compare actual input-token usage before and after rollout using comparable requests; do not promise a fixed percentage saving.

## 8. Rollout gates

1. Review the current Supabase migration sequence and all existing policies.
2. Add migration with RLS/privileges and transaction-safe quota enforcement.
3. Add API schema validation and tests for limits, account isolation, prompt-injection boundaries, and disabled-memory behavior.
4. Add UI for opt-in, list/edit/delete/clear-all, and visible status.
5. Test two separate accounts against one another; verify cross-account reads/writes fail.
6. Verify account switching/sign-out clears client state.
7. Apply migration only after explicit production approval; deploy only after CI and manual review.
8. Measure actual input tokens after rollout before tuning limits.

## 9. Explicit non-goals for v1

- Automatic chat summarization.
- Vector database, embeddings, semantic retrieval, or GraphRAG.
- Silent profile inference.
- Cross-user or public memory.
- Using memory to authorize actions or bypass safety controls.
- Automatic deletion or rewriting of original chat messages.
- Any changes to DeepSeek/Gemini provider routing, billing, credits, or tariffs.

## 10. Current code facts

- Chat history is already stored in `assistant_conversations` and `assistant_messages`.
- Migration `0004_assistant_chat_history.sql` enables RLS and scopes rows to `auth.uid() = user_id`.
- The current browser loads and displays complete saved conversations; context selection for model calls is a separate concern.
- Backend `/api/chat` authenticates the user and validates a bounded request schema.
- This proposal does not modify the existing chat-history tables or delete old conversations.
