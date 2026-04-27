"""
ABPR Multi-Expert Agent Orchestrator

This module coordinates multiple expert agents for robust ARC task solving:
1. Parallel execution of experts with diverse random seeds
2. Train-only candidate selection to avoid label leakage
3. Pass@2 evaluation after ranking for offline reporting
"""

import json
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from .expert import solve_expert
from .validate import validate_with_trace


PROJECT_ROOT = Path(__file__).parent.parent


def compute_pass_at_2(ranked_results: list, task_json_path: str, test_solutions: list) -> tuple:
    """
    Compute pass@2 score: for each test sample, if any of the top 2 experts
    produces the correct output, it counts as passed.
    """
    if not test_solutions:
        return 0, 0, 0.0
    
    top_2_results = ranked_results[:2] if len(ranked_results) >= 2 else ranked_results
    
    correct = 0
    total = len(test_solutions)
    
    for i, _ in enumerate(test_solutions):
        for result in top_2_results:
            eval_result = result.get('_offline_eval')
            if eval_result is None:
                eval_result = validate_with_trace(
                    code=result.get('code', ''),
                    task_json_path=task_json_path,
                    include_test=True
                )
                result['_offline_eval'] = eval_result

            case_results = eval_result.get('case_results', [])
            if any(
                case.get('type') == 'test' and
                case.get('id') == i and
                case.get('passed')
                for case in case_results
            ):
                correct += 1
                break
    
    score = correct / max(total, 1)
    return correct, total, score


def vote_and_rank(expert_results: list) -> list:
    """
    Rank expert results using only train-visible validation signals.
    """
    return sorted(
        expert_results,
        key=lambda x: (
            x.get('is_train_passed', False),
            x.get('selection_score', x.get('train_score', 0)),
            x.get('train_passed', 0),
            -x.get('iteration', 0),
        ),
        reverse=True
    )


def solve_parallel(task_json_path: str, task_id: str, num_experts: int = 8,
                   model: str = "gpt-4", max_iterations: int = 10,
                   base_seed: int = 42, temperature: float = 0.7,
                   verbose: bool = False) -> list:
    """
    Run multiple experts in parallel and aggregate results.
    """
    expert_configs = []
    for i in range(num_experts):
        expert_configs.append({
            'expert_id': i,
            'seed': base_seed + i * 1000,
            'model': model,
            'max_iterations': max_iterations,
            'temperature': temperature
        })
    
    expert_results = []
    
    with ThreadPoolExecutor(max_workers=num_experts) as executor:
        futures = {}
        for config in expert_configs:
            future = executor.submit(
                solve_expert,
                expert_id=config['expert_id'],
                task_json_path=task_json_path,
                task_id=task_id,
                model=config['model'],
                max_iterations=config['max_iterations'],
                seed=config['seed'],
                temperature=config['temperature'],
                verbose=verbose
            )
            futures[future] = config['expert_id']
        
        for future in as_completed(futures):
            expert_id = futures[future]
            try:
                result = future.result()
                expert_results.append(result)
                if verbose:
                    print(f"Expert-{expert_id} completed: "
                          f"train {result['train_passed']}/{result['train_total']}")
            except Exception as e:
                if verbose:
                    print(f"Expert-{expert_id} failed: {e}")
    
    ranked_results = vote_and_rank(expert_results)
    return ranked_results


