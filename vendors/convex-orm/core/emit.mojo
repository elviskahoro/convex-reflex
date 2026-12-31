"""TypeScript emitter: IR wire format (IR.md 8b) -> Convex mutations that run on real Convex.

Output uses the helpers in convex/_rt.ts. Variables are prefixed v_ and args a_ to avoid JS keywords.
Each program becomes `export const <name> = mutation({ args: {...}, handler })`.
"""
from std.python import Python, PythonObject


def js(o: PythonObject) raises -> String:
    return String(Python.import_module("json").dumps(o))


def emit_expr(o: PythonObject) raises -> String:
    if "obj" in o:
        var out = String("{")
        for k in o["obj"]:
            out += js(k) + ": " + emit_expr(o["obj"][k]) + ", "
        return out + "}"
    if "list" in o:
        var out2 = String("[")
        for x in o["list"]:
            out2 += emit_expr(x) + ", "
        return out2 + "]"
    if "lit" in o:
        return js(o["lit"])
    if "absent" in o:
        return "undefined"
    if "arg" in o:
        return "a_" + String(o["arg"])
    if "var" in o:
        return "v_" + String(o["var"])
    if "field" in o:
        var f = o["field"]
        return "(v_" + String(f["of"]) + " as any)?.[" + js(f["name"]) + "]"
    if "op" in o:
        var name = String(o["op"])
        var a = o["args"]
        if name == "id_of":
            return "rt.doc(v_" + String(a[0]["var"]) + ")._id"
        if name == "now":
            return "rt.now()"
        if name == "first_field":
            return "((v_" + String(a[0]["var"]) + " as any)[0]?.[" + js(a[1]["lit"]) + "])"
        if name == "last_field":
            return "((v_" + String(a[0]["var"]) + " as any)[(v_" + String(a[0]["var"]) + " as any).length - 1]?.[" + js(a[1]["lit"]) + "])"
        if name == "list_len":
            return "((v_" + String(a[0]["var"]) + " as any).length)"
        if name == "has_more":
            return "(v_" + String(a[0]["var"]) + " as any).__more"
        var x = emit_expr(a[0])
        if name == "length":
            return "[...rt.str(" + x + ")].length"
        if name == "lower":
            return "rt.lower(rt.str(" + x + "))"
        if name == "upper":
            return "rt.upper(rt.str(" + x + "))"
        if name == "not":
            return "(!rt.bool(" + x + "))"
        if name == "is_absent":
            return "((" + x + ") === undefined)"
        var y = emit_expr(a[1])
        if name == "if":
            return "(rt.bool(" + x + ") ? " + y + " : " + emit_expr(a[2]) + ")"
        if name == "coalesce":
            return "((" + x + ") === undefined ? " + y + " : " + x + ")"
        if name == "and":
            return "(rt.bool(" + x + ") && rt.bool(" + y + "))"
        if name == "or":
            return "(rt.bool(" + x + ") || rt.bool(" + y + "))"
        if name == "eq":
            return "(rt.cmp(" + x + ", " + y + ") === 0)"
        if name == "ne":
            return "(rt.cmp(" + x + ", " + y + ") !== 0)"
        if name == "lt":
            return "(rt.cmp(" + x + ", " + y + ") < 0)"
        if name == "le":
            return "(rt.cmp(" + x + ", " + y + ") <= 0)"
        if name == "gt":
            return "(rt.cmp(" + x + ", " + y + ") > 0)"
        if name == "ge":
            return "(rt.cmp(" + x + ", " + y + ") >= 0)"
        if name == "starts_with":
            return "rt.str(" + x + ").startsWith(rt.str(" + y + "))"
        if name == "ends_with":
            return "rt.str(" + x + ").endsWith(rt.str(" + y + "))"
        if name == "contains":
            return "rt.str(" + x + ").includes(rt.str(" + y + "))"
        if name == "concat":
            return "(rt.str(" + x + ") + rt.str(" + y + "))"
        if name == "min":
            return "rt.min(rt.num(" + x + "), rt.num(" + y + "))"
        if name == "max":
            return "rt.max(rt.num(" + x + "), rt.num(" + y + "))"
        var sym: String
        if name == "add":
            sym = "+"
        elif name == "sub":
            sym = "-"
        elif name == "mul":
            sym = "*"
        elif name == "div":
            sym = "/"
        elif name == "mod":
            sym = "%"
        else:
            raise Error("emit: unknown op " + name)
        return "(rt.num(" + x + ") " + sym + " rt.num(" + y + "))"
    raise Error("emit: unrecognised expression")


def obj_literal(fields: PythonObject) raises -> String:
    var out = String("{")
    for k in fields:
        out += js(k) + ": " + emit_expr(fields[k]) + ", "
    return out + "}"


def index_fields(schema: PythonObject, table: PythonObject, index: PythonObject) raises -> PythonObject:
    return schema["tables"][table]["indexes"][index]


