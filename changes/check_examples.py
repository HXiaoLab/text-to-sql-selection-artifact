"""Synthetic edge cases for the syntax categories and independent stopping test."""
import sys
sys.dont_write_bytecode = True
from classify import classify, sqlglot
from replay import decisions, PARSER


def main():
    if not __debug__ or sqlglot.__version__ != PARSER:
        raise RuntimeError(f'Use SQLGlot {PARSER} with assertions enabled.')
    pairs = [
        ('SELECT a FROM t', 'SELECT  a /* note */ FROM t', 'spacing_or_comments', []),
        ('SELECT a FROM t', 'select A From t', 'unquoted_case', []),
        ('SELECT a FROM t t1', 'SELECT a FROM t AS t1', 'same_tree', []),
        ('SELECT a FROM t', 'SELECT a AS renamed FROM t', 'alias_form', []),
        ('SELECT x.a FROM t x WHERE x.b = 1', 'SELECT y.a FROM t y WHERE y.b = 1',
         'alias_form', []),
        ("SELECT * FROM t WHERE a='NY'", "SELECT * FROM t WHERE a='ny'",
         'different_tree', ['predicate']),
        ("SELECT 'a b'", "SELECT 'a  b'", 'different_tree', ['projection']),
        ('SELECT "A" FROM t', 'SELECT "a" FROM t', 'different_tree', ['projection']),
        ('SELECT * FROM t', 'SELECT * FROM s', 'different_tree', ['source_or_join']),
        ('SELECT a.k FROM t a JOIN t b ON a.i=b.j', 'SELECT b.k FROM t a JOIN t b ON a.i=b.j',
         'different_tree', ['projection']),
        ('SELECT COUNT(c) FROM t', 'SELECT COUNT(DISTINCT c) FROM t',
         'different_tree', ['group_aggregate_distinct', 'projection']),
        ('SELECT a FROM t LIMIT 1', 'SELECT a FROM t LIMIT 2',
         'different_tree', ['order_or_limit']),
        ('SELECT a FROM t', 'SELECT a FROM t; SELECT 1', 'unclassified', []),
        ('SELECT a FROM t', "SELECT 'broken", 'unclassified', []),
    ]
    for a, b, category, flags in pairs:
        assert classify(a, b) == classify(b, a) == (category, flags)
    # Duplicate positions share a score. An earlier score of one prevents a later win.
    q = dict(slots=[dict(tier=2, text=k, key=k, result=0) for k in (1, 1, 0)])
    assert decisions(q, {0: 1, 1: 1}) == (0, dict(G=(0, 0), R=(1, 0)))
    assert decisions(q, {0: 1, 1: 0}) == (2, dict(G=(0, 0), R=(2, 2)))
    for x in q['slots']:
        x['tier'] = 0
    assert decisions(q, {0: 1, 1: 0}) == (2, dict(G=(2, 2), R=(2, 2)))
    print(f'Checked {len(pairs)} pairs in both directions and three stopping cases.')


if __name__ == '__main__':
    main()
