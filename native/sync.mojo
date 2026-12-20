"""Convex sync-protocol client: Connect, subscribe to queries, call mutations, read Transitions."""
from ws import WebSocket
from std.ffi import external_call
from std.time import perf_counter_ns
from json import parse, quote, Doc, J_NULL, J_OBJ


def new_session_id() -> String:
    """Random UUIDv4 text. The server dedups mutations per (session, request id), so it must differ per client."""
    var seed = UInt64(perf_counter_ns()) ^ (UInt64(Int(external_call["getpid", Int32]())) << 32) ^ UInt64(0x9E3779B97F4A7C15)
    var hexd = "0123456789abcdef".as_bytes()
    var out = List[UInt8]()
    for i in range(36):
        if i == 8 or i == 13 or i == 18 or i == 23:
            out.append(45)
            continue
        seed ^= seed << 13
        seed ^= seed >> 7
        seed ^= seed << 17
        var nib = Int(seed & 15)
        if i == 14:
            nib = 4
        elif i == 19:
            nib = 8 | (nib & 3)
        out.append(hexd[nib])
    return String(unsafe_from_utf8=out)


struct SyncClient(Movable, Writable):
    var ws: WebSocket
    var query_version: Int
    var next_query_id: Int
    var next_request_id: Int

    def __init__(out self, host: String, port: Int, tls: Bool = False, client_version: String = "1.17.0") raises:
        self.ws = WebSocket(host, port, "/api/" + client_version + "/sync", tls)
        self.query_version = 0
        self.next_query_id = 0
        self.next_request_id = 0
        self.ws.send_text('{"type":"Connect","sessionId":"' + new_session_id() + '","connectionCount":0,"lastCloseReason":"InitialConnect","clientTs":0}')

    def authenticate(mut self, jwt: String, identity_version: Int = 0) raises:
        self.ws.send_text('{"type":"Authenticate","tokenType":"User","value":' + quote(jwt) + ',"baseVersion":' + String(identity_version) + "}")

    def authenticate_admin(mut self, key: String, impersonating_json: String = "", identity_version: Int = 0) raises:
        """Admin key auth (self-hosted deployments, internal functions); optionally act as a user identity."""
        var imp = "" if impersonating_json == "" else ',"impersonating":' + impersonating_json
        self.ws.send_text('{"type":"Authenticate","tokenType":"Admin","value":' + quote(key) + ',"baseVersion":' + String(identity_version) + imp + "}")

    def subscribe(mut self, udf_path: String, args_json: String = "{}") raises -> Int:
        """Add a live query; returns its query id."""
        var qid = self.next_query_id
        self.next_query_id += 1
        var nv = self.query_version + 1
        self.ws.send_text('{"type":"ModifyQuerySet","baseVersion":' + String(self.query_version) + ',"newVersion":' + String(nv) + ',"modifications":[{"type":"Add","queryId":' + String(qid) + ',"udfPath":' + quote(udf_path) + ',"args":[' + args_json + "]}]}")
        self.query_version = nv
        return qid

    def unsubscribe(mut self, qid: Int) raises:
        var nv = self.query_version + 1
        self.ws.send_text('{"type":"ModifyQuerySet","baseVersion":' + String(self.query_version) + ',"newVersion":' + String(nv) + ',"modifications":[{"type":"Remove","queryId":' + String(qid) + "}]}")
        self.query_version = nv

    def mutate(mut self, udf_path: String, args_json: String = "{}") raises -> Int:
        """Send a mutation; returns its request id (the MutationResponse arrives via recv)."""
        var rid = self.next_request_id
        self.next_request_id += 1
        self.ws.send_text('{"type":"Mutation","requestId":' + String(rid) + ',"udfPath":' + quote(udf_path) + ',"args":[' + args_json + "]}")
        return rid

    def write_to[W: Writer](self, mut w: W):
        w.write("SyncClient")

    def write_repr_to[W: Writer](self, mut w: W):
        w.write("SyncClient()")

    def recv(mut self) raises -> Tuple[Doc, Int]:
        """Next server message as (doc, root); skips nothing, callers dispatch on `type`."""
        return parse(self.ws.recv_text())

    def close(mut self):
        self.ws.close()
