% ABPR Declarative Debugger for Neuro-Symbolic APD
% 
% This module implements a meta-interpreter that builds materialized proof trees,
% enabling Algorithmic Program Debugging (APD) analysis by LLMs.
%
% Key features:
% - Builds proof tree showing successful execution path
% - Expands user-defined predicates to reveal internal logic
% - Special handling for bk:map_grid_cells to trace mapper calls
% - Tree nodes contain IN/OUT snapshots for APD analysis

:- module(declarative_debugger, [
    solve_and_trace/2,
    print_trace/1,
    print_trace/2,
    debug_solve/4,
    summarize_term/2,
    run_debug_test/3
]).

:- use_module(library(lists)).

% Configuration
max_trace_depth(25).
max_children(30).
debug_verbose(false).
full_display_mode(true).

% Core Meta-Interpreter: solve_and_trace/2
% Builds materialized proof tree, recording only successful paths
% Node format: node(Type, InputSnapshot, OutputSnapshot, Children)

solve_and_trace(Goal, TraceTree) :-
    solve_with_depth(Goal, 0, TraceTree).

solve_with_depth(Goal, Depth, TraceTree) :-
    max_trace_depth(MaxDepth),
    ( Depth > MaxDepth ->
        copy_term(Goal, Snapshot),
        ( call(Goal) ->
            copy_term(Goal, OutputSnapshot),
            TraceTree = node(depth_limit, Snapshot, OutputSnapshot, [])
        ; fail
        )
    ;
        interpret_goal(Goal, Depth, TraceTree)
    ).

% Goal interpretation based on type
interpret_goal(Goal, _Depth, _) :- var(Goal), !, fail.
interpret_goal(true, _Depth, node(builtin, true, true, [])) :- !.
interpret_goal(fail, _Depth, _) :- !, fail.
interpret_goal(!, _Depth, node(builtin, '!', '!', [])) :- !.

interpret_goal((A, B), Depth, node(conj, (A,B), (A1,B1), [TreeA|TreesB])) :- !,
    solve_with_depth(A, Depth, TreeA),
    TreeA = node(_, _, A1, _),
    interpret_conjunction_rest(B, Depth, TreesB, B1).

interpret_goal((A ; B), Depth, TraceTree) :- !,
    ( solve_with_depth(A, Depth, TraceTree)
    ; solve_with_depth(B, Depth, TraceTree)
    ).

interpret_goal((Cond -> Then ; Else), Depth, TraceTree) :- !,
    ( solve_with_depth(Cond, Depth, CondTree) ->
        solve_with_depth(Then, Depth, ThenTree),
        ThenTree = node(_, _, Result, _),
        TraceTree = node(if_then_else, (Cond->Then;Else), Result, [CondTree, ThenTree])
    ;
        solve_with_depth(Else, Depth, TraceTree)
    ).

interpret_goal((Cond -> Then), Depth, node(if_then, (Cond->Then), Result, [CondTree, ThenTree])) :- !,
    solve_with_depth(Cond, Depth, CondTree),
    solve_with_depth(Then, Depth, ThenTree),
    ThenTree = node(_, _, Result, _).

interpret_goal(\+(A), _Depth, node(negation, \+(A), success, [])) :- !,
    \+ call(A).

interpret_goal(findall(Template, Goal, List), _Depth, 
               node(findall, findall(TemplateCopy, GoalSummary, _), findall(TemplateCopy, GoalSummary, ListSummary), [])) :- !,
    copy_term(Template, TemplateCopy),
    summarize_goal(Goal, GoalSummary),
    findall(Template, call(Goal), List),
    summarize_list_result(List, ListSummary).

interpret_goal(forall(Cond, Action), _Depth, node(forall, forall(Cond, Action), success, [])) :- !,
    forall(Cond, call(Action)).

% Special handling for bk:map_grid_cells - expand mapper calls for APD analysis
interpret_goal(M:Goal, Depth, TraceTree) :- 
    Goal = map_grid_cells(Grid, Mapper, Result), !,
    copy_term(M:Goal, InputSnap),
    trace_map_grid_cells(M, Grid, Mapper, Result, Depth, Children),
    copy_term(M:Goal, OutputSnap),
    TraceTree = node('bk:map_grid_cells/3', InputSnap, OutputSnap, Children).

interpret_goal(M:Goal, _Depth, node(silent, M:Goal, M:Goal, [])) :- !,
    call(M:Goal).

interpret_goal(Goal, _Depth, node(silent, Goal, Goal, [])) :-
    is_system_predicate(Goal), !,
    call(Goal).

interpret_goal(Goal, _Depth, node(silent, Goal, Goal, [])) :-
    is_bk_predicate(Goal), !,
    call(Goal).

