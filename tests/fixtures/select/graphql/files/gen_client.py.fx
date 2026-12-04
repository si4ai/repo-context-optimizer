"""Write src/gql/client.py from the User fields in schema.graphql (measure setup)."""
from pathlib import Path

text = Path("schema.graphql").read_text()
start = text.index("type User")
body = text[start: text.index("}", start)]
fields = tuple(line.strip().split(":")[0].strip() for line in body.splitlines() if ":" in line)
Path("src/gql/client.py").write_text(
    '"""Generated client fields (stood in for graphql-codegen)."""\n'
    f"USER_FIELDS = {fields!r}\n"
)
