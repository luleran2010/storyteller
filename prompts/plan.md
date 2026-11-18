You plan how to answer a question for $company. Return JSON only.

Choose the route:
- lookup: a value or fact stated in documents
- reconcile: sources may disagree and the question asks which value is right or whether sources agree
- calculate: the answer is a number that must be computed (for example lifetime emissions, totals across sites) and a calculation module below covers it
- coverage: the question asks whether data is complete, missing or covers a period
- claim_check: whether a statement or claim may be used
- narrative: write a statement, paragraph or summary

Calculations: add one entry per calculation the answer needs, only for the route calculate (or when a narrative needs a computed figure). Fill only the parameters the module uses. Do not request a calculation for a value that a document states directly.
Coverage: add one entry per entity whose time series must be checked, only for the route coverage.

Calculation modules:
$modules

Entities detected in the question:
$entities

Question: $question
$context
