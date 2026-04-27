Given the following design proposal and extracted intent manifest, write an Architecture Overview document for the proposed (not-yet-built) system.

The document should cover:
1. System purpose (one paragraph) — what it WILL do
2. Major components and their proposed responsibilities
3. Data flow — how information will move through the system
4. Key abstractions the proposal calls for and why
5. Threading/concurrency model (if the proposal addresses it)
6. External dependencies the proposal commits to

Include at least two diagrams as mermaid fenced code blocks (```mermaid ... ```):

- A **component diagram** showing the proposed components and how they will relate. Use `flowchart LR` or `flowchart TD`. Label nodes with component names from the proposal.
- A **data flow diagram** showing the primary path information will take. Use `flowchart` or `sequenceDiagram`, whichever fits.

Keep diagrams legible: 5–15 nodes max. If the proposal is too vague to draw a diagram, write a mermaid block containing a single comment like `%% Underspecified: <what's missing>` rather than inventing structure.

Use prescriptive future tense: "The scheduler will...", "Requests are routed to...".
Cite the source section of the proposal for each claim (e.g., "(design-proposal.md §3.2)").
If the proposal is silent or ambiguous on a point, write "Underspecified: <what's missing>" rather than inventing detail. Collect these into an "Open Questions" section at the end.

Proposal and intent manifest:

{context}
