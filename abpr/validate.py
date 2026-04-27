"""
ABPR Prolog Validator with APD Trace Generation

This module validates Prolog solver code against ARC tasks using a declarative debugger
that generates proof trees for Algorithmic Program Debugging (APD) analysis.
"""

import json
import subprocess
import tempfile
from pathlib import Path


PROJECT_ROOT = Path(__file__).parent.parent
DEBUGGER_PATH = PROJECT_ROOT / "abpr" / "debugger.pl"


def grid_to_prolog(grid: list) -> str:
    rows = []
    for row in grid:
        rows.append("[" + ",".join(str(x) for x in row) + "]")
    return "[" + ",".join(rows) + "]"


def validate_with_trace(code: str, task_json_path: str, timeout: int = 60,
                        include_test: bool = False) -> dict:
    """
    Validate Prolog code using declarative debugger with proof tree generation.
    
    The proof tree enables LLMs to apply Algorithmic Program Debugging (APD):
    - Nodes show IN/OUT snapshots for correctness checking
    - Tree structure allows systematic bug localization
    
    Returns detailed trace for APD analysis.
    """
    task_path = Path(task_json_path)
    if not task_path.is_absolute():
        task_path = PROJECT_ROOT / task_json_path
    
    with open(task_path, 'r') as f:
        task = json.load(f)
    
    bk_path = PROJECT_ROOT / "abpr" / "bk.pl"
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.pl', delete=False, encoding='utf-8') as f:
        f.write(code)
        solver_path = Path(f.name)
    
    try:
        test_script = _generate_debugger_script(
            task, solver_path, bk_path, DEBUGGER_PATH, include_test=include_test
        )
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.pl', delete=False, encoding='utf-8') as f:
            f.write(test_script)
            test_file = Path(f.name)
        
        try:
            result = subprocess.run(
                ['swipl', '-t', 'halt', str(test_file)],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(PROJECT_ROOT)
            )
            
            return _parse_debugger_output(
                result.stdout, result.stderr, task, include_test=include_test
            )
            
        except subprocess.TimeoutExpired:
            return {
                "passed": False,
                "train_passed": 0,
                "train_total": len(task['train']),
                "test_passed": 0,
                "test_total": len(task.get('test', [])) if include_test else 0,
                "failed_cases": [],
                "trace_summary": "",
                "trace_details": {},
                "error": "Timeout: execution exceeded time limit"
            }
        finally:
            test_file.unlink(missing_ok=True)
    
    except Exception as e:
        import traceback
        return {
            "passed": False,
            "train_passed": 0,
            "train_total": len(task.get('train', [])),
            "test_passed": 0,
            "test_total": len(task.get('test', [])) if include_test else 0,
            "failed_cases": [],
            "trace_summary": "",
            "trace_details": {},
            "error": f"Validation error: {str(e)}\n{traceback.format_exc()}"
        }
    finally:
        solver_path.unlink(missing_ok=True)


