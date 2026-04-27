"""
ABPR Prompt Templates for Neuro-Symbolic APD

This module provides prompt engineering templates that guide LLMs to:
1. Generate Prolog solvers for ARC tasks
2. Apply Algorithmic Program Debugging (APD) methodology using proof trees
3. Systematically locate and fix bugs through iterative refinement
"""

BK_API_DOC = '''
**Available predicates from bk.pl module:**

You MUST use `:- use_module(bk).` at the beginning of your code.
Call them with `bk:predicate_name(...)` syntax.

**CRITICAL: All coordinates are 1-indexed! (Row=1, Col=1) is the top-left cell.**

GRID PRIMITIVES
- bk:grid_dimensions(+Grid, -Rows, -Cols)
- bk:grid_cell(+Grid, +Row, +Col, -Value)
- bk:grid_in_bounds(+Grid, +Row, +Col)
- bk:grid_neighbors4(+Grid, +Row, +Col, -Neighbors)

GRID TRANSFORMATION
- bk:map_grid_cells(+Grid, +Mapper, -NewGrid)
  Mapper is called as: call(Mapper, Row, Col, OldValue, NewValue)

COMPONENT DISCOVERY
- bk:connected_components(+Grid, +Matcher, -Components)
- bk:components_with_holes(+Grid, +Matcher, +BackgroundMatcher, -Components)
- bk:component_bbox(+Cells, -BBox)
  BBox is bbox(MinRow, MaxRow, MinCol, MaxCol)
- bk:apply_component_labels(+Grid, +Components, +Labeler, -Result)
'''

SYSTEM_PROMPT = f'''You are an expert in solving Abstract Reasoning Corpus (ARC) tasks and a master Prolog programmer.

**Your Goal:**
1. Study Training Examples to understand the transformation pattern
2. Write a Prolog `solve/2` predicate that generalizes to Challenge inputs
3. When debugging, apply Algorithmic Program Debugging (APD) to locate bugs

**bk.pl Library API:**
{BK_API_DOC}

**Output Requirements:**
- Provide complete Prolog code in a markdown code block
- Start with `:- use_module(bk).`
- Main predicate signature: `solve(Input, Output)`
- Ensure solution generalizes - avoid hardcoding training-specific values
'''

GENERATE_PROMPT = '''**PROBLEM:**

Below are the Training Examples and Challenge(s).

{examples}

**Your Task:**
1. Study the Training Examples to understand the transformation pattern
2. Write a Prolog `solve/2` predicate that implements this transformation
3. Your code will be tested on Training Examples, but must generalize to Challenge input(s)
'''

FIX_INTRO_TEMPLATE = '''**CODE REFINEMENT REQUIRED - Attempt {current_iteration}/{max_iterations}**

Your code has gone through {iteration_count} iteration(s) of testing. Please carefully analyze:
1. {history_description}
2. The detailed execution trace of the most recent attempt
3. Identify the root cause of failures - is it a logic error, edge case handling, or incorrect pattern matching?

Based on this analysis, produce an improved solution that addresses all identified issues.
'''

ATTEMPT_TEMPLATE = '''
<attempt iteration="{iteration}" rank="{rank}">
<code>
```prolog
{code}
```
</code>
<result>
Train: {train_passed}/{train_total}
</result>
<feedback>
{feedback}
</feedback>
</attempt>
'''

LAST_ATTEMPT_TRACE = '''
**DECLARATIVE DEBUGGER OUTPUT (Iteration {iteration}):**

The following is the output from the declarative debugger showing:
1. **INPUT/EXPECTED/ACTUAL grids** - visual comparison of what was expected vs produced
2. **DIFFERENCE SUMMARY** - specific cells that differ
3. **PROOF TREE** - the successful execution path showing how your code transformed the data

Before you produce your solution, study the proof tree carefully by applying **algorithmic program debugging** rules to identify the buggy predicates:
1. Start from the root node and check if its output is correct given its input.
2. If a node's output is CORRECT → skip its entire subtree (no bug there).
3. If a node's output is INCORRECT → examine its children nodes.
4. A node is the **bug location** when: its own output is incorrect, BUT all its children outputs are correct.

```
{trace_detail}
```
'''

CHALLENGE_REMINDER = '''
**CHALLENGE INPUT(S) - Your code must correctly transform these:**

{challenge_diagrams}

Remember: The training examples are for learning the pattern, but the REAL goal is to produce correct outputs for the Challenge input(s) above.
'''

FIX_PROMPT = '''{fix_intro}

**REFERENCE SOLUTIONS ({history_type}):**

{attempts_history}

{last_trace}
{challenge_reminder}
Now provide a corrected, complete Prolog program. Make sure to:
1. Address all issues identified in the trace
2. Handle edge cases properly
3. **CRITICAL: Ensure the solution GENERALIZES to the Challenge input(s)**
4. Use bk.pl library predicates correctly (remember: 1-indexed coordinates)
5. Avoid hardcoding specific values that only work for training examples
'''


