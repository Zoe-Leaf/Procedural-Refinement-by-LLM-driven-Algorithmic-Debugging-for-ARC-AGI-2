# Neuro-Symbolic APD Demonstration

This demo shows how ABPR guides an LLM to apply Algorithmic Program Debugging (APD)
using proof trees from a declarative debugger.

## What This Demo Shows

1. **Buggy Prolog Solver**: A solver with an intentional bug in the `is_part_of_any_cross/3` predicate
2. **Declarative Debugger Output**: Proof tree with IN/OUT snapshots for each predicate call
3. **APD Analysis by LLM**: Step-by-step reasoning to locate the bug using APD rules
4. **Bug Fix**: LLM generates corrected code based on APD analysis

## The Bug

In `solver_buggy.pl`, the `is_part_of_any_cross/3` predicate has a bug:

```prolog
% BUG: Right neighbor check uses CC - 1 instead of CC + 1
;   (R =:= CR,     C =:= CC - 1) % Should be CC + 1 for right neighbor
```

This causes the right arms of cross patterns to not be colored.

## APD Methodology

The demo demonstrates the APD algorithm:

1. **Start from root**: Check if `solve/2` output is correct
2. **If incorrect**: Examine child predicates
3. **Recursive check**: For each child, check if its output is correct given its input
4. **Bug location**: A predicate is buggy when its output is incorrect, but all children outputs are correct

## Files

- `run_demo.py` - Main demo script
- `solver_buggy.pl` - Buggy Prolog solver
- `solver_correct.pl` - Reference correct solver
- `task.json` - ARC task data (task 1818057f)

## Running the Demo

```bash
python run_demo.py
```

## Output

The demo produces `demo_output.log` containing:
1. Task overview (input/output grids)
2. Buggy solver execution with proof tree
3. LLM's APD analysis reasoning
4. Fixed code and validation results
