"""Extract sample tests from a markdown statement."""
import re

_BLOCK = re.compile(r"```[a-z]*\n(.*?)```", re.S)


def extract(statement: str):
    """Return list of (input, output). Relies on '**Ввод**' / '**Вывод**' (or Input/Output) labels."""
    pairs = []
    parts = re.split(r"###\s*(?:Пример|Example)[^\n]*\n", statement)
    for part in parts[1:]:
        blocks = _BLOCK.findall(part)
        if len(blocks) >= 2:
            pairs.append((blocks[0], blocks[1]))
    return pairs