def solve_task(task_json_path: str, task_id: str = None, num_experts: int = 8,
               max_iterations: int = 10, base_seed: int = 42,
               temperature: float = 0.7, model: str = "gpt-4",
               output_dir: str = None, verbose: bool = False) -> dict:
    """
    Main entry point for solving an ARC task with multi-expert voting.
    """
    if task_id is None:
        task_id = Path(task_json_path).stem
    
    task_path = Path(task_json_path)
    if not task_path.is_absolute():
        task_path = PROJECT_ROOT / task_json_path
    
    with open(task_path, 'r') as f:
        task_data = json.load(f)
    
    test_examples = task_data.get('test', [])
    test_solutions = [ex['output'] for ex in test_examples if 'output' in ex]
    if len(test_solutions) != len(test_examples):
        test_solutions = []
    
    print(f"\n{'#'*70}")
    print(f"# ABPR Multi-Expert System")
    print(f"# Task: {task_id}")
    print(f"# Experts: {num_experts}, Iterations: {max_iterations}")
    print(f"{'#'*70}")
    
    start_time = time.time()
    ranked_results = solve_parallel(
        task_json_path=task_json_path,
        task_id=task_id,
        num_experts=num_experts,
        model=model,
        max_iterations=max_iterations,
        base_seed=base_seed,
        temperature=temperature,
        verbose=verbose
    )
    elapsed = time.time() - start_time
    
    if ranked_results:
        best = ranked_results[0]
        best_code = best['code']
        best_score = best.get('selection_score', best.get('train_score', 0.0))
        train_passed = best['train_passed']
        train_total = best['train_total']
        best_expert_id = best['expert_id']
        
        test_correct, test_total, pass_at_2_score = compute_pass_at_2(
            ranked_results, task_json_path, test_solutions
        )
        is_solved = best.get('is_train_passed', False) and test_correct == test_total
    else:
        best_code = ""
        best_score = 0.0
        train_passed = 0
        train_total = 0
        test_correct = 0
        test_total = len(test_solutions)
        best_expert_id = -1
        is_solved = False
        pass_at_2_score = 0.0
    
    total_tokens = sum(r.get('total_tokens', 0) for r in ranked_results)
    
    print(f"\n{'#'*70}")
    print(f"# Results")
    print(f"{'#'*70}")
    print(f"  Solved: {'Yes' if is_solved else 'No'}")
    print(f"  Best Score: {best_score:.2%}")
    print(f"  Train: {train_passed}/{train_total}")
    print(f"  Test (pass@2): {test_correct}/{test_total}")
    print(f"  Best Expert: Expert-{best_expert_id}")
    print(f"  Time: {elapsed:.1f}s")
    print(f"  Total Tokens: {total_tokens}")
    
    if output_dir:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        codes_dir = output_path / "codes"
        codes_dir.mkdir(exist_ok=True)
        
        results_dir = output_path / "results"
        results_dir.mkdir(exist_ok=True)
        
        if best_code:
            code_file = codes_dir / f"{task_id}.pl"
            with open(code_file, 'w', encoding='utf-8') as f:
                f.write(best_code)
        
        result_file = results_dir / f"{task_id}.json"
        result_data = {
            "task_id": task_id,
            "is_solved": is_solved,
            "best_score": best_score,
            "pass_at_2_score": pass_at_2_score,
            "train_passed": train_passed,
            "train_total": train_total,
            "test_passed": test_correct,
            "test_total": test_total,
            "num_experts": num_experts,
            "best_expert_id": best_expert_id,
            "elapsed_time": elapsed,
            "total_tokens": total_tokens,
            "expert_summary": [
                {
                    "expert_id": r['expert_id'],
                    "train_passed": r['train_passed'],
                    "train_total": r['train_total'],
                    "score": r.get('selection_score', r.get('train_score', 0.0)),
                    "iteration": r['iteration']
                }
                for r in ranked_results
            ]
        }
        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump(result_data, f, indent=2)
    
    return {
        "task_id": task_id,
        "is_solved": is_solved,
        "best_code": best_code,
        "best_score": best_score,
        "pass_at_2_score": pass_at_2_score,
        "train_passed": train_passed,
        "train_total": train_total,
        "test_passed": test_correct,
        "test_total": test_total,
        "elapsed_time": elapsed,
        "expert_results": ranked_results
    }


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="ABPR Multi-Expert System")
    parser.add_argument("task", help="Task JSON file path or task ID")
    parser.add_argument("-n", "--num-experts", type=int, default=8)
    parser.add_argument("-i", "--iterations", type=int, default=10)
    parser.add_argument("-o", "--output", type=str, default=None)
    parser.add_argument("-v", "--verbose", action="store_true")
    
    args = parser.parse_args()
    
    task_path = args.task
    if not task_path.endswith('.json'):
        task_path = f"data/{args.task}.json"
    
    result = solve_task(
        task_json_path=task_path,
        num_experts=args.num_experts,
        max_iterations=args.iterations,
        output_dir=args.output,
        verbose=args.verbose
    )
