from tldre.globals import GlobalsMap, short_method_name, simplify_type


def test_simplify_type() -> None:
    assert simplify_type("System.Collections.Generic.List`1<UnityEngine.GameObject>") == (
        "List<GameObject>"
    )
    assert simplify_type(
        "UnityEngine.Pool.CollectionPool`2<System.Collections.Generic.List`1<UnityEngine.GameObject>,"
        " UnityEngine.GameObject>"
    ) == "CollectionPool<List<GameObject>,GameObject>"
    assert simplify_type("Outer+Inner") == "Outer/Inner"


def test_short_method_name() -> None:
    assert short_method_name(
        "System.Void System.Collections.Generic.List`1<System.Object>.AddWithResize"
    ) == "List<Object>.AddWithResize"
    assert short_method_name(
        "System.Boolean System.Collections.Generic.List`1+Enumerator<UnityEngine.GameObject>.MoveNext"
    ) == "List/Enumerator<GameObject>.MoveNext"
    assert short_method_name("System.Void Foo`1<System.Int32>..ctor") == "Foo<Int32>..ctor"
    assert short_method_name("Container.PopulateWithRandomGear") == "Container.PopulateWithRandomGear"


def test_global_symbols() -> None:
    g = GlobalsMap([
        {"k": "global", "addr": 1, "kind": "StringLiteral", "name": "GEAR_Hatchet (rare)"},
        {"k": "global", "addr": 2, "kind": "TypeInfo", "name": "System.Collections.Generic.List`1<GearItem>"},
        {"k": "global", "addr": 3, "kind": "MethodRef",
         "name": "System.Void System.Collections.Generic.List`1<System.String>.Add"},
        {"k": "generic", "addr": 4, "names": ["System.Void A`1<B>.Run", "System.Void A`1<C>.Run"]},
    ])
    assert g.globals[1].symbol == "StringLiteral_GEAR_Hatchet_rare"
    assert g.globals[2].symbol == "List<GearItem>_TypeInfo"
    assert g.globals[3].symbol == "List<String>.Add_MethodInfo"
    assert g.generics[4].symbol == "A<B>.Run__x2"
