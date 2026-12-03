"""SQLite token control, same bounded lexical whitelist as identity-vote. Quotes stay intact."""
import re
TOKEN=re.compile(r"""(?P<space>[ \t\r\n\f]+|--[^\n]*|/\*[\s\S]*?\*/)|(?P<blob>[xX]'[0-9a-fA-F]*')|(?P<quoted>'(?:[^']|'')*'|"(?:""|[^"])*"|`(?:``|[^`])*`|\[[^\]]*\])|(?P<num>0[xX][0-9a-fA-F]+|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)|(?P<word>[A-Za-z_][A-Za-z0-9_$]*)|(?P<op>->>|->|!=|==|<>|<=|>=|<<|>>|\|\||[-+*/%.,;()=<>~&|])""")
def lex(sql):
    seq=[]
    i=0
    while i<len(sql):
        match=TOKEN.match(sql,i)
        if match is None or (sql.startswith("/*",i) and match.lastgroup!="space"):
            return None
        i=match.end()
        if match.lastgroup=="num" and i<len(sql) and (sql[i].isalnum() or sql[i] in "_$"):
            return None
        if match.lastgroup!="space":
            seq.append((match.lastgroup,match.group()))
    return tuple(seq)

