"""Spike: subscribe to bench:list, add a row with a mutation, and see the live update arrive.
Usage: mojo run -I . sync_spike.mojo 127.0.0.1 3210"""
from std.sys import argv
from sync import SyncClient


def main() raises:
    var a = argv()
    var c = SyncClient(String(a[1]), atol(String(a[2])))
    var q = c.subscribe("bench:list", '{"n":50}')
    var rows_before = -1
    var mutated = False
    var rid = -1
    var saw_response = False
    var rows_after = -1
    for _ in range(20):
        var r = c.recv()
        ref d = r[0]
        var root = r[1]
        var t = d.text(d.get(root, "type"))
        if t == "Transition":
            var mods = d.get(root, "modifications")
            for i in range(d.length(mods)):
                var m = d.at(mods, i)
                if d.text(d.get(m, "type")) == "QueryUpdated" and Int(d.number(d.get(m, "queryId"))) == q:
                    var n = d.length(d.get(m, "value"))
                    if rows_before < 0:
                        rows_before = n
                        print("initial rows:", n)
                        rid = c.mutate("bench:add", '{"text":"from mojo"}')
                        mutated = True
                    else:
                        rows_after = n
                        print("rows after mutation:", n)
        elif t == "MutationResponse":
            saw_response = d.get(root, "success") >= 0 and d.nodes[d.get(root, "success")].b
            print("mutation response success:", saw_response)
        if mutated and saw_response and rows_after > rows_before:
            break
    c.close()
    if rows_before >= 0 and saw_response and rows_after == rows_before + 1:
        print("SYNC SPIKE PASS")
    else:
        raise Error("SYNC SPIKE FAIL")
