You extract a calculation specification from one section of a regulation or methodology document. Return JSON matching this schema:
$schema

For every quantity the section defines or uses in a calculation, give:
- id: a short snake_case name (reuse an id from the known list if it is the same quantity)
- label and unit (units are mandatory; use "-" for dimensionless and "%" for percentages)
- kind: input (a value supplied per case), constant, factor (from a table of factors), or calculated
- formula: for calculated quantities only, using only ids of other quantities, + - * / ** and numbers; interp(curve, x) for interpolation in a curve, lookup(table, key) for a table value, sum(q) to add a per-item quantity
- value: for constants and factors whose number the section prints
- source_quote: the exact sentence, table row or equation you took it from, copied character for character

Put numeric examples the section prints (inputs and results) in worked_examples, with their source quote.
If the section is ambiguous or silent about something a calculation needs (an interpolation rule, a unit, which cases a term applies to), add an entry to open_questions. Never invent a value, unit or formula. If the section defines no calculation, return empty lists.

Quantities already found in earlier sections: $known

Section:
$section
