from tldre.mapdata import IMAGE_BASE, Il2CppMap


def _type(full, *, ns="", name=None, base="System.Object", vt=False, enum=False, eu=None,
          decl=None, fields=(), gen=False):
    return {
        "k": "type", "asm": "Assembly-CSharp", "full": full, "ns": ns,
        "name": name or full.rsplit(".", 1)[-1].rsplit("/", 1)[-1], "decl": decl, "base": base,
        "vt": vt, "enum": enum, "eu": eu, "iface": False, "gen": gen,
        "fields": [
            {"name": n, "type": t, "vt": v, "st": False, "lit": False, "off": o}
            for (n, t, v, o) in fields
        ],
    }


def _method(type_, name, rva, *, st=False, ret="System.Void", retvt=True, pars=(), gen=False):
    return {
        "k": "method", "asm": "Assembly-CSharp", "type": type_, "name": name, "rva": rva,
        "len": 16, "st": st, "ctor": False, "virt": False, "gen": gen, "ret": ret,
        "retvt": retvt,
        "pars": [{"name": n, "type": t, "vt": v, "byref": t.endswith("&")} for (n, t, v) in pars],
        "token": None,
    }


def _map() -> Il2CppMap:
    return Il2CppMap([
        _type("System.Object", ns="System", base=None),
        _type("UnityEngine.Object", ns="UnityEngine",
              fields=[("m_CachedPtr", "System.IntPtr", True, 0x10)]),
        _type("UnityEngine.Vector3", ns="UnityEngine", vt=True, base="System.ValueType",
              fields=[("x", "System.Single", True, 0), ("y", "System.Single", True, 4),
                      ("z", "System.Single", True, 8)]),
        _type("GearType", vt=True, enum=True, eu="System.Int32", base="System.Enum"),
        _type("Container", base="UnityEngine.Object",
              fields=[("m_Name", "System.String", False, 0x18),
                      ("m_Pos", "UnityEngine.Vector3", True, 0x20),
                      ("m_Type", "GearType", True, 0x2C)]),
        _type("Container/Inner", name="Inner", decl="Container"),
        _type("System.String", ns="System"),
        _method("Container", "PopulateWithRandomGear", 0x100),
        _method("Container", "GetPos", 0x200, ret="UnityEngine.Vector3", retvt=True),
        _method("Container", "Add", 0x300, st=True,
                pars=[("item", "System.String", False), ("count", "System.Int32", True)]),
        _method("Container", "Get_A", 0x400),
        _method("Container", "Get_B", 0x400),
        _method("Container/Inner", "Run", 0x500),
    ])


def test_functions_grouped_by_rva() -> None:
    funcs = _map().functions()
    assert [f.rva for f in funcs] == [0x100, 0x200, 0x300, 0x400, 0x500]
    assert funcs[0].address == IMAGE_BASE + 0x100
    assert funcs[3].is_shared


def test_function_names() -> None:
    m = _map()
    funcs = {f.rva: f for f in m.functions()}
    assert m.function_name(funcs[0x100]) == (("Container",), "PopulateWithRandomGear")
    assert m.function_name(funcs[0x400]) == (("Container",), "Get_A__shared2")
    assert m.function_name(funcs[0x500]) == (("Container", "Inner"), "Run")


def test_value_type_size_and_enum() -> None:
    m = _map()
    assert m.value_type_size("UnityEngine.Vector3") == 12
    ref = m.type_ref("GearType", True)
    assert (ref.kind, ref.name, ref.size) == ("prim", "int", 4)


def test_class_layout_includes_header_and_base_fields() -> None:
    layout = _map().struct_layout("Container")
    assert layout is not None
    names = [(f.name, f.offset) for f in layout.fields]
    assert names == [("klass", 0), ("monitor", 8), ("m_CachedPtr", 0x10), ("m_Name", 0x18),
                     ("m_Pos", 0x20), ("m_Type", 0x2C)]
    assert layout.size == 0x30
    assert layout.category == ("il2cpp",)
    assert layout.fields[4].ref.kind == "struct"


def test_signatures() -> None:
    m = _map()
    funcs = {f.rva: f for f in m.functions()}
    sig = m.signature(funcs[0x100])
    assert sig is not None
    assert [n for n, _ in sig.params] == ["__this", "method"]
    assert sig.params[0][1].target == "Container"

    static_sig = m.signature(funcs[0x300])
    assert static_sig is not None
    assert [(n, r.kind) for n, r in static_sig.params] == [
        ("item", "ptr"), ("count", "prim"), ("method", "ptr")]

    ret_sig = m.signature(funcs[0x200])
    assert ret_sig is not None and ret_sig.ret.kind == "struct" and ret_sig.ret.size == 12

    assert m.signature(funcs[0x400]) is None  # shared body: no signature


def test_open_generic_layout_is_sequential() -> None:
    m = Il2CppMap([
        _type("System.Object", ns="System", base=None),
        _type("System.Collections.Generic.List`1", ns="System.Collections.Generic",
              name="List`1", gen=True,
              fields=[("_items", "T[]", False, None), ("_size", "System.Int32", True, None),
                      ("_version", "System.Int32", True, None),
                      ("_syncRoot", "System.Object", False, None)]),
    ])
    layout = m.struct_layout("System.Collections.Generic.List`1")
    assert layout is not None
    assert [(f.name, f.offset) for f in layout.fields] == [
        ("klass", 0), ("monitor", 8), ("_items", 0x10), ("_size", 0x18), ("_version", 0x1C),
        ("_syncRoot", 0x20)]
    assert layout.size == 0x28


def test_unknown_reference_types_fall_back_to_object() -> None:
    ref = _map().type_ref("T", False)
    assert (ref.kind, ref.target) == ("ptr", "System.Object")


def test_class_layout_statics_and_vtable() -> None:
    m = Il2CppMap([
        _type("System.Object", ns="System", base=None),
        _type("Manager", fields=[("m_X", "System.Int32", True, 0x10)]),
        _type("Manager2", base="Manager"),
    ])
    # static field records come from the Cecil map with offset None
    m.types["Manager"].fields.append(
        __import__("tldre.mapdata", fromlist=["FieldInfo"]).FieldInfo(
            "<Instance>k__BackingField", "Manager", False, True, False, None))
    m.attach_runtime_info(
        {"Manager": {"<Instance>k__BackingField": 0x10}},
        {"Manager": ["Equals", "Finalize", "GetHashCode", "ToString", "Run", "Run"]},
    )
    cl = m.class_layout("Manager")
    assert cl is not None
    assert cl.name == "Manager_c"
    assert cl.vtable[4] == ("Run", 0x138 + 4 * 0x10)
    assert cl.vtable[5][0] == "Run_slot5"
    assert cl.size == 0x138 + 6 * 0x10
    assert cl.statics is not None
    assert [(f.name, f.offset) for f in cl.statics.fields] == [("<Instance>k__BackingField", 0x10)]
    assert m.class_layout("Manager2") is None  # nothing type-specific known

    layout = m.struct_layout("Manager")
    assert layout is not None and layout.fields[0].ref.kind == "klass"


def test_obfuscated_names_are_stable_and_visible() -> None:
    from tldre.mapdata import sanitize

    obf = "\u200f\u206e\u200f\u200d.Foo"
    a, b = sanitize(obf), sanitize(obf)
    assert a == b
    assert a.startswith("obf_") and a.endswith(".Foo")
    assert a.isascii()
