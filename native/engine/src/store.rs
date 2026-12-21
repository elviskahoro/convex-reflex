//! Transactional document store with ordered secondary indexes (computed per scan), field validation and an undo log.
use crate::value::{compare, V};
use std::cmp::Ordering;

pub struct Doc {
    pub table: String,
    pub obj: Vec<(String, V)>,
    pub alive: bool,
}

pub struct FieldSpec {
    pub table: String,
    pub name: String,
    pub tag: u8,
    pub optional: bool,
}

pub struct Index {
    pub name: String,
    pub table: String,
    pub fields: Vec<String>,
}

enum Undo {
    Inserted(usize),
    Deleted(usize),
    Patched(usize, Vec<(String, V)>),
}

#[derive(Default)]
pub struct Store {
    pub docs: Vec<Doc>,
    pub fields: Vec<FieldSpec>,
    pub indexes: Vec<Index>,
    undo: Vec<Undo>,
    pub now_ms: i64,
}

pub fn field_in<'a>(obj: &'a [(String, V)], name: &str) -> Option<&'a V> {
    obj.iter().find(|(k, _)| k == name).map(|(_, v)| v)
}

pub struct Range<'a> {
    pub eq: &'a [V],
    pub lo: Option<(&'a V, bool)>,
    pub hi: Option<(&'a V, bool)>,
    pub desc: bool,
    pub take: usize,
}

impl Store {
    pub fn new() -> Store {
        Store { now_ms: 1_700_000_000_000, ..Default::default() }
    }

    pub fn insert(&mut self, table: &str, obj: Vec<(String, V)>) -> usize {
        self.docs.push(Doc { table: table.to_string(), obj, alive: true });
        let id = self.docs.len() - 1;
        self.undo.push(Undo::Inserted(id));
        id
    }

    pub fn delete(&mut self, id: usize) {
        self.docs[id].alive = false;
        self.undo.push(Undo::Deleted(id));
    }

    /// Set a field; `value == None` removes it (patch with undefined).
    pub fn patch(&mut self, id: usize, name: &str, value: Option<V>) {
        let old = self.docs[id].obj.clone();
        self.docs[id].obj.retain(|(k, _)| k != name);
        if let Some(v) = value {
            self.docs[id].obj.push((name.to_string(), v));
        }
        self.undo.push(Undo::Patched(id, old));
    }

    pub fn begin(&mut self) {
        self.undo.clear();
    }

    pub fn rollback(&mut self) {
        while let Some(u) = self.undo.pop() {
            match u {
                Undo::Inserted(id) => self.docs[id].alive = false,
                Undo::Deleted(id) => self.docs[id].alive = true,
                Undo::Patched(id, old) => self.docs[id].obj = old,
            }
        }
    }

    /// As Convex does on every insert/patch: required fields present, declared types, no undeclared fields.
    pub fn validate(&self, id: usize) -> Result<(), String> {
        let d = &self.docs[id];
        let declared: Vec<&FieldSpec> = self.fields.iter().filter(|f| f.table == d.table).collect();
        if declared.is_empty() {
            return Ok(());
        }
        for f in &declared {
            match field_in(&d.obj, &f.name) {
                None | Some(V::Absent) => {
                    if !f.optional {
                        return Err(format!("runtime: schema validation: missing field {}", f.name));
                    }
                }
                Some(v) => {
                    if v.tag() != f.tag {
                        return Err(format!("runtime: schema validation: wrong type for field {}", f.name));
                    }
                }
            }
        }
        for (k, _) in &d.obj {
            if !declared.iter().any(|f| &f.name == k) {
                return Err("runtime: schema validation: undeclared field".to_string());
            }
        }
        Ok(())
    }

    fn key(&self, ix: &Index, doc: usize) -> Vec<V> {
        ix.fields
            .iter()
            .map(|f| field_in(&self.docs[doc].obj, f).cloned().unwrap_or(V::Absent))
            .collect()
    }

    /// Documents of index `ix` in index order (key, then creation order), restricted to the eq prefix and range.
    pub fn scan(&self, ix: usize, r: &Range) -> Vec<usize> {
        let index = &self.indexes[ix];
        let mut rows: Vec<(Vec<V>, usize)> = (0..self.docs.len())
            .filter(|&i| self.docs[i].alive && self.docs[i].table == index.table)
            .map(|i| (self.key(index, i), i))
            .filter(|(k, _)| {
                r.eq.iter().enumerate().all(|(j, v)| k.get(j).map_or(false, |x| compare(x, v) == Ordering::Equal))
            })
            .filter(|(k, _)| {
                let c = match k.get(r.eq.len()) {
                    Some(c) => c,
                    None => return r.lo.is_none() && r.hi.is_none(),
                };
                if let Some((lo, incl)) = r.lo {
                    let o = compare(c, lo);
                    if o == Ordering::Less || (!incl && o == Ordering::Equal) {
                        return false;
                    }
                }
                if let Some((hi, incl)) = r.hi {
                    let o = compare(c, hi);
                    if o == Ordering::Greater || (!incl && o == Ordering::Equal) {
                        return false;
                    }
                }
                true
            })
            .collect();
        rows.sort_by(|a, b| {
            for (x, y) in a.0.iter().zip(b.0.iter()) {
                let c = compare(x, y);
                if c != Ordering::Equal {
                    return c;
                }
            }
            a.1.cmp(&b.1)
        });
        if r.desc {
            rows.reverse();
        }
        rows.into_iter().take(r.take).map(|(_, i)| i).collect()
    }
}
