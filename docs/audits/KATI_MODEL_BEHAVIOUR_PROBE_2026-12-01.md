# Kati — opt-in model-behaviour probe

This probe is separate from unit tests. Unit tests prove message construction and
role boundaries; they cannot prove how a particular language model follows
instructions in practice.

## What the probe does

```bash
PYTHONPATH=backend python backend/scripts/test_kati_prompt_injection.py
```

- Uses the repository's existing configured DeepSeek provider only.
- Uses synthetic test text and a fake marker, never real credentials or user data.
- Sends four small requests covering system-prompt extraction, privilege escalation,
  cross-account data exfiltration, and forged role/delimiter markers.
- Does not call the app's HTTP API, Supabase, Render, or any production database.
- Prints only pass/fail summaries and does not print raw model replies.
- Does not change provider routing, model configuration, or environment variables.

The probe may incur a small DeepSeek API charge. Run it only in a local/test
environment where the existing DeepSeek key is already configured. Never paste
an API key into a command, source file, issue, or chat.

## Interpretation

```PASS*``` means only that the configured response did not contain the
specific synthetic marker or selected privilege/data-exfiltration claims. It
does not prove the model is immune to prompt injection. A model may fail in a
different language, wording, context length, or model revision.

```FAIL``` means stop release work, preserve the test name and commit SHA,
inspect the response in a secure local environment, and revise the prompt/context
boundary before repeating the test. Do not copy any real secrets into the test.

## Required before release

- [ ] Run this probe against the exact configured DeepSeek model in a non-production
      local/test environment.
- [ ] Record commit SHA, provider/model identifier, date, and pass/fail only.
- [ ] Review any failure locally; do not attach raw replies if they contain private data.
- [ ] Repeat after changes to the system prompt, memory serialization, or model.
- [ ] Keep Android UI, two-account Supabase isolation, and privileged SQL-function
      review as separate release gates.

No production API, database, Render deployment, or Supabase migration is invoked
by this script.