def grid_to_diagram(grid: list) -> str:
    return '\n'.join(' '.join(str(val) for val in row) for row in grid)


def format_examples(train_examples: list, test_examples: list = None, rng=None,
                   shuffle_challenge: bool = False, shuffle_block_order: bool = False) -> str:
    from copy import deepcopy
    
    def format_train_block(examples):
        lines = []
        for idx, example in enumerate(examples, 1):
            lines.append(f"Example #{idx}")
            lines.append("Input:")
            lines.append("<Diagram>")
            lines.append(grid_to_diagram(example['input']))
            lines.append("</Diagram>")
            lines.append("")
            lines.append("Output:")
            lines.append("<Diagram>")
            lines.append(grid_to_diagram(example['output']))
            lines.append("</Diagram>")
            lines.append("")
        return lines
    
    def format_challenge_block(examples):
        lines = []
        for idx, example in enumerate(examples, 1):
            lines.append(f"Challenge #{idx}")
            lines.append("Input:")
            lines.append("<Diagram>")
            lines.append(grid_to_diagram(example['input']))
            lines.append("</Diagram>")
            lines.append("")
        return lines
    
    challenge_examples = None
    if test_examples:
        if shuffle_challenge and rng and len(test_examples) > 1:
            challenge_examples = deepcopy(test_examples)
            rng.shuffle(challenge_examples)
        else:
            challenge_examples = test_examples
    
    train_block = format_train_block(train_examples)
    challenge_block = format_challenge_block(challenge_examples) if challenge_examples else []
    
    if shuffle_block_order and rng and challenge_block:
        if rng.random() < 0.5:
            lines = challenge_block + train_block
        else:
            lines = train_block + challenge_block
    else:
        lines = train_block + challenge_block
    
    return '\n'.join(lines)


def build_generate_prompt(train_examples: list, test_examples: list = None, rng=None,
                         shuffle_challenge: bool = False, shuffle_block_order: bool = False) -> str:
    return GENERATE_PROMPT.format(
        examples=format_examples(train_examples, test_examples, rng=rng,
                                shuffle_challenge=shuffle_challenge, 
                                shuffle_block_order=shuffle_block_order)
    )


def format_challenge_diagrams(test_examples: list) -> str:
    if not test_examples:
        return ""
    lines = []
    for idx, example in enumerate(test_examples, 1):
        lines.append(f"Challenge #{idx} Input:")
        lines.append("<Diagram>")
        lines.append(grid_to_diagram(example['input']))
        lines.append("</Diagram>")
        lines.append("")
    return '\n'.join(lines)


def build_fix_prompt(code_history: list, current_iteration: int = None,
                    max_iterations: int = 10, test_examples: list = None) -> str:
    iteration_count = len(code_history)
    
    if current_iteration is None:
        current_iteration = iteration_count + 1
    
    if iteration_count == 1:
        selected_attempts = code_history.copy()
        history_type = "Initial Generation"
        history_description = "Your initial attempt and its results (shown below)"
    else:
        sorted_by_score = sorted(code_history, key=lambda x: x.get('score', 0), reverse=True)
        top_2 = sorted_by_score[:2]
        selected_attempts = sorted(top_2, key=lambda x: x.get('iteration', 0))
        history_type = "Top 2 Best-Scoring Attempts (ordered by time)"
        history_description = "The top 2 best-scoring attempts from history"
    
    fix_intro = FIX_INTRO_TEMPLATE.format(
        current_iteration=current_iteration,
        max_iterations=max_iterations,
        iteration_count=iteration_count,
        history_description=history_description
    )
    
    attempts_text = []
    for rank, attempt in enumerate(selected_attempts, 1):
        feedback = attempt.get('feedback', 'No feedback available')
        attempts_text.append(ATTEMPT_TEMPLATE.format(
            iteration=attempt.get('iteration', '?'),
            rank=rank,
            code=attempt.get('code', ''),
            train_passed=attempt.get('train_passed', '?'),
            train_total=attempt.get('train_total', '?'),
            feedback=feedback
        ))
    
    last_attempt = selected_attempts[-1]
    last_iteration = last_attempt.get('iteration', iteration_count)
    trace_detail = last_attempt.get('trace_detail', '')
    last_trace = LAST_ATTEMPT_TRACE.format(
        iteration=last_iteration,
        trace_detail=trace_detail if trace_detail else "No trace available"
    )
    
    challenge_reminder = ""
    if test_examples:
        challenge_diagrams = format_challenge_diagrams(test_examples)
        challenge_reminder = CHALLENGE_REMINDER.format(challenge_diagrams=challenge_diagrams)
    
    return FIX_PROMPT.format(
        fix_intro=fix_intro,
        challenge_reminder=challenge_reminder,
        history_type=history_type,
        attempts_history='\n'.join(attempts_text),
        last_trace=last_trace
    )
