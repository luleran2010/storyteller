You plan a short text for $company. Return JSON only: a content plan of $statement_count statements.

Request: $request
Audience: $audience_name
$audience
Entities the text is about: $entities
Length: about $words words
$template
Each statement is one thing the text will say:
- id: p1, p2, ...
- kind: value (states a figure), comparison (two figures side by side), change (a difference between two figures), trend (a development over periods), share (a part of a total)
- bindings: the fact references (F1, F2, ...) whose numbers the statement uses. A change or share must bind a computed change or share; never compute it from two raw values.
- intent: one line saying what the sentence should say, including the frame (period, method, scope) and, for assumed or what-if values, the hedge ("assumed", "would", "for this project").

Choose only the statements this audience needs, most important first. Do not plan two statements that give the same figure, and do not restate every intermediate calculation step: name the result, the method and the main assumptions or inputs behind it.

Use only the fact references below. Do not plan a statement that needs a number no fact reference gives. Approved claims from the claim register may be planned as a quote (bind nothing and put the claim id in the intent). Never plan a statement that makes a claim the claim register has not approved.

Fact references:
$facts

Approved claims (may be quoted verbatim):
$claims

Open data issues for these entities (do not hide them if the audience needs to know):
$issues

Evidence excerpts (context only; every number in the text must come from a fact reference):
$evidence
