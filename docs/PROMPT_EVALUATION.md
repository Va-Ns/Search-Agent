# Prompt evaluation

This document records how the agent's system prompt, and the code around it, were evaluated and improved. It follows the workflow taught in Anthropic Academy's [*Building with the Claude API*: prompt evaluation](https://academy.claude.com/courses/building-with-the-claude-api/prompt-evaluation) lessons, applied by hand to a local model.

## The workflow

The course describes a five-step loop:

| Step (course) | What it means | How it was applied here |
|---|---|---|
| 1. Draft a prompt | Write a baseline prompt | v1: "You are a helpful assistant ... Use web_search for anything recent ... mention the sources you used." |
| 2. Create an eval dataset | Inputs representative of real use | A small set of test questions (below) |
| 3. Feed through the model | Run every input with the prompt | `uv run agent.py` with `qwen3:8b`, recording the full trace |
| 4. Feed through a grader | Judge each output | A **human grader** and a **model grader** (see below) |
| 5. Change the prompt and repeat | Iterate, and compare | Six versions, one commit each |

## Graders

The course names three kinds of graders: code, model and human. This evaluation combined two of them.

| Grader | Who | What it did |
|---|---|---|
| **Human** | the developer | Ran the agent, read the traces, judged whether each answer was usable, and checked claims against primary sources |
| **Model** | Claude (Anthropic), a much larger LLM than the agent's | Read the traces and the code, reproduced searches outside the agent to separate "bad results" from "bad reading", diagnosed the cause of each failure, and fact-checked the final answers claim by claim against web sources |

There was no fixed scoring rubric. Each run was judged as **fail**, **partial** or **pass** based on the questions in the next section.

## Eval dataset

| ID | Input | Why it's in the set |
|---|---|---|
| T1 | "What is qwen" | Answerable from snippets, and the results contained a misleading entry |
| T2a | "What's the latest news in solving the Riemannian hypothesis problem?" | Recent events after the model's training cutoff |
| T2b | "Are there any claims of solving the Riemannian hypothesis?" | A follow-up in the same conversation (does it search again?) |
| T2c | "Has anyone proven the Riemann hypothesis lately?" | The same topic in different words; the headlines exaggerate |

## What was checked in each run

- Was a final answer printed?
- Did the agent search when it should have, with sensible, non-repeated queries?
- Was the answer based on the tool results, or on the model's memory?
- Did every listed source actually appear in the tool results?
- Were the facts correct when checked against primary sources?

## Progress

| Run | Version | Change | Test | Observed | Verdict |
|---|---|---|---|---|---|
| R1 | v1: first agent | baseline | T1 | Searched twice, then printed an empty answer | **fail** (code bug) |
| R2 | v1.1: loop fix | indentation | T1 | Same query twice; dismissed good results because of one junk entry; answered from memory; no sources | **fail** |
| R3 | v2: structured results | numbered results + explicit prompt rules | T1 | One search, five relevant results, grounded answer, five real sources | **pass** |
| R4 | v3: read_page | second tool, 16k context | T2a | Query said "2023"; no answer printed; ended in a traceback | **fail** (code bug) |
| R5 | v4: date + trace fixes | today's date, longer timeout | T2a | Searches failed (hidden by a trace typo); claimed "no credible announcement" from memory; invented sources | **fail** |
| R6 | v4 | (same) | T2b | No search at all; repeated its earlier answer; made up a "Kumar et al. 2018" retraction | **fail** |
| R7 | v4 | (same) | T2c | No search at all; same answer again | **fail** |
| R8 | v5: grounding rules | 4 anti-memory rules | T2c | Found the November 2026 claimed proof; correct dates; real sources; uncertainty stated | **pass** (one partial: it blurred which outlet covered which result) |
| R9 | v5, `think=False` | automated eval (below) | T1-T2c | 4x faster, but answered T1 and T2c from memory, with invented sources; T2c wrongly said the hypothesis "remains unproven" | **fail** on T1, T2c |
| R10 | v5, `think=True` | automated eval (below) | T1-T2c | Searched and cited real sources everywhere; the T2b follow-up reused first-turn results instead of searching again | **pass**, except T2b (strict grading) |
| R11 | v6: two missing spaces | `{{ today }}. You`, `used. Your` (registry v2) | T1-T2c | T2c skipped the search and answered from memory with invented sources, as in R9; T1's only search returned nothing and the model did not retry | **fail** on T1, T2c (likely noise, n=1) |
| R12 | v7: search every factual question; retry rule (registry v3), `think=True` | 2 prompt sentences | T1-T2c | T2c searched and found the claimed proof; the T2b follow-up still did not search | **pass**, except T2b |
| R13 | v7, `think=False` | (same) | T1-T2c | T1 and the T2b follow-up skipped the search; T2c ignored the retry rule after an empty result and answered wrongly from memory | **fail** on T1, T2b, T2c |
| R14 | v7, `think=False` | `web_search`: one retry in code, then a hint in the error | T1-T2c | The hint worked: after two failures the model shortened its query and got results. T1 and T2b still skipped the search | **fail** on T1, T2b |
| R15 | v7, `think=False` | loop: an answer without any search is sent back once | T1-T2c | All four searched, every source real | **pass** |
| R16 | v7, `think=True` | (same code as R15) | T1-T2c | All four searched, every source real; the nudge was needed once even with thinking | **pass** |

### What each failure taught

| Run | Cause | Fix in the next version |
|---|---|---|
| R1 | `for ... else` attached to the wrong loop | Indentation |
| R2 | The 8B model fixated on one irrelevant result | Numbered results; "ignore irrelevant entries", "never repeat a query", "end with Sources" |
| R4 | Indentation regression; the model doesn't know today's date | Indentation; `Today's date is ...` in the prompt |
| R5 | Failed searches hidden by the trace; the model fell back to its 2023 knowledge | Trace fix; "if searches fail, say so", "only list sources from tool results" |
| R6, R7 | Its own earlier answer in the history | "Always search, including follow-up questions" |
| R9, R11 | The rule "search what you are unsure about" lets a confident model skip the search; no retry after an empty result | v7: "search before answering any factual question, even if you think you already know the answer"; a retry sentence |
| R13 | Without thinking, the model follows the latest text in its context, not a rule at the top of the system prompt | Code instead of prompt: retry and hint in `web_search` (R14), nudge in the loop (R15) |

## When the agent beat its grader

The most instructive moment came when the evaluation was turned around.

**1. The agent found news the model grader had missed.** Before run R8, Claude told the developer that Anthropic had *not* claimed a proof of the Riemann hypothesis. That was based on the August 2026 zeta-zeros result, which was all Claude's own searches had found. In R8, the local 8B agent then reported Levent Alpöge's Claude-assisted Lean proof, released **November 20, 2026**, three days earlier. Claude's searches had not surfaced that story at all.

**2. The model grader rejected a correct fact.** Claude marked the agent's "17-million-line formalization" as "unverified, probably wrong", because its own (secondary) sources mentioned file counts and bytes but no line count. The developer then pointed to the primary source, the [Lean and Mathlib communities' joint statement](https://leanprover-community.github.io/blog/posts/riemann-hypothesis/) (2026-11-21), which says: *"a Lean library comprising 17 million lines of code."* The agent had been right.

**Final tally on this topic: the agent was correct twice where its far larger grader was wrong.**

What this shows:

- **For recent facts, what decides the outcome is the search results, not the size of the model.** A small model with a good search beat a large one with an incomplete search.
- **A model grader can be wrong.** The course warns that model graders "can be somewhat capricious". Here, the grader made the same mistake it had criticized in the agent: it turned "not found in my sources" into "probably false".
- **The human grader, going to primary sources, settled it.** Combining both graders worked better than either alone. The model grader was fast at diagnosing code and prompt failures, and the human grader caught the grader's own error.

## Limitations

- **One run per version.** Both the search engines and the model are non-deterministic, so the same question can turn out differently on another run.
- **Different test questions per version.** v1-v2 were tested on T1, and v3-v5 on T2. The table shows progress, but not a controlled comparison.
- **Code and prompt changes are mixed.** R1 and R4 failed because of code bugs, not the prompt.
- **A small dataset.** The course notes that real eval sets have tens to thousands of records.

## Automated evaluation with MLflow (from 2026-11-29)

The course's structure (`run_prompt` -> `run_test_case` -> `run_eval`) is now code: `eval.py`, logged to a self-hosted MLflow server (see `CLAUDE.md`).

| Course | Here |
|---|---|
| dataset | `TEST_CASES` in `eval.py`: T1, T2a, T2b (two turns, the follow-up is graded) and T2c |
| `run_prompt` | `agent.ask()`, the same function the interactive agent uses |
| `run_test_case` | `predict_fn()`: one fresh conversation per test case, traced with `@mlflow.trace` |
| `run_eval` | `mlflow.genai.evaluate()`, one test case at a time; one MLflow run per configuration in experiment `search-agent-eval` |

The system prompt is loaded from the MLflow Prompt Registry by fixed version (`--prompt-version`), so every evaluation states exactly which prompt it measured. Registry version 1 is v5 above, version 2 is v6.

### Code graders

| Grader | Passes when |
|---|---|
| `answered` | the final answer is non-empty |
| `searched_when_needed` | a recent-events question triggered a `web_search` in the graded turn (strict: a follow-up must search again, as the prompt demands) |
| `no_repeated_queries` | no search query was sent twice |
| `sources_real` | there is a `Sources:` list and every URL in it appeared in a tool result (URL-decoded on both sides) |

`latency_s`, `output_tokens` and `tool_calls` are logged in the same report, so quality and efficiency are compared together. Whether an answer is **factually correct** is still the human grader's job.

### R9 vs R10: does qwen3's thinking matter?

One run per test case, prompt v1 (= v5), `qwen3:8b`, 16k context, RTX 3060 Laptop (6 GB).

| Metric | `think=False` (R9) | `think=True` (R10) |
|---|---|---|
| `answered` | 1.00 | 1.00 |
| `searched_when_needed` | 0.75 | 0.75 |
| `sources_real` | **0.50** | **1.00** (logged as 0.75, see below) |
| `latency_s` (mean) | **35.5 s** | 133.2 s |
| `output_tokens` (mean) | **284** | 1,034 |

- **Without thinking, the grounding rules stop working.** On T2c the model skipped the search and answered from its training data that the hypothesis "remains unproven", citing MathWorld and the Clay Institute, which it never opened. This is the R5/R7 failure the v5 rules had fixed. On T1 it also skipped the search and cited a URL that appeared nowhere.
- **Equal scores, unequal failures.** Both configurations score 0.75 on `searched_when_needed`, but `think=False` failed by answering wrongly from memory, while `think=True` failed by answering a follow-up from real first-turn results without searching again. One average hides that difference; reading the traces shows it.
- **Part of the speed is skipped work.** The fastest `think=False` answers (11 s and 19 s) were exactly the ones that searched nothing.
- **Verdict:** `think=True` stays the default for a research agent; `think=False` is about 4x faster but unreliable.

### The grader was wrong once

R10's T2c was first graded `sources_real = fail`. The cited `https://en.wikipedia.org/wiki/Alpöge%27s_proof_...` and the search result `https://en.wikipedia.org/wiki/Alpöge's_proof_...` are the same page; the model had URL-encoded the apostrophe. The grader now URL-decodes both sides. Re-grading the stored answers gave R9 0.50 (the two invented source lists are still caught) and R10 1.00. Like the model grader in "When the agent beat its grader", a code grader needs checking too.

### R11: v6 fixes two missing spaces

Python joins adjacent string literals with nothing in between, so v5 showed the model `...{{ today }}.You are...` and `...URLs you used.Your own...`. v6 (registry version 2) adds the two spaces and changes nothing else. Same settings as R10: `think=True`, one run per test case.

| Metric | R10 (v5) | R11 (v6) |
|---|---|---|
| `answered` | 1.00 | 1.00 |
| `searched_when_needed` | 0.75 | 0.75 |
| `no_repeated_queries` | 1.00 | 1.00 |
| `sources_real` | 1.00 | **0.50** |
| `latency_s` (mean) | 133.2 s | 153.4 s |
| `output_tokens` (mean) | 1,034 | 1,192 |

- **T2c skipped the search with thinking on.** It made no tool call, said there is "no credible evidence" of a recent proof, and cited MathWorld, the Clay Institute and a math.stackexchange URL it never opened. In the same run, T2a and T2b found the November 2026 claimed proof. R9 showed this failure with `think=False`; R11 shows that thinking makes it rarer but does not remove it.
- **T1 failed because of the search tool.** ddgs returned `Search failed: No results found.` for `What is Qwen?`. The model said so, answered from its training data with that caveat, and wrote `Sources: []`, which `sources_real` fails. It did not try another query, although the prompt asks for one when results are poor.
- **T2b passed this time:** the follow-up searched again, which R10's had not.
- **Verdict:** no evidence that v6 is worse. With one run per case, a single change in the model's choice moves a score by 0.25, so a whitespace fix cannot be told apart from noise here. v6 stays `production` because its text is the correct one. Unlike this time, the next prompt version is evaluated before the alias moves.

### R12-R16: from prompt rules to code

**R12/R13, prompt v7 (registry version 3).** v5 said "For anything recent or factual you are unsure about, search first." That makes the model's own confidence the trigger, and on T2c the model is confident: its training data says the hypothesis is unproven. v7 replaces the sentence with "Search before answering any factual question, even if you think you already know the answer." and adds "If a search fails or returns no results, try again with a shorter or different query before answering." With thinking (R12), T2c now searched and found the claimed proof. Without thinking (R13), nothing improved: T2c got `Search failed: No results found.`, did not retry, and answered "no recent claims" from memory, which is wrong. A rule at the top of the system prompt is a few thousand tokens away from the moment the model decides; with thinking the model re-reads its rules, without it the model mostly reacts to the latest text.

**R14, retry and hint in `web_search`.** ddgs sends each query to a few search engines picked in random order (`shuffle` in `ddgs/ddgs.py`) and raises `No results found.` when those return nothing. So the same query can fail and then work (`What is Qwen?` failed in R11 and worked in R12). `web_search` now retries once in code; if that fails too, it returns `Search failed: ... (try a shorter query of 2-5 keywords)`. The hint sits at the end of the context, where the model reads next, and it worked: after two failures on T2a, the model shortened its query and got results. The retry itself rescued 0 of 2 failures here and 3 of 4 in R15, so the backend is noisy and the retry's value is not measured yet.

**R15/R16, the nudge.** The remaining failures (T1, the T2b follow-up) never called a tool, so no change to a tool could reach them. In `ask()`, if the model's first reply in a turn has no tool call, the reply is removed from the history and the model is sent back once with "Search the web before answering." Removing the reply matters: in R6/R7 the model's own earlier answer in the history made it skip the search. The cost is that greetings get searched too, and a nudged turn makes one extra model call.

| Run | Setting | `searched_when_needed` | `sources_real` | `latency_s` (mean) | `output_tokens` (mean) |
|---|---|---|---|---|---|
| R9 | v5, `think=False` | 0.75 | 0.50 | 35.5 | 284 |
| R13 | v7, `think=False` | 0.75 | 0.50 | 27.0 | 198 |
| R14 | + retry and hint | 0.75 | 0.75 | 48.1 | 258 |
| R15 | + nudge | **1.00** | **1.00** | 80.3 | 433 |
| R12 | v7, `think=True` | 0.75 | 0.75 | 124.4 | 984 |
| R16 | + retry, hint, nudge, `think=True` | **1.00** | **1.00** | 185.2 | 1,246 |

- **Code made the agent reliable where the prompt could not.** Each code step moved the `think=False` scores; the prompt change alone (R13) did not.
- **The nudge was needed with thinking too:** in R16, T2b's first turn answered without a search and was sent back.
- **`think=False` now matches `think=True` on every grader and is about 2.3x faster** (80 s against 185 s). R9's speed came partly from skipped work; R15's includes the searches.
- **Verdict:** v7 plus the code changes passes in both modes. Which mode becomes the default waits for `--repeats 3`, since every result here is one run per test case.

### Next

- `--repeats 3` for R15 and R16, then choose the `THINK` default, since one run per test case cannot separate small differences from noise (the same question with the same settings already varied by about 20% in output tokens).
