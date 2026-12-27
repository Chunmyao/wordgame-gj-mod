import json
import os
import struct

PCK_PATH = r"C:\Program Files\Steam\steamapps\common\文字遊戲：第零章\文字遊戲：第零章.pck"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "dump"))
os.makedirs(OUT_DIR, exist_ok=True)

TOKENS_V13 = [
    "EMPTY", "IDENTIFIER", "CONSTANT", "SELF", "BUILT_IN_TYPE", "BUILT_IN_FUNC",
    "OP_IN", "OP_EQUAL", "OP_NOT_EQUAL", "OP_LESS", "OP_LESS_EQUAL",
    "OP_GREATER", "OP_GREATER_EQUAL", "OP_AND", "OP_OR", "OP_NOT",
    "OP_ADD", "OP_SUB", "OP_MUL", "OP_DIV", "OP_MOD",
    "OP_SHIFT_LEFT", "OP_SHIFT_RIGHT", "OP_ASSIGN",
    "OP_ASSIGN_ADD", "OP_ASSIGN_SUB", "OP_ASSIGN_MUL", "OP_ASSIGN_DIV", "OP_ASSIGN_MOD",
    "OP_ASSIGN_SHIFT_LEFT", "OP_ASSIGN_SHIFT_RIGHT",
    "OP_ASSIGN_BIT_AND", "OP_ASSIGN_BIT_OR", "OP_ASSIGN_BIT_XOR",
    "OP_BIT_AND", "OP_BIT_OR", "OP_BIT_XOR", "OP_BIT_INVERT",
    "CF_IF", "CF_ELIF", "CF_ELSE", "CF_FOR", "CF_WHILE", "CF_BREAK", "CF_CONTINUE",
    "CF_PASS", "CF_RETURN", "CF_MATCH",
    "PR_FUNCTION", "PR_CLASS", "PR_CLASS_NAME", "PR_EXTENDS", "PR_IS", "PR_ONREADY",
    "PR_TOOL", "PR_STATIC", "PR_EXPORT", "PR_SETGET", "PR_CONST", "PR_VAR",
    "PR_AS", "PR_VOID", "PR_ENUM", "PR_PRELOAD", "PR_ASSERT", "PR_YIELD",
    "PR_SIGNAL", "PR_BREAKPOINT", "PR_REMOTE", "PR_SYNC", "PR_MASTER", "PR_SLAVE",
    "PR_PUPPET", "PR_REMOTESYNC", "PR_MASTERSYNC", "PR_PUPPETSYNC",
    "BRACKET_OPEN", "BRACKET_CLOSE", "CURLY_BRACKET_OPEN", "CURLY_BRACKET_CLOSE",
    "PARENTHESIS_OPEN", "PARENTHESIS_CLOSE", "COMMA", "SEMICOLON", "PERIOD",
    "QUESTION_MARK", "COLON", "DOLLAR", "FORWARD_ARROW", "NEWLINE",
    "CONST_PI", "CONST_TAU", "WILDCARD", "CONST_INF", "CONST_NAN",
    "ERROR", "EOF", "CURSOR", "MAX"
]