def emit_stmts(stmts: PythonObject, schema: PythonObject, pad: String) raises -> String:
    var out = String("")
    for s in stmts:
        if "let" in s:
            var b = s["let"]
            out += pad + "const v_" + String(b["as"]) + " = " + emit_expr(b["expr"]) + ";\n"
        elif "get" in s:
            var b = s["get"]
            out += pad + "const v_" + String(b["as"]) + " = (await ctx.db.get(" + emit_expr(b["id"]) + " as any)) ?? undefined;\n"
        elif "read" in s:
            var b = s["read"]
            var fields = index_fields(schema, b["table"], b["index"])
            var chain = String("q")
            var n = 0
            for x in b["eq"]:
                chain += ".eq(" + js(fields[n]) + ", " + emit_expr(x) + ")"
                n += 1
            if "lo" in b:
                chain += (".gte(" if ("lo_incl" in b and Bool(b["lo_incl"])) else ".gt(") + js(fields[n]) + ", " + emit_expr(b["lo"]) + ")"
            if "hi" in b:
                chain += (".lte(" if ("hi_incl" in b and Bool(b["hi_incl"])) else ".lt(") + js(fields[n]) + ", " + emit_expr(b["hi"]) + ")"
            var order = ".order(\"desc\")" if ("desc" in b and Bool(b["desc"])) else ""
            var q = "ctx.db.query(" + js(b["table"]) + ").withIndex(" + js(b["index"]) + ", (q: any) => " + chain + ")" + order + ".take(" + String(b["take"]) + " + 1)"
            if "filter" in b:
                # take scanned first (bounded), then filter in JS; has_more tracks the scan, as in eval (GH79)
                out += pad + "const scan_" + String(b["as"]) + " = await " + q + ";\n"
                out += pad + "const v_" + String(b["as"]) + " = rt.rows(scan_" + String(b["as"]) + ".filter((v_$row: any) => rt.bool(" + emit_expr(b["filter"]) + ")), " + String(b["take"]) + ");\n"
                out += pad + "v_" + String(b["as"]) + ".__more = scan_" + String(b["as"]) + ".length > " + String(b["take"]) + ";\n"
            else:
                out += pad + "const v_" + String(b["as"]) + " = rt.rows(await " + q + ", " + String(b["take"]) + ");\n"
        elif "require" in s:
            var b = s["require"]
            out += pad + "if (!rt.bool(" + emit_expr(b["cond"]) + ")) throw new Error(\"require:\" + " + js(b["code"]) + ");\n"
        elif "insert" in s:
            var b = s["insert"]
            var name = String(b["as"])
            out += pad + "const id_" + name + " = await ctx.db.insert(" + js(b["table"]) + " as any, " + obj_literal(b["fields"]) + " as any);\n"
            # The read-back is only needed when a later statement refers to the binding. The binding name appears
            # once as this insert's own "as"; any further quoted occurrence (conservatively, even a field name) keeps it.
            var needle = String("\"") + name + String("\"")
            if Int(py=Python.import_module("json").dumps(stmts).count(needle)) > 1:
                out += pad + "const v_" + name + " = (await ctx.db.get(id_" + name + ")) ?? undefined;\n"
        elif "patch" in s:
            var b = s["patch"]
            var fields = String("{")
            for k in b["set"]:
                fields += js(k) + ": " + emit_expr(b["set"][k]) + ", "
            if "unset" in b:
                for k in b["unset"]:
                    fields += js(k) + ": undefined, "
            fields += "}"
            out += pad + "await ctx.db.patch(rt.doc(v_" + String(b["doc"]) + ")._id, " + fields + " as any);\n"
        elif "delete" in s:
            out += pad + "await ctx.db.delete(rt.doc(v_" + String(s["delete"]) + ")._id);\n"
        elif "upsert" in s or "get_or_insert" in s:
            var is_up = "upsert" in s
            var b = s["upsert"] if is_up else s["get_or_insert"]
            var name = String(b["as"])
            var fields = index_fields(schema, b["table"], b["index"])
            var chain = String("q")
            var n = 0
            for x in b["eq"]:
                chain += ".eq(" + js(fields[n]) + ", " + emit_expr(x) + ")"
                n += 1
            var lit = obj_literal(b["fields"])
            out += pad + "let v_" + name + ": any = (await ctx.db.query(" + js(b["table"]) + ").withIndex(" + js(b["index"]) + ", (q: any) => " + chain + ").first()) ?? undefined;\n"
            out += pad + "if (v_" + name + " === undefined) {\n"
            out += pad + "  const id_" + name + " = await ctx.db.insert(" + js(b["table"]) + " as any, " + lit + " as any);\n"
            out += pad + "  v_" + name + " = await ctx.db.get(id_" + name + ");\n"
            out += pad + "}"
            if is_up:
                out += " else {\n"
                out += pad + "  await ctx.db.patch(v_" + name + "._id, " + lit + " as any);\n"
                out += pad + "  v_" + name + " = await ctx.db.get(v_" + name + "._id);\n"
                out += pad + "}"
            out += "\n"
        elif "foreach" in s:
            var b = s["foreach"]
            var idx = String(b["index"]) if "index" in b else String("k")
            out += pad + "for (let k = 0; k < v_" + String(b["in"]) + ".length; k++) {\n"
            out += pad + "  const v_" + String(b["as"]) + " = v_" + String(b["in"]) + "[k];\n"
            out += pad + "  const v_" + idx + " = k;\n"
            out += emit_stmts(b["body"], schema, pad + "  ")
            out += pad + "}\n"
        elif "fold" in s:
            var b = s["fold"]
            var src = "v_" + String(b["in"])
            var row = String(b["as"])
            out += pad + "const v_" + String(b["into"]) + ": any[] = [];\n"
            out += pad + "{ const __m = new Map<string, any>();\n"
            out += pad + "  for (let k = 0; k < " + src + ".length; k++) {\n"
            out += pad + "    const v_" + row + " = " + src + "[k];\n"
            out += pad + "    const __key = " + emit_expr(b["key"]) + ";\n"
            out += pad + "    const __val = rt.num(" + emit_expr(b["value"]) + ");\n"
            out += pad + "    const __mk = JSON.stringify(__key);\n"
            out += pad + "    const __cur = __m.get(__mk);\n"
            out += pad + "    if (__cur) __cur.value += __val; else __m.set(__mk, { key: __key, value: __val });\n"
            out += pad + "  }\n"
            out += pad + "  v_" + String(b["into"]) + ".push(...[...__m.values()].sort((x: any, y: any) => rt.cmp(x.key, y.key)));\n"
            out += pad + "}\n"
        elif "append" in s:
            var b = s["append"]
            out += pad + "v_" + String(b["to"]) + ".push(" + emit_expr(b["value"]) + ");\n"
        elif "when" in s:
            var b = s["when"]
            out += pad + "if (rt.bool(" + emit_expr(b["cond"]) + ")) {\n"
            out += emit_stmts(b["body"], schema, pad + "  ")
            out += pad + "}\n"
        elif "return" in s:
            out += pad + "return rt.ret(" + emit_expr(s["return"]) + ");\n"
        else:
            raise Error("emit: unrecognised statement")
    return out


