"""Minimal blocking TCP/HTTP client over libc sockets (IPv4, plain HTTP: the self-hosted backend case)."""
from std.ffi import external_call


def _htons(p: Int) -> Int:
    return ((p & 0xFF) << 8) | ((p >> 8) & 0xFF)


def connect_tcp(ip: StringSpan, port: Int) raises -> Int:
    var fd = Int(external_call["socket", Int32](Int32(2), Int32(1), Int32(0)))
    if fd < 0:
        raise Error("socket() failed")
    var sa = List[UInt8](length=16, fill=0)
    sa[0] = 2  # AF_INET (little endian u16)
    var p = _htons(port)
    sa[2] = UInt8(p & 0xFF)
    sa[3] = UInt8((p >> 8) & 0xFF)
    var parts = String(ip).split(".")
    if len(parts) != 4:
        raise Error("only dotted IPv4 hosts are supported: " + String(ip))
    for i in range(4):
        sa[4 + i] = UInt8(atol(parts[i]))
    var rc = external_call["connect", Int32](Int32(fd), sa.unsafe_ptr(), Int32(16))
    if rc != 0:
        _ = external_call["close", Int32](Int32(fd))
        raise Error("connect() failed")
    return fd


def send_all(fd: Int, data: String) raises:
    var bytes = data.as_bytes()
    var sent = 0
    while sent < len(bytes):
        var n = Int(external_call["send", Int](Int32(fd), bytes.unsafe_ptr().unsafe_offset(sent), len(bytes) - sent, Int32(0)))
        if n <= 0:
            raise Error("send() failed")
        sent += n


def recv_all(fd: Int) raises -> String:
    var out = List[UInt8]()
    var buf = List[UInt8](length=65536, fill=0)
    while True:
        var n = Int(external_call["recv", Int](Int32(fd), buf.unsafe_ptr(), 65536, Int32(0)))
        if n < 0:
            raise Error("recv() failed")
        if n == 0:
            break
        for i in range(n):
            out.append(buf[i])
    return String(unsafe_from_utf8=out)


def http_post_json(ip: StringSpan, port: Int, path: String, body: String) raises -> String:
    """POST `body` as JSON and return the response body (the server closes the connection: HTTP/1.0 semantics)."""
    var fd = connect_tcp(ip, port)
    var req = "POST " + path + " HTTP/1.0\r\nHost: " + String(ip) + "\r\nContent-Type: application/json\r\nContent-Length: " + String(body.byte_length()) + "\r\n\r\n" + body
    send_all(fd, req)
    var resp = recv_all(fd)
    _ = external_call["close", Int32](Int32(fd))
    var split = resp.find("\r\n\r\n")
    if not split:
        raise Error("malformed HTTP response")
    return String(resp[byte = split.value() + 4 :])


def set_recv_timeout(fd: Int, seconds: Int):
    """SO_RCVTIMEO so a stuck peer raises instead of hanging forever."""
    var tv = List[UInt8](length=16, fill=0)
    for i in range(8):
        tv[i] = UInt8((seconds >> (8 * i)) & 0xFF)
    _ = external_call["setsockopt", Int32](Int32(fd), Int32(1), Int32(20), tv.unsafe_ptr(), Int32(16))


def recv_exact(fd: Int, n: Int) raises -> List[UInt8]:
    var out = List[UInt8](capacity=n)
    var buf = List[UInt8](length=n if n > 0 else 1, fill=0)
    while len(out) < n:
        var got = Int(external_call["recv", Int](Int32(fd), buf.unsafe_ptr(), n - len(out), Int32(0)))
        if got <= 0:
            raise Error("recv() failed or connection closed")
        for i in range(got):
            out.append(buf[i])
    return out^


def send_bytes(fd: Int, data: List[UInt8]) raises:
    var sent = 0
    while sent < len(data):
        var n = Int(external_call["send", Int](Int32(fd), data.unsafe_ptr().unsafe_offset(sent), len(data) - sent, Int32(0)))
        if n <= 0:
            raise Error("send() failed")
        sent += n


def close_fd(fd: Int):
    _ = external_call["close", Int32](Int32(fd))