TOKEN_STR = {
    "SELF": "self", "OP_IN": "in", "OP_EQUAL": "==", "OP_NOT_EQUAL": "!=",
    "OP_LESS": "<", "OP_LESS_EQUAL": "<=", "OP_GREATER": ">", "OP_GREATER_EQUAL": ">=",
    "OP_AND": "and", "OP_OR": "or", "OP_NOT": "not",
    "OP_ADD": "+", "OP_SUB": "-", "OP_MUL": "*", "OP_DIV": "/", "OP_MOD": "%",
    "OP_SHIFT_LEFT": "<<", "OP_SHIFT_RIGHT": ">>", "OP_ASSIGN": "=",
    "OP_ASSIGN_ADD": "+=", "OP_ASSIGN_SUB": "-=", "OP_ASSIGN_MUL": "*=", "OP_ASSIGN_DIV": "/=", "OP_ASSIGN_MOD": "%=",
    "OP_ASSIGN_SHIFT_LEFT": "<<=", "OP_ASSIGN_SHIFT_RIGHT": ">>=",
    "OP_ASSIGN_BIT_AND": "&=", "OP_ASSIGN_BIT_OR": "|=", "OP_ASSIGN_BIT_XOR": "^=",
    "OP_BIT_AND": "&", "OP_BIT_OR": "|", "OP_BIT_XOR": "^", "OP_BIT_INVERT": "~",
    "CF_IF": "if", "CF_ELIF": "elif", "CF_ELSE": "else", "CF_FOR": "for", "CF_WHILE": "while",
    "CF_BREAK": "break", "CF_CONTINUE": "continue", "CF_PASS": "pass", "CF_RETURN": "return", "CF_MATCH": "match",
    "PR_FUNCTION": "func", "PR_CLASS": "class", "PR_CLASS_NAME": "class_name", "PR_EXTENDS": "extends",
    "PR_IS": "is", "PR_ONREADY": "onready", "PR_TOOL": "tool", "PR_STATIC": "static",
    "PR_EXPORT": "export", "PR_SETGET": "setget", "PR_CONST": "const", "PR_VAR": "var",
    "PR_AS": "as", "PR_VOID": "void", "PR_ENUM": "enum", "PR_PRELOAD": "preload",
    "PR_ASSERT": "assert", "PR_YIELD": "yield", "PR_SIGNAL": "signal", "PR_BREAKPOINT": "breakpoint",
    "PR_REMOTE": "remote", "PR_SYNC": "sync", "PR_MASTER": "master", "PR_SLAVE": "slave",
    "PR_PUPPET": "puppet", "PR_REMOTESYNC": "remotesync", "PR_MASTERSYNC": "mastersync", "PR_PUPPETSYNC": "puppetsync",
    "BRACKET_OPEN": "[", "BRACKET_CLOSE": "]", "CURLY_BRACKET_OPEN": "{", "CURLY_BRACKET_CLOSE": "}",
    "PARENTHESIS_OPEN": "(", "PARENTHESIS_CLOSE": ")", "COMMA": ", ", "SEMICOLON": "; ", "PERIOD": ".",
    "QUESTION_MARK": "?", "COLON": ":", "DOLLAR": "$", "FORWARD_ARROW": "->",
    "CONST_PI": "PI", "CONST_TAU": "TAU", "WILDCARD": "_", "CONST_INF": "INF", "CONST_NAN": "NAN",
}

BUILTIN_TYPES = [
    "null", "bool", "int", "float", "String", "Vector2", "Rect2", "Vector3",
    "Transform2D", "Plane", "Quat", "AABB", "Basis", "Transform", "Color",
    "NodePath", "RID", "Object", "Dictionary", "Array", "PoolByteArray",
    "PoolIntArray", "PoolRealArray", "PoolStringArray", "PoolVector2Array",
    "PoolVector3Array", "PoolColorArray"
]

BUILTIN_FUNCS = [
    "sin", "cos", "tan", "sinh", "cosh", "tanh", "asin", "acos", "atan", "atan2",
    "sqrt", "fmod", "fposmod", "posmod", "floor", "ceil", "round", "abs", "sign",
    "pow", "log", "exp", "is_nan", "is_inf", "is_equal_approx", "is_zero_approx",
    "ease", "decimals", "step_decimals", "stepify", "lerp", "lerp_angle", "inverse_lerp",
    "range_lerp", "smoothstep", "move_toward", "dectime", "randomize", "randi", "randf",
    "rand_range", "seed", "rand_seed", "deg2rad", "rad2deg", "linear2db", "db2linear",
    "polar2cartesian", "cartesian2polar", "wrapi", "wrapf", "max", "min", "clamp",
    "nearest_po2", "weakref", "funcref", "convert", "typeof", "type_exists", "char",
    "ord", "str", "print", "printt", "prints", "printerr", "printraw", "print_debug",
    "push_error", "push_warning", "var2str", "str2var", "var2bytes", "bytes2var",
    "range", "load", "inst2dict", "dict2inst", "validate_json", "parse_json", "to_json",
    "hash", "Color8", "ColorN", "print_stack", "get_stack", "instance_from_id", "len",
    "is_instance_valid"
]


def read_padded_str(buf, pos):
    slen = struct.unpack_from("<I", buf, pos)[0]
    pos += 4
    s = buf[pos:pos + slen].decode("utf-8", errors="replace")
    pos += slen + ((4 - (slen % 4)) % 4)
    return s, pos


