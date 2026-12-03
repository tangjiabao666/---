"""Static code similarity detection engine for Python submissions.

Implements tokenization, normalization, k-gram window indexing with original
1-based line spans, and unmasked/template-masked Jaccard similarity scoring.
All processing is strictly static and uses only the Python 3.11 standard library.
"""

from __future__ import annotations

import ast
import io
import keyword
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

MAX_FILE_SIZE = 200 * 1024  # 200 KiB
MAX_EVIDENCE = 5

TokenKey: TypeAlias = tuple[str, str]
WindowKey: TypeAlias = tuple[TokenKey, ...]

_SKIP_TOKEN_TYPES = frozenset(
    {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
    }
)

_STRUCTURAL_TOKEN_NAMES = {
    tokenize.NEWLINE: "NEWLINE",
    tokenize.INDENT: "INDENT",
    tokenize.DEDENT: "DEDENT",
}


class InputError(Exception):
    """Structured error raised when a single input file cannot be prepared."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class Occurrence:
    """A single occurrence of a normalized k-gram window in a source file."""

    token_index: int
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Prepared:
    """Precomputed k-gram window index for a single Python source file."""

    k: int
    index: dict[WindowKey, tuple[Occurrence, ...]]
    path: Path | None = None


@dataclass(frozen=True)
class Evidence:
    """Matched 1-based inclusive line intervals on both sides for manual review."""

    left_lines: list[int]
    right_lines: list[int]


@dataclass(frozen=True)
class MethodResult:
    """Similarity result for either the unmasked or template-masked method."""

    status: str
    score: float | None
    left_features: int
    right_features: int
    shared_features: int
    evidence: list[Evidence]


@dataclass(frozen=True)
class PairComparison:
    """Comparison output containing both unmasked and template-masked results."""

    unmasked: MethodResult
    masked: MethodResult


@dataclass(frozen=True)
class _NormToken:
    key: TokenKey
    start_line: int
    end_line: int
    is_structural: bool


def _validate_positive_int(value: int, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be an integer >= 1, got {value!r}")


def _read_and_decode(path: Path) -> str:
    if path.suffix != ".py":
        raise InputError("not_python", f"Expected a .py file, got: {path.name}")

    try:
        if not path.is_file():
            raise InputError("unreadable", f"Path is not a regular file: {path}")
        with path.open("rb") as fh:
            raw = fh.read(MAX_FILE_SIZE + 1)
    except InputError:
        raise
    except OSError as exc:
        raise InputError("unreadable", f"Failed to read file: {exc}") from exc

    if len(raw) > MAX_FILE_SIZE:
        raise InputError(
            "too_large",
            f"File exceeds {MAX_FILE_SIZE} bytes (200 KiB) limit",
        )

    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    except (SyntaxError, LookupError) as exc:
        raise InputError(
            "invalid_encoding",
            f"Failed to detect source encoding: {exc}",
        ) from exc

    try:
        source = raw.decode(encoding, errors="strict")
    except (UnicodeDecodeError, LookupError) as exc:
        raise InputError(
            "invalid_encoding",
            f"Failed to decode source with {encoding}: {exc}",
        ) from exc

    return source.replace("\r\n", "\n").replace("\r", "\n")


def _tokenize_and_normalize(source: str, filename: str) -> list[_NormToken]:
    try:
        ast.parse(source, filename=filename)
    except (SyntaxError, ValueError) as exc:
        raise InputError("invalid_syntax", f"Invalid Python syntax: {exc}") from exc

    norm_tokens: list[_NormToken] = []
    try:
        token_stream = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in token_stream:
            tok_type = tok.type
            if tok_type in _SKIP_TOKEN_TYPES:
                continue

            if tok_type in _STRUCTURAL_TOKEN_NAMES:
                norm_tokens.append(
                    _NormToken(
                        key=(_STRUCTURAL_TOKEN_NAMES[tok_type], ""),
                        start_line=tok.start[0],
                        end_line=tok.end[0],
                        is_structural=True,
                    )
                )
                continue

            if tok_type == tokenize.NAME:
                if keyword.iskeyword(tok.string):
                    key = ("KW", tok.string)
                else:
                    key = ("ID", "")
            elif tok_type == tokenize.OP:
                key = ("OP", tok.string)
            elif tok_type == tokenize.NUMBER:
                key = ("NUM", "")
            elif tok_type == tokenize.STRING:
                key = ("STR", "")
            else:
                key = (tokenize.tok_name.get(tok_type, str(tok_type)), tok.string)

            norm_tokens.append(
                _NormToken(
                    key=key,
                    start_line=tok.start[0],
                    end_line=tok.end[0],
                    is_structural=False,
                )
            )
    except (tokenize.TokenError, IndentationError, SyntaxError) as exc:
        raise InputError("invalid_syntax", f"Tokenization failed: {exc}") from exc

    return norm_tokens


def _build_window_index(
    tokens: list[_NormToken],
    k: int,
) -> dict[WindowKey, tuple[Occurrence, ...]]:
    grouped: dict[WindowKey, list[Occurrence]] = {}
    limit = len(tokens) - k + 1
    if limit <= 0:
        return {}

    for idx in range(limit):
        window = tokens[idx : idx + k]
        non_structural = [tok for tok in window if not tok.is_structural]
        if not non_structural:
            continue

        start_line = min(tok.start_line for tok in non_structural)
        end_line = max(tok.end_line for tok in non_structural)
        window_key: WindowKey = tuple(tok.key for tok in window)
        grouped.setdefault(window_key, []).append(
            Occurrence(
                token_index=idx,
                start_line=start_line,
                end_line=end_line,
            )
        )

    return {key: tuple(occs) for key, occs in grouped.items()}


def prepare(path: Path, *, k: int = 5) -> Prepared:
    """Parse, normalize, and index a single Python file into k-gram windows.

    Args:
        path: Path to a .py source file.
        k: Sliding window length (>= 1).

    Returns:
        A Prepared object storing k and the window-to-occurrences index.

    Raises:
        ValueError: If k < 1.
        InputError: If the file fails validation, reading, decoding, or parsing.
    """
    _validate_positive_int(k, "k")
    file_path = Path(path)
    source = _read_and_decode(file_path)
    tokens = _tokenize_and_normalize(source, filename=str(file_path))
    index = _build_window_index(tokens, k)
    return Prepared(k=k, index=index, path=file_path)


def _evaluate_method(
    left_keys: set[WindowKey],
    right_keys: set[WindowKey],
    left_index: dict[WindowKey, tuple[Occurrence, ...]],
    right_index: dict[WindowKey, tuple[Occurrence, ...]],
    min_features: int,
) -> MethodResult:
    left_count = len(left_keys)
    right_count = len(right_keys)
    shared_keys = left_keys & right_keys
    shared_count = len(shared_keys)

    if left_count < min_features or right_count < min_features:
        return MethodResult(
            status="insufficient_features",
            score=None,
            left_features=left_count,
            right_features=right_count,
            shared_features=shared_count,
            evidence=[],
        )

    union_count = len(left_keys | right_keys)
    score = shared_count / union_count

    candidates: list[tuple[int, int, WindowKey, Occurrence, Occurrence]] = []
    for key in shared_keys:
        left_occ = min(left_index[key], key=lambda occ: occ.token_index)
        right_occ = min(right_index[key], key=lambda occ: occ.token_index)
        candidates.append(
            (left_occ.token_index, right_occ.token_index, key, left_occ, right_occ)
        )

    candidates.sort(key=lambda item: (item[0], item[1], item[2]))

    evidence: list[Evidence] = []
    seen_spans: set[tuple[int, int, int, int]] = set()
    for _, _, _, left_occ, right_occ in candidates:
        span = (
            left_occ.start_line,
            left_occ.end_line,
            right_occ.start_line,
            right_occ.end_line,
        )
        if span in seen_spans:
            continue
        seen_spans.add(span)
        evidence.append(
            Evidence(
                left_lines=[left_occ.start_line, left_occ.end_line],
                right_lines=[right_occ.start_line, right_occ.end_line],
            )
        )
        if len(evidence) >= MAX_EVIDENCE:
            break

    return MethodResult(
        status="ok",
        score=score,
        left_features=left_count,
        right_features=right_count,
        shared_features=shared_count,
        evidence=evidence,
    )


def compare(
    left: Prepared,
    right: Prepared,
    *,
    template: Prepared | None = None,
    min_features: int = 3,
) -> PairComparison:
    """Compare two Prepared files with both unmasked and template-masked methods.

    Args:
        left: Prepared representation of the left submission.
        right: Prepared representation of the right submission.
        template: Optional Prepared teacher template to subtract after windowing.
        min_features: Minimum distinct windows required on each side to score.

    Returns:
        PairComparison containing unmasked and masked MethodResult objects.

    Raises:
        ValueError: If k values do not match or min_features < 1.
    """
    _validate_positive_int(min_features, "min_features")
    if left.k != right.k:
        raise ValueError(
            f"Mismatched k values between left ({left.k}) and right ({right.k})"
        )
    if template is not None and template.k != left.k:
        raise ValueError(
            f"Mismatched k values between submissions ({left.k}) and template ({template.k})"
        )

    left_keys = set(left.index)
    right_keys = set(right.index)
    template_keys = set(template.index) if template is not None else set()

    unmasked = _evaluate_method(
        left_keys=left_keys,
        right_keys=right_keys,
        left_index=left.index,
        right_index=right.index,
        min_features=min_features,
    )

    if template is None:
        masked = unmasked
    else:
        masked = _evaluate_method(
            left_keys=left_keys - template_keys,
            right_keys=right_keys - template_keys,
            left_index=left.index,
            right_index=right.index,
            min_features=min_features,
        )

    return PairComparison(unmasked=unmasked, masked=masked)