% User-defined predicates: full expansion for APD
interpret_goal(Goal, Depth, node(Functor/Arity, InputSnap, OutputSnap, Children)) :-
    functor(Goal, Functor, Arity),
    copy_term(Goal, InputSnap),
    ( can_access_clauses(Goal),
      catch(clause(Goal, Body), _, fail) ->
        Depth1 is Depth + 1,
        ( Body = true -> Children = [] ; expand_body(Body, Depth1, Children) ),
        copy_term(Goal, OutputSnap)
    ;
        call(Goal),
        copy_term(Goal, OutputSnap),
        Children = []
    ).

can_access_clauses(Goal) :-
    catch(
        ( predicate_property(Goal, interpreted),
          \+ predicate_property(Goal, built_in),
          \+ predicate_property(Goal, foreign)
        ),
        _,
        fail
    ).

interpret_conjunction_rest(true, _Depth, [], true) :- !.
interpret_conjunction_rest((A, B), Depth, [TreeA|TreesB], (A1, B1)) :- !,
    solve_with_depth(A, Depth, TreeA),
    TreeA = node(_, _, A1, _),
    interpret_conjunction_rest(B, Depth, TreesB, B1).
interpret_conjunction_rest(Goal, Depth, [Tree], Output) :-
    solve_with_depth(Goal, Depth, Tree),
    Tree = node(_, _, Output, _).

expand_body(true, _Depth, []) :- !.
expand_body((A, B), Depth, Children) :- !,
    expand_body(A, Depth, ChildrenA),
    expand_body(B, Depth, ChildrenB),
    append(ChildrenA, ChildrenB, Children).
expand_body((A ; B), Depth, Children) :- !,
    ( expand_body(A, Depth, Children) ; expand_body(B, Depth, Children) ).
expand_body((Cond -> Then ; Else), Depth, Children) :- !,
    ( call(Cond) -> expand_body(Then, Depth, Children) ; expand_body(Else, Depth, Children) ).
expand_body((Cond -> Then), Depth, Children) :- !,
    ( call(Cond) -> expand_body(Then, Depth, Children) ; fail ).
expand_body(\+(A), _Depth, []) :- !, \+ call(A).
expand_body(Goal, Depth, Children) :-
    ( Goal = bk:map_grid_cells(Grid, Mapper, Result) ->
        trace_map_grid_cells(bk, Grid, Mapper, Result, Depth, MapChildren),
        copy_term(Goal, InputSnap),
        copy_term(Goal, OutputSnap),
        Children = [node('bk:map_grid_cells/3', InputSnap, OutputSnap, MapChildren)]
    ; should_trace_goal(Goal) ->
        ( solve_with_depth(Goal, Depth, Tree) -> Children = [Tree] ; fail )
    ;
        call(Goal),
        Children = []
    ).

should_trace_goal(Goal) :-
    \+ var(Goal),
    \+ is_system_predicate(Goal),
    \+ is_bk_predicate(Goal),
    \+ Goal = (_:_),
    functor(Goal, Functor, Arity),
    is_user_important(Functor, Arity).

is_user_important(solve, 2) :- !.
is_user_important(Functor, _) :-
    atom(Functor),
    important_keyword(Keyword),
    sub_atom(Functor, _, _, _, Keyword).

% Domain keywords for ARC tasks
important_keyword(grid).
important_keyword(cell).
important_keyword(transform).
important_keyword(process).
important_keyword(detect).
important_keyword(find).
important_keyword(pattern).
important_keyword(component).
important_keyword(region).
important_keyword(color).
important_keyword(fill).
important_keyword(map).
important_keyword(apply).
important_keyword(convert).

is_system_predicate(Goal) :-
    functor(Goal, Functor, Arity),
    system_pred(Functor, Arity).

system_pred(is, 2).
system_pred(=, 2).
system_pred(\=, 2).
system_pred(==, 2).
system_pred(\==, 2).
system_pred(=:=, 2).
system_pred(=\=, 2).
system_pred(>, 2).
system_pred(<, 2).
system_pred(>=, 2).
system_pred(=<, 2).
system_pred(between, 3).
system_pred(member, 2).
system_pred(append, 2).
system_pred(append, 3).
system_pred(length, 2).
system_pred(reverse, 2).
system_pred(sort, 2).
system_pred(nth0, 3).
system_pred(nth1, 3).
system_pred(flatten, 2).
system_pred(maplist, 2).
system_pred(maplist, 3).
system_pred(maplist, 4).
system_pred(findall, 3).

is_bk_module(bk).

is_bk_predicate(Goal) :-
    functor(Goal, Functor, Arity),
    bk_pred(Functor, Arity).