def has_writes(stmts: PythonObject) raises -> Bool:
    """Effect analysis: does any statement (including loop bodies) write? Read-only programs become Convex queries."""
    for s in stmts:
        if "insert" in s or "patch" in s or "delete" in s or "upsert" in s or "get_or_insert" in s:
            return True
        if "foreach" in s and has_writes(s["foreach"]["body"]):
            return True
        if "when" in s and has_writes(s["when"]["body"]):
            return True
    return False


def arg_validator(prog: PythonObject, name: String) raises -> String:
    """`v.<type>()` from the program's optional `arg_types` (set by the tracer from Python annotations);
    an argument with no declared type stays `v.any()`."""
    if "arg_types" not in prog or name not in prog["arg_types"]:
        return "v.any()"
    var spec = prog["arg_types"][name]
    var base = "v." + String(spec["type"]) + "()"
    if String(spec["type"]) == "id":
        base = "v.id(" + js(spec["table"]) + ")"
    if "optional" in spec:
        return "v.optional(" + base + ")"
    return base


def emit_module(programs: PythonObject, schema: PythonObject) raises -> PythonObject:
    var out = String("// GENERATED by core/emit.mojo from golden IR programs. Do not edit.\n")
    out += "import { mutation, query, internalMutation, internalQuery } from \"./_generated/server\";\nimport { v } from \"convex/values\";\nimport * as rt from \"./_rt\";\n\n"
    for name in programs:
        var prog = programs[name]
        var argdecl = String("")
        var destruct = String("")
        for a in prog["args"]:
            argdecl += String(a) + ": " + arg_validator(prog, String(a)) + ", "
            destruct += String(a) + ": a_" + String(a) + ", "
        var kind = "mutation" if has_writes(prog["body"]) else "query"
        if "internal" in prog and Bool(prog["internal"]):   # not callable from clients without the admin key
            kind = "internalMutation" if kind == "mutation" else "internalQuery"
        out += "export const " + String(name) + " = " + kind + "({\n  args: { " + argdecl + "},\n"
        out += "  handler: async (ctx, { " + destruct + "}: any) => {\n"
        if "auth" in prog and Bool(prog["auth"]):
            # Identity comes from the verified JWT (convex/auth.config.ts), never from client arguments.
            out += "    const identity_ = await ctx.auth.getUserIdentity();\n"
            out += "    if (identity_ === null) throw new Error(\"unauthenticated\");\n"
            out += "    const a__viewer = identity_.subject;\n"
        out += emit_stmts(prog["body"], schema, "    ")
        out += "    return null;\n  },\n});\n\n"
    return PythonObject(out)
