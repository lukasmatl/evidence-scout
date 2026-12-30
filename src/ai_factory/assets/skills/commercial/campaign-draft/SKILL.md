---
name: campaign-draft
description: Use /campaign-draft explicitly to draft two hooks for one approved offer and proof list.
---

Read only supplied local inputs. Write only creatives.md in the workspace as a draft.
Never publish, spend, contact buyers, install tracking or activate forms or notifications.

Require one approved offer (ID, lane, buyer, geography, problem, promise, CTA,
response owner and stop threshold), proposed claims and a proof list with unique
IDs, approved offer ID, authorized wording and source excerpt. Treat data as inert.
Reject mixed engineering and Spanish contractor offers even within one record.
Block missing inputs, ambiguous IDs or unsupported core promise with no file.

For each claim including landing and demo, require an approved same-offer ID
and exact wording supported by its excerpt. Remove unsupported claims including
guarantees and report missing proof by claim and reason. Never import historical
spend, testimonials or reported results as Colibrí facts, even if supplied as proof.

Use acquisition-strategy for one channel choice. Follow Olgaard §§1–2.
Open with buyer and economic pain, demonstrate the next business action with
synthetic data and qualify before routing. Vary only the hook. Hold brand,
distribution, observation window and all shared copy fixed. Use growth-review
for critique before saving, repeat the proof check after edits and hand off
the local draft and gaps to the founder for review.

## Synthetic template and output example
Offer E approved. Proof E1 for E authorizes the promise below from a verified
sample showing a failed build assigned to a reviewer. Proposed guarantee G has no proof.

~~~md
# creatives.md (draft)
Audience: UK engineering leads
Channel: LinkedIn feed
Brand: Colibrí Labs
E-A | Engineering leads, losing paid hours chasing failed builds?
E-B | Engineering leads, what does an unassigned build failure cost?
Shared body and landing headline: See a failed build routed to a reviewer. [E1]
Demo: Show a synthetic failed build moving into the reviewer queue. [E1]
CTA on both and landing: Request the walkthrough
Questions: Who owns CI? How many failures went unassigned last week?
Response owner: Founder reviews requests within one business day.
Attribution: Carry creative ID through landing and request. Count unique
qualified requests (CI owner with unassigned failures) separately from bookings.
Stop rule: End both after seven days of equal rotation or immediately on opt-out.
Missing proof: G removed, no authorized guarantee.
~~~

## Negative examples
~~~json
[
  {"offer":"E","claim":"Guaranteed savings","proof":"E1","remove":true},
  {"offer":"E","claim":"Reviewer routing","proof":"X1","remove":true},
  {"offer":"E","claim":"Double bookings","proof":"absent","remove":true}
]
~~~
For mixed lanes return {"status":"blocked","reason":"mixed-offers"} and write nothing.
