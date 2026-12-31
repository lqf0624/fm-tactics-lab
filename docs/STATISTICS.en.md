# Statistics

[简体中文](STATISTICS.md) | **English**

The outcome of a match is the tested side's xG minus the opponent's. An effect is the change in its mean. A context is one opponent at one venue and, if chosen, one team quality.

| Part | Source |
| --- | --- |
| Whole-match comparison (A/B) | `src/tactics_ui/experiment-results.js` |
| Labs, manual match counts | `src/desktop_tactical_analysis.py` |
| Labs, automatic plan | `src/desktop_sampling_plan.py` |
| Find best tactic | `src/desktop_best_tactic.py`, `src/desktop_best_search.py`, `src/desktop_best_rating.py` |

## Whole-match comparison

- With paired matches (same opponent, venue, team quality and seed) the range is a 95% Student t interval on the B minus A differences. Without pairs it is a Welch interval on the two means.
- Team qualities count equally, however many matches of each are finished. Matches of different qualities that share an opponent, venue and seed are one block when the error is worked out.
- In an opponent mix every tactic gets its exact share of the matches, by largest remainder, spread evenly along the seed list.

## Labs: manual match counts

Every option is played against the unchanged tactic on the same seeds. The two best options of each setting, ranked by points and then xG, are played again on new seeds, or all of them if that is chosen.

**Chance from luck** is a two-sided paired t-test on the xG change, with one value per seed, averaged over the contexts. The smaller figure is the Benjamini-Hochberg adjusted value over all options of that stage [1].

## Labs: automatic plan

The user chooses the target effect (0.05 to 0.60 xG), the confidence `1 − α` (80, 90, 95 or 99%), improvements only or both directions, and whether interactions are flagged at no extra cost or the first stage is sized to find them.

**What the confidence means.** Of the options reported as real, on average at most `α` are false (false discovery rate). An option with an effect of the target size is confirmed with a probability of about `1 − α`.

The planner takes the cheaper of two designs: a screen followed by a retest, or a retest of every option.

### 1. Screen

Each match changes many settings at once. Of the matches, each of a setting's `k` options gets a share of `1 / (k + √k)` and the original value `1 / (1 + √k)`. At most 1,000 distinct tactics are used; larger screens repeat them on new seeds.

A regression separates the options. The options other than the one being judged are treated as small random effects, unless they look large. An option's own estimate is not shrunk.

The screen has up to three rounds after an opening block of about 300 matches that only measures the spread. After each round, options that can no longer have an effect of the target size leave the design. The screen stops when retesting the rest costs less than another round.

The screen makes no claims. It can only lose a real option, and may use 65% of `α` for that. At most 24 options and 4 pairs go on, 8 pairs if the screen is sized for interactions.

### 2. Interactions

An interaction is the effect of two options together minus the sum of their separate effects. Half of the allowance for chance finds goes to pairs with at least one promising option, half to all other pairs. In the retest a pair is played as `A+B`, `A`, `B` and unchanged; its effect is `AB − A − B + 0`.

### 3. Retest

The options that are left are played alone against the unchanged tactic, on matches the screen has not used. All of them share one baseline, whose size is chosen to keep the total smallest [2].

Each claim is sized for 90% of the target, at the level it has to meet when no other claim is real, and is checked 2 to 8 times:

- the error budget is spent evenly over the checks, the miss budget by a Hwang-Shih-DeCani function with `γ = 1` [3]. The bounds are found by numerical integration [4];
- a claim whose evidence falls below the lower bound stops as unproven. The upper bounds ignore this, so it does not raise the error rate;
- each check measures the spread in the claim's own matches (Welch-Satterthwaite) and sizes the next check with it.

At every check each claim has a sequential p-value: the smallest error budget at which it would have been a success by now. The Benjamini-Hochberg step-up is applied to these values, separately for each direction and for options and pairs, at the level that belongs to the group's share of all claims.

