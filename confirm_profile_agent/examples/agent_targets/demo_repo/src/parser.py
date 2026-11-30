"""Tiny parser used by the agent planning demo."""


def parse(lines):
    values = []
    for line in lines:
        key, _, value = line.partition("=")
        values.append((key.strip(), value.strip()))
    return dict(values)
