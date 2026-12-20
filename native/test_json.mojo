from json import parse, quote, J_ARR, J_OBJ


def check(cond: Bool, msg: String) raises:
    if not cond:
        raise Error("FAIL " + msg)
    print("PASS " + msg)


def main() raises:
    var r = parse('{"status":"success","value":{"rows":[{"text":"h\\u00e9llo \\ud83d\\ude00\\n","n":-1.5e2,"ok":true,"z":null}],"hasMore":false}}')
    ref d = r[0]
    var root = r[1]
    check(d.text(d.get(root, "status")) == "success", "string field")
    var rows = d.get(d.get(root, "value"), "rows")
    check(d.kind(rows) == J_ARR and d.length(rows) == 1, "array")
    var row = d.at(rows, 0)
    check(d.text(d.get(row, "text")) == "héllo 😀\n", "unicode + escapes")
    check(d.number(d.get(row, "n")) == -150.0, "number with exponent")
    check(d.get(row, "missing") == -1, "missing key")
    var again = parse(d.dump(root))
    check(again[0].dump(again[1]) == d.dump(root), "dump/parse round trip")
    check(quote('a"b\\c') == '"a\\"b\\\\c"', "quote escapes")
    var bad = False
    try:
        _ = parse('{"a":')
    except:
        bad = True
    check(bad, "truncated input raises")
