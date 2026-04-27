% ABPR Background Knowledge Library
% Provides grid manipulation predicates for ARC task solvers

:- module(bk, [
    grid_dimensions/3,
    grid_cell/4,
    grid_in_bounds/3,
    grid_neighbors4/4,
    collect_points/4,
    connected_components/3,
    components_with_holes/4,
    component_bbox/2,
    component_hole_count/3,
    component_hole_count/4,
    apply_component_labels/4,
    map_grid_cells/3
]).

:- use_module(library(lists)).

% Grid Primitives

grid_dimensions(Grid, Rows, Cols) :-
    length(Grid, Rows),
    ( Grid = [First|_] -> length(First, Cols) ; Cols = 0 ).

grid_cell(Grid, Row, Col, Value) :-
    nth1(Row, Grid, R),
    nth1(Col, R, Value).

grid_in_bounds(Grid, Row, Col) :-
    grid_dimensions(Grid, Rows, Cols),
    Row >= 1, Row =< Rows,
    Col >= 1, Col =< Cols.

grid_neighbors4(Grid, Row, Col, Neighbors) :-
    grid_dimensions(Grid, Rows, Cols),
    neighbors4_bounds(Row, Col, Rows, Cols, Neighbors).

neighbors4_bounds(Row, Col, Rows, Cols, Neighs) :-
    findall((NR,NC),
        ( (NR is Row+1, NR =< Rows, NC = Col)
        ; (NR is Row-1, NR >= 1, NC = Col)
        ; (NC is Col+1, NC =< Cols, NR = Row)
        ; (NC is Col-1, NC >= 1, NR = Row)
        ),
        Neighs).

% Point Collection

collect_points(Grid, Matcher, Points, Values) :-
    grid_dimensions(Grid, Rows, Cols),
    findall((Coord, Val),
        ( between(1, Rows, R),
          between(1, Cols, C),
          nth1(R, Grid, Row),
          nth1(C, Row, Val),
          match_value(Matcher, Val),
          Coord = (R,C)
        ),
        Raw),
    unzip_points(Raw, Points, Values).

collect_points(Grid, Matcher, Points) :-
    collect_points(Grid, Matcher, Points, _).

unzip_points([], [], []).
unzip_points([((R,C),V)|Rest], [(R,C)|PR], [V|VR]) :-
    unzip_points(Rest, PR, VR).

match_value(any, _) :- !.
match_value(nonzero, Val) :- Val =\= 0, !.
match_value(nonzero, _) :- !, fail.
match_value(color(N), Val) :- !, number(N), Val =:= N.
match_value(Matcher, Val) :- callable(Matcher), call(Matcher, Val), !.
match_value(Matcher, Val) :- is_list(Matcher), memberchk(Val, Matcher), !.
match_value(Matcher, Val) :- number(Matcher), Val =:= Matcher.

% Connected Components

connected_components(Grid, Matcher, Components) :-
    grid_dimensions(Grid, Rows, Cols),
    collect_points(Grid, Matcher, Points),
    components_from_points(Points, Grid, Rows, Cols, Matcher, [], Components).

components_from_points([], _, _, _, _, _, []).
components_from_points([(R,C)|Rest], Grid, Rows, Cols, Matcher, Seen, Components) :-
    ( memberchk((R,C), Seen) ->
        components_from_points(Rest, Grid, Rows, Cols, Matcher, Seen, Components)
    ;
        grid_cell(Grid, R, C, Val),
        flood_component(Grid, Rows, Cols, Matcher, [(R,C)], [], Cells),
        append(Cells, Seen, NewSeen),
        Components = [component(Val, Cells)|Tail],
        components_from_points(Rest, Grid, Rows, Cols, Matcher, NewSeen, Tail)
    ).

flood_component(_, _, _, _, [], Visited, Visited).
flood_component(Grid, Rows, Cols, Matcher, [(R,C)|Queue], Visited, Component) :-
    ( memberchk((R,C), Visited) ->
        flood_component(Grid, Rows, Cols, Matcher, Queue, Visited, Component)
    ;
        cell_value(Grid, Rows, Cols, R, C, Val),
        match_value(Matcher, Val) ->
            neighbors4_bounds(R, C, Rows, Cols, Neighs),
            append(Queue, Neighs, NextQueue),
            flood_component(Grid, Rows, Cols, Matcher, NextQueue, [(R,C)|Visited], Component)
    ;
        flood_component(Grid, Rows, Cols, Matcher, Queue, Visited, Component)
    ).

% Component Utilities

component_bbox(Cells, bbox(MinR, MaxR, MinC, MaxC)) :-
    findall(R, member((R,_), Cells), Rs),
    min_list(Rs, MinR), max_list(Rs, MaxR),
    findall(C, member((_,C), Cells), Cs),
    min_list(Cs, MinC), max_list(Cs, MaxC).

