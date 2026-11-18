Read the document below and list the figures it states about these entities, so a person can decide which become facts:
$entities

Fact names already in use for these kinds of entities (reuse the last part, for example "avg_load", when a figure means the same):
$known

Rules:
- Only figures the document states as numbers. Do not calculate, convert, add up or guess.
- For each figure give: the entity id from the list (only the id, for example "W-31", without its type or name); the attribute, a short snake_case name for what the figure is (for example "running_hours", "engine_hours", "rated_power"); for a figure stated at a point, such as a load point ("189 g/kWh at 75% load"), add the point after @ the way the fact names in use do (for example "sfoc@75"); the label, a few plain words a reader understands (for example "2025 running hours"); the number; its unit as written; and the quote: the exact sentence or table row that contains the number, copied character for character.
- Skip dates, years, document numbers, page numbers, counts of items in a list and identifiers such as model names.
- If the same figure is repeated, list it once. If the document states different values for the same thing, list each.
- If the document states no such figures, return an empty list.

Document:
$text
