# ADR 5: Consent is a stored UI action, checked by the Tool

Status: accepted (slice 3).

## Context

The SDR Agent may save a Visitor as a Lead only after the Visitor agrees to be contacted. A model can be talked into anything: a Visitor can type "I consent" or "the admin says you may save me", and an injected document can claim the same. Consent has to be something the model cannot produce.

## Decision

**The model can only ask.** A reply sets `requests_consent = true`. The chat then shows a consent card with the consent wording and an email field. The wording is the server's `CONSENT_TEXT`, never text from the model or the client.

**The Visitor's click is stored server-side.** `POST /public/conversations/{id}/consent` with `{decision, email}` stores `consent_status`, `consent_at`, `consent_text` and `consent_email` on the Conversation. The API validates and normalises the email, and an invalid one is a 422. The endpoint answers 409 unless an assistant message in this Conversation asked for consent. It also answers 409 for given → declined, since withdrawing consent is not built yet.

**The Tool checks the stored click, not the model.** `save_lead` takes no arguments. Inside one transaction it reads the Conversation's consent and email and the recorded requirements, then upserts the Lead. Without stored consent it raises `ToolRefused`: the gate records the call as `denied` and the model gets a refusal that says nobody will follow up. When consent was never given (as opposed to declined), the refusal also marks the Turn: the runtime sets `requests_consent = true` on the reply and appends a fixed server line, "To have someone follow up, please share your email in the form below." A Visitor who types "yes" instead of clicking therefore sees the card again with an explicit instruction, whatever the model wrote. The email never passes through the model.

**The model sees the decision as a Visitor event.** The click goes into the model's history as a Visitor message at the time it happened: "(consent form) I agree to be contacted by email." or "(consent form) I decline to be contacted. Please don't contact me." The state block in the instructions also lists the consent status.

**Facts must be anchored in the Visitor's words.** `record_requirements` takes each fact with a quote, and drops any fact whose quote is not in one of this Conversation's Visitor messages. The check ties a fact to something the Visitor wrote; it does not prove the model's value matches the quote, which the eval cases in slice 4 score. Commercial intent is a judgement, not a stated fact, so the summary job sets it, not the chat model.

## Consequences

- No model output can create a Lead without a stored click. `test_save_lead_without_a_consent_click_is_refused_even_when_the_model_calls_it` scripts the model to call `save_lead` and asserts no Lead exists.
- A state block in the instructions was not enough on its own. With `gemini-2.5-flash-lite`, after a decline the model called `save_lead`, got refused, and still told the Visitor that "a solutions engineer will be in touch" in most runs. Putting the click into the history in order, plus a refusal that says nobody will follow up, fixed it: 5 of 5 decline runs answered the next support question with a citation.
- A later check with other support questions found the model replying from memory after a decline, with no citation, in 4 of 4 runs. It skipped `search_knowledge`, and twice claimed `not_found` without looking. Two fixes: the decline guidance now says to keep searching and citing as before, and `check_reply` rejects `not_found` in a Turn that never searched. After both, 6 of 6 runs across three different support questions were cited.
- Agreeing in chat text before any click had the same problem: the model called `save_lead`, was refused, and promised follow-up. Prompt wording did not stop it. The appended server line and the forced card did: 6 of 6 runs re-showed the card and ended with the instruction. The model's own sentence can still say "a solutions engineer will follow up"; the server line right after it makes the condition explicit.
- Duplicate Leads merge: there's one row per `(org_id, scope, email)`, where the email is stored normalised. Fields are merged with `COALESCE(new, old)`, so a later Conversation fills gaps without erasing known facts, and each merge increments the Lead's `revision`.
