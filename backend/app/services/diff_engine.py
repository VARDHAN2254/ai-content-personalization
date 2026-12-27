"""Pure deterministic block + inline text diff engine (zero LLM calls, zero raw HTML)."""

import difflib
import re
from dataclasses import dataclass
from typing import Literal

DiffChangeType = Literal["equal", "added", "removed", "modified"]
DiffOp = Literal["equal", "insert", "delete"]


@dataclass(frozen=True)
class DiffSegment:
    op: DiffOp
    text: str


@dataclass(frozen=True)
class DiffBlock:
    change_type: DiffChangeType
    base_text: str | None
    target_text: str | None
    segments: list[DiffSegment]


@dataclass(frozen=True)
class ComputedDiff:
    added_blocks: int
    removed_blocks: int
    modified_blocks: int
    blocks: list[DiffBlock]


def _split_blocks(markdown_text: str) -> list[str]:
    normalized = markdown_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    return [blk.strip() for blk in re.split(r"\n{2,}", normalized) if blk.strip()]


def _tokenize_words(text: str) -> list[str]:
    return re.findall(r"\S+|\s+", text)


def _inline_segments(base_text: str, target_text: str) -> list[DiffSegment]:
    matcher = difflib.SequenceMatcher(
        a=_tokenize_words(base_text), b=_tokenize_words(target_text), autojunk=False
    )
    segments: list[DiffSegment] = []
    a_tokens = _tokenize_words(base_text)
    b_tokens = _tokenize_words(target_text)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            segments.append(DiffSegment(op="equal", text="".join(a_tokens[i1:i2])))
        elif tag == "insert":
            segments.append(DiffSegment(op="insert", text="".join(b_tokens[j1:j2])))
        elif tag == "delete":
            segments.append(DiffSegment(op="delete", text="".join(a_tokens[i1:i2])))
        elif tag == "replace":
            segments.append(DiffSegment(op="delete", text="".join(a_tokens[i1:i2])))
            segments.append(DiffSegment(op="insert", text="".join(b_tokens[j1:j2])))
    return segments


def compute_text_diff(base_markdown: str, target_markdown: str) -> ComputedDiff:
    """Compute deterministic block-level + inline diff without executing or emitting HTML."""
    base_blocks = _split_blocks(base_markdown)
    target_blocks = _split_blocks(target_markdown)
    matcher = difflib.SequenceMatcher(a=base_blocks, b=target_blocks, autojunk=False)

    blocks: list[DiffBlock] = []
    added = 0
    removed = 0
    modified = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for blk in base_blocks[i1:i2]:
                blocks.append(
                    DiffBlock(
                        change_type="equal",
                        base_text=blk,
                        target_text=blk,
                        segments=[DiffSegment(op="equal", text=blk)],
                    )
                )
        elif tag == "insert":
            for blk in target_blocks[j1:j2]:
                added += 1
                blocks.append(
                    DiffBlock(
                        change_type="added",
                        base_text=None,
                        target_text=blk,
                        segments=[DiffSegment(op="insert", text=blk)],
                    )
                )
        elif tag == "delete":
            for blk in base_blocks[i1:i2]:
                removed += 1
                blocks.append(
                    DiffBlock(
                        change_type="removed",
                        base_text=blk,
                        target_text=None,
                        segments=[DiffSegment(op="delete", text=blk)],
                    )
                )
        elif tag == "replace":
            left = base_blocks[i1:i2]
            right = target_blocks[j1:j2]
            pair_count = min(len(left), len(right))
            for k in range(pair_count):
                modified += 1
                blocks.append(
                    DiffBlock(
                        change_type="modified",
                        base_text=left[k],
                        target_text=right[k],
                        segments=_inline_segments(left[k], right[k]),
                    )
                )
            for blk in left[pair_count:]:
                removed += 1
                blocks.append(
                    DiffBlock(
                        change_type="removed",
                        base_text=blk,
                        target_text=None,
                        segments=[DiffSegment(op="delete", text=blk)],
                    )
                )
            for blk in right[pair_count:]:
                added += 1
                blocks.append(
                    DiffBlock(
                        change_type="added",
                        base_text=None,
                        target_text=blk,
                        segments=[DiffSegment(op="insert", text=blk)],
                    )
                )

    return ComputedDiff(
        added_blocks=added,
        removed_blocks=removed,
        modified_blocks=modified,
        blocks=blocks,
    )