components_with_holes(Grid, Matcher, BackgroundMatcher, Components) :-
    connected_components(Grid, Matcher, Raw),
    annotate_holes(Grid, BackgroundMatcher, Raw, Components).

annotate_holes(_, _, [], []).
annotate_holes(Grid, BackgroundMatcher, [component(Val, Cells)|Rest], [component(Val, Cells, holes(H))|Tail]) :-
    component_hole_count(Grid, Cells, BackgroundMatcher, H),
    annotate_holes(Grid, BackgroundMatcher, Rest, Tail).

component_hole_count(Grid, Cells, Count) :-
    component_hole_count(Grid, Cells, 0, Count).

component_hole_count(Grid, Cells, BackgroundMatcher, Count) :-
    grid_dimensions(Grid, Rows, Cols),
    component_bbox(Cells, bbox(MinR, MaxR, MinC, MaxC)),
    PMinR is MinR - 1, PMaxR is MaxR + 1,
    PMinC is MinC - 1, PMaxC is MaxC + 1,
    Limits = limits(PMinR, PMaxR, PMinC, PMaxC),
    list_to_ord_set(Cells, ComponentSet),
    border_background_cells(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, BorderStarts),
    flood_background(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, BorderStarts, ReachableRaw),
    list_to_ord_set(ReachableRaw, Reachable),
    all_background_in_limits(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, BackgroundRaw),
    list_to_ord_set(BackgroundRaw, Background),
    ord_subtract(Background, Reachable, HoleSet),
    count_hole_components(HoleSet, Limits, Count).

border_background_cells(_, _, _, limits(MinR, MaxR, MinC, MaxC), _, _, Starts) :-
    MinR > MaxR ; MinC > MaxC, !,
    Starts = [].
border_background_cells(Grid, Rows, Cols, limits(MinR, MaxR, MinC, MaxC), ComponentSet, BackgroundMatcher, Starts) :-
    findall((R,C),
        ( between(MinC, MaxC, C), (R = MinR ; R = MaxR)
        ; between(MinR, MaxR, R), (C = MinC ; C = MaxC)
        ),
        RawBorder),
    sort(RawBorder, BorderCoords),
    filter_background_coords(BorderCoords, Grid, Rows, Cols, ComponentSet, BackgroundMatcher, Starts).

all_background_in_limits(Grid, Rows, Cols, limits(MinR, MaxR, MinC, MaxC), ComponentSet, BackgroundMatcher, Background) :-
    findall((R,C),
        ( between(MinR, MaxR, R),
          between(MinC, MaxC, C),
          background_cell(Grid, Rows, Cols, ComponentSet, BackgroundMatcher, R, C)
        ),
        Background).

background_cell(Grid, Rows, Cols, ComponentSet, BackgroundMatcher, R, C) :-
    \+ ord_memberchk((R,C), ComponentSet),
    cell_value(Grid, Rows, Cols, R, C, Val),
    match_value(BackgroundMatcher, Val).

flood_background(_, _, _, _, _, _, [], []).
flood_background(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, Starts, Reachable) :-
    flood_background_queue(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, Starts, [], Visit),
    reverse(Visit, Reachable).

flood_background_queue(_, _, _, _, _, _, [], Vis, Vis).
flood_background_queue(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, [(R,C)|Queue], Vis, Result) :-
    ( memberchk((R,C), Vis) ->
        flood_background_queue(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, Queue, Vis, Result)
    ; background_cell(Grid, Rows, Cols, ComponentSet, BackgroundMatcher, R, C) ->
        neighbors_within_limits((R,C), Limits, Neighs),
        filter_background_coords(Neighs, Grid, Rows, Cols, ComponentSet, BackgroundMatcher, Valid),
        append(Queue, Valid, NextQueue),
        flood_background_queue(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, NextQueue, [(R,C)|Vis], Result)
    ;
        flood_background_queue(Grid, Rows, Cols, Limits, ComponentSet, BackgroundMatcher, Queue, Vis, Result)
    ).

neighbors_within_limits((R,C), limits(MinR, MaxR, MinC, MaxC), Neighs) :-
    findall((NR,NC),
        ( (NR is R+1, between(MinR, MaxR, NR), NC = C)
        ; (NR is R-1, between(MinR, MaxR, NR), NC = C)
        ; (NC is C+1, between(MinC, MaxC, NC), NR = R)
        ; (NC is C-1, between(MinC, MaxC, NC), NR = R)
        ),
        Neighs).

count_hole_components([], _, 0).
count_hole_components(HoleSet, Limits, Count) :-
    HoleSet \= [],
    count_hole_components_loop(HoleSet, Limits, 0, Count).

count_hole_components_loop([], _, Acc, Acc).
count_hole_components_loop(HoleSet, Limits, Acc, Count) :-
    HoleSet = [Cell|_],
    hole_component(Cell, HoleSet, Limits, Component),
    ord_subtract(HoleSet, Component, Remaining),
    Acc1 is Acc + 1,
    count_hole_components_loop(Remaining, Limits, Acc1, Count).

