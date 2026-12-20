"""RFC 6455 websocket client over a plain TCP socket (masked client frames, ping/pong, fragmentation)."""
from net import connect_tcp, send_all, send_bytes, recv_exact, set_recv_timeout, close_fd


def base64(data: List[UInt8]) -> String:
    var tbl = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    var t = tbl.as_bytes()
    var out = List[UInt8]()
    var i = 0
    while i < len(data):
        var b0 = Int(data[i])
        var b1 = Int(data[i + 1]) if i + 1 < len(data) else 0
        var b2 = Int(data[i + 2]) if i + 2 < len(data) else 0
        out.append(t[(b0 >> 2) & 63])
        out.append(t[((b0 << 4) | (b1 >> 4)) & 63])
        out.append(t[((b1 << 2) | (b2 >> 6)) & 63] if i + 1 < len(data) else 61)
        out.append(t[b2 & 63] if i + 2 < len(data) else 61)
        i += 3
    return String(unsafe_from_utf8=out)


struct WebSocket(Movable):
    var fd: Int
    var seed: UInt64

    def __init__(out self, ip: String, port: Int, path: String) raises:
        self.fd = connect_tcp(ip, port)
        self.seed = UInt64(0x9E3779B97F4A7C15) ^ UInt64(self.fd)
        set_recv_timeout(self.fd, 15)
        var key = List[UInt8]()
        for _ in range(16):
            key.append(UInt8(self._rand() & 0xFF))
        var req = "GET " + path + " HTTP/1.1\r\nHost: " + ip + ":" + String(port) + "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: " + base64(key) + "\r\nSec-WebSocket-Version: 13\r\n\r\n"
        send_all(self.fd, req)
        var head = List[UInt8]()
        while True:  # read byte by byte so no frame bytes are consumed with the headers
            head.append(recv_exact(self.fd, 1)[0])
            var n = len(head)
            if n >= 4 and head[n - 4] == 13 and head[n - 3] == 10 and head[n - 2] == 13 and head[n - 1] == 10:
                break
            if n > 16384:
                raise Error("websocket handshake: headers too large")
        var text = String(unsafe_from_utf8=head)
        if not text.startswith("HTTP/1.1 101"):
            raise Error("websocket handshake failed: " + String(text[byte=0:40]))

    def _rand(mut self) -> UInt64:
        self.seed ^= self.seed << 13
        self.seed ^= self.seed >> 7
        self.seed ^= self.seed << 17
        return self.seed

    def _send_frame(mut self, opcode: Int, payload: List[UInt8]) raises:
        var f = List[UInt8]()
        f.append(UInt8(0x80 | opcode))
        var n = len(payload)
        if n < 126:
            f.append(UInt8(0x80 | n))
        elif n < 65536:
            f.append(UInt8(0x80 | 126))
            f.append(UInt8((n >> 8) & 0xFF))
            f.append(UInt8(n & 0xFF))
        else:
            f.append(UInt8(0x80 | 127))
            for i in range(8):
                f.append(UInt8((n >> (8 * (7 - i))) & 0xFF))
        var mask = List[UInt8]()
        for _ in range(4):
            mask.append(UInt8(self._rand() & 0xFF))
        for m in mask:
            f.append(m)
        for i in range(n):
            f.append(payload[i] ^ mask[i % 4])
        send_bytes(self.fd, f)

    def send_text(mut self, text: String) raises:
        var p = List[UInt8]()
        for b in text.as_bytes():
            p.append(b)
        self._send_frame(1, p)

    def recv_text(mut self) raises -> String:
        """Next complete text message; answers pings, raises on close."""
        var msg = List[UInt8]()
        while True:
            var h = recv_exact(self.fd, 2)
            var fin = (h[0] & 0x80) != 0
            var opcode = Int(h[0] & 0x0F)
            var n = Int(h[1] & 0x7F)
            if n == 126:
                var e = recv_exact(self.fd, 2)
                n = (Int(e[0]) << 8) | Int(e[1])
            elif n == 127:
                var e = recv_exact(self.fd, 8)
                n = 0
                for i in range(8):
                    n = (n << 8) | Int(e[i])
            var payload = recv_exact(self.fd, n)
            if opcode == 9:
                self._send_frame(10, payload)
            elif opcode == 8:
                raise Error("websocket closed by server")
            elif opcode == 1 or opcode == 2 or opcode == 0:
                for b in payload:
                    msg.append(b)
                if fin:
                    return String(unsafe_from_utf8=msg)

    def close(mut self):
        try:
            self._send_frame(8, List[UInt8]())
        except:
            pass
        close_fd(self.fd)