A check only uses matches assigned to it in advance, so an interrupted experiment resumes to the same decisions.

### 4. Numbers shown

- **Between checks:** the estimate from all matches so far, once every tactic compared has 30. It is not used for decisions.
- **After a claim has stopped:** the estimate is corrected for the optimism of early stopping, and the 95% range follows the stagewise ordering of outcomes [5].
- **Spread:** the plan starts from an SD of 1.3 xG per match. The run then uses its own.

### 5. Size

Six settings with two options each, two contexts, a target of 0.2 xG, improvements only, as calculated by `make_plan`:

| Confidence | Expected total | One option at a time |
| --- | ---: | ---: |
| 80% | 3,676 | 17,885 |
| 90% | 5,116 | 27,397 |
| 95% | 6,485 | 37,204 |
| 99% | 9,569 | 60,687 |

"One option at a time" gives each option its own baseline and the level `α / 12`, without early stopping.

### 6. Limits

- Results are averages over the chosen opponents, venues and team qualities.
- The screen measures an option while other settings vary, the retest measures it on the original tactic. If interactions make the two differ, a useful option can fail the screen.
- "Unproven" does not mean "no effect".
- The confidence covers one experiment, not several in a row.
- Interactions of three or more options are not modelled.
- The limit of 100,000 matches applies to the expected total. The maximum can be higher.

## Find best tactic

### 1. Search

The search looks for a better tactic among all allowed changes of role, position, player instruction, team instruction and mentality. Each match plays a tactic with many changes. A regression shares what it learns: the same role or instruction has one effect wherever it is played, plus a part of its own for each option. Later rounds play what looks best so far. The tactic recommended has the best cautious estimate, that is the predicted gain minus 0.5 standard errors (1 when more than roles is searched).

The search makes no claim. Its predicted gain is shown reduced to 60%, because the best of many candidates looks better than it is.

If the user starts from 2 to 20 whole tactics, they are rated instead. All meet the same opponents at the same venues in three rounds. A tactic that is clearly worse than the leader is dropped; the last round is for the best five. With 95% confidence the pick is at most the shown amount worse than the best tactic rated.

### 2. Proof

A fifth of the matches, at least about 384, or about 960 after a rating, is kept for the proof. They are played after the search, on new seeds, half with the tactic found and half with the user's own.

There are four looks. After look `k` the range is the estimate ± `2.024 × √(4/k)` standard errors, with a Student t correction (O'Brien-Fleming repeated confidence intervals [6]). With 95% confidence all four ranges contain the true gain, so the user may stop after any look.

If the proof is unclear but in favour of the new tactic, the user can add one second proof. It is judged on its own matches alone. With two proofs, a tactic that gains nothing is called better in about 3.2% of cases, against 2.5% with one.

## Seeds

A lab experiment derives its seeds from the starting seed and everything that defines the experiment. Two different experiments therefore do not share matches, and a repeated one plays the same matches. In the automatic plan, tactics that share a seed count as independent: their results have a correlation of .003 over 9,500 recorded matches.

## References

1. Benjamini Y, Hochberg Y. Controlling the false discovery rate: a practical and powerful approach to multiple testing. *JRSS B* 1995;57:289–300.
2. Dunnett CW. A multiple comparison procedure for comparing several treatments with a control. *JASA* 1955;50:1096–1121.
3. Hwang IK, Shih WJ, DeCani JS. Group sequential designs using a family of type I error probability spending functions. *Statistics in Medicine* 1990;9:1439–1445.
4. Armitage P, McPherson CK, Rowe BC. Repeated significance tests on accumulating data. *JRSS A* 1969;132:235–244.
5. Emerson SS, Fleming TR. Parameter estimation following group sequential hypothesis testing. *Biometrika* 1990;77:875–892.
6. Jennison C, Turnbull BW. Interim analyses: the repeated confidence interval approach. *JRSS B* 1989;51:305–334.
