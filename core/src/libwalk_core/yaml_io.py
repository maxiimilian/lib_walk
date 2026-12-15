"""YAML for the hand-kept lists (data/curated/topic_tree.yaml, data/curated/components.yaml): read a list of mappings,
write one with every definition as a folded block, where colons and quotes need no escaping and long text wraps:

  - name: Radiation
    definition: >-
      Shortwave and longwave radiative transfer schemes and their coupling with clouds, aerosols and the surface.
"""

import yaml

WIDTH = 108


class _Folded(str):
    pass


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(_Folded, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style=">"))


def _fold(value):
    if isinstance(value, dict):
        return {k: _Folded(v) if k == "definition" and v else _fold(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_fold(v) for v in value]
    return value


def dump_list(items: list[dict], header: str = "") -> str:
    """One block per item, separated by blank lines, after the header's comment lines."""
    blocks = [yaml.dump([_fold(it)], Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=WIDTH) for it in items]
    return "\n".join(([header + "\n"] if header else []) + blocks)


def load_list(text: str, what: str) -> list[dict]:
    """The file's list of mappings; ValueError naming `what` if it is not one."""
    try:
        data = yaml.safe_load(text) or []
    except yaml.YAMLError as e:
        raise ValueError(f"{what} is not valid YAML: {e}") from None
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        raise ValueError(f"{what} must be a list of entries, each with a name and a definition")
    return data


def text(value) -> str:
    return "" if value is None else str(value).strip()
