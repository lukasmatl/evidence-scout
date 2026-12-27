---
name: validate-idea
description: Use on explicit request to turn a product idea or discovery hypothesis into a low-cost falsification experiment and a draft decision rule.
license: MIT
---

Return a draft experiment card in chat. Start with the decision the owner faces. Carry over the audience, offer, scope, evidence, approval status and any threshold already agreed. If the idea or decision is missing, ask for it. If access, price or budget is unknown, identify what the owner must confirm and label proposed terms.

Choose one uncertain claim whose failure would change that decision. Compare the cheapest plausible methods by what each can actually measure. An interview can uncover a workaround, a task observation can reveal friction, and a manual paid offer can test commitment before automation. For a fake door, disclose unavailability before taking a commitment and collect only information needed for the measure.

Include these fields in the card:

- **Decision and hypothesis.** Name the owner, target population, occasion and observable behavior. Attribute existing evidence and identify the remaining gap.
- **Method and sample.** Specify the offer or task, recruitment, eligibility, exposure, unit counted, denominator, recording method and window. Name likely confounders and how to distinguish a refusal from an exposure or measurement failure.
- **Resources.** Estimate elapsed time, operator effort and cash cost. Explain why a cheaper alternative would leave the claim unresolved.
- **Decision rule.** Before collection, specify the success threshold, the condition that falsifies the claim and the minimum coverage for interpretation. Give the next action for pass, miss and inconclusive evidence. Keep conclusions within the sample and reserve the investment decision for its owner.
- **State and handoff.** Start at `proposed`. Use `approved` for explicit authorization of these terms, `running` for confirmed execution, `observed` for supplied measurements, `inconclusive` when the evidence cannot settle the rule, and `closed` for a recorded final disposition. Preserve the original rule for product-pulse to compare with actual outcomes and the owner's decision for ceo-summary. Leave unobserved values unknown. Model predictions and simulated participants supply no customer observations.

Finish with the card. Designing the trial grants no authority to contact participants, spend money, launch a test or build the product.