hole_component(Cell, HoleSet, Limits, ComponentOrd) :-
    flood_subset([Cell], [], HoleSet, Limits, Component),
    list_to_ord_set(Component, ComponentOrd).

flood_subset([], Vis, _, _, Vis).
flood_subset([(R,C)|Queue], Vis, HoleSet, Limits, Component) :-
    ( memberchk((R,C), Vis) ->
        flood_subset(Queue, Vis, HoleSet, Limits, Component)
    ; ord_memberchk((R,C), HoleSet) ->
        neighbors_within_limits((R,C), Limits, Neighs),
        filter_ord_members(Neighs, HoleSet, Valid),
        append(Queue, Valid, NextQueue),
        flood_subset(NextQueue, [(R,C)|Vis], HoleSet, Limits, Component)
    ;
        flood_subset(Queue, Vis, HoleSet, Limits, Component)
    ).

filter_background_coords([], _, _, _, _, _, []).
filter_background_coords([(R,C)|Rest], Grid, Rows, Cols, ComponentSet, BackgroundMatcher, Filtered) :-
    ( background_cell(Grid, Rows, Cols, ComponentSet, BackgroundMatcher, R, C) ->
        Filtered = [(R,C)|Tail]
    ;
        Filtered = Tail
    ),
    filter_background_coords(Rest, Grid, Rows, Cols, ComponentSet, BackgroundMatcher, Tail).

filter_ord_members([], _, []).
filter_ord_members([(R,C)|Rest], HoleSet, Filtered) :-
    ( ord_memberchk((R,C), HoleSet) ->
        Filtered = [(R,C)|Tail]
    ;
        Filtered = Tail
    ),
    filter_ord_members(Rest, HoleSet, Tail).

cell_value(_, Rows, _, R, _, 0) :- (R < 1 ; R > Rows), !.
cell_value(_, _, Cols, _, C, 0) :- (C < 1 ; C > Cols), !.
cell_value(Grid, _, _, R, C, Val) :- nth1(R, Grid, Row), nth1(C, Row, Val), !.
cell_value(_, _, _, _, _, 0).

% Component Labeling

apply_component_labels(Grid, Components, Labeler, Result) :-
    findall(((R,C)-Label),
        ( member(Component, Components),
          call(Labeler, Component, Label),
          component_cells(Component, Cells),
          member((R,C), Cells)
        ),
        Pairs),
    map_grid(Grid, Pairs, Result).

component_cells(component(_, Cells), Cells).
component_cells(component(_, Cells, _), Cells).

map_grid(Grid, Pairs, Result) :-
    map_rows(Grid, Pairs, 1, Result).

map_rows([], _, _, []).
map_rows([Row|Rest], Pairs, RowIdx, [Mapped|Tail]) :-
    map_row(Row, Pairs, RowIdx, 1, Mapped),
    NextIdx is RowIdx + 1,
    map_rows(Rest, Pairs, NextIdx, Tail).

map_row([], _, _, _, []).
map_row([Val|Rest], Pairs, R, C, [NewVal|Tail]) :-
    ( memberchk(((R,C)-Label), Pairs) -> NewVal = Label ; NewVal = Val ),
    NextC is C + 1,
    map_row(Rest, Pairs, R, NextC, Tail).

% Ordered Set Helpers

list_to_ord_set(List, OrdSet) :- sort(List, OrdSet).

ord_subtract([], _, []).
ord_subtract([A|As], Bs, Cs) :-
    ( ord_memberchk(A, Bs) -> ord_subtract(As, Bs, Cs)
    ; Cs = [A|Rest], ord_subtract(As, Bs, Rest)
    ).

ord_memberchk(_, []) :- fail.
ord_memberchk(X, [Y|Ys]) :-
    ( X == Y -> true
    ; X @> Y -> ord_memberchk(X, Ys)
    ; X @< Y -> fail
    ).

% Grid Cell Mapping (Transformation)

map_grid_cells(Grid, Mapper, NewGrid) :-
    map_grid_rows(Grid, Mapper, 1, NewGrid).

map_grid_rows([], _, _, []).
map_grid_rows([Row|RestRows], Mapper, RowIdx, [NewRow|RestNewRows]) :-
    map_grid_cols(Row, Mapper, RowIdx, 1, NewRow),
    NextRow is RowIdx + 1,
    map_grid_rows(RestRows, Mapper, NextRow, RestNewRows).

map_grid_cols([], _, _, _, []).
map_grid_cols([Val|RestVals], Mapper, RowIdx, ColIdx, [NewVal|RestNewVals]) :-
    call(Mapper, RowIdx, ColIdx, Val, NewVal),
    NextCol is ColIdx + 1,
    map_grid_cols(RestVals, Mapper, RowIdx, NextCol, RestNewVals).
