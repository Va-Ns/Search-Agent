# CLAUDE.md

Guidance for Claude Code in this repo (Search-Agent, GitHub `Va-Ns/Search-Agent`).

## What this is

A learning project: a local tool-calling agent with no framework. A small Ollama model (`qwen3:8b`) decides when to call `web_search` (ddgs) and `read_page` (trafilatura). The user builds it step by step to understand every part, so keep it readable and explain changes (see the teaching format in the global CLAUDE.md).

## Layout

- `agent.py`: the whole agent (tools, settings, system prompt, loop). This is the real entry point.
- `register_prompt.py`: registers a new version of the system prompt (`search-agent-system-prompt`) in MLflow; it does not move the `production` alias. `agent.py` loads `@production` at startup, so prompt changes go through this script, not through `agent.py`, and are promoted with `mlflow.genai.set_prompt_alias` only after `eval.py` has tested them.
- `eval.py`: automated evaluation (`uv run eval.py [--think] [--prompt-version N] [--repeats N]`). Imports `agent.ask()`, runs the test set through `mlflow.genai.evaluate()` with code graders, one MLflow run per configuration in experiment `search-agent-eval`. It must keep `MLFLOW_GENAI_EVAL_MAX_WORKERS=1` (default 10 runs test cases in parallel on the GPU) and `@mlflow.trace` on `predict_fn` (needed because `MLFLOW_GENAI_EVAL_SKIP_TRACE_VALIDATION` also skips MLflow's automatic tracing; without a trace, per-case grades are not saved).
- `src/my_agent/__init__.py`: leftover `uv init` stub (`main()` prints hello). The `my-agent` script in `pyproject.toml` points here, not at the agent.
- `docs/PROMPT_EVALUATION.md`: the prompt-evaluation log (test questions, grades, revisions, progress table). Update it when the system prompt changes.
- `README.md`: user-facing docs, including the config table. Keep it in sync with the constants in `agent.py`.

## Commands

- `uv sync`: install the locked environment into `.venv`.
- `uv run agent.py`: start the interactive agent (`quit`/`exit` to leave). Needs Ollama running with `qwen3:8b` pulled.
- `uv add <pkg>`: add a dependency. Use uv, not pip.
- MLflow server (required by `agent.py`): runs in Docker from a compose file kept outside this repo (image `ghcr.io/mlflow/mlflow:v3.18.0`, SQLite + artifacts in a named volume, UI at http://127.0.0.1:5000, bound to localhost only). Start it with `docker compose up -d` in that folder. Keep the `mlflow==` pin in `pyproject.toml` equal to the image tag.
- Windows: MLflow prints emoji after each run, which crashes on consoles with a non-UTF-8 code page; set `PYTHONUTF8=1` (in PowerShell for one session: `$env:PYTHONUTF8 = "1"`).

## MLflow tracking

Each question is one run in experiment `search-agent`: params `model`, `num_ctx`, `max_steps`, `prompt_name`, `prompt_version`, `question`; metrics `latency_s`, `llm_calls`, `tool_calls`, `prompt_tokens`, `output_tokens`, `gen_tokens_per_s`; artifact `answer.md`. MLflow does not link runs to prompt versions by itself, hence the `prompt_version` param.

## How the agent works (things to keep intact)

- Ollama builds each tool's schema from the function's name, type hints and docstring, so the docstring is the tool description the model sees.
- Tools are dispatched through the `TOOLS` dict; a new tool is one function plus one dict entry.
- Tools return error strings instead of raising, so the model can recover. The trace check matches the exact prefix `"Search failed"`.
- `CONTEXT_TOKENS` (16384) is sent as `num_ctx`; Ollama's default (4096) was too small for a page. `MAX_PAGE_CHARS` (12000) keeps two pages in the context.
- The system prompt includes today's date and rules against answering recent events from memory. Changes to it should go through the evaluation in `docs/PROMPT_EVALUATION.md`.

## Constraints

- Hardware: 6 GB laptop GPU. `qwen3:8b` spills 30% to the CPU at 4k context and 46% at 16k, so larger models or context are slow locally.
- License: PolyForm Noncommercial 1.0.0.
- No tests exist yet; verify changes by running the agent and reading its trace.

## Open next steps (proposed 2026-11-22/23; MLflow tracking added 2026-11-26)

0. Done 2026-11-29: `eval.py` with code graders; R9/R10 compared `think=False`/`True` (results in `docs/PROMPT_EVALUATION.md`). Open: `--repeats 3`, prompt v2 (two missing spaces in the template), a prompt that makes `think=False` search. Graders are strict by the user's choice: a follow-up must search again.

1. "Always read before answering news" mode: one prompt line, compare accuracy against speed.
2. A third tool that searches the developer's own notes.
3. Write up how the agent was built.
4. Optional: switch to Ollama's built-in `web_search`/`web_fetch` (needs an Ollama account and `OLLAMA_API_KEY`).
5. Known gaps from the README: history grows without limit; JavaScript-only pages return no text.
