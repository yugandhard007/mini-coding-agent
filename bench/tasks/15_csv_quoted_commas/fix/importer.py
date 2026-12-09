import csv


def parse_line(line):
    return next(csv.reader([line.rstrip("\n")]))


def parse(text):
    return [parse_line(l) for l in text.splitlines() if l.strip()]
