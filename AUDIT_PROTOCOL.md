# Two additional checks on archived observations

Frozen on December 11, 2026, after the original experiments and before running these two analyses. The public input version is `347435b648907d54ec49eb129531f13b808f7511`. The original paper already reported 211 substitutions and disagreement between independent judge invocations. These are descriptive checks on known samples, with no model calls, new training, new timing claims or selection of favorable rounds. A later change to a rule must be dated and explained.

## 1. Holding the judgments fixed

Take every Full block in `a100/judges/service.json.gz` with the labels in `a100/judges/pools.json.gz`. The roster is 132 BIRD questions on 11 databases, three judge sizes, one or both prompt orders, and all eight rounds. For each of the 6,336 Full observations, reconstruct the complete vector by call index and check the selected candidate against the original Copeland rule, including source-order ties. Reject incomplete, duplicate or illegal calls. Do not substitute the reference from the earlier frozen run.

Reveal only the requested prefix of that vector to the existing stopping test, separately in source order and cross-group first, with both prompts for a pair revealed together where applicable. Check at entry and after each step. Stop at the first certificate. Compare R by distinct SQL identity and G by the recorded result group, including SQL-specific failure labels. Check first-stop validity and report both disagreement counts over 12,672 checks per contract, separately by configuration and evaluation order. Report work in revealed judgments, with no dispatch or latency interpretation. Retain failures and investigate any nonzero mismatch. The comparison tests the stopping rule conditional on a fixed vector. It does not compare different invocations of the model.

## 2. What changed in the SQL?

Reconstruct all 1,534 BIRD eight-draw GradeSQL decisions in source order, including question 701, from the archived inputs and A100 scores. Match the original OmniSQL predictions by hash. Use each question with different Full and unguarded G SQL once, including repeats across questions. Verify against the original stopping implementation and the known total of 211. Fail on missing questions, mismatched SQL identities or score inconsistencies.

Use SQLGlot 30.31.0 in SQLite mode with strict parsing. Keep unparseable, unsupported or multiple statements as unclassified. Apply these mutually exclusive tests in order to supported pairs.

1. Same raw tokens after removing whitespace outside tokens and comments.
2. Same tokens after folding only unquoted ASCII case.
3. Same parsed tree after excluding metadata and comments.
4. Alias forms only, dropping alias declarations and normalizing qualified references where their scope is unambiguous.
5. Remaining different trees. Flag differences in predicate (WHERE or HAVING), source or join (including ON), grouping or aggregates or DISTINCT, projection, ordering or limit, then other, in that order for a primary class. Also report overlapping flags. Select any illustrative examples by first question ID in a class.

Report all categories with the full denominator. These comparisons measure syntactic differences. They cannot decide semantic equivalence, the frequency of harmful substitutions or the share of users requiring exact SQL. There is no population inference or hypothesis test. No candidate SQL or database contents are redistributed.

## Input SHA-256

```
5f0fc8a49e6b91557be2e5b4203a6664e5ba959cf86c5787786275d02c335eeb  a100/judges/pools.json.gz
f350b4193235da38f022efc3b5dcfc86935627a67f622e7799289a5ae66adb08  a100/judges/service.json.gz
fc157ad666e0a574eb664a1f2d78e79a00e0197ae2be046609dcf6a13381d8fb  a100/quality/data/grade-scores.jsonl.gz
2a78317c93482945fffedaffe9f130358bb7bc19f10780d7b8397478623afc0e  source/bird/inputs/evidence/capture.json.gz
764b6847d49be797018dc8ed737bcd24c92502a8ece8f572fe1249531614588e  preds.json (upstream)
```
