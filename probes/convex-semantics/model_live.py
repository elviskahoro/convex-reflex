"""Model-layer programs over the golden `notes` table, merged into the generated module as `m_*` (see run_diff.sh, probe14.py)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../python"))
from typing import Optional
from convex_orm import Index
from convex_orm.model import Table, Aggregate, Require, require, mutation, query, count, _


class Note(Table):
    owner: str
    done: bool
    points: float
    by_owner = Index("owner")
    open_per_owner = Aggregate(count, group_by="owner", where=_.done == False)


class Boom(Require): pass


@mutation
def m_add(owner: str, points: float):
    Note.insert(owner=owner, done=False, points=points)

@mutation
def m_close(owner: str):
    Note.where(owner=owner).limit(50).update(done=True)

@mutation
def m_purge(owner: str):
    Note.where(owner=owner).limit(50).delete()

@mutation
def m_guard(owner: str):
    require(owner != "boom", Boom)
    Note.insert(owner=owner, done=False, points=1)

@query
def m_open(owner: str):
    return Note.open_per_owner.get(owner)

@mutation(public=True)
def m_public(owner: str):
    Note.insert(owner=owner, done=True, points=0)

MODEL_PROGRAMS = {p.name: p.ir for p in (m_add, m_close, m_purge, m_guard, m_open, m_public)}
