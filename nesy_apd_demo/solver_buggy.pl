% Buggy solver for APD demonstration
% Note: bk module is loaded by the test harness
% Task: Identify "cross" patterns of color 4 and change them to color 8

solve(Input, Output) :-
    bk:grid_dimensions(Input, Rows, Cols),
    findall((R,C), (
        between(1, Rows, R),
        between(1, Cols, C),
        is_cross_center(Input, R, C)
    ), Centers),
    bk:map_grid_cells(Input, transform(Centers), Output).

is_cross_center(Grid, R, C) :-
    bk:grid_cell(Grid, R, C, 4),
    R_up is R - 1,    bk:grid_cell(Grid, R_up, C, 4),
    R_down is R + 1,  bk:grid_cell(Grid, R_down, C, 4),
    C_left is C - 1,  bk:grid_cell(Grid, R, C_left, 4),
    C_right is C + 1, bk:grid_cell(Grid, R, C_right, 4).

transform(Centers, R, C, OldVal, NewVal) :-
    (   is_part_of_any_cross(R, C, Centers)
    ->  NewVal = 8
    ;   NewVal = OldVal
    ).

% BUG: The right neighbor check uses CC - 1 instead of CC + 1
is_part_of_any_cross(R, C, Centers) :-
    member((CR, CC), Centers),
    (   (R =:= CR,     C =:= CC)
    ;   (R =:= CR - 1, C =:= CC)
    ;   (R =:= CR + 1, C =:= CC)
    ;   (R =:= CR,     C =:= CC - 1)
    ;   (R =:= CR,     C =:= CC - 1)  % BUG: Should be CC + 1
    ),
    !.
