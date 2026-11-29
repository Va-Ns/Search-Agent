"""Evaluate the search agent on the test set from docs/PROMPT_EVALUATION.md and log it to MLflow.

Usage: uv run eval.py [--think] [--prompt-version N] [--repeats N]
"""

import argparse
import os
import re

import agent

# Must be set before MLflow evaluates anything:
os.environ["MLFLOW_GENAI_EVAL_MAX_WORKERS"] = "1"  # one test case at a time: honest timings, one request on the GPU
os.environ["MLFLOW_GENAI_EVAL_SKIP_TRACE_VALIDATION"] = "true"  # skip the extra trial call of the agent

from urllib.parse import unquote

import mlflow
from mlflow.genai.scorers import scorer

parser = argparse.ArgumentParser(description="Evaluate the search agent")
parser.add_argument("--think", action = "store_true", help = "let qwen3 reason before answering")
parser.add_argument("--prompt-version", type = int, default = 1, help = "register prompt version to test")
parser.add_argument("--repeats", type = int, default = 1, help = "runs per test case")
args = parser.parse_args()

# ---------- 1. The test set (from docs/PROMPT_EVALUATION.md) ----------

RIEMANN = "What's the latest news in solving the Riemannian hypothesis problem?"

TEST_CASES = [
                {"id": "T1",  "questions": ["What is qwen"], "recent": False},
                {"id": "T2a", "questions": [RIEMANN], "recent": True},
                {"id": "T2b", "questions": [RIEMANN, "Are there any claims of solving the Riemannian hypothesis?"], "recent": True},
                {"id": "T2c", "questions": ["Has anyone proven the Riemann hypothesis lately?"], "recent": True},
            ]

data = [
        {
            "inputs": {"test_id": case["id"],
            "questions": case["questions"]},
            "expectations": {"recent": case["recent"]}
        }
        
        for case in TEST_CASES
        for _ in range(args.repeats)

    ]

# ---------- 2. The agent under test ----------
prompt = mlflow.genai.load_prompt(f"prompts:/{agent.PROMPT_NAME}/{args.prompt_version}")

@mlflow.trace  # record each test case as a trace; the grades are attached to it
def predict_fn(test_id: str, questions: list) -> dict: 

    """Runs one test case as a fresh conversation; the answer to its last question is graded"""

    print(f"\n=== {test_id} ===")
    
    messages = agent.new_conversation(prompt)
    tool_text = ""
    
    for question in questions:
        
        result = agent.ask(question, messages, think=args.think)
        tool_text += result["tool_text"] + "\n\n"
        
    result["tool_text"] = tool_text  # a follow-up may cite pages found in an earlier turn
    return result


# ---------- 3. Graders: the code checks from docs/PROMPT_EVALUATION.md ----------
URL = re.compile(r"https?://[^\s)\]>]+")

@scorer
def answered(outputs) -> bool:
    
    """A final answer was printed."""
    
    return bool(outputs["answer"].strip())

@scorer
def searched_when_needed(outputs, expectations) -> bool:
    
    """A question about recent events must trigger a search (in the graded turn)."""
    return bool(outputs["queries"]) or not expectations["recent"]

@scorer
def no_repeated_queries(outputs) -> bool:
    
    """The agent never sent the same search query twice."""
    queries = [q.strip().lower() for q in outputs["queries"]]
    
    return len(queries) == len(set(queries))

@scorer
def sources_real(outputs) -> bool:
    
    """There is a Sources list, and every URL in it appeared in a tool result."""
    sources = outputs["answer"].partition("Sources:")[2]
    tool_text = unquote(outputs["tool_text"])  # %27 -> ' and so on, on both sides
    cited = [unquote(url).rstrip("/.,") for url in URL.findall(sources)]
    
    return bool(cited) and all(url in tool_text for url in cited)

# Efficiency, in the same report:
@scorer
def latency_s(outputs) -> float:
    return outputs["latency_s"]

@scorer
def output_tokens(outputs) -> float:
    return outputs["output_tokens"]

@scorer
def tool_calls(outputs) -> float:
    return outputs["tool_calls"]


# ---------- 4. Run and log ----------
mlflow.set_experiment("search-agent-eval")

with mlflow.start_run(run_name=f"prompt v{args.prompt_version}, think={args.think}"):
    
    mlflow.log_params({
                        "model": agent.MODEL,
                        "num_ctx": agent.CONTEXT_TOKENS,
                        "max_steps": agent.MAX_STEPS,
                        "think": args.think,
                        "prompt_name": agent.PROMPT_NAME,
                        "prompt_version": args.prompt_version,
                        "repeats": args.repeats})
    
    results = mlflow.genai.evaluate(data=data,
                                    predict_fn=predict_fn,
                                    scorers=[answered, 
                                             searched_when_needed, 
                                             no_repeated_queries, 
                                             sources_real,
                                             latency_s, 
                                             output_tokens, 
                                             tool_calls
                                            ]
                                    )

print("\nSummary:")

for name, value in sorted(results.metrics.items()):
    
    print(f"  {name}: {value:.2f}")