bk_pred(grid_dimensions, 3).
bk_pred(grid_cell, 4).
bk_pred(connected_components, 3).
bk_pred(component_bbox, 2).
bk_pred(components_with_holes, 4).
bk_pred(apply_component_labels, 4).

% Special handling: trace_map_grid_cells - expand mapper calls
trace_map_grid_cells(M, Grid, Mapper, Result, Depth, Children) :-
    call(M:map_grid_cells(Grid, Mapper, Result)),
    sample_mapper_calls(Grid, Result, Mapper, Depth, Children).

sample_mapper_calls(Grid, Result, Mapper, Depth, Children) :-
    length(Grid, Rows),
    Grid = [FirstRow|_],
    length(FirstRow, Cols),
    findall(
        child(R, C, OldVal, NewVal),
        ( between(1, Rows, R),
          between(1, Cols, C),
          nth1(R, Grid, Row),
          nth1(C, Row, OldVal),
          nth1(R, Result, ResRow),
          nth1(C, ResRow, NewVal),
          OldVal \= NewVal
        ),
        ChangedCells
    ),
    ( length(ChangedCells, Len), Len > 5 ->
        length(Sample, 5),
        append(Sample, _, ChangedCells)
    ;
        Sample = ChangedCells
    ),
    trace_sampled_cells(Sample, Mapper, Depth, Children).

trace_sampled_cells([], _, _, []) :- !.
trace_sampled_cells([child(R, C, OldVal, NewVal)|Rest], Mapper, Depth, [Child|ChildrenRest]) :-
    trace_single_mapper_call(Mapper, R, C, OldVal, NewVal, Depth, Child),
    trace_sampled_cells(Rest, Mapper, Depth, ChildrenRest).

trace_single_mapper_call(Mapper, R, C, OldVal, NewVal, Depth, Child) :-
    Mapper =.. [MapperName|MapperArgs],
    append(MapperArgs, [R, C, OldVal, NewVal], FullArgs),
    MapperCall =.. [MapperName|FullArgs],
    copy_term(MapperCall, InputSnap),
    Depth1 is Depth + 1,
    ( catch(solve_with_depth(MapperCall, Depth1, SubTree), _, fail) ->
        SubTree = node(Type, _, OutputSnap, SubChildren),
        Child = node(Type, InputSnap, OutputSnap, SubChildren)
    ;
        copy_term(MapperCall, OutputSnap),
        Child = node(mapper_call, InputSnap, OutputSnap, [])
    ).

% Proof Tree Printing

print_trace(TraceTree) :-
    print_trace(user_output, TraceTree).

print_trace(Stream, TraceTree) :-
    format(Stream, "~n", []),
    format(Stream, "================================================================================~n", []),
    format(Stream, "  DECLARATIVE DEBUGGER - Materialized Proof Tree for APD Analysis~n", []),
    format(Stream, "  (Showing successful execution path with IN/OUT snapshots)~n", []),
    format(Stream, "================================================================================~n~n", []),
    print_node(Stream, TraceTree, 0),
    format(Stream, "~n================================================================================~n", []).

print_node(_Stream, node(silent, _, _, _), _Indent) :- !.

print_node(Stream, node(Type, Input, Output, Children), Indent) :-
    format_type_tag(Type, Tag, _Color),
    summarize_term(Input, InputSum),
    summarize_term(Output, OutputSum),
    print_indent(Stream, Indent),
    ( is_control_type(Type) ->
        format(Stream, "~w~n", [Tag])
    ; Type = truncated ->
        format(Stream, "... (more children truncated)~n", [])
    ; InputSum = OutputSum ->
        format(Stream, "~w ~w~n", [Tag, InputSum])
    ;
        format(Stream, "~w~n", [Tag]),
        print_indent(Stream, Indent),
        format(Stream, "|  IN:  ~w~n", [InputSum]),
        print_indent(Stream, Indent),
        format(Stream, "|  OUT: ~w~n", [OutputSum])
    ),
    Indent1 is Indent + 1,
    print_children(Stream, Children, Indent1).

print_children(_, [], _) :- !.
print_children(Stream, [Child|Rest], Indent) :-
    print_node(Stream, Child, Indent),
    print_children(Stream, Rest, Indent).

print_indent(Stream, Level) :-
    ( Level =< 0 -> true
    ;
        format(Stream, "|   ", []),
        Level1 is Level - 1,
        print_indent(Stream, Level1)
    ).

format_type_tag(Functor/Arity, Tag, user) :- !,
    format(atom(Tag), "+--[~w/~w]", [Functor, Arity]).
