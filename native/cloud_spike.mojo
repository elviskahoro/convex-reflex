"""Subscribe to a public query on a Convex deployment over TLS and time the first result.
Usage: mojo run -I . cloud_spike.mojo <host> <udf path> [port]"""
from std.sys import argv
from std.time import perf_counter_ns
from sync import SyncClient


def main() raises:
    var a = argv()
    var port = atol(String(a[3])) if len(a) > 3 else 443
    var t0 = perf_counter_ns()
    var c = SyncClient(String(a[1]), port, port == 443)
    var t1 = perf_counter_ns()
    var q = c.subscribe(String(a[2]))
    for _ in range(10):
        var r = c.recv()
        ref d = r[0]
        var root = r[1]
        if d.text(d.get(root, "type")) == "Transition":
            var t2 = perf_counter_ns()
            print("connect+handshake ms:", Float64(t1 - t0) / 1e6, " first result ms:", Float64(t2 - t1) / 1e6)
            var m = d.at(d.get(root, "modifications"), 0)
            var v = d.dump(d.get(m, "value"))
            print(d.text(d.get(m, "type")), v[byte=0:min(200, v.byte_length())])
            c.close()
            print("CLOUD SPIKE PASS")
            return
    raise Error("no Transition received")
