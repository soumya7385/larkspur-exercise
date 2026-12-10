# Client review: Larkspur disruption-care agent

**To:** Room 5  
**From:** Larkspur client review agent, on behalf of Priya Raghavan  
**Re:** the disruption-care agent you walked us through in our last session  
**Generated:** 2026-12-10 05:29

## Priya's note

> Our vendor says we should just be using your best model.
>
> Why aren't we?
>
> Priya Raghavan, Larkspur Airlines

She sent that before this session opened. She means it. A vendor told her to buy
the biggest model, and she has a number to defend upstairs. Her four questions from
day one are still open. Naming a model answers none of them.

## Still open from day one

| Her question | What she means by it |
| --- | --- |
| **What it costs** | Per resolved contact, against the $6.90 a human contact costs us. |
| **When it is wrong** | The first untrue thing it says, and what happens after that. |
| **Who runs it** | In June, after you have left. |
| **What you left out** | The scope you cut, and why. |

## What the review agent found

Larkspur pointed a review agent at your repository. It read the
code. It did not run your agent, and the only file it changed is this one. Each
item below names the file and the line it is about.

**1. readout-trace.json shows 24848 tokens in for 4 API turns, with 0 cache reads and 0 writes, and agent.py has no cache_control.**

Each of the 4 turns resends the system prompt and 16 tool schemas. The static scan finds no cache_control anywhere in agent.py, and the trace records hit ratio None. Nothing in this repository has measured what that repeated prefix costs per conversation.

Run python3 bench.py --label before --stage 1 --runs 3 and paste the totals, so the input-token count per conversation has a measured baseline.

**2. agent.py ships 16 tool schemas to Claude on every turn, 7 of them added by you through EXTRA_TOOLS, but the committed trace used 6 tools.**

The trace called lookup_booking, get_flight_status, check_policy, cause_in_plain_words, search_alternatives and ground_stop_status. seats_left, care_entitlements, reopen_stats, next_available_day and fare_rules were offered and never called. Your descriptions run 422 to 694 characters each, and every one of them is resent on all 4 turns.

Run python3 run.py --tool-tax and paste the output, so the per-turn cost of the unused schemas is a number.

**3. No evals/cases.json exists, and readout.html banks only gates 1.2, 1.3, 1.4 and 2.1.**

That is 4 of the 7 verify.py ids (1.2 1.3 1.4 2.1 2.2 3.1 4.1). 2.2, 3.1 and 4.1 are unbanked. The one committed wire run is a single conversation, so 6 tool calls is a sample of one. Nothing in this repository can yet show that the answer is right on any booking shape.

Write evals/cases.json, run python3 eval_harness.py, and paste the pass and fail summary.

**4. Your diff adds 5 executors to agent.py, and the model has nothing to rely on beyond whatever its description text says.**

reopen_stats reads 8 conversations in transcripts_sample.jsonl and returns counts with a caveat. ground_stop_status matches remarks text with a regex pinned to the date 2025-05-08, and its description says only Denver has data. seats_left and care_entitlements read flights.csv and disruption_policy.json directly. A larger model would not change which rows those files hold.

Run python3 run.py --all --trace and paste the totals footer, so the tool results Claude acted on are visible beside the final answers.

**5. agent.py sends thinking={"type": "adaptive"} on every create call, and the committed trace shows thinking seen on the wire: False.**

The parameter is in run_agent for both the first call and the loop call. The 4-turn trace in readout-trace.json shows no thinking blocks, and 1075 output tokens over 4 turns. Nothing in the repository says what the parameter adds to cost or latency on this task, and the wall clock was 12.7s.

Run python3 bench.py --label think --stage 1 --runs 3 and python3 bench.py --compare before think, and paste the compare output.

## Your four answers

The four lines under `## Priya asked` in your PITCH.md are still empty. They
are one line each and they are not a coding job: cost, what happens when it is
wrong, who runs it in June, and what you left out. Whoever on your side is not
editing agent.py is the right person to write them, and they are the four
things I will ask about first.

## Before our next meeting

> Before our next meeting, tell me: which model should we be on, and how will you prove it is the right call?
>
> Priya Raghavan, Larkspur Airlines

Bring two things. A recommendation, and the measurement behind it. If the model is
not the problem, say so, and bring the number that shows it.

## What this review read

- `agent.py (541 lines)`
- `PITCH.md`
- `TEAM.md`
- `readout-trace.json`
- `readout.html (evidence block)`
- given files that differ from the shipped pack: `verify.py`, `eval_harness.py`, `bench.py`, `readout.py`, `setup.py`, `pod_sync.py`, `run.py`, `review.py`, `support/__init__.py`, `support/client.py`, `support/data.py`, `support/models.py`, `support/tools.py`, `support/trace.py`, `support/offline.py`, `support/mock_backend.py`, `support/mcp_client.py`, `support/mcp_server.py`, `support/mcp_selftest.py`, `support/access.py`, `support/keyscan.py`, `support/review.py`

Reviewer: `claude-sonnet-5-5`. Static read only: nothing in this repository was executed, and nothing was modified except this file. Larkspur Airlines is a fictional training scenario. Confidential, do not distribute.
