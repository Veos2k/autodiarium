# People decide, the AI proposes

The AI assistant (*AI-stödet*) saves time: it reads every new document, proposes its details, looks for documents that
answer a request, proposes confidentiality and masking, and writes drafts. It never decides. This page explains the
rule and how the code enforces it.

## The rule

- The AI **reads, proposes and registers**. It never **decides, releases, approves, deletes or overwrites** what a person has set.
- Only a person approves a document's details. Until then they are a proposal.
- Only a person with the right to decide, named in the board's signed delegation decision, may mask or refuse. The
  person confirms each such decision (*step-up*).
- Only a person sends a reply, a download link or a decision.

## How it is enforced

| Where | How |
|---|---|
| No role | The AI has no user account and no role in the web interface. It reaches the diarium only through the MCP server. |
| A fixed list of tools | The MCP server offers only the tools in [AI tools (MCP)](../reference/mcp-tools.md). A test checks that the list is exactly that one. No tool decides, releases, approves or deletes. |
| Every call is logged | Each tool call is written to the audit log with the actor `AI`, the model name and the version of the AI's instructions. At most 60 calls a minute. |
| A person's value wins | A field that a person has set is never changed by the AI. If the AI's answer comes after a person has approved the document, the AI's answer loses. |
| Confidentiality only grows | An AI proposal can add a confidentiality marking, never remove one. On an approved document, the proposal becomes a correction that the registrar accepts or rejects. |
| Backups | The AI can only ask for a backup action. The system administrator approves it on the page Säkerhetskopia. |
| The chat | *Fråga AI* acts with the rights of the person who asks. It proposes a change as a Ja/Nej question and never makes one by itself. It cannot decide on a request. |

## Two exceptions, both chosen by people

- **Godkänna automatiskt** (Settings, off by default). The AI's proposals for new documents are approved at once. Such
  a document is still not shown in the public diary until a person approves it, and every release still goes through a
  person's assessment.
- **Forms in a student case.** A form that the student health team or the principal filled in and saved is approved at
  once. A person wrote it; the AI only helped with the wording.

## Why

Swedish law puts the duty to assess confidentiality and to decide on the people at the school operator. The AI can be
wrong, and its errors can expose a child's personal data. A person checking every proposal is the main protection. The
data protection impact assessment (*konsekvensbedömningen*) lists this as the measure against the largest risk.
