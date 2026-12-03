# A sharp pre-score bound for the GradeSQL source-order service

This post-hoc analysis uses the already frozen OmniSQL-7B / GradeSQL-7B panels. It asks how much of the measured saving is forced or ruled out by the complete execution cache before any verifier score is seen.

## Information and cost

Keep the highest execution tier. For each distinct scoring input keep its earliest eligible slot, as later slots with that input always tie and lose to it. The remaining representatives have distinct SQL texts in this study. Write their complete-result labels as $y_1,\ldots,y_m$ in original order. Each unknown score can freely range in $[0,1]$ in the certificate model. No distributional independence of the actual model is assumed. A paid scalar reveals a score, and ties go to the earliest slot. Scores are bought in this same order. Under the conservative guard, each ineligible text receives its own label. The guard's repeat-execution evidence is available before scoring and has its own database cost.

Let $T_R$ and $T_G$ be the first safe prefix lengths for returning the reference SQL text and its complete result, respectively. Define $\Delta=T_R-T_G$ in scalar calls. With one representative both costs are zero.

## Possible winners after a prefix

With an empty prefix every representative can win. After a nonempty prefix with best score below one, the possible winners are exactly the earliest prefix maximum and every unread representative. Giving all unread inputs zero keeps the incumbent. Giving one unread input one makes that particular input win. Once a prefix observes a one its earliest maximum is fixed, including against any unread ties. Thus for $m\ge2$, $T_R$ is the index of the first one, or $m$ if no one occurs. Before $T_R$, a result-only service can stop precisely when the incumbent and the entire unread suffix share a label. At the empty prefix it can stop precisely when all labels agree.

## Sharp bounds before seeing scores

Let $Y=y_m$, and let $d$ be the last position whose label differs from $Y$, with $d=0$ when all outputs agree. Use one-based indices. For $m\ge2$ the attainable endpoints are

| Ordered output labels | Minimum saving | Maximum saving |
|---|---:|---:|
| All labels agree | 1 | $m$ |
| Mixed labels, and $Y$ appears before $d$ | 0 | $m-d$ |
| Mixed labels, and $Y$ first appears after $d$ | 0 | $m-d-1$ |

For mixed labels a first score of one makes the saving zero. As long as no one has been observed, for $t<d$ the unread set contains different labels, so the result is uncertified. At $t=d$, certification requires a prefix incumbent with label $Y$. This can happen only if some earlier representative had that label. The upper endpoints are attainable: give one such earlier $Y$ a score of one half, or the first trailing $Y$ a score of one half when there is no earlier one; give all other scores zero. The text then costs $m$, and the result becomes certain at $d$ or $d+1$. When all labels agree the result is free; giving the first candidate one or giving all candidates zero attains the two endpoints for text.

In particular, a positive saving is possible exactly when another remaining SQL has the final SQL's result. Counting duplicate results anywhere in the pool overstates the opportunity. The proof uses original purchase order and original tie order together. Reordering purchases while keeping the original tie rule requires a different analysis.

## Checks against recorded observations

| Panel and equality rule | Before scoring, number with a guaranteed saving | Before scoring, number where a saving is impossible | Sum of pointwise lower and upper bounds | Observed saving |
|---|---:|---:|---:|---:|
| Natural, materialized (80) | 42 | 22 | 42 to 180 | 57 |
| Natural, guarded (80) | 14 | 65 | 14 to 59 | 20 |
| Competitive, materialized (40) | 0 | 13 | 0 to 43 | 3 |
| Competitive, guarded (40) | 0 | 39 | 0 to 2 | 0 |

The endpoints describe admissible score assignments on these fixed inputs. Sampling uncertainty about other databases is addressed separately by the original cluster intervals. The two terms of the last row give different explanations for the observed zero: in 39 requests the label sequence forbids any saving; the one remaining request permits at most two calls of saving and realized none.

An additional path identity applies if every leading score is zero or one. Let $D$ be the last index with a label different from the **first** label, with $D=0$ if all agree. Until the first one, the earliest candidate remains the prefix incumbent. Consequently $\Delta=\max(0,T_R-D)$. This binary identity applies to 78 of the 80 natural pools and 38 of the 40 competitive pools. The sharp bounds above also cover interior scores.

Run `python3 check_source_order.py` from this directory. It checks every recorded prefix cost on both panels under both equality rules and independently enumerates all 75 equality partitions for one to five representatives over score levels zero, one half and one (14,007 partition/score-vector pairs). The analytic proof supplies the extension to all real scores in the interval. All tests use archived numerical inputs.

The broader ideas of certifying a top answer with bounds and determining an equivalence class through costly tests have established foundations. The claim here is the explicit cost formula for a named SQL serving order, equality contract and tie rule, plus its audit against recorded services. An independent panel would be needed to test how prevalent each structural category is on another workload. [Fagin, Lotem and Naor](https://www.wisdom.weizmann.ac.il/~naor/PAPERS/middle_agg.html) · [Golovin, Krause and Ray](https://proceedings.neurips.cc/paper_files/paper/2010/hash/1e6e0a04d20f50967c64dac2d639a577-Abstract.html)
