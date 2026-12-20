from convex_orm.model import Table, mutation, query, viewer, require, Require, schema_ir
from convex_orm import Index
from convex_orm.errors import Unauthenticated, translate


class Note(Table):
    owner: str
    text: str
    by_owner = Index("owner")


@mutation(public=True)
def add(text: str):
    Note.insert(owner=viewer(), text=text)


@query(public=True, auth=True)
def mine():
    return Note.where(owner=viewer()).limit(10)


@query(public=True)
def anyone():
    return Note.where().limit(10)


assert add.ir["auth"] is True and mine.ir["auth"] is True
assert "auth" not in anyone.ir
assert add.ir["args"] == ["text"], add.ir["args"]          # the viewer is never a client argument
assert "_viewer" in str(add.ir["body"])
assert isinstance(translate(Exception("Server Error Uncaught Error: unauthenticated")), Unauthenticated)
print("auth flag ok")
