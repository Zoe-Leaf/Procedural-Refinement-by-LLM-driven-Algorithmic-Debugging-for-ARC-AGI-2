#!/usr/bin/env python3
"""
Neuro-Symbolic APD Demo

Demonstrates how ABPR guides an LLM to apply Algorithmic Program Debugging (APD)
using proof trees from a declarative debugger to systematically locate and fix bugs.
"""

import os
import sys
import json
import time
import tempfile
import subprocess
import re
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    import cloudscraper
except ImportError:
    print("Please install cloudscraper: pip install cloudscraper")
    sys.exit(1)


PROJECT_ROOT = Path(__file__).parent.parent
DEMO_DIR = Path(__file__).parent
TASK_FILE = DEMO_DIR / "task.json"
BUGGY_SOLVER = DEMO_DIR / "solver_buggy.pl"
CORRECT_SOLVER = DEMO_DIR / "solver_correct.pl"
OUTPUT_LOG = DEMO_DIR / "demo_output.log"

API_KEY = os.environ.get("API_KEY", "YOUR_API_KEY")
BASE_URL = "YOUR_BASE_URL"
MODEL = "gemini-3-pro-preview"


class Logger:
    def __init__(self, log_file):
        self.log_file = log_file
        self.lines = []
    
    def log(self, text=""):
        print(text)
        self.lines.append(text)
    
    def section(self, title):
        sep = "=" * 80
        self.log(f"\n{sep}")
        self.log(f"  {title}")
        self.log(sep)
    
    def subsection(self, title):
        self.log(f"\n--- {title} ---")
    
    def save(self):
        with open(self.log_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.lines))
        print(f"\n[Log saved to {self.log_file}]")


logger = Logger(OUTPUT_LOG)


def grid_to_prolog(grid):
    rows = []
    for row in grid:
        rows.append("[" + ",".join(str(x) for x in row) + "]")
    return "[" + ",".join(rows) + "]"


def grid_to_ascii(grid):
    return '\n'.join(' '.join(f"{v:2}" for v in row) for row in grid)


def run_solver_with_trace(solver_code, input_grid, expected_output):
    bk_path = PROJECT_ROOT / "abpr" / "bk.pl"
    debugger_path = PROJECT_ROOT / "abpr" / "debugger.pl"
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.pl', delete=False, encoding='utf-8') as f:
        f.write(solver_code)
        solver_path = Path(f.name)
    
    input_prolog = grid_to_prolog(input_grid)
    expected_prolog = grid_to_prolog(expected_output)
    
    abpr_dir = PROJECT_ROOT / "abpr"
    test_script = f"""
:- set_prolog_flag(verbose, silent).
:- asserta(user:file_search_path(library, '{abpr_dir}')).
:- working_directory(_, '{PROJECT_ROOT}').
:- use_module('{debugger_path}').
:- use_module('{bk_path}').
:- consult('{solver_path}').

run_test :-
    Input = {input_prolog},
    Expected = {expected_prolog},
    ( catch(
        declarative_debugger:debug_solve(Input, Expected, Output, TraceTree),
        Error,
        ( format("ERROR: ~w~n", [Error]), fail )
      ) ->
        ( Output = Expected ->
            format("RESULT: PASS~n", [])
        ;
            format("RESULT: FAIL~n", []),
            format("~nEXPECTED OUTPUT:~n", []),
            print_grid(Expected),
            format("~nACTUAL OUTPUT:~n", []),
            print_grid(Output),
            format("~nDIFFERENCES:~n", []),
            find_diffs(Expected, Output, 1)
        ),
        format("~nPROOF TREE:~n", []),
        declarative_debugger:print_trace(TraceTree)
    ;
        format("RESULT: ERROR~n", [])
    ).

print_grid([]).
print_grid([Row|Rows]) :-
    format("  ~w~n", [Row]),
    print_grid(Rows).

find_diffs([], [], _).
find_diffs([ERow|ERest], [ARow|ARest], R) :-
    find_row_diffs(ERow, ARow, R, 1),
    R1 is R + 1,
    find_diffs(ERest, ARest, R1).

find_row_diffs([], [], _, _).
find_row_diffs([E|Es], [A|As], R, C) :-
    ( E \\= A -> format("  Cell(~w,~w): expected ~w, got ~w~n", [R, C, E, A]) ; true ),
    C1 is C + 1,
    find_row_diffs(Es, As, R, C1).

:- run_test, halt.
:- halt(1).
"""
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.pl', delete=False, encoding='utf-8') as f:
        f.write(test_script)
        test_file = Path(f.name)
    
    try:
        result = subprocess.run(
            ['swipl', '-t', 'halt', str(test_file)],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(PROJECT_ROOT)
        )
        
        output = result.stdout + result.stderr
        passed = "RESULT: PASS" in output
        
        return {
            "passed": passed,
            "output": output,
            "trace": output
        }
    except Exception as e:
        return {
            "passed": False,
            "output": str(e),
            "trace": f"Error: {e}"
        }
    finally:
        solver_path.unlink(missing_ok=True)
        test_file.unlink(missing_ok=True)


