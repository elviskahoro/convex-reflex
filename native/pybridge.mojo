"""Python extension `convexnative`: the Mojo sync client as a Python class (see convex_native.py).

    c = Client(host="...", port=443, tls=True)
    c.subscribe(path, args_json) -> query id;  c.mutate(path, args_json) -> request id;  c.authenticate(jwt)
    c.recv() -> raw JSON message text (blocks);  c.fd();  c.pending();  c.close()
"""
from std.python import PythonObject
from std.python.bindings import PythonModuleBuilder
from std.os import abort
from sync import SyncClient


def _init(out self: SyncClient, args: PythonObject, kwargs: PythonObject) raises:
    self = SyncClient(String(py=kwargs["host"]), Int(py=kwargs["port"]), Bool(py=kwargs["tls"]))


def _subscribe(py_self: PythonObject, path: PythonObject, args: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    return PythonObject(c[].subscribe(String(py=path), String(py=args)))


def _unsubscribe(py_self: PythonObject, qid: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    c[].unsubscribe(Int(py=qid))
    return PythonObject(None)


def _mutate(py_self: PythonObject, path: PythonObject, args: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    return PythonObject(c[].mutate(String(py=path), String(py=args)))


def _authenticate(py_self: PythonObject, jwt: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    c[].authenticate(String(py=jwt))
    return PythonObject(None)


def _authenticate_admin(py_self: PythonObject, key: PythonObject, impersonating: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    c[].authenticate_admin(String(py=key), String(py=impersonating))
    return PythonObject(None)


def _recv(py_self: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    return PythonObject(c[].ws.recv_text())


def _fd(py_self: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    return PythonObject(c[].ws.conn.fd)


def _pending(py_self: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    return PythonObject(c[].ws.conn.pending())


def _close(py_self: PythonObject) raises -> PythonObject:
    var c = py_self.downcast_value_ptr[SyncClient]()
    c[].close()
    return PythonObject(None)


@export
def PyInit_convexnative() abi("C") -> PythonObject:
    try:
        var m = PythonModuleBuilder("convexnative")
        _ = (
            m.add_type[SyncClient]("Client")
            .def_py_init[_init]()
            .def_method[_subscribe]("subscribe")
            .def_method[_unsubscribe]("unsubscribe")
            .def_method[_mutate]("mutate")
            .def_method[_authenticate]("authenticate")
            .def_method[_authenticate_admin]("authenticate_admin")
            .def_method[_recv]("recv")
            .def_method[_fd]("fd")
            .def_method[_pending]("pending")
            .def_method[_close]("close")
        )
        return m.finalize()
    except e:
        abort(String("failed to create convexnative: ", e))
