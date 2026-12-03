import re

KEYWORDS = set("SELECT WHERE FROM AND OR GROUP BY AS ORDER JOIN LEFT RIGHT INNER OUTER ON HAVING LIMIT OFFSET IS NOT NULL LIKE IN BETWEEN DISTINCT ASC DESC CASE WHEN THEN ELSE END ALL".split())
NUMBER = r"(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][+-]?[0-9]+)?"
TOKEN = re.compile(r"(?P<white>[ \t\r\n\f]+)|(?P<str>'(?:[^']|'')*')|(?P<number>" + NUMBER +
                   r")|(?P<word>[A-Za-z_][A-Za-z_0-9]*)|(?P<sym><=|>=|<>|!=|==|\|\||[().,;=<>+*/%\-])", re.ASCII)


def cache_key(sql):
    """Previously registered conservative key. The scorer still receives literal SQL."""
    if any(x in sql for x in ('--', '/*', '*/', '"', '`', '[', ']', '$', ':', '@', '?', '\x00')):
        return ('raw', sql)
    if re.search(r"\b(random|randomblob|current_date|current_time|current_timestamp)\b|'now'|\bX\s*'", sql, re.I):
        return ('raw', sql)
    tokens, pos = [], 0
    while pos < len(sql):
        match = TOKEN.match(sql, pos)
        if not match:
            return ('raw', sql)
        kind, val, pos = match.lastgroup, match.group(), match.end()
        if kind == 'white':
            continue
        if kind == 'number' and pos < len(sql) and (sql[pos].isalnum() or sql[pos] == '_'):
            return ('raw', sql)
        if kind == 'word':
            if val.upper() in ('WITH', 'VALUES', 'UNION', 'INTERSECT', 'EXCEPT'):
                return ('raw', sql)
            if val.upper() in KEYWORDS:
                val = val.upper()
        tokens.append((kind, val))
    if not tokens or tokens[0] != ('word', 'SELECT') or tokens.count(('word', 'SELECT')) != 1:
        return ('raw', sql)
    return ('lex', tuple(tokens))


