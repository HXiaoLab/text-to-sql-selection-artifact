"""Extract syntax-only differences from the upstream OmniSQL BIRD file."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import string
import sys

sys.dont_write_bytecode = True
import sqlglot
from sqlglot import Dialect, ErrorLevel, exp
from sqlglot.errors import SqlglotError

from replay import FLAGS, PARSER, PREDICTIONS, VERSION, substitutions, tally

SQLITE = Dialect.get_or_raise('sqlite')
LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def parse(sql):
    """One query per prediction. Trailing empty statements/comments have no tree."""
    exprs = SQLITE.parse(sql, error_level=ErrorLevel.RAISE)
    roots = [v for v in exprs if v is not None and not isinstance(v, exp.Semicolon)]
    if len(roots) != 1 or not isinstance(roots[0], (exp.Select, exp.SetOperation)):
        raise ValueError('Expected one SELECT or compound query')
    if roots[0].find(exp.Command, exp.DDL, exp.DML):
        raise ValueError('Unsupported statement')
    # Use exact spans. SQLGlot token.text would discard some quotes and escapes.
    tokens = []
    folded = []
    for tok in SQLITE.tokenize(sql):
        raw = sql[tok.start:tok.end + 1]
        protected = any(q in raw for q in ("'", '"', '`', '['))
        if not protected:
            # Multiword tokens such as ORDER BY may have internal spaces.
            raw = re.sub(r'[ \t\n\r\f]+', ' ', raw)
        tokens.append((tok.token_type.name, raw))
        folded.append((tok.token_type.name, raw if protected else raw.translate(LOWER)))
    return tokens, folded, roots[0]


def tree(expr):
    """Compare typed arguments directly, omitting comments, positions and metadata."""
    if isinstance(expr, exp.Expr):
        return (expr.key, tuple((k, tree(v)) for k, v in sorted(expr.args.items())))
    if isinstance(expr, (tuple, list)):
        return tuple(tree(v) for v in expr)
    return type(expr).__name__, expr


def unalias(root):
    root = root.copy()
    # Each SELECT has its own name space. Only rewrite qualifiers resolved
    # uniquely to a direct source in that same SELECT. Preserve outer references.
    for select in list(root.find_all(exp.Select)):
        for item in list(select.expressions):
            if isinstance(item, exp.Alias):
                item.replace(item.this)
        origin = select.args.get('from_')
        if not origin:
            continue
        targets = [origin.this, *(j.this for j in select.args.get('joins', ()))]
        names = [s.alias_or_name.translate(LOWER) for s in targets]
        seen = Counter(names)
        canonical = {}
        for i, (s, name) in enumerate(zip(targets, names, strict=True)):
            alias = s.args.get('alias')
            if (not name or seen[name] != 1 or not isinstance(s, (exp.Table, exp.Subquery))
                    or (alias and alias.args.get('columns'))):
                continue
            canonical[name] = i
            if alias:
                s.set('alias', None)
        for c in select.find_all(exp.Column):
            if c.find_ancestor(exp.Select) is not select or c.db or c.catalog:
                continue
            name = c.table.translate(LOWER)
            if name in canonical:
                # Numbered nodes cannot collide with an ordinary SQL identifier.
                c.set('table', exp.Literal.number(canonical[name]))
    return root


def features(root):
    nodes = list(root.walk(bfs=False))

    def fields(*names):
        return tuple((k, tree(x.args[k])) for x in nodes
                     if isinstance(x, (exp.Select, exp.SetOperation))
                     for k in names if x.args.get(k) is not None)

    return (fields('where', 'having'), fields('from_', 'joins'),
            (fields('group', 'distinct'), tuple(tree(x) for x in nodes if isinstance(x, exp.AggFunc))),
            fields('expressions'), fields('order', 'offset', 'limit'))


def classify(a, b):
    try:
        x, xc, u = parse(a)
        y, yc, v = parse(b)
        if x == y:
            return 'spacing_or_comments', []
        if xc == yc:
            return 'unquoted_case', []
        if tree(u) == tree(v):
            return 'same_tree', []
        u, v = unalias(u), unalias(v)
        if tree(u) == tree(v):
            return 'alias_form', []
        flags = [name for name, first, second in zip(FLAGS[:-1], features(u), features(v), strict=True)
                 if first != second]
        return 'different_tree', flags or ['other']
    except (SqlglotError, ValueError, RecursionError):
        return 'unclassified', []


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--predictions', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if not __debug__ or sqlglot.__version__ != PARSER:
        p.error(f'Use SQLGlot {PARSER} and enable Python assertions.')
    data = args.predictions.read_bytes()
    if hashlib.sha256(data).hexdigest() != PREDICTIONS:
        p.error('Expected the original pinned sampling_.json file.')
    predictions = json.loads(data)
    pairs = substitutions(predictions)
    records = []
    for pair in pairs:
        candidates = predictions[pair['q']]['pred_sqls']
        category, flags = classify(candidates[pair['full']], candidates[pair['g']])
        records.append(dict(pair, category=category, flags=flags))
    summary = tally(records, pairs)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(dict(VERSION, records=records), out, indent=2)
        out.write('\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
