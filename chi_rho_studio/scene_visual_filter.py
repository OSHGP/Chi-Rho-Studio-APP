"""Shared typed-search and exact-keyword matching for scene visuals."""


def scene_visual_matches_filter(visual: dict, query: str, *, exact: bool = False) -> bool:
    requested = [part.strip().casefold() for part in str(query or '').split(',') if part.strip()]
    if not requested:
        return True
    keywords = [str(value).strip().casefold() for value in visual.get('keywords', []) if str(value).strip()]
    if exact:
        return any(token == keyword for token in requested for keyword in keywords)
    fields = keywords + [str(visual.get(key) or '').casefold() for key in ('title', 'name', 'description')]
    return any(token in field for token in requested for field in fields)
