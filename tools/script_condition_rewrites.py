from __future__ import annotations

import re


COMPARE_FN_PATTERN = r"(?:cmp|ucmp|icmp|pcmp|fcmp)"
COMPARE_ARG_PATTERN = r"[^,()]+?(?:\([^()]*\)[^,()]*)*"
SIMPLE_EXPR_PATTERN = r"[A-Za-z_]\w*(?:\([^()]*\))?"


NEGATED_BOOL_COMPARE_RE = re.compile(
    rf"!\(\s*bool\(\s*(?P<op>{COMPARE_FN_PATTERN})\(\s*(?P<lhs>{COMPARE_ARG_PATTERN})\s*,\s*(?P<rhs>{COMPARE_ARG_PATTERN})\s*\)\s*\)\s*\)"
)
BOOL_COMPARE_RE = re.compile(
    rf"(?<![!\w])bool\(\s*(?P<op>{COMPARE_FN_PATTERN})\(\s*(?P<lhs>{COMPARE_ARG_PATTERN})\s*,\s*(?P<rhs>{COMPARE_ARG_PATTERN})\s*\)\s*\)"
)
NEGATED_COMPARE_RE = re.compile(
    rf"!\(\s*(?P<op>{COMPARE_FN_PATTERN})\(\s*(?P<lhs>{COMPARE_ARG_PATTERN})\s*,\s*(?P<rhs>{COMPARE_ARG_PATTERN})\s*\)\s*\)"
)
NEGATED_BOOL_CMP_LITERAL_RE = re.compile(
    rf"!\(\s*cmp\(\s*bool\(\s*(?P<expr>{SIMPLE_EXPR_PATTERN})\s*\)\s*,\s*bool\(\s*(?P<lit>[01])\s*\)\s*\)\s*\)"
)
BOOL_EXPR_EQ_BOOL_LITERAL_RE = re.compile(
    rf"bool\(\s*(?P<expr>{SIMPLE_EXPR_PATTERN})\s*\)\s*==\s*bool\(\s*(?P<lit>[01])\s*\)"
)
BOOL_EXPR_NE_BOOL_LITERAL_RE = re.compile(
    rf"bool\(\s*(?P<expr>{SIMPLE_EXPR_PATTERN})\s*\)\s*!=\s*bool\(\s*(?P<lit>[01])\s*\)"
)
EXPR_EQ_BOOL_LITERAL_RE = re.compile(
    rf"(?<!bool\()(?P<expr>{SIMPLE_EXPR_PATTERN})\s*==\s*bool\(\s*(?P<lit>[01])\s*\)"
)
EXPR_NE_BOOL_LITERAL_RE = re.compile(
    rf"(?<!bool\()(?P<expr>{SIMPLE_EXPR_PATTERN})\s*!=\s*bool\(\s*(?P<lit>[01])\s*\)"
)


def negate_expr(expr: str) -> str:
    normalized = expr.strip()
    if re.fullmatch(r"[A-Za-z_]\w*(?:\([^()]*\))?", normalized):
        return f"!{normalized}"
    return f"!({normalized})"


def truthy_expr_for_literal(expr: str, literal: str, *, negate: bool = False) -> str:
    normalized = expr.strip()
    if literal == "1":
        return negate_expr(normalized) if negate else normalized
    return normalized if negate else negate_expr(normalized)


def rewrite_script_bool_condition_text(text: str) -> tuple[str, dict[str, int]]:
    stats = {
        "bool_compare_negated_rewrites": 0,
        "bool_compare_rewrites": 0,
        "compare_negated_rewrites": 0,
        "negated_cmp_bool_literal_rewrites": 0,
        "bool_expr_eq_literal_rewrites": 0,
        "bool_expr_ne_literal_rewrites": 0,
        "expr_eq_bool_literal_rewrites": 0,
        "expr_ne_bool_literal_rewrites": 0,
    }

    def replace_negated_bool_compare(match: re.Match[str]) -> str:
        stats["bool_compare_negated_rewrites"] += 1
        return f"{match.group('lhs').strip()} == {match.group('rhs').strip()}"

    def replace_bool_compare(match: re.Match[str]) -> str:
        stats["bool_compare_rewrites"] += 1
        return f"{match.group('lhs').strip()} != {match.group('rhs').strip()}"

    def replace_negated_compare(match: re.Match[str]) -> str:
        stats["compare_negated_rewrites"] += 1
        return f"{match.group('lhs').strip()} == {match.group('rhs').strip()}"

    def replace_negated_cmp_bool_literal(match: re.Match[str]) -> str:
        stats["negated_cmp_bool_literal_rewrites"] += 1
        return truthy_expr_for_literal(match.group("expr"), match.group("lit"))

    def replace_bool_expr_eq_literal(match: re.Match[str]) -> str:
        stats["bool_expr_eq_literal_rewrites"] += 1
        return truthy_expr_for_literal(match.group("expr"), match.group("lit"))

    def replace_bool_expr_ne_literal(match: re.Match[str]) -> str:
        stats["bool_expr_ne_literal_rewrites"] += 1
        return truthy_expr_for_literal(match.group("expr"), match.group("lit"), negate=True)

    def replace_expr_eq_literal(match: re.Match[str]) -> str:
        stats["expr_eq_bool_literal_rewrites"] += 1
        return truthy_expr_for_literal(match.group("expr"), match.group("lit"))

    def replace_expr_ne_literal(match: re.Match[str]) -> str:
        stats["expr_ne_bool_literal_rewrites"] += 1
        return truthy_expr_for_literal(match.group("expr"), match.group("lit"), negate=True)

    rewritten = text
    rewritten = NEGATED_BOOL_COMPARE_RE.sub(replace_negated_bool_compare, rewritten)
    rewritten = BOOL_COMPARE_RE.sub(replace_bool_compare, rewritten)
    rewritten = NEGATED_COMPARE_RE.sub(replace_negated_compare, rewritten)
    rewritten = NEGATED_BOOL_CMP_LITERAL_RE.sub(replace_negated_cmp_bool_literal, rewritten)
    rewritten = BOOL_EXPR_EQ_BOOL_LITERAL_RE.sub(replace_bool_expr_eq_literal, rewritten)
    rewritten = BOOL_EXPR_NE_BOOL_LITERAL_RE.sub(replace_bool_expr_ne_literal, rewritten)
    rewritten = EXPR_EQ_BOOL_LITERAL_RE.sub(replace_expr_eq_literal, rewritten)
    rewritten = EXPR_NE_BOOL_LITERAL_RE.sub(replace_expr_ne_literal, rewritten)
    stats["script_bool_condition_rewrites"] = sum(stats.values())
    return rewritten, stats
