import ipaddress
import socket
import time
from datetime import date
from urllib.parse import urlparse

import mlflow
import ollama
import trafilatura
from ddgs import DDGS


# ---------- 1. Tools ----------
# The model never sees this code. It sees only the name, the type hint and the docstring
def web_search(query:str) -> str:
    """
        Search the web and return the top 5 results (title, link, snippet).

        Args:
            
            query: what to search for, phrased like a search-engine query
    """

    try:

        results = DDGS(timeout=15).text(query, max_results=5)

    except Exception:

        print("     (no results, retrying)")

        try: # ddgs asks its search engines in random order, so a second call often reaches ones that answer
    
            results = DDGS(timeout=15).text(query, max_results=5)
    
        except Exception as e:
    
            return f"Search failed: {e} (try a shorter query of 2-5 keywords)" # the hint sits right where the model reads next

    return "\n\n".join(
        
            f"[{i}] {r['title']}\nURL: {r['href']}\nSnippet: {r['body']}"
            
            for i, r in enumerate(results, 1)
                      )

MAX_PAGE_CHARS = 12000 # about 3k tokens, so two pages fit in the context

def is_public_url(url: str)-> bool:

    """True if url is http(s) and every address its host resolves to is public"""

    parts = urlparse(url)

    if parts.scheme not in ("http","https") or not parts.hostname: 

        return False

    try: 

        infos = socket.getaddrinfo(parts.hostname, parts.port or None)

    except (socket.gaierror, ValueError): # unknown host, or a bad port like :99999

        return False

    # info[4][0] is the IP; IPv6 link-local may carry a "%zone" suffix that ip_address() rejects
    return bool(infos) and all(ipaddress.ip_address(info[4][0].split("%")[0]).is_global for info in infos)
    

def read_page(url: str) -> str: 

    """

        Open a web page and return its main text (no menus or ads).
        Use it on the most relevant search results when the snippets are not enough.

        Args: 

            url: the full address of the page, copied from a search result.

    """

    # shortcut: checks only the first URL; a redirect, or DNS changing between check and fetch (DNS rebinding), can still reach a private address. Upgrade: fetch without following redirects and check every hop.
    if not is_public_url(url):

        return f"Refused to open {url}: only public http(s) addresses are allowed."

    html = trafilatura.fetch_url(url)

    if html is None: 

        return f"Couldn't fetch {url}. Try another result."

    text = trafilatura.extract(html)

    if not text: 

        return f"No readable text found at {url} (the page may need JavaScript). Try another result."

    if len(text) > MAX_PAGE_CHARS:

        text = text[:MAX_PAGE_CHARS] + "\n\n[page truncated]"

    return text

TOOLS = {"web_search": web_search, "read_page": read_page} # Every entry of dictionary points to the corresponding function.


# ---------- 2. Settings ----------
MODEL = "qwen3:8b"
MAX_STEPS = 8 # With the search + reading of pages, we need more rounds
CONTEXT_TOKENS = 16384 
THINK = True 

mlflow.set_tracking_uri("http://127.0.0.1:5000") # the MLflow server in Docker
PROMPT_NAME = "search-agent-system-prompt"

def new_conversation(prompt) -> list: 

    """Start a message history with teh system prompt (a prompt loaded from the registry)"""

    return [{
                "role": "system",
                "content": prompt.format(today=date.today())
            }]


# ---------- 3. The agent ----------

def ask(question: str, messages: list, think: bool = THINK) -> dict: 

    """Answer one question with the tool loop. Appends to messages; returns the answer and the measurements"""

    messages.append({
                        "role": "user",
                        "content": question
                    })

    start = time.perf_counter()
    stats = {
                "llm_calls": 0,
                "tool_calls": 0,
                "prompt_tokens": 0,
                "output_tokens": 0,
                "load_s": 0.0
            }
    gen_seconds = 0.0
    queries, tool_results = [], [] # kept for the graders in eval.py
    stopped = False

    for step in range(MAX_STEPS): 

        response = ollama.chat(
                                model = MODEL,
                                messages = messages,
                                tools = list(TOOLS.values()),
                                options = {"num_ctx": CONTEXT_TOKENS},
                                think = think
                              )

        stats["llm_calls"] += 1
        stats["prompt_tokens"] += response.prompt_eval_count or 0
        stats["output_tokens"] += response.eval_count or 0
        stats["load_s"] += (response.load_duration or 0) / 1e9 # time spent loading the model
        gen_seconds += (response.eval_duration or 0) / 1e9 # nanoseconds -> seconds
        
        messages.append(response.message) # Remember what the model said

        if not response.message.tool_calls: # If the tool was not requested, then we have our final answer
        
            if step == 0: # answered without any search in this turn: send it back once
    
                messages.pop() # drop the unsearched answer, so it can't anchor the retry
                messages.append({
                                    "role": "user", 
                                    "content": "Search the web before answering."
                                })
                print("  [nudge: answered without searching, sent back]")
                continue
               
            break 
                

        for call in response.message.tool_calls: # In the case where the model does call the tool

            stats["tool_calls"] += 1

            name, args = call.function.name, call.function.arguments

            print(f"  [step  {step+1}] {name}({args})")

            if name == "web_search": 

                queries.append(args.get("query", ""))

            function = TOOLS.get(name)

            if function is None: 

                result = f"Unknown tool: {name}. Available tools: {', '.join(TOOLS)}."

            else: 

                result = function(**args)

            tool_results.append(result)

            # Trace: show what came back

            if name == "web_search" and not result.startswith("Search failed"):
            
                for line in result.splitlines():

                    if line.startswith("["):

                        print("     " + line)

            else:

                print(f"     returned {len(result)} characters: {result[:80]!r}...")

            messages.append(
                            {"role": "tool",
                                "content": result,
                                "tool_name": name}
                            )

    else:
        
        print("  [stopped: reached MAX_STEPS]")
        stopped = True
        
    stats["latency_s"] = time.perf_counter() - start
    stats["gen_tokens_per_s"] = stats["output_tokens"] / gen_seconds if gen_seconds else 0

    return {"answer": response.message.content,
            "queries": queries,
            "tool_text": "\n\n".join(tool_results),
            "stopped": stopped,
            **stats}


# ---------- 4. Interactive mode (only when run directly, not when imported) ----------
if __name__ == "__main__":

    mlflow.set_experiment("search-agent") # all interactive runs go into this experiment
    system_prompt = mlflow.genai.load_prompt(f"prompts:/{PROMPT_NAME}@production")
    print(f"System prompt: {PROMPT_NAME} v{system_prompt.version} (@production)")
    
    messages = new_conversation(system_prompt)
    
    while True:
    
        question = input("\nYou: ")
    
        if question.lower() in ("quit", "exit"):
    
            break
    
        with mlflow.start_run(run_name=question[:40]): # one run per question
    
            mlflow.log_params({"model": MODEL,
                                "num_ctx": CONTEXT_TOKENS,
                                "max_steps": MAX_STEPS,
                                "think": THINK,
                                "prompt_name": PROMPT_NAME,
                                "prompt_version": system_prompt.version,
                                "question": question})
    
            result = ask(question, messages)
    
            print("\nAgent:", result["answer"])
    
            if result["stopped"]:
    
                mlflow.set_tag("stopped", "max_steps") # mark runs that hit the cap
    
            mlflow.log_metrics({k: result[k] for k in ("latency_s", "llm_calls", "tool_calls", "prompt_tokens",
                                                        "output_tokens", "gen_tokens_per_s", "load_s")})
            mlflow.log_text(result["answer"], "answer.md")