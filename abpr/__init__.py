"""
ABPR: Agent-Based Program Repair with Neuro-Symbolic APD

A framework combining LLMs with Algorithmic Program Debugging for
automated iterative debugging of Prolog programs on ARC-AGI tasks.
"""

from .agent import solve_task, solve_parallel
from .expert import solve_expert
from .validate import validate_with_trace

__all__ = ['solve_task', 'solve_parallel', 'solve_expert', 'validate_with_trace']