def _generate_debugger_script(task: dict, solver_path: Path, bk_path: Path,
                              debugger_path: Path, include_test: bool = False) -> str:
    script = f""":- set_prolog_flag(verbose, silent).
:- asserta(user:file_search_path(library, '{PROJECT_ROOT}')).
:- working_directory(_, '{PROJECT_ROOT}').
:- use_module('{debugger_path}').
:- use_module('{bk_path}').
:- consult('{solver_path}').

"""
    
    for idx, example in enumerate(task['train']):
        input_grid = grid_to_prolog(example['input'])
        output_grid = grid_to_prolog(example['output'])
        in_rows = len(example['input'])
        in_cols = len(example['input'][0]) if example['input'] else 0
        out_rows = len(example['output'])
        out_cols = len(example['output'][0]) if example['output'] else 0
        
        script += f"""
test_train_{idx} :-
    format("~n=== Train Example {idx}: Input({in_rows}x{in_cols}) -> Expected({out_rows}x{out_cols}) ===~n", []),
    Input = {input_grid},
    Expected = {output_grid},
    ( catch(
        declarative_debugger:debug_solve(Input, Expected, Output, TraceTree),
        Error,
        ( format("ERROR: ~w~n", [Error]), fail )
      ) ->
        ( Output = Expected ->
            format("CASE:train:{idx}:pass~n", [])
        ;
            format("CASE:train:{idx}:fail~n", []),
            format("~nINPUT:~n", []), print_grid(Input),
            format("~nEXPECTED:~n", []), print_grid(Expected),
            format("~nACTUAL:~n", []), print_grid(Output),
            format("~nPROOF TREE FOR APD ANALYSIS:~n", []),
            declarative_debugger:print_trace(TraceTree)
        )
    ;
        format("CASE:train:{idx}:fail~n", []),
        format("Execution FAILED (Too Specific)~n", [])
    ).

"""
    
    test_calls = []
    if include_test and 'test' in task:
        for idx, example in enumerate(task['test']):
            if 'output' not in example:
                continue
            input_grid = grid_to_prolog(example['input'])
            output_grid = grid_to_prolog(example['output'])
            test_calls.append(f"test_test_{idx}")
            
            script += f"""
test_test_{idx} :-
    Input = {input_grid},
    Expected = {output_grid},
    ( catch(
        ( solve(Input, Output) -> true ; Output = failed ),
        _Error,
        ( Output = failed )
      ) ->
        ( Output = Expected ->
            format("CASE:test:{idx}:pass~n", [])
        ;
            format("CASE:test:{idx}:fail~n", [])
        )
    ;
        format("CASE:test:{idx}:fail~n", [])
    ).

"""
    
    script += """
print_grid(Grid) :-
    ( is_list(Grid), Grid = [Row|_], is_list(Row) ->
        maplist(print_grid_row, Grid)
    ;
        format("  ~w~n", [Grid])
    ).

print_grid_row(Row) :-
    format("  ", []),
    print_row_cells(Row),
    nl.

print_row_cells([]) :- !.
print_row_cells([C]) :- !, format("~|~` t~d~2+", [C]).
print_row_cells([C|Cs]) :- format("~|~` t~d~2+ ", [C]), print_row_cells(Cs).

"""
    
    train_count = len(task['train'])
    test_count = len(test_calls)
    
    train_calls = [f"test_train_{i}" for i in range(train_count)]
    all_calls = train_calls + test_calls
    
    calls_str = ",\n    ".join(all_calls) if all_calls else "true"
    
    script += f"""
run_all_tests :-
    format("~n=== ABPR Declarative Debugger Validation ===~n", []),
    format("Testing {train_count} train + {test_count} test example(s)~n", []),
    {calls_str}.

:- initialization(run_all_tests, main).
"""
    
    return script


def _parse_debugger_output(stdout: str, stderr: str, task: dict,
                           include_test: bool = False) -> dict:
    train_total = len(task['train'])
    test_total = sum(1 for ex in task.get('test', []) if 'output' in ex) if include_test else 0
    
    if 'ERROR' in stderr and 'Warning' not in stderr:
        return {
            "passed": False,
            "train_passed": 0,
            "train_total": train_total,
            "test_passed": 0,
            "test_total": test_total,
            "failed_cases": [],
            "trace_summary": "",
            "trace_details": {},
            "error": stderr[:1000]
        }
    
    train_passed = 0
    test_passed = 0
    failed_cases = []
    case_results = []
    
    lines = stdout.split('\n')
    for line in lines:
        line = line.strip()
        if line.startswith('CASE:'):
            parts = line.split(':')
            if len(parts) >= 4:
                case_type = parts[1]
                case_id = int(parts[2])
                status = parts[3]
                
                if status == 'pass':
                    if case_type == 'train':
                        train_passed += 1
                    else:
                        test_passed += 1
                else:
                    failed_cases.append({
                        "type": case_type,
                        "id": case_id,
                        "expected": "",
                        "actual": ""
                    })
                case_results.append({
                    "type": case_type,
                    "id": case_id,
                    "passed": status == 'pass'
                })
    
    total_passed = train_passed + test_passed
    total_cases = train_total + test_total
    passed = (total_passed == total_cases)
    
    trace_summary = _build_trace_summary(failed_cases)
    
    trace_details = {}
    import re
    current_example = None
    current_content = []
    
    for line in lines:
        match = re.search(r'Train Example (\d+)', line)
        if match:
            if current_example is not None:
                trace_details[current_example] = '\n'.join(current_content)
            current_example = f"train_{match.group(1)}"
            current_content = [line]
        elif current_example is not None:
            if 'CASE:test:' in line:
                trace_details[current_example] = '\n'.join(current_content)
                current_example = None
                current_content = []
            else:
                current_content.append(line)
    
    if current_example is not None:
        trace_details[current_example] = '\n'.join(current_content)
    
    return {
        "passed": passed,
        "train_passed": train_passed,
        "train_total": train_total,
        "test_passed": test_passed,
        "test_total": test_total,
        "failed_cases": failed_cases,
        "case_results": case_results,
        "trace_summary": trace_summary,
        "trace_details": trace_details,
        "error": None
    }


def _build_trace_summary(failed_cases: list) -> str:
    train_failures = [c for c in failed_cases if c.get('type') == 'train']
    
    if not train_failures:
        return "All training cases passed!"
    
    lines = ["Failed training cases:"]
    for case in train_failures[:3]:
        lines.append(f"  train_{case['id']}: FAIL")
    
    if len(train_failures) > 3:
        lines.append(f"  ... and {len(train_failures) - 3} more failures")
    
    return '\n'.join(lines)
