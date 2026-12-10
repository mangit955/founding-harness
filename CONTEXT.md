# Founding Harness

A reusable foundation for building, releasing and operating AI agents, demonstrated with a support and sales-development agent for the fictional startup Fluxgate and an employee knowledge agent.

## Language

### Agents and releases

**Agent**:
A named assistant owned by one Org, identified by a stable id across all of its Versions.
_Avoid_: Bot, assistant, app

**Draft**:
The single editable working copy of an Agent's configuration; editing it never affects live traffic.
_Avoid_: Working config, unsaved version

**Version**:
An immutable, content-hashed snapshot of an Agent's complete configuration (model, instructions, Skills, Tools, Knowledge Sources, Execution Policy and Eval Dataset), frozen from the Draft.
_Avoid_: Revision, snapshot, release

**Live Version**:
The one Version of an Agent that currently serves Visitors.
_Avoid_: Production config, active agent

**Publication**:
Making an approved Version the Live Version.
_Avoid_: Deploy, release, go-live

**Rollback**:
Making an earlier, previously published Version the Live Version again.
_Avoid_: Revert, undo

**Release**:
The audit record of one Publication or Rollback: which Version, who, when and why. Each Release starts a monitoring window that lasts until the next one.
_Avoid_: Deployment, changelog entry

**Approval**:
An Admin's sign-off on a Version, permitted only when its latest Evaluation Run passed every Mandatory Case.
_Avoid_: Review, accept

**Execution Policy**:
The limits a Version runs under, such as maximum steps, tool calls, tokens and time per turn.
_Avoid_: Guardrails, settings

### Capabilities

**Catalog**:
The fixed, code-defined set of Tools, Skills and models an Agent may select from; nothing outside it can be configured.
_Avoid_: Registry, marketplace, plugins

**Tool**:
A typed action the harness performs on the model's request, whose permission is checked outside the model.
_Avoid_: Function, action, plugin

**Skill**:
A named, reusable bundle of instruction guidance and the Tools it requires.
_Avoid_: Capability, module, behaviour

**Knowledge Source**:
A named collection of documents an Agent can retrieve from and cite.
_Avoid_: Corpus, dataset, index

### Evaluation

**Eval Case**:
One input scenario with expected assertions about the Agent's behaviour.
_Avoid_: Test, example, prompt

**Mandatory Case**:
An Eval Case whose failure blocks Approval.
_Avoid_: Blocking test, critical case

**Eval Dataset**:
The set of Eval Cases attached to an Agent configuration.
_Avoid_: Test suite, benchmark

**Evaluation Run**:
One execution of an Eval Dataset against exactly one Version, with a pass or fail result per case.
_Avoid_: Eval job, test run

### Customer journey

**Conversation**:
An ordered exchange of messages between one Visitor and one Agent's Live Version.
_Avoid_: Chat, session, thread

**Turn**:
One Visitor message and the Agent's complete response to it, including every model call and Tool call in between.
_Avoid_: Run, request, exchange

**Playground**:
A Studio conversation with an Agent's Draft, used by an Admin to try changes before freezing a Version.
_Avoid_: Preview chat, test chat

**Sandbox**:
The isolated scope that Playground and Evaluation Run conversations write to, so their Leads and Escalations never mix with live data.
_Avoid_: Test mode, dry run

**Lead**:
A record of a prospective customer, existing only once Consent is given and a valid email is known; fields the Visitor did not state stay unknown.
_Avoid_: Contact, prospect, opportunity

**Consent**:
A Visitor's explicit agreement to be contacted, recorded with when it was given and the wording they agreed to.
_Avoid_: Opt-in, permission

**Escalation**:
A request, linked to a Conversation, for a human to handle what the Agent could not resolve.
_Avoid_: Ticket, handoff, transfer

### Identity

**Org**:
The tenant boundary; every Agent, Conversation, Lead and Knowledge Source belongs to exactly one Org.
_Avoid_: Tenant, workspace, account, company

**Admin**:
A person who can configure, approve, publish and roll back Agents in their Org.
_Avoid_: Owner, superuser

**Analyst**:
A person with read-only access to their Org's Conversations, Leads, metrics and Evaluation Runs.
_Avoid_: Viewer, member

**Visitor**:
An anonymous member of the public chatting with one Agent's Live Version.
_Avoid_: Customer, user, guest

**Service Identity**:
A non-human caller, authenticated by an Org-scoped key, used for automation such as Evaluation Runs and knowledge ingestion.
_Avoid_: Bot user, system user, API user

**Studio**:
The Admin-facing interface where Agents are described in conversation, edited, tested, evaluated and released.
_Avoid_: Builder, console, dashboard
