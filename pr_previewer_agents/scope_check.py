"""Deterministic scope check applied to each reviewer's report after the model answers.

The skills say what each reviewer must not report, but the model does not
reliably follow them. Here a finding is kept only if the code it points at
really contains that kind of problem, judged from the diff (plus the full files,
when available) and the finding's
structured fields (category, file, lines). No finding text is read, each
reviewer's report is checked on its own, and a removed finding is returned with
the reason, never dropped silently.

When the diff does not show the surrounding code completely (or it is not
Python), nothing can be proved, so the finding is kept.
"""

import ast
from dataclasses import dataclass

from .static_analysis import FileView, python_files_in_diff

NOT_ASYNC = "A blocking call is in scope only inside an async function."
NO_REPEATED_WORK = "No loop at the cited lines, so there is no growing cost."
MUTABLE_DEFAULT = "A mutable default argument is the code quality reviewer's job."
NO_UNTRUSTED_INPUT = "No untrusted input source or dangerous operation is visible in this code."
ERROR_STYLE = "How errors are handled is the code quality reviewer's job unless a security check fails silently."
PART_OF_DUPLICATION = "A value inside duplicated code belongs to the duplication finding."
NOT_A_MAGIC_VALUE = "No unexplained number used in a calculation or threshold at the cited lines."
NO_ERROR_HANDLER = "No code here catches or discards an error."
NO_DESIGN_FACT = "The function is short, with no hidden side effect or long parameter list."
NO_CONCRETE_PROBLEM = "No dead code, magic value, error handler, or design problem at the cited lines."

