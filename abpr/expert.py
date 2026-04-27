"""
ABPR Single Expert Agent with Neuro-Symbolic APD

This module implements a single LLM-based expert that:
1. Generates initial Prolog solver code
2. Validates using declarative debugger (produces proof trees)
3. Applies APD methodology via prompts to locate and fix bugs
4. Iterates until solved or max iterations reached
"""

import json
import os
import re
import time
import random
import cloudscraper
from pathlib import Path
from copy import deepcopy

from .validate import validate_with_trace
from .prompts import SYSTEM_PROMPT, build_generate_prompt, build_fix_prompt


PROJECT_ROOT = Path(__file__).parent.parent

API_KEY = os.environ.get("API_KEY", "YOUR_API_KEY")
BASE_URL = "base_url"
DEFAULT_MODEL = "model, recommended model: gemini-3 series"


def call_llm(model: str, messages: list, temperature: float = 0.7, 
             timeout: int = 3000, retry: int = 3) -> tuple:
    scraper = cloudscraper.create_scraper()
    
    data = {
        "model": model,
        "messages": messages,
        "temperature": temperature
    }
    
    last_error = None
    for attempt in range(retry):
        try:
            if attempt > 0:
                time.sleep(2 ** attempt)
            
            response = scraper.post(
                f"{BASE_URL}/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {API_KEY}",
                    "Content-Type": "application/json"
                },
                json=data,
                timeout=timeout
            )
            
            if response.status_code == 200:
                result = response.json()
                content = result['choices'][0]['message']['content']
                usage = result.get('usage', {})
                if content and content.strip():
                    return content, usage
        except Exception as e:
            last_error = str(e)
    
    raise Exception(f"LLM call failed after {retry} retries: {last_error}")


def extract_prolog_code(response: str) -> str:
    match = re.search(r'```prolog\s*(.*?)\s*```', response, re.DOTALL)
    if match:
        return match.group(1).strip()
    
    match = re.search(r'```\s*(.*?)\s*```', response, re.DOTALL)
    if match:
        return match.group(1).strip()
    
    return response.strip()


def solve_expert(expert_id: int, task_json_path: str, task_id: str,
                 model: str = DEFAULT_MODEL, max_iterations: int = 10,
                 seed: int = 42, temperature: float = 0.7,
                 shuffle_examples: bool = True, validation_timeout: int = 60,
                 verbose: bool = False) -> dict:
    """
    Single expert solving with APD-guided iterative debugging.
    
    The expert uses declarative debugger proof trees to:
    1. Visualize execution flow with IN/OUT snapshots
    2. Apply APD rules to systematically locate bugs
    3. Generate targeted fixes based on bug analysis
    """
    task_path = Path(task_json_path)
    if not task_path.is_absolute():
        task_path = PROJECT_ROOT / task_json_path
    
    with open(task_path, 'r') as f:
        task = json.load(f)
    
    train_examples = task['train']
    test_examples = task.get('test', [])
    
    rng = random.Random(seed)
    
    if shuffle_examples and len(train_examples) > 1:
        shuffled_train = deepcopy(train_examples)
        rng.shuffle(shuffled_train)
        train_examples_for_prompt = shuffled_train
    else:
        train_examples_for_prompt = train_examples
    
    if verbose:
        print(f"[Expert-{expert_id}] Starting (seed={seed}, model={model})")
    
    code_history = []
    first_response = ""
    best_code = ""
    best_score = -1.0
    best_train_passed = 0
    best_train_total = len(train_examples)
    best_test_passed = 0
    best_test_total = 0
    best_iteration = 0
    
    total_prompt_tokens = 0
    total_completion_tokens = 0
    
    for iteration in range(max_iterations):
        if verbose:
            print(f"[Expert-{expert_id}] Iteration {iteration + 1}/{max_iterations}")
        
        iter_seed = seed + iteration
        iter_rng = random.Random(iter_seed)
        
        if shuffle_examples and len(train_examples) > 1 and iteration > 0:
            shuffled_train = deepcopy(train_examples)
            iter_rng.shuffle(shuffled_train)
            train_examples_for_prompt = shuffled_train
        
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        
        generate_prompt = build_generate_prompt(
            train_examples_for_prompt, test_examples,
            rng=iter_rng, shuffle_challenge=shuffle_examples
        )
        
        if iteration == 0:
            messages.append({"role": "user", "content": generate_prompt})
        else:
            messages.append({"role": "user", "content": generate_prompt})
            if first_response:
                messages.append({"role": "assistant", "content": first_response})
            fix_prompt = build_fix_prompt(
                code_history=code_history,
                current_iteration=iteration + 1,
                max_iterations=max_iterations,
                test_examples=test_examples
            )
            messages.append({"role": "user", "content": fix_prompt})
        
        try:
            response, usage = call_llm(model, messages, temperature)
            
            total_prompt_tokens += usage.get('prompt_tokens', 0)
            total_completion_tokens += usage.get('completion_tokens', 0)
            
            current_code = extract_prolog_code(response)
            
            if iteration == 0:
                first_response = response
            
        except Exception as e:
            if verbose:
                print(f"[Expert-{expert_id}] LLM call failed: {e}")
            continue
        
        if not current_code:
            continue
        
        result = validate_with_trace(
            code=current_code,
            task_json_path=task_json_path,
            timeout=validation_timeout,
            include_test=False
        )
        
        trace_detail = result.get('trace_summary', '')
        if result.get('trace_details'):
            trace_parts = []
            for name, content in result['trace_details'].items():
                trace_parts.append(f"=== {name} ===\n{content}")
            trace_detail = '\n\n'.join(trace_parts)
        
        train_score = result['train_passed'] / result['train_total'] if result['train_total'] > 0 else 0.0
        selection_score = train_score
        
        if verbose:
            print(f"[Expert-{expert_id}] train {result['train_passed']}/{result['train_total']}, "
                  f"test {result['test_passed']}/{result['test_total']}")
        
        code_history.append({
            'code': current_code,
            'feedback': result.get('trace_summary', ''),
            'score': train_score,
            'iteration': iteration + 1,
            'train_passed': result['train_passed'],
            'train_total': result['train_total'],
            'trace_detail': trace_detail
        })
        
        if selection_score > best_score:
            best_code = current_code
            best_score = selection_score
            best_train_passed = result['train_passed']
            best_train_total = result['train_total']
            best_iteration = iteration + 1
        
        if result['train_passed'] == result['train_total']:
            if verbose:
                print(f"[Expert-{expert_id}] All train examples passed! Stopping.")
            break
    
    return {
        'expert_id': expert_id,
        'code': best_code,
        'train_passed': best_train_passed,
        'train_total': best_train_total,
        'test_passed': best_test_passed,
        'test_total': best_test_total,
        'train_score': best_train_passed / best_train_total if best_train_total > 0 else 0.0,
        'selection_score': best_score,
        # Kept for backward compatibility. This is train-only, not train+test.
        'overall_score': best_score,
        'iteration': best_iteration,
        'is_train_passed': best_train_passed == best_train_total,
        'code_history': code_history,
        'total_prompt_tokens': total_prompt_tokens,
        'total_completion_tokens': total_completion_tokens,
        'total_tokens': total_prompt_tokens + total_completion_tokens
    }
