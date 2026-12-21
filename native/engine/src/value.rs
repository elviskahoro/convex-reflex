//! Convex value model and total order: absent < null < int64 < float64 < bool < string < bytes < array < object.
use std::cmp::Ordering;

#[derive(Clone, Debug)]
pub enum V {
    Absent,
    Null,
    I64(i64),
    F64(f64),
    Bool(bool),
    Str(String),
    Array(Vec<V>),
    Object(Vec<(String, V)>),
}

impl V {
    pub fn tag(&self) -> u8 {
        match self {
            V::Absent => 0,
            V::Null => 1,
            V::I64(_) => 2,
            V::F64(_) => 3,
            V::Bool(_) => 4,
            V::Str(_) => 5,
            V::Array(_) => 7,
            V::Object(_) => 8,
        }
    }
    pub fn is_absent(&self) -> bool {
        matches!(self, V::Absent)
    }
}

/// Total-order bit pattern for floats; every NaN is one value above +inf, -0.0 sorts below +0.0.
fn ord_f64(f: f64) -> u64 {
    if f.is_nan() {
        return 0x7FF8000000000000 | (1u64 << 63);
    }
    let bits = f.to_bits();
    if bits >> 63 == 1 {
        !bits
    } else {
        bits | (1u64 << 63)
    }
}

pub fn compare(a: &V, b: &V) -> Ordering {
    let (ta, tb) = (a.tag(), b.tag());
    if ta != tb {
        return ta.cmp(&tb);
    }
    match (a, b) {
        (V::I64(x), V::I64(y)) => x.cmp(y),
        (V::Bool(x), V::Bool(y)) => x.cmp(y),
        (V::F64(x), V::F64(y)) => ord_f64(*x).cmp(&ord_f64(*y)),
        (V::Str(x), V::Str(y)) => x.as_bytes().cmp(y.as_bytes()),
        (V::Array(x), V::Array(y)) => {
            for (p, q) in x.iter().zip(y.iter()) {
                let c = compare(p, q);
                if c != Ordering::Equal {
                    return c;
                }
            }
            x.len().cmp(&y.len())
        }
        (V::Object(x), V::Object(y)) => {
            let mut xs: Vec<&(String, V)> = x.iter().collect();
            let mut ys: Vec<&(String, V)> = y.iter().collect();
            xs.sort_by(|p, q| p.0.as_bytes().cmp(q.0.as_bytes()));
            ys.sort_by(|p, q| p.0.as_bytes().cmp(q.0.as_bytes()));
            for (p, q) in xs.iter().zip(ys.iter()) {
                let c = p.0.as_bytes().cmp(q.0.as_bytes());
                if c != Ordering::Equal {
                    return c;
                }
                let c = compare(&p.1, &q.1);
                if c != Ordering::Equal {
                    return c;
                }
            }
            xs.len().cmp(&ys.len())
        }
        _ => Ordering::Equal, // absent/null
    }
}
