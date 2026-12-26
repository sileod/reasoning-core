"""Parse untrusted math text (model answers) with sympy, without letting it run Python.

`sympify` and `parse_expr` end in `eval`. Filtering the text is not enough: Python normalises identifiers, so
fullwidth letters reach ASCII attributes. The check here is on the syntax tree of the code sympy would evaluate.
"""
import ast

import sympy
from sympy.parsing.sympy_parser import convert_xor, parse_expr, standard_transformations, stringify_expr

SYMPIFY_TRANSFORMS = standard_transformations + (convert_xor,)  # what sympy.sympify applies to a string
_GLOBALS = {c.__name__: c for c in (sympy.Symbol, sympy.Function, sympy.Integer, sympy.Float, sympy.Rational,
                                    sympy.Add, sympy.Mul, sympy.Pow)}
_NODES = (ast.Expression, ast.Load, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
          ast.UnaryOp, ast.UAdd, ast.USub)


def _check(tree, names):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            ok = node.id in names
        elif isinstance(node, ast.Call):
            ok = isinstance(node.func, ast.Name) and not node.keywords
        elif isinstance(node, ast.Subscript):
            ok = isinstance(node.value, ast.Name)
        elif isinstance(node, ast.Constant):
            ok = type(node.value) in (int, float, str)
        else:
            ok = isinstance(node, _NODES)
        if not ok:
            raise ValueError(f"{type(node).__name__} is not allowed in a math answer")


def safe_parse_expr(text, names=None, transformations=SYMPIFY_TRANSFORMS, evaluate=True):
    """Arithmetic over numbers, `names` (symbols, functions, indexed bases) and free symbols; else ValueError.

    Other sympy functions are rejected unless listed in `names`. Syntax errors propagate from sympy.
    """
    text, names = str(text).replace("\n", ""), dict(names or {})
    if "'" in text or '"' in text:  # sympy functions sympify string arguments, which would evaluate them
        raise ValueError("quotes are not allowed in a math answer")
    scope = {**_GLOBALS, "__builtins__": {}}
    code = stringify_expr(text, dict(names), dict(scope), transformations)
    _check(ast.parse(code.strip(), mode="eval"), _GLOBALS.keys() | names.keys())
    return parse_expr(text, local_dict=names, global_dict=scope, transformations=transformations, evaluate=evaluate)
