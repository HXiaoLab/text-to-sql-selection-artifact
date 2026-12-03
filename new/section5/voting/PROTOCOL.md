# Offline voting schedule audit

Frozen on 2026-12-03 UTC before generating new policy bills. The paper and existing numerical artifacts already disclose totals for the original three methods. This is a retrospective comparison on previously studied pools.

## Population, observation, and bill

Use all 2,147 Spider test and 1,534 BIRD dev questions with eight OmniSQL-7B draws. For the matched primary comparison use the original Spider voting interface on both panels, lexical execution keys and the unchanged artifact certificates. Compute BIRD’s native raw-SQL interface separately as a sensitivity, preserving seed-42 all-error fallback in arrival order. Each question starts empty. Every distinct purchased execution costs one, including a purchased first key. No reuse between requests. Candidate generation is common and outside this execution-count metric. No new SQL, gold labels, model calls or timings.

The selector keeps all eight vote weights and original order for group and representative ties. G returns an eligible candidate agreeing with the exhaustive complete positional result or the exhaustive SQL. R returns the exhaustive delivered SQL. Keep every existing dynamic/eligibility guard, all-error rule and certificate. Each ordering has identical access to public source position, key multiplicity and static facts; paid results become visible only after purchase. Validate every emitted answer against the fixed exhaustive outcome. Search ends at the first certified mask for the requested contract.

## Frozen policy menu

Keys are indexed in first-source-occurrence order after deduplication. Frequency order sorts by descending draw multiplicity, then by original key position. Evaluate both nested menus, in this preference order when training losses tie.

1. Published comparison menu: frequency, first key then remaining frequency, source.
2. Expanded menu: the three above, then frequency switching to source order once the *native winning group* is certified (the published interleave policy), then the first 2, 3, 4, 5, or 6 source keys followed by remaining frequency, then five rules that prioritize the first key iff its weight is within 1, 2, 3, 4, or 5 draws of the maximum; otherwise use frequency. The rest follow frequency. All schedules stop as soon as their contract allows. No threshold is fitted per question. In this eight-draw setting prefix lengths 7–8 give source, margin 0 gives frequency, margin 6 gives first-then-frequency. Where different names attain identical total cost, retain every minimizing name. These finite menus need not contain the best possible online policy.

## Analysis and validation

For each menu and panel, count executions per policy and contract, whole-panel minima, R-minimum minus G-minimum, cost of applying the other contract’s chosen method, and savings against serving both with fixed frequency. Separately leave each entire database out, choose each contract’s least expensive policy by total executions on all other databases, apply both choices to the held-out database, and aggregate. Give database-level costs/bills, chosen policies, paired savings and both directions of cross-application. Quantify differences per 100 requests via 20,000 paired database bootstrap draws with replacement, seed 20261203. For leave-one-database-out resamples refit training separately, excluding all copies of the held-out database identity. Report full-batch costs as descriptive and interpret intervals cautiously, especially at eleven databases. The prespecified primary contrast tests whether choosing with the right contract saves calls over using the other contract’s rule on the held-out database. A point estimate alone supplies no general ordering claim.

Use published per-question bills for three base policies as input checks. Reimplement the native winner tie independently from the certificate. Also check every observed trace step has a unique newly paid key and agrees with an all-keys certified reference. Record exact source hashes. Outputs concern execution counts on these static pools.

Before computing new bills the coordinating reviewer requested a joint-deployment comparison. In each menu also select one shared policy to minimize G+R at equal demand (one independent empty-cache request of each type), with the same deterministic tie preference. Compare its total to separately selected G and R policies, in-sample and by held-out database. Bootstrap/refit applies here too. Report units as executions per 100 pairs. No execution cache is shared within a pair.
