def parse_line(line):
    return [field.strip() for field in line.rstrip("\n").split(",")]


def parse(text):
    return [parse_line(l) for l in text.splitlines() if l.strip()]