SECURITY_CHECK_WORDS = ("verify", "auth", "permission", "signature", "token", "password", "login", "crypt")
ROUTE_DECORATORS = {"route", "get", "post", "put", "patch", "delete", "websocket", "api_view"}
GROWING_METHODS = {"append", "add", "update", "extend", "insert", "setdefault", "pop", "remove", "clear"}
LOOPS = (ast.For, ast.AsyncFor, ast.While, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _touches(node: ast.AST, start: int, end: int) -> bool:
    return getattr(node, "lineno", None) is not None and node.lineno <= end and start <= node.end_lineno


def _dotted(node: ast.AST) -> str:
    """'os.system' for a call target such as os.system; '' when it is not a plain name."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


@dataclass
class Code:
    """The code a finding cites, with every enclosing top-level statement fully visible."""

    view: FileView
    start: int
    end: int
    statements: list[ast.stmt]

    def nodes(self):
        return (node for statement in self.statements for node in ast.walk(statement))

    def cited(self, kinds) -> list:
        return [n for n in self.nodes() if isinstance(n, kinds) and _touches(n, self.start, self.end)]

    # --- facts about the code ---

    def functions(self) -> list:
        return self.cited(FUNCTIONS)

    def inside_loop(self) -> bool:
        return bool(self.cited(LOOPS))

    def handles_errors(self) -> bool:
        if any(t.handlers for t in self.cited(ast.Try)):
            return True
        return any(
            _dotted(item.context_expr.func).endswith("suppress")
            for node in self.cited((ast.With, ast.AsyncWith))
            for item in node.items
            if isinstance(item.context_expr, ast.Call)
        )

    def business_number(self) -> bool:
        """A number used in arithmetic or as a threshold, outside tests."""
        if any(part.startswith("test") for part in self.view.path.split("/")):
            return False

        def number(node, fraction_only=False) -> bool:
            if isinstance(node, ast.UnaryOp):
                node = node.operand
            if not isinstance(node, ast.Constant) or type(node.value) not in (int, float):
                return False
            return isinstance(node.value, float) and not node.value.is_integer() if fraction_only \
                else node.value not in (0, 1)

        repetition = (ast.List, ast.Tuple, ast.JoinedStr)  # [0] * 9 builds a structure, it computes nothing
        for node in self.cited((ast.BinOp, ast.AugAssign, ast.Compare, ast.Call)):
            if isinstance(node, ast.BinOp):
                sides = (node.left, node.right)
                text = any(isinstance(s, ast.Constant) and isinstance(s.value, str) for s in sides)
                if not text and not any(isinstance(s, repetition) for s in sides) and any(map(number, sides)):
                    return True
            elif isinstance(node, ast.AugAssign):
                if number(node.value):
                    return True
            elif isinstance(node, ast.Compare):
                ordering = all(isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for op in node.ops)
                if ordering and any(map(number, [node.left, *node.comparators])):
                    return True
            elif any(number(arg, fraction_only=True) for arg in node.args):  # apply_rate(x, 0.0275)
                return True
        return False

    def dead_code(self) -> bool:
        if any(self.view.lines.get(n, "").strip().startswith("#") for n in range(self.start, self.end + 1)):
            return True
        for function in self.functions():
            names = [n for n in ast.walk(function) if isinstance(n, ast.Name)]
            read = {n.id for n in names if not isinstance(n.ctx, ast.Store)}
            read |= {name for n in ast.walk(function) if isinstance(n, (ast.Global, ast.Nonlocal)) for name in n.names}
            if any(isinstance(n.ctx, ast.Store) and n.id not in read and _touches(n, self.start, self.end) for n in names):
                return True
        for node in self.cited(FUNCTIONS):  # a private helper nothing in the file uses
            used = any(isinstance(n, ast.Name) and n.id == node.name for n in self.nodes())
            if node.name.startswith("_") and not node.name.startswith("__") and not used:
                return True
        for node in self.nodes():  # statements after return or raise
            body = getattr(node, "body", None)
            if isinstance(body, list):
                for first, second in zip(body, body[1:]):
                    if isinstance(first, (ast.Return, ast.Raise)) and _touches(second, self.start, self.end):
                        return True
        return False

    def design_problem(self) -> bool:
        """A size, parameter, or side-effect fact about a cited function."""
        for function in self.functions():
            args = function.args
            params = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs) if a.arg not in ("self", "cls")]
            if function.end_lineno - function.lineno >= 8 or len(params) > 4:
                return True
            if _mutable_defaults(function) or any(isinstance(n, (ast.Global, ast.Nonlocal)) for n in ast.walk(function)):
                return True
            if _changes(function, set(params)) or _depth(function) >= 4:
                return True
        return False

    def untrusted_input_or_sink(self) -> bool:
        scope = self.functions() or self.statements
        for node in (n for root in scope for n in ast.walk(root)):
            if isinstance(node, ast.Attribute) and (_dotted(node).startswith("request.") or _dotted(node) == "sys.argv"):
                return True
            if isinstance(node, FUNCTIONS):
                for decorator in node.decorator_list:
                    target = decorator.func if isinstance(decorator, ast.Call) else decorator
                    if isinstance(target, ast.Attribute) and target.attr in ROUTE_DECORATORS:
                        return True
            if isinstance(node, ast.Call) and _dangerous(node):
                return True
        return False

    def only_error_handling(self) -> bool:
        """The cited lines are an except block around code with no security check."""
        for attempt in (n for n in self.nodes() if isinstance(n, ast.Try)):
            for handler in attempt.handlers:
                if handler.lineno <= self.start and self.end <= handler.end_lineno:
                    names = " ".join(
                        _dotted(n.func).lower() for s in attempt.body for n in ast.walk(s) if isinstance(n, ast.Call)
                    )
                    return not any(word in names for word in SECURITY_CHECK_WORDS)
        return False


def _mutable_defaults(function) -> set[str]:
    args = function.args
    positional = [*args.posonlyargs, *args.args]
    pairs = list(zip(positional[len(positional) - len(args.defaults):], args.defaults))
    pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None]
    return {a.arg for a, d in pairs if isinstance(d, (ast.List, ast.Dict, ast.Set))}


def _changes(function, names: set[str]) -> bool:
    """Whether the function writes into one of these names (attribute, item, or growing method)."""
    for node in ast.walk(function):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, (ast.Attribute, ast.Subscript)) and _dotted_root(t) in names for t in targets):
                return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in GROWING_METHODS and _dotted(node.func.value) in names:
                return True
    return False


def _dotted_root(node: ast.AST) -> str:
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


def _depth(node: ast.AST) -> int:
    nested = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith)
    return max((isinstance(c, nested) + _depth(c) for c in ast.iter_child_nodes(node)), default=0)


def _dangerous(call: ast.Call) -> bool:
    """Operations that are risky whatever their input's origin."""
    name = _dotted(call.func)
    if name in ("eval", "exec", "input", "os.system", "os.popen", "yaml.load", "marshal.loads"):
        return True
    if name.startswith(("pickle.load", "jsonpickle.decode")):
        return True
    if name.startswith("subprocess.") and any(
        k.arg == "shell" and getattr(k.value, "value", False) is True for k in call.keywords
    ):
        return True
    if name.endswith(".execute") and call.args:  # SQL assembled from strings
        return isinstance(call.args[0], (ast.JoinedStr, ast.BinOp, ast.Name))
    return False


def _read(view: FileView | None, start: int | None, end: int | None) -> Code | None:
    if view is None or start is None:
        return None
    end = end if end is not None else start
    try:
        tree = ast.parse(view.source())
    except SyntaxError:
        return None
    statements = [s for s in tree.body if _touches(s, start, end)]
    # Every line of those statements must be in the diff; otherwise unseen code
    # (an "async def" header, an input source) could change the answer.
    if not statements or any(
        line not in view.lines for s in statements for line in range(s.lineno, s.end_lineno + 1)
    ):
        return None
    return Code(view, start, end, statements)


# --- one rule set per reviewer: return a reason to remove, or None to keep ----


def _security(category: str, code: Code, duplications: list) -> str | None:
    if category in ("unsafe_input", "other_security") and code.only_error_handling():
        return ERROR_STYLE
    if category == "unsafe_input" and not code.untrusted_input_or_sink():
        return NO_UNTRUSTED_INPUT
    return None


def _performance(category: str, code: Code, duplications: list) -> str | None:
    if category == "blocking_call" and not code.cited(ast.AsyncFunctionDef):
        return NOT_ASYNC
    if category == "other_performance" and not code.inside_loop():
        return NO_REPEATED_WORK
    if category == "unbounded_memory":
        for function in code.functions():
            defaults = _mutable_defaults(function)
            if defaults and (code.start <= function.lineno <= code.end or _changes(function, defaults)):
                return MUTABLE_DEFAULT
    return None


def _code_quality(category: str, code: Code, duplications: list) -> str | None:
    duplicated = any(d.file == code.view.path and d.start_line is not None
                     and d.start_line <= code.start and code.end <= (d.end_line or d.start_line)
                     for d in duplications)
    magic = code.business_number() and not duplicated
    if category == "magic_value" and not magic:
        return PART_OF_DUPLICATION if duplicated else NOT_A_MAGIC_VALUE
    if category == "error_handling" and not code.handles_errors():
        return NO_ERROR_HANDLER
    if category == "design" and code.functions() and not code.design_problem():
        return NO_DESIGN_FACT
    if category == "maintainability" and not (magic or code.dead_code() or code.handles_errors() or code.design_problem()):
        return PART_OF_DUPLICATION if duplicated else NO_CONCRETE_PROBLEM
    return None


RULES = {"security": _security, "performance": _performance, "code_quality": _code_quality}


def split_out_of_scope(
    name: str, findings: list, diff: str, sources: dict[str, str] | None = None
) -> tuple[list, list[tuple[object, str]]]:
    """Return (findings to keep, [(removed finding, reason)]) for one reviewer."""
    views = {view.path: view for view in python_files_in_diff(diff, sources)}
    duplications = [f for f in findings if f.category == "duplication"]
    kept, removed = [], []
    for finding in findings:
        view = views.get(finding.file.removeprefix("b/"))
        code = _read(view, finding.start_line, finding.end_line)
        reason = RULES[name](str(finding.category), code, duplications) if code else None
        if reason:
            removed.append((finding, reason))
        else:
            kept.append(finding)
    return kept, removed