def call_llm(prompt, temperature=0.7):
    scraper = cloudscraper.create_scraper()
    
    messages = [{"role": "user", "content": prompt}]
    
    data = {
        "model": MODEL,
        "messages": messages,
        "temperature": temperature
    }
    
    response = scraper.post(
        f"{BASE_URL}/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json"
        },
        json=data,
        timeout=3000
    )
    
    if response.status_code == 200:
        result = response.json()
        content = result['choices'][0]['message']['content']
        usage = result.get('usage', {})
        return content, usage
    else:
        raise Exception(f"API Error: {response.status_code}")


APD_ANALYSIS_PROMPT = '''**CODE REFINEMENT REQUIRED - Attempt 2/10**

Your code has gone through 1 iteration(s) of testing. Please carefully analyze:
1. Your initial attempt and its results (shown below)
2. The detailed execution trace of the most recent attempt
3. Identify the root cause of failures

Based on this analysis, produce an improved solution.

**REFERENCE SOLUTION (Initial Generation):**

<attempt iteration="1" rank="1">
<code>
```prolog
{buggy_code}
```
</code>
<result>
Train: 0/4
</result>
</attempt>

**DECLARATIVE DEBUGGER OUTPUT (Iteration 1):**

The following is the output from the declarative debugger showing:
1. **INPUT/EXPECTED/ACTUAL grids** - visual comparison
2. **DIFFERENCE SUMMARY** - specific cells that differ
3. **PROOF TREE** - execution path with IN/OUT snapshots

Before you produce your solution, apply **algorithmic program debugging** rules:
1. Start from the root node and check if its output is correct given its input.
2. If a node's output is CORRECT -> skip its entire subtree (no bug there).
3. If a node's output is INCORRECT -> examine its children nodes.
4. A node is the **bug location** when: its own output is incorrect, BUT all its children outputs are correct.

```
{execution_result}
```

**IMPORTANT**: Before providing your fix, output your APD analysis process. Walk through the proof tree, describe your reasoning as you check each node, and explain how you located the bug.

Now provide a corrected, complete Prolog program.
'''


def main():
    logger.section("NEURO-SYMBOLIC APD DEMONSTRATION")
    logger.log(f"Timestamp: {datetime.now().isoformat()}")
    logger.log(f"Model: {MODEL}")
    
    with open(TASK_FILE) as f:
        task = json.load(f)
    
    with open(BUGGY_SOLVER) as f:
        buggy_code = f.read()
    
    train_example = task['train'][0]
    input_grid = train_example['input']
    expected_output = train_example['output']
    
    logger.section("STEP 1: Task Overview")
    logger.log("Input Grid:")
    logger.log(grid_to_ascii(input_grid))
    logger.log("\nExpected Output:")
    logger.log(grid_to_ascii(expected_output))
    
    logger.section("STEP 2: Run Buggy Solver with Declarative Debugger")
    logger.log("Executing buggy solver and capturing proof tree...")
    
    result = run_solver_with_trace(buggy_code, input_grid, expected_output)
    
    logger.subsection("Execution Result")
    logger.log(f"Passed: {result['passed']}")
    logger.log("\nDebugger Output with Proof Tree:")
    logger.log(result['trace'])
    
    if result['passed']:
        logger.log("\n[INFO] Buggy solver unexpectedly passed.")
        logger.save()
        return
    
    logger.section("STEP 3: LLM APD Analysis")
    logger.log("Calling LLM with APD analysis prompt...")
    logger.log("The LLM will apply APD rules to the proof tree to locate the bug.")
    
    prompt = APD_ANALYSIS_PROMPT.format(
        buggy_code=buggy_code,
        execution_result=result['trace']
    )
    
    logger.subsection("Prompt Sent to LLM (truncated)")
    logger.log(prompt[:2000] + "\n... [truncated] ...")
    
    try:
        start_time = time.time()
        response, usage = call_llm(prompt)
        elapsed = time.time() - start_time
        
        logger.subsection("LLM Response with APD Analysis")
        logger.log(f"Time: {elapsed:.1f}s")
        logger.log(f"Tokens: input={usage.get('prompt_tokens', '?')}, output={usage.get('completion_tokens', '?')}")
        logger.log("\n" + response)
        
    except Exception as e:
        logger.log(f"[ERROR] LLM call failed: {e}")
        logger.save()
        return
    
    logger.section("STEP 4: Validate Fixed Code")
    
    code_matches = re.findall(r'```prolog\s*(.*?)```', response, re.DOTALL)
    
    if code_matches:
        fixed_code = code_matches[-1].strip()
        
        logger.subsection("Extracted Fixed Code")
        logger.log(fixed_code)
        
        logger.subsection("Running Fixed Code")
        fix_result = run_solver_with_trace(fixed_code, input_grid, expected_output)
        
        logger.log(f"Passed: {fix_result['passed']}")
        
        if fix_result['passed']:
            logger.subsection("Testing on All Training Examples")
            all_passed = True
            for i, ex in enumerate(task['train']):
                ex_result = run_solver_with_trace(fixed_code, ex['input'], ex['output'])
                status = "PASS" if ex_result['passed'] else "FAIL"
                logger.log(f"  Train #{i+1}: {status}")
                if not ex_result['passed']:
                    all_passed = False
            
            if all_passed:
                logger.log("\n[SUCCESS] All training examples passed!")
            else:
                logger.log("\n[PARTIAL] Some examples still failing.")
    else:
        logger.log("[ERROR] Could not extract fixed code from LLM response")
    
    logger.section("DEMO COMPLETE")
    logger.save()


if __name__ == "__main__":
    main()
