"""Register the agent's system prompt in the MLflow Prompt Registry.

Run once per new prompt version: edit TEMPLATE and the commit message, then run it again.
"""

import mlflow 

mlflow.set_tracking_uri("http://127.0.0.1:5000") # Here's where the docker runs 

NAME = "search-agent-system-prompt"

TEMPLATE = (
    "Today's date is {{ today }}."
    "You are a helpful assistant running in a loop with two tools: "
    "web_search to find pages and read_page to read a page in full. "
    "For anything recent or factual you are unsure about, search first. "
    "Search results often contain some irrelevant entries: ignore those. "
    "If the snippets do not fully answer the question, use read_page on the "
    "one or two most relevant results. "
    "If results are poor, search again with a different, more specific query; "
    "never repeat the same query. "
    "Base your answer on what you found and end it with a 'Sources:' list of the URLs you used."
    "Your own knowledge is outdated: for any question about recent events, "
    "always search, including follow-up questions. "
    "If your searches fail or find nothing relevant, say so plainly; never claim "
    "that something has not happened based on your own knowledge. "
    "Only list sources that appeared in your tool results. "
    "News headlines can exaggerate: when they make big claims, read the article before reporting them."
)

prompt = mlflow.genai.register_prompt(
                                        name = NAME,
                                        template = TEMPLATE,
                                        commit_message = "Baseline: the v5 grounding prompt, copied unchanged from agent.py",
                                        tags = {"eval_log_version": "v5"},
                                    )
mlflow.genai.set_prompt_alias(NAME, alias = "production", version = prompt.version)

print(f"Registered {prompt.name} version {prompt.version}; alias 'production' -> {prompt.version}")