format_type_tag(mapper_call, "+--[MAPPER]", user) :- !.
format_type_tag('bk:map_grid_cells/3', "+--[bk:map_grid_cells/3]", bk) :- !.
format_type_tag(findall, "+--[FINDALL]", control) :- !.
format_type_tag(forall, "+--[FORALL]", control) :- !.
format_type_tag(conj, "+--[AND]", control) :- !.
format_type_tag(if_then_else, "+--[IF-THEN-ELSE]", control) :- !.
format_type_tag(if_then, "+--[IF-THEN]", control) :- !.
format_type_tag(negation, "+--[NOT]", control) :- !.
format_type_tag(builtin, "+--[BUILTIN]", system) :- !.
format_type_tag(depth_limit, "+--[DEPTH-LIMIT]", warning) :- !.
format_type_tag(Type, Tag, other) :-
    format(atom(Tag), "+--[~w]", [Type]).

is_control_type(conj).
is_control_type(if_then_else).
is_control_type(if_then).

% Term Summarization

summarize_term(Term, Summary) :-
    full_display_mode(FullMode),
    ( FullMode = true ->
        ( var(Term) -> Summary = '_' ; term_to_atom(Term, Summary) )
    ;
        ( var(Term) -> Summary = '_'
        ; is_grid(Term) -> summarize_grid(Term, Summary)
        ; is_list(Term) -> summarize_list(Term, Summary)
        ; compound(Term) -> summarize_compound(Term, Summary)
        ; atom(Term) -> Summary = Term
        ; number(Term) -> Summary = Term
        ; term_to_atom_safe(Term, 300, Summary)
        )
    ).

is_grid(Term) :-
    is_list(Term),
    Term = [First|_],
    is_list(First),
    First = [E|_],
    number(E).

summarize_grid(Grid, Summary) :-
    full_display_mode(FullMode),
    ( FullMode = true ->
        term_to_atom(Grid, Summary)
    ;
        length(Grid, Rows),
        ( Grid = [First|_] -> length(First, Cols) ; Cols = 0 ),
        format(atom(Summary), "Grid(~wx~w)", [Rows, Cols])
    ).

summarize_list([], '[]') :- !.
summarize_list(List, Summary) :-
    full_display_mode(FullMode),
    ( FullMode = true ->
        term_to_atom(List, Summary)
    ;
        length(List, Len),
        format(atom(Summary), "list(~w)", [Len])
    ).

summarize_compound(Term, Summary) :-
    full_display_mode(FullMode),
    ( FullMode = true ->
        term_to_atom(Term, Summary)
    ;
        Term =.. [Functor|Args],
        length(Args, Arity),
        ( Arity = 0 -> Summary = Functor
        ; format(atom(Summary), "~w/~w(...)", [Functor, Arity])
        )
    ).

term_to_atom_safe(Term, MaxLen, Atom) :-
    catch(
        ( term_to_atom(Term, Full),
          atom_length(Full, Len),
          ( Len =< MaxLen -> Atom = Full
          ; sub_atom(Full, 0, MaxLen, _, Sub), atom_concat(Sub, '...', Atom)
          )
        ),
        _,
        Atom = '<term>'
    ).

summarize_goal(Goal, Summary) :-
    ( var(Goal) -> Summary = '_'
    ; compound(Goal) ->
        functor(Goal, F, Ar),
        format(atom(Summary), "~w/~w", [F, Ar])
    ; Summary = Goal
    ).

summarize_list_result(List, Summary) :-
    full_display_mode(FullMode),
    ( FullMode = true -> Summary = List
    ; length(List, Len),
      ( Len =< 3 -> Summary = List ; format(atom(Summary), "list(~w)", [Len]) )
    ).

% Debug Entry Point

debug_solve(Input, Expected, Output, TraceTree) :-
    Goal = solve(Input, Output),
    format("~nExecuting solve/2 with tracing...~n", []),
    ( catch(solve_and_trace(Goal, TraceTree), Error, 
            (format("ERROR during tracing: ~w~n", [Error]), fail)) ->
        Goal = solve(_, Output),
        ( Output = Expected ->
            format("CORRECT~n", [])
        ;
            format("WRONG (Too General)~n", [])
        )
    ;
        Output = failed,
        TraceTree = node(failed, solve(Input, _), failed, []),
        format("FAILED (Too Specific)~n", [])
    ).

run_debug_test(SolverFile, Input, Expected) :-
    format("~nLoading solver: ~w~n", [SolverFile]),
    ( exists_file(SolverFile) ->
        consult(SolverFile),
        format("Solver loaded~n", [])
    ;
        format("Solver file not found~n", []),
        fail
    ),
    debug_solve(Input, Expected, Output, TraceTree),
    ( Output \= Expected, Output \= failed ->
        format("~nGenerating Proof Tree for APD analysis...~n", []),
        print_trace(TraceTree)
    ;
        true
    ).

exists_file(File) :-
    catch(( open(File, read, S), close(S) ), _, fail).
