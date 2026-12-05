"""Mathematical expression detection, LaTeX conversion, and optional SymPy consistency warnings.

IMPORTANT: Never silently rewrite, simplify, or correct a teacher's mathematical work.
SymPy runs solely to attach an optional diagnostic warning when an apparent inconsistency is found.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

import sympy as sp
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

TRANSFORMS = standard_transformations + (implicit_multiplication_application,)

MATH_HINT_RE = re.compile(
    r"(=|!=|<=|>=|<|>|\+|\-|\*|/|\\frac|\\sqrt|√|\^|\u00b2|\u00b3|∫|∑|π|θ|α|β|Δ|lim|sin|cos|tan|log|dx|dy)"
)

SUPERSCRIPT_MAP = str.maketrans({"²": "^2", "³": "^3", "¹": "^1", "⁰": "^0"})


@dataclass
class MathAnalysisResult:
    is_math: bool
    latex: Optional[str]
    sympy_valid: Optional[bool]
    sympy_warning: Optional[str]


def detect_math_content(text: str) -> bool:
    """Heuristically determine whether a text line contains mathematical expressions or equations."""
    if not text:
        return False
    if MATH_HINT_RE.search(text):
        return True
    # Fractions or variable equations like 2x + 5 = 15
    if re.search(r"\b\d+[a-zA-Z]\b", text) or re.search(r"[a-zA-Z]\s*=", text):
        return True
    return False


def text_to_latex(text: str) -> str:
    """Convert raw recognized mathematical text into clean KaTeX-compatible LaTeX without altering steps."""
    s = text.strip().translate(SUPERSCRIPT_MAP)
    if not s:
        return ""

    # Normalize Unicode math symbols
    replacements = [
        ("−", "-"),
        ("×", r"\times "),
        ("÷", r"\div "),
        ("·", r"\cdot "),
        ("≤", r"\le "),
        ("≥", r"\ge "),
        ("≠", r"\neq "),
        ("≈", r"\approx "),
        ("→", r"\rightarrow "),
        ("⇒", r"\Rightarrow "),
        ("∫", r"\int "),
        ("∑", r"\sum "),
        ("π", r"\pi "),
        ("θ", r"\theta "),
        ("α", r"\alpha "),
        ("β", r"\beta "),
        ("γ", r"\gamma "),
        ("Δ", r"\Delta "),
        ("∞", r"\infty "),
        ("±", r"\pm "),
    ]
    for old, new in replacements:
        s = s.replace(old, new)

    # Convert simple sqrt(expr) or √expr -> \sqrt{expr}
    s = re.sub(r"√\s*\(([^)]+)\)", r"\\sqrt{\1}", s)
    s = re.sub(r"√\s*([A-Za-z0-9]+)", r"\\sqrt{\1}", s)
    s = re.sub(r"\bsqrt\s*\(([^)]+)\)", r"\\sqrt{\1}", s)

    # Convert simple fractions like 10/2 or a/b -> \frac{10}{2} when isolated
    s = re.sub(
        r"(?<![A-Za-z0-9_\\])([A-Za-z0-9]+)\s*/\s*([A-Za-z0-9]+)(?![A-Za-z0-9_])",
        r"\\frac{\1}{\2}",
        s,
    )

    # Preserve multi-digit exponents nicely: x^10 -> x^{10}
    s = re.sub(r"\^([A-Za-z0-9]{2,})", r"^{\1}", s)
    return s.strip()


def _parse_equation_sides(raw_eq: str) -> Optional[sp.Eq]:
    cleaned = raw_eq.strip().translate(SUPERSCRIPT_MAP)
    cleaned = cleaned.replace("−", "-").replace("×", "*").replace("÷", "/")
    cleaned = re.sub(r"^(?:Step\s*\d+[:.)\-]?\s*)", "", cleaned, flags=re.IGNORECASE)
    if "=" not in cleaned:
        return None
    parts = cleaned.split("=")
    if len(parts) != 2:
        return None
    lhs_s, rhs_s = parts[0].strip(), parts[1].strip()
    if not lhs_s or not rhs_s:
        return None
    try:
        lhs = parse_expr(lhs_s, transformations=TRANSFORMS)
        rhs = parse_expr(rhs_s, transformations=TRANSFORMS)
        return sp.Eq(lhs, rhs)
    except Exception:
        return None


def analyze_math_line(text: str) -> MathAnalysisResult:
    """Convert recognized math text to LaTeX and optionally validate standalone numeric identities."""
    is_math = detect_math_content(text)
    if not is_math:
        return MathAnalysisResult(is_math=False, latex=None, sympy_valid=None, sympy_warning=None)

    latex = text_to_latex(text)
    eq = _parse_equation_sides(text)
    if eq is not None and not eq.free_symbols:
        try:
            diff = sp.simplify(eq.lhs - eq.rhs)
            if diff == 0:
                return MathAnalysisResult(is_math=True, latex=latex, sympy_valid=True, sympy_warning=None)
            return MathAnalysisResult(
                is_math=True,
                latex=latex,
                sympy_valid=False,
                sympy_warning=f"Optional check: LHS and RHS evaluate differently ({sp.simplify(eq.lhs)} vs {sp.simplify(eq.rhs)}). Original teacher content preserved.",
            )
        except Exception:
            pass

    return MathAnalysisResult(is_math=True, latex=latex, sympy_valid=None, sympy_warning=None)


def check_step_sequence_consistency(equation_texts: List[str]) -> List[Optional[str]]:
    """
    Check consecutive algebraic equation steps with SymPy.
    Returns a warning list aligned with equation_texts; never modifies the source steps.
    """
    warnings: List[Optional[str]] = [None] * len(equation_texts)
    parsed = [_parse_equation_sides(t) for t in equation_texts]
    for idx in range(1, len(parsed)):
        prev_eq = parsed[idx - 1]
        curr_eq = parsed[idx]
        if prev_eq is None or curr_eq is None:
            continue
        common_syms = prev_eq.free_symbols.intersection(curr_eq.free_symbols)
        if len(common_syms) == 1:
            sym = next(iter(common_syms))
            try:
                sol_prev = sp.solve(prev_eq, sym)
                sol_curr = sp.solve(curr_eq, sym)
                if sol_prev and sol_curr and set(sol_prev) != set(sol_curr):
                    warnings[idx] = (
                        f"Optional SymPy check: solution set shifted from {sol_prev} to {sol_curr}. "
                        "Teacher's exact written step has been preserved."
                    )
            except Exception:
                continue
    return warnings
