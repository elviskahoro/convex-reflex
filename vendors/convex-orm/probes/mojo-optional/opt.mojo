from std.python import Python, PythonObject
from std.python.bindings import PythonModuleBuilder
from std.collections import Optional
from std.os import abort

def describe(o: Optional[Int]) -> String:
    if o:
        return String("Some(", o.value(), ")")
    return "None"

# Classify one field of a Python dict the way the IR frontend must: absent / null / value.
def classify(d: PythonObject, key: PythonObject) raises -> PythonObject:
    if key not in d:
        return PythonObject("absent")
    if d[key] is None:
        return PythonObject("null")
    return PythonObject("value")

def mojo_optionals() raises -> PythonObject:
    var a: Optional[Int] = None
    var b: Optional[Int] = 3
    var n: Optional[Optional[Int]] = Optional[Int](None)   # Some(None)
    var m: Optional[Optional[Int]] = None                  # None
    return PythonObject(String(describe(a), " ", describe(b), " | Some(None) present=", Bool(n), " None present=", Bool(m)))

@export
def PyInit_opt() abi("C") -> PythonObject:
    try:
        var mod = PythonModuleBuilder("opt")
        mod.def_function[classify]("classify")
        mod.def_function[mojo_optionals]("mojo_optionals")
        return mod.finalize()
    except e:
        abort(String("failed: ", e))
