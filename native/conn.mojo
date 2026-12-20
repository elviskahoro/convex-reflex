"""Transport: DNS + TCP, optionally wrapped in TLS through OpenSSL loaded at runtime (libssl.so.3)."""
from std.ffi import external_call, OwnedDLHandle
from net import connect_tcp, set_recv_timeout, close_fd


def resolve_ipv4(host: String) raises -> String:
    """Dotted IPv4 for `host` (a literal passes through)."""
    var parts = host.split(".")
    if len(parts) == 4 and parts[0].byte_length() > 0 and ord(parts[0][byte=0]) >= 48 and ord(parts[0][byte=0]) <= 57:
        return host
    var h = host + "\0"
    var ent = external_call["gethostbyname", Int](h.unsafe_ptr())
    if ent == 0:
        raise Error("DNS lookup failed for " + host)
    var list_ptr = _load_ptr(ent + 24)  # hostent.h_addr_list
    var first = _load_ptr(list_ptr)
    if first == 0:
        raise Error("no IPv4 address for " + host)
    var a = _load_u8(first)
    var b = _load_u8(first + 1)
    var c = _load_u8(first + 2)
    var d = _load_u8(first + 3)
    return String(a) + "." + String(b) + "." + String(c) + "." + String(d)


def _load_ptr(addr: Int) -> Int:
    var buf = List[UInt8](length=8, fill=0)
    _ = external_call["memcpy", Int](buf.unsafe_ptr(), addr, 8)
    var v = 0
    for i in range(8):
        v |= Int(buf[i]) << (8 * i)
    return v


def _load_u8(addr: Int) -> Int:
    var buf = List[UInt8](length=1, fill=0)
    _ = external_call["memcpy", Int](buf.unsafe_ptr(), addr, 1)
    return Int(buf[0])


struct Conn(Movable):
    var fd: Int
    var tls: Bool
    var lib: OwnedDLHandle
    var ssl: Int
    var ctx: Int

    def __init__(out self, host: String, port: Int, tls: Bool) raises:
        self.tls = tls
        self.ssl = 0
        self.ctx = 0
        self.lib = OwnedDLHandle("libssl.so.3" if tls else "libc.so.6")
        self.fd = connect_tcp(resolve_ipv4(host), port)
        set_recv_timeout(self.fd, 15)
        if tls:
            var method = self.lib.call["TLS_client_method", Int]()
            self.ctx = self.lib.call["SSL_CTX_new", Int](method)
            _ = self.lib.call["SSL_CTX_set_default_verify_paths", Int32](self.ctx)
            self.lib.call["SSL_CTX_set_verify", NoneType](self.ctx, Int32(1), Int(0))
            self.ssl = self.lib.call["SSL_new", Int](self.ctx)
            _ = self.lib.call["SSL_set_fd", Int32](self.ssl, Int32(self.fd))
            var name = host + "\0"
            _ = self.lib.call["SSL_ctrl", Int](self.ssl, Int32(55), Int(0), name.unsafe_ptr())  # SNI
            _ = self.lib.call["SSL_set1_host", Int32](self.ssl, name.unsafe_ptr())  # verify the certificate name
            if Int(self.lib.call["SSL_connect", Int32](self.ssl)) != 1:
                raise Error("TLS handshake with " + host + " failed")

    def send(mut self, data: List[UInt8]) raises:
        var sent = 0
        while sent < len(data):
            var n: Int
            if self.tls:
                n = Int(self.lib.call["SSL_write", Int32](self.ssl, data.unsafe_ptr().unsafe_offset(sent), Int32(len(data) - sent)))
            else:
                n = Int(external_call["send", Int](Int32(self.fd), data.unsafe_ptr().unsafe_offset(sent), len(data) - sent, Int32(0)))
            if n <= 0:
                raise Error("send failed")
            sent += n

    def recv_exact(mut self, n: Int) raises -> List[UInt8]:
        var out = List[UInt8](capacity=n)
        var buf = List[UInt8](length=n if n > 0 else 1, fill=0)
        while len(out) < n:
            var got: Int
            if self.tls:
                got = Int(self.lib.call["SSL_read", Int32](self.ssl, buf.unsafe_ptr(), Int32(n - len(out))))
            else:
                got = Int(external_call["recv", Int](Int32(self.fd), buf.unsafe_ptr(), n - len(out), Int32(0)))
            if got <= 0:
                raise Error("recv failed or connection closed")
            for i in range(got):
                out.append(buf[i])
        return out^

    def pending(mut self) -> Int:
        """Bytes already decrypted and buffered inside TLS (the socket may look idle while this is > 0)."""
        if self.tls and self.ssl != 0:
            return Int(self.lib.call["SSL_pending", Int32](self.ssl))
        return 0

    def close(mut self):
        if self.tls and self.ssl != 0:
            _ = self.lib.call["SSL_shutdown", Int32](self.ssl)
            self.lib.call["SSL_free", NoneType](self.ssl)
            self.lib.call["SSL_CTX_free", NoneType](self.ctx)
            self.ssl = 0
        close_fd(self.fd)
