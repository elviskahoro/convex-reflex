"""Convex sync-protocol client: Connect, subscribe to queries, call mutations, read Transitions."""
from ws import WebSocket
from json import parse, quote, Doc, J_NULL, J_OBJ


struct SyncClient(Movable):
    var ws: WebSocket
    var query_version: Int
    var next_query_id: Int
    var next_request_id: Int

    def __init__(out self, host: String, port: Int, tls: Bool = False, client_version: String = "1.17.0") raises:
        self.ws = WebSocket(host, port, "/api/" + client_version + "/sync", tls)
        self.query_version = 0
        self.next_query_id = 0
        self.next_request_id = 0
        self.ws.send_text('{"type":"Connect","sessionId":"6f1b7c3a-0d2e-4a5b-9c8d-1e2f3a4b5c6d","connectionCount":0,"lastCloseReason":"InitialConnect","clientTs":0}')

    def authenticate(mut self, jwt: String, identity_version: Int = 0) raises:
        self.ws.send_text('{"type":"Authenticate","tokenType":"User","value":' + quote(jwt) + ',"baseVersion":' + String(identity_version) + "}")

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

    def recv(mut self) raises -> Tuple[Doc, Int]:
        """Next server message as (doc, root); skips nothing, callers dispatch on `type`."""
        return parse(self.ws.recv_text())

    def close(mut self):
        self.ws.close()