def decode_variant(buf, pos):
    vtype_raw = struct.unpack_from("<I", buf, pos)[0]
    pos += 4
    vtype = vtype_raw & 0xFFFF
    flags = vtype_raw >> 16
    if vtype == 0:
        return None, pos
    if vtype == 1:
        return struct.unpack_from("<I", buf, pos)[0] != 0, pos + 4
    if vtype == 2:
        if flags & 1:
            return struct.unpack_from("<q", buf, pos)[0], pos + 8
        return struct.unpack_from("<i", buf, pos)[0], pos + 4
    if vtype == 3:
        if flags & 1:
            return struct.unpack_from("<d", buf, pos)[0], pos + 8
        return struct.unpack_from("<f", buf, pos)[0], pos + 4
    if vtype == 4:
        return read_padded_str(buf, pos)
    if vtype == 5:
        x, y = struct.unpack_from("<ff", buf, pos)
        return f"Vector2({x:g}, {y:g})", pos + 8
    if vtype == 6:
        x, y, w, h = struct.unpack_from("<ffff", buf, pos)
        return f"Rect2({x:g}, {y:g}, {w:g}, {h:g})", pos + 16
    if vtype == 7:
        x, y, z = struct.unpack_from("<fff", buf, pos)
        return f"Vector3({x:g}, {y:g}, {z:g})", pos + 12
    if vtype == 14:
        r, g, b, a = struct.unpack_from("<ffff", buf, pos)
        return f"Color({r:g}, {g:g}, {b:g}, {a:g})", pos + 16
    if vtype == 15:
        nc, sc, abs_flag = struct.unpack_from("<III", buf, pos)
        pos += 12
        names = []
        for _ in range(nc & 0x7FFFFFFF):
            s, pos = read_padded_str(buf, pos)
            names.append(s)
        subs = []
        for _ in range(sc):
            s, pos = read_padded_str(buf, pos)
            subs.append(s)
        p = ("/" if abs_flag else "") + "/".join(names) + ((":" + ":".join(subs)) if subs else "")
        return f'@"{p}"', pos
    if vtype == 18:
        count = struct.unpack_from("<I", buf, pos)[0] & 0x7FFFFFFF
        pos += 4
        d = {}
        for _ in range(count):
            k, pos = decode_variant(buf, pos)
            v, pos = decode_variant(buf, pos)
            d[k] = v
        return d, pos
    if vtype == 19:
        count = struct.unpack_from("<I", buf, pos)[0] & 0x7FFFFFFF
        pos += 4
        arr = []
        for _ in range(count):
            v, pos = decode_variant(buf, pos)
            arr.append(v)
        return arr, pos
    if vtype == 20:
        count = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        pos += count + ((4 - (count % 4)) % 4)
        return f"PoolByteArray(len={count})", pos
    if vtype == 21:
        count = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        vals = list(struct.unpack_from(f"<{count}i", buf, pos))
        return vals, pos + count * 4
    if vtype == 22:
        count = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        vals = list(struct.unpack_from(f"<{count}f", buf, pos))
        return vals, pos + count * 4
    if vtype == 23:
        count = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        vals = []
        for _ in range(count):
            s, pos = read_padded_str(buf, pos)
            vals.append(s)
        return vals, pos
    raise ValueError(f"Unhandled variant type {vtype} at pos {pos - 4}")


