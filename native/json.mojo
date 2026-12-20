"""Small JSON document model: a flat arena of nodes addressed by index, a parser, and a writer."""

comptime J_NULL = 0
comptime J_BOOL = 1
comptime J_NUM = 2
comptime J_STR = 3
comptime J_ARR = 4
comptime J_OBJ = 5


struct JNode(Copyable, Movable):
    var kind: Int
    var b: Bool
    var n: Float64
    var s: String
    var kids: List[Int]
    var keys: List[String]

    def __init__(out self, kind: Int):
        self.kind = kind
        self.b = False
        self.n = 0.0
        self.s = String()
        self.kids = List[Int]()
        self.keys = List[String]()


struct Doc(Movable):
    var nodes: List[JNode]

    def __init__(out self):
        self.nodes = List[JNode]()

    def add(mut self, var node: JNode) -> Int:
        self.nodes.append(node^)
        return len(self.nodes) - 1

    def kind(self, id: Int) -> Int:
        return self.nodes[id].kind

    def get(self, id: Int, key: String) -> Int:
        """Child of object `id` under `key`, or -1."""
        if self.nodes[id].kind != J_OBJ:
            return -1
        for i in range(len(self.nodes[id].keys)):
            if self.nodes[id].keys[i] == key:
                return self.nodes[id].kids[i]
        return -1

    def at(self, id: Int, i: Int) -> Int:
        return self.nodes[id].kids[i]

    def length(self, id: Int) -> Int:
        return len(self.nodes[id].kids)

    def text(self, id: Int) -> String:
        """String value of node `id` (empty if it is not a string or id is -1)."""
        if id < 0 or self.nodes[id].kind != J_STR:
            return String()
        return self.nodes[id].s

    def number(self, id: Int) -> Float64:
        if id < 0:
            return 0.0
        return self.nodes[id].n

    def dump(self, id: Int) -> String:
        ref nd = self.nodes[id]
        if nd.kind == J_NULL:
            return "null"
        if nd.kind == J_BOOL:
            return "true" if nd.b else "false"
        if nd.kind == J_NUM:
            if nd.n == Float64(Int(nd.n)) and abs(nd.n) < 9.0e15:
                return String(Int(nd.n))
            return String(nd.n)
        if nd.kind == J_STR:
            return quote(nd.s)
        var out = String()
        if nd.kind == J_ARR:
            out += "["
            for i in range(len(nd.kids)):
                if i > 0:
                    out += ","
                out += self.dump(nd.kids[i])
            return out + "]"
        out += "{"
        for i in range(len(nd.kids)):
            if i > 0:
                out += ","
            out += quote(nd.keys[i]) + ":" + self.dump(nd.kids[i])
        return out + "}"


def quote(s: String) -> String:
    var out = String('"')
    for cp in s.codepoints():
        var c = Int(cp)
        if c == 34:
            out += '\\"'
        elif c == 92:
            out += "\\\\"
        elif c == 10:
            out += "\\n"
        elif c == 13:
            out += "\\r"
        elif c == 9:
            out += "\\t"
        elif c < 32:
            out += "\\u00" + _hex2(c)
        else:
            out += String(cp)
    return out + '"'


def _hex2(c: Int) -> String:
    var d = "0123456789abcdef"
    return String(d[byte=(c >> 4) & 15]) + String(d[byte=c & 15])


