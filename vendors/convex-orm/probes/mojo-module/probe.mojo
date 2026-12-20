from std.python import PythonObject
from std.python.bindings import PythonModuleBuilder
from std.os import abort

def add_one(x: PythonObject) raises -> PythonObject:
    return x + 1

@export
def PyInit_probe() abi("C") -> PythonObject:
    try:
        var m = PythonModuleBuilder("probe")
        m.def_function[add_one]("add_one")
        return m.finalize()
    except e:
        abort(String("failed: ", e))