def decompile_gdc(buf):
    if buf[:4] != b"GDSC":
        return None
    ver, id_cnt, const_cnt, line_cnt, tok_cnt = struct.unpack_from("<IIIII", buf, 4)
    pos = 24
    idents = []
    for _ in range(id_cnt):
        slen = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        raw = bytes(b ^ 0xB6 for b in buf[pos:pos + slen])
        idents.append(raw.rstrip(b"\x00").decode("utf-8", errors="replace"))
        pos += slen
    consts = []
    for _ in range(const_cnt):
        v, pos = decode_variant(buf, pos)
        consts.append(v)
    pos += line_cnt * 8
    out_lines = []
    cur = []
    indent = 0
    for _ in range(tok_cnt):
        if pos >= len(buf):
            break
        b0 = buf[pos]
        if b0 & 0x80:
            tok_word = struct.unpack_from("<I", buf, pos)[0]
            pos += 4
            tok_id = tok_word & 0x7F
            data = (tok_word >> 8) & 0xFFFFFF
        else:
            tok_id = b0
            pos += 1
            data = 0
        tname = TOKENS_V13[tok_id] if tok_id < len(TOKENS_V13) else f"TOK_{tok_id}"
        if tname == "NEWLINE":
            out_lines.append("    " * indent + " ".join(cur))
            cur = []
            indent = data
        elif tname == "IDENTIFIER":
            cur.append(idents[data] if data < len(idents) else f"ID_{data}")
        elif tname == "CONSTANT":
            val = consts[data] if data < len(consts) else f"C_{data}"
            if isinstance(val, str) and not (
                val.startswith(("Vector", "Color", "Rect", '@"'))
            ):
                cur.append(json.dumps(val, ensure_ascii=False))
            elif val is None:
                cur.append("null")
            elif isinstance(val, bool):
                cur.append("true" if val else "false")
            else:
                cur.append(str(val))
        elif tname == "BUILT_IN_TYPE":
            cur.append(BUILTIN_TYPES[data] if data < len(BUILTIN_TYPES) else f"TYPE_{data}")
        elif tname == "BUILT_IN_FUNC":
            cur.append(BUILTIN_FUNCS[data] if data < len(BUILTIN_FUNCS) else f"FUNC_{data}")
        elif tname == "EOF":
            if cur:
                out_lines.append("    " * indent + " ".join(cur))
            break
        elif tname in TOKEN_STR:
            cur.append(TOKEN_STR[tname])
        else:
            cur.append(f"<{tname}:{data}>")
    return "\n".join(out_lines)


def main():
    summary = {"scripts": [], "json": [], "txt": [], "tscn": [], "project": {}, "errors": []}
    with open(PCK_PATH, "rb") as fp:
        assert fp.read(4) == b"GDPC"
        struct.unpack("<IIII", fp.read(16))
        fp.read(16 * 4)
        file_count = struct.unpack("<I", fp.read(4))[0]
        entries = []
        for _ in range(file_count):
            plen = struct.unpack("<I", fp.read(4))[0]
            p = fp.read(plen).rstrip(b"\x00").decode("utf-8", errors="replace")
            off, size = struct.unpack("<QQ", fp.read(16))
            fp.read(16)
            entries.append((p, off, size))

        for p, off, size in entries:
            rel = p.replace("res://", "")
            ext = os.path.splitext(rel)[1].lower()
            if ext in (".gdc", ".json", ".txt", ".tscn", ".binary"):
                fp.seek(off)
                raw = fp.read(size)
                dst = os.path.join(OUT_DIR, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as out:
                    out.write(raw)
                if ext == ".gdc":
                    summary["scripts"].append(rel)
                    try:
                        code = decompile_gdc(raw)
                        with open(dst[:-1], "w", encoding="utf-8") as out:
                            out.write(code)
                    except Exception as e:
                        summary["errors"].append({"file": rel, "error": str(e)})
                elif ext == ".json":
                    summary["json"].append(rel)
                elif ext == ".txt":
                    summary["txt"].append(rel)
                elif ext == ".tscn":
                    summary["tscn"].append(rel)

    proj_bin = os.path.join(OUT_DIR, "project.binary")
    with open(proj_bin, "rb") as fp:
        buf = fp.read()
    assert buf[:4] == b"ECFG"
    cnt = struct.unpack_from("<I", buf, 4)[0]
    pos = 8
    for _ in range(cnt):
        klen = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        key = buf[pos:pos + klen].decode("utf-8", errors="replace")
        pos += klen
        vlen = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        vbuf = buf[pos:pos + vlen]
        pos += vlen
        if key.startswith(("autoload/", "application/", "input/", "display/")):
            try:
                val, _ = decode_variant(vbuf, 0)
                summary["project"][key] = "<input>" if key.startswith("input/") else val
            except Exception as e:
                summary["project"][key] = f"<err: {e}>"

    with open(os.path.join(OUT_DIR, "_summary.json"), "w", encoding="utf-8") as out:
        json.dump(summary, out, ensure_ascii=False, indent=2)
    print(f"Done! Extracted to {OUT_DIR}")
    print(f"Scripts: {len(summary['scripts'])}, Errors: {len(summary['errors'])}")


if __name__ == "__main__":
    main()