struct Parser(Movable):
    var src: List[UInt8]
    var pos: Int
    var doc: Doc

    def __init__(out self, text: String):
        self.src = List[UInt8]()
        for b in text.as_bytes():
            self.src.append(b)
        self.pos = 0
        self.doc = Doc()

    def finish(deinit self) -> Doc:
        return self.doc^

    def _ws(mut self):
        while self.pos < len(self.src):
            var c = self.src[self.pos]
            if c == 32 or c == 10 or c == 13 or c == 9:
                self.pos += 1
            else:
                break

    def _expect(mut self, lit: String) raises:
        for b in lit.as_bytes():
            if self.pos >= len(self.src) or self.src[self.pos] != b:
                raise Error("json: expected " + lit)
            self.pos += 1

    def _string(mut self) raises -> String:
        self.pos += 1  # opening quote
        var out = List[UInt8]()
        while True:
            if self.pos >= len(self.src):
                raise Error("json: unterminated string")
            var c = self.src[self.pos]
            self.pos += 1
            if c == 34:
                break
            if c != 92:
                out.append(c)
                continue
            var e = self.src[self.pos]
            self.pos += 1
            if e == 110:
                out.append(10)
            elif e == 116:
                out.append(9)
            elif e == 114:
                out.append(13)
            elif e == 98:
                out.append(8)
            elif e == 102:
                out.append(12)
            elif e == 117:
                var cp = self._hex4()
                if cp >= 0xD800 and cp < 0xDC00 and self.pos + 1 < len(self.src) and self.src[self.pos] == 92 and self.src[self.pos + 1] == 117:
                    self.pos += 2
                    var lo = self._hex4()
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00)
                _utf8(cp, out)
            else:
                out.append(e)  # \" \\ \/
        return String(unsafe_from_utf8=out)

    def _hex4(mut self) raises -> Int:
        var v = 0
        for _ in range(4):
            var c = Int(self.src[self.pos])
            self.pos += 1
            if c >= 48 and c <= 57:
                v = v * 16 + c - 48
            elif c >= 97 and c <= 102:
                v = v * 16 + c - 87
            elif c >= 65 and c <= 70:
                v = v * 16 + c - 55
            else:
                raise Error("json: bad \\u escape")
        return v

    def value(mut self) raises -> Int:
        self._ws()
        if self.pos >= len(self.src):
            raise Error("json: unexpected end")
        var c = self.src[self.pos]
        if c == 123:  # {
            self.pos += 1
            var node = JNode(J_OBJ)
            self._ws()
            if self.src[self.pos] == 125:
                self.pos += 1
                return self.doc.add(node^)
            while True:
                self._ws()
                var key = self._string()
                self._ws()
                self._expect(":")
                var kid = self.value()
                node.keys.append(key)
                node.kids.append(kid)
                self._ws()
                var d = self.src[self.pos]
                self.pos += 1
                if d == 125:
                    break
                if d != 44:
                    raise Error("json: expected , or }")
            return self.doc.add(node^)
        if c == 91:  # [
            self.pos += 1
            var node = JNode(J_ARR)
            self._ws()
            if self.src[self.pos] == 93:
                self.pos += 1
                return self.doc.add(node^)
            while True:
                node.kids.append(self.value())
                self._ws()
                var d = self.src[self.pos]
                self.pos += 1
                if d == 93:
                    break
                if d != 44:
                    raise Error("json: expected , or ]")
            return self.doc.add(node^)
        if c == 34:
            var node = JNode(J_STR)
            node.s = self._string()
            return self.doc.add(node^)
        if c == 116:
            self._expect("true")
            var node = JNode(J_BOOL)
            node.b = True
            return self.doc.add(node^)
        if c == 102:
            self._expect("false")
            return self.doc.add(JNode(J_BOOL))
        if c == 110:
            self._expect("null")
            return self.doc.add(JNode(J_NULL))
        var start = self.pos
        while self.pos < len(self.src):
            var d = self.src[self.pos]
            if (d >= 48 and d <= 57) or d == 45 or d == 43 or d == 46 or d == 101 or d == 69:
                self.pos += 1
            else:
                break
        if self.pos == start:
            raise Error("json: unexpected character")
        var node = JNode(J_NUM)
        var tmp = List[UInt8]()
        for i in range(start, self.pos):
            tmp.append(self.src[i])
        node.n = atof(String(unsafe_from_utf8=tmp))
        return self.doc.add(node^)


def _utf8(cp: Int, mut out: List[UInt8]):
    if cp < 0x80:
        out.append(UInt8(cp))
    elif cp < 0x800:
        out.append(UInt8(0xC0 | (cp >> 6)))
        out.append(UInt8(0x80 | (cp & 0x3F)))
    elif cp < 0x10000:
        out.append(UInt8(0xE0 | (cp >> 12)))
        out.append(UInt8(0x80 | ((cp >> 6) & 0x3F)))
        out.append(UInt8(0x80 | (cp & 0x3F)))
    else:
        out.append(UInt8(0xF0 | (cp >> 18)))
        out.append(UInt8(0x80 | ((cp >> 12) & 0x3F)))
        out.append(UInt8(0x80 | ((cp >> 6) & 0x3F)))
        out.append(UInt8(0x80 | (cp & 0x3F)))


def parse(text: String) raises -> Tuple[Doc, Int]:
    """Parse `text`; returns the document and the root node id."""
    var p = Parser(text)
    var root = p.value()
    return (p^.finish(), root)
