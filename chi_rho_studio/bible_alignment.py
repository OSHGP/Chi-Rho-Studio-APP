"""Ordered Parallel Bible display groups on shared book and chapter coordinates."""

from collections import defaultdict, deque
from itertools import pairwise

from .bible_selection import verse_coverage, verse_identity


def _coordinates(row):
    if not isinstance(row, dict):
        return None, []
    anchor = row.get("verse")
    chapter = row.get("chapter")
    if type(anchor) is not int or type(chapter) is not int:
        return None, []
    return chapter, verse_coverage(str(row.get("verse_label") or ""), anchor)


def overlaps(left, right):
    return any(low <= end and start <= high for low, high in left for start, end in right)


def shared_coverage(primary, secondary):
    chapters = defaultdict(list)
    for row in secondary:
        chapter, spans = _coordinates(row)
        chapters[chapter].extend(spans)
    return any(overlaps(spans, chapters[chapter])
               for chapter, spans in map(_coordinates, primary))


def _exact_key(row):
    identity = verse_identity(row)
    return (*identity, row["verse"]) if identity is not None and type(row.get("verse")) is int else None


def _finish_order(edges):
    """Depth-first postorder without a recursion limit on long selections."""
    seen = set()
    for root in edges:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(edges[root]))]
        while stack:
            node, neighbors = stack[-1]
            neighbor = next(neighbors, None)
            if neighbor is None:
                stack.pop()
                yield node
            elif neighbor not in seen:
                seen.add(neighbor)
                stack.append((neighbor, iter(edges[neighbor])))


def _ordered_groups(primary, secondary):
    # Every adjacent pair in a lane imposes a before/after constraint.
    # A cycle means the links cross, or a group surrounds other records.
    # Merge just the strongly connected groups so neither lane is reordered.
    components = dict.fromkeys(primary + secondary)
    forwards = {root: [] for root in components}
    backwards = {root: [] for root in components}
    for lane in (primary, secondary):
        for left, right in pairwise(lane):
            if left != right:
                forwards[left].append(right)
                backwards[right].append(left)
    ordered = []
    assigned = {}
    for root in reversed(list(_finish_order(forwards))):
        if root in assigned:
            continue
        index = len(ordered)
        ordered.append({"primary": [], "secondary": []})
        stack = [root]
        assigned[root] = index
        while stack:
            for previous in backwards[stack.pop()]:
                if previous not in assigned:
                    assigned[previous] = index
                    stack.append(previous)
    for name, lane in (("primary", primary), ("secondary", secondary)):
        for index, root in enumerate(lane):
            ordered[assigned[root]][name].append(index)
    return ordered


def _lane_reference(rows, indices):
    passages = []
    coordinates = None
    for index in indices:
        row = rows[index]
        current = (row.get("book_name", ""), row.get("chapter"))
        label = str(row.get("verse_label") or row.get("verse", ""))
        if len(indices) > 1 and "," in label:
            label = f"[{label}]"
        if current != coordinates:
            passages.append(f"{current[0]} {current[1]}:{label}".strip())
            coordinates = current
        else:
            passages[-1] += f", {label}"
    return " · ".join(passages)


def align_bible_rows(primary: list[dict], secondary: list[dict]) -> list[dict]:
    """Return display groups containing each record once, in each lane's source order."""
    offset = len(primary)
    parents = list(range(offset + len(secondary)))

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def join(left, right):
        parents[root(right)] = root(left)

    secondary_keys = {_exact_key(row): index for index, row in enumerate(secondary, offset)}
    exact_primary, exact_secondary = set(), set()
    for index, row in enumerate(primary):
        key = _exact_key(row)
        match = secondary_keys.get(key) if key is not None else None
        if match is not None:
            join(index, match)
            exact_primary.add(index)
            exact_secondary.add(match)

    lanes = []
    for rows, start in ((primary, 0), (secondary, offset)):
        by_chapter = defaultdict(list)
        for index, row in enumerate(rows, start):
            chapter, coverage = _coordinates(row)
            if coverage:
                by_chapter[chapter].append((index, coverage))
        lanes.append(by_chapter)

    # Unmatched coverage may connect several records (one bridge, several split
    # records, or overlapping bridges). Exact matches stay preferred.
    left, right = lanes
    linked = set()
    for chapter, rows in left.items():
        remaining = [(index, spans) for index, spans in right[chapter] if index not in exact_secondary]
        for index, spans in rows:
            if index not in exact_primary:
                for other, other_spans in remaining:
                    if overlaps(spans, other_spans):
                        join(index, other)
                        linked.update((index, other))

    # A leftover split record can share its one exact counterpart's group.
    # If distinct exact matches are possible, keep it visible on its own.
    for own, opposite, exact_own, exact_other in (
        (left, right, exact_primary, exact_secondary),
        (right, left, exact_secondary, exact_primary),
    ):
        for chapter, rows in own.items():
            exact = [(index, spans) for index, spans in opposite[chapter] if index in exact_other]
            if exact:
                for index, spans in rows:
                    if index not in exact_own and index not in linked:
                        matches = {root(other) for other, other_spans in exact if overlaps(spans, other_spans)}
                        if len(matches) == 1:
                            join(matches.pop(), index)

    groups = _ordered_groups(
        [root(index) for index in range(offset)],
        [root(index) for index in range(offset, len(parents))],
    )
    for group in groups:
        group["reference"] = " • ".join(filter(None, (
            _lane_reference(primary, group["primary"]), _lane_reference(secondary, group["secondary"]),
        )))
    return groups


def group_for_record(groups, lane, index):
    return next((position for position, group in enumerate(groups) if index in group[lane]), None)


def active_alignment(snapshot):
    groups = snapshot.get("parallel_groups") if snapshot.get("parallel_enabled") else None
    if not groups:
        return [], 0
    index = min(max(0, snapshot.get("parallel_focus_index", 0)), len(groups) - 1)
    return groups, index


def secondary_focus_identity(snapshot, groups, index):
    """Identify a secondary-only focus without borrowing a primary label."""
    if not groups or groups[index]["primary"]:
        return None
    row = snapshot["parallel_verses"][groups[index]["secondary"][0]]
    identity = verse_identity(row)
    return (snapshot["parallel_translation"], *identity) if identity is not None else None
