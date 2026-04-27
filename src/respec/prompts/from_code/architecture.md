Given the following codebase inventory and source excerpts, write an Architecture Overview document.

The document should cover:
1. System purpose (one paragraph)
2. Major components and their responsibilities (one paragraph each)
3. Data flow — how information moves through the system
4. Key abstractions (traits, interfaces, base classes) and why they exist
5. Threading/concurrency model (if applicable)
6. External dependencies and why each is needed

Include at least two diagrams as mermaid fenced code blocks (```mermaid ... ```):

- A **component diagram** showing the major components and how they relate. Use `flowchart LR` or `flowchart TD`. Label nodes with component names from the code (modules, packages, services).
- A **data flow diagram** showing the primary path information takes through the system. Use `flowchart` or `sequenceDiagram`, whichever fits the system better. For request/response systems, sequenceDiagram usually fits; for pipelines, flowchart fits.

If concurrency is non-trivial, add a third diagram showing the threading model.

Keep diagrams legible: 5–15 nodes max per diagram. If the real graph is larger, group related nodes into subgraphs or summarize.

Do NOT describe what you think the system should do. Describe what the code actually does.
Cite specific files and types. If something is unclear from the code, say so.

Codebase:

{context}
