"""Assemble exactly the archived verifier prompts on the pinned source images."""
TASK = ("Task Overview:\nYou are a data science expert. Below, you are provided with a database schema, "
        "a natural language question, a candidate SQL query and the result of executing it. Your task is "
        "to decide whether the candidate SQL query answers the question correctly.\n\nDatabase Engine:\nSQLite\n\n")
ENDING = ("Does the candidate SQL query answer the question correctly, returning exactly the requested "
          "information? Answer with one word: Yes or No.")


def schema_question(ddl, q):
    text = ('Database Schema:\n' + ddl + "\nThis schema describes the database's structure, including tables, "
            'columns, primary keys, foreign keys, and any relevant relationships or constraints.\n\nQuestion:\n' + q['question'])
    if q.get('evidence'):
        text += '\n\nHint: ' + q['evidence']
    return text
