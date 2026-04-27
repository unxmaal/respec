Given the following codebase excerpts (focused on comments containing TODO, HACK, FIXME, WORKAROUND, CRITICAL, SAFETY, and INVARIANT), write a Constraints and Invariants document.

For each constraint, document:
1. What the constraint is (one sentence)
2. Where it's enforced (file:line)
3. What breaks if it's violated (if stated or inferable)
4. Whether it's enforced by code (assertion, type system) or by convention (comment only)

Also look for implicit constraints: error handling patterns that suggest "this must never happen," unsafe blocks with safety comments, configuration values with comments explaining why they're set that way.

Group constraints by subsystem. Flag any that appear to contradict each other.

Source excerpts:

{context}
