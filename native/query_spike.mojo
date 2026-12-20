"""Spike that calls a Convex query from Mojo, with no Python or Node in the path (see docs/native-build.md).
Usage: mojo run -I . query_spike.mojo 127.0.0.1 3210 generated:list_tasks"""
from std.sys import argv
from net import http_post_json


def main() raises:
    var a = argv()
    var body = '{"path":"' + String(a[3]) + '","args":{},"format":"json"}'
    print(http_post_json(a[1], atol(String(a[2])), "/api/query", body))
