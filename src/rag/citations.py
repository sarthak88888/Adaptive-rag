"""Number sources for the prompt and turn the model's [n] markers into citations."""
import re

# Code is matched first and left alone, so `items[0]` is not mistaken for a citation.
_MARKER = re.compile(r"```.*?```|`[^`]*`|\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]", re.DOTALL)


def label(source: dict) -> str:
    if source.get("url"):
        published = f", published {source['published']}" if source.get("published") else ""
        return f"{source['name']} ({source['url']}{published})"
    return f"{source['name']}, page {source['page']}" if source.get("page") else source["name"]


def format_sources(sources: list[dict]) -> str:
    return "\n\n".join(f"[{i}] {label(s)}\n{s['text']}" for i, s in enumerate(sources, start=1))


def resolve(answer: str, sources: list[dict]) -> tuple[str, list[dict]]:
    """Renumber markers by first use, drop any that point to no source, list those cited."""
    order: list[int] = []

    def replace(match: re.Match) -> str:
        if match.group(1) is None:
            return match.group(0)
        out = ""
        for number in (int(n) for n in match.group(1).split(",")):
            if 1 <= number <= len(sources):
                if number not in order:
                    order.append(number)
                out += f"[{order.index(number) + 1}]"
        return out

    text = _MARKER.sub(replace, answer)
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text)  # tidy up after a dropped marker
    citations = [
        {
            "id": i,
            "source": sources[n - 1]["name"],
            "page": sources[n - 1].get("page"),
            "url": sources[n - 1].get("url"),
            "snippet": sources[n - 1]["text"][:400],
        }
        for i, n in enumerate(order, start=1)
    ]
    return text, citations
