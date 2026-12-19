from tldre.slim import slim, strip_attributes


def test_keeps_returns_and_gotos_but_drops_declarations():
    code = "int f(void)\n{\n  int iVar1;\n  Foo *pFoo;\n\n  return iVar1;\n  goto LAB_1;\n}\n"
    assert slim(code) == "int f(void)\n{\n  return iVar1;\n  goto LAB_1;\n}\n"


def test_drops_class_init():
    code = "a;\n  if (X_TypeInfo->cctor_finished_or_no_cctor == 0) {\n    init(X);\n  }\n  b;"
    assert slim(code) == "a;\n  b;"


def test_strips_only_injected_attributes():
    code = (
        'using Cpp2ILInjected;\n\t[Token(Token = "0x1")]\n\t[field: FieldOffset(Offset = "0x8")]\n'
        "\t[SerializeField]\n\tprivate int m_X;\n"
    )
    assert strip_attributes(code) == "\t[SerializeField]\n\tprivate int m_X;\n"
