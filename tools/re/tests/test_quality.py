from tldre.quality import measure, total

SAMPLE_NOISY = """\
void FUN_180123456(longlong param_1)
{
  undefined8 uVar1;
  uVar1 = *(undefined8 *)(param_1 + 0x160);
  FUN_18036e3e0(DAT_1851ee6d0, unaff_RBX);
  if (in_RAX == 0) goto LAB_1;
  /* WARNING: Subroutine does not return */
}
"""

SAMPLE_CLEAN = """\
void Container_PopulateWithRandomGear(Container *__this, MethodInfo *method)
{
  List_1 *items = __this->m_GearToInstantiate;
  Container_UpdateActiveMeshFromTotalWeight(__this, 0, NULL);
}
"""


def test_noisy_counts() -> None:
    m = measure(SAMPLE_NOISY)
    assert m.unnamed_call == 2
    assert m.unnamed_data == 1
    assert m.raw_offset == 1
    assert m.unaff == 1
    assert m.in_reg == 1
    assert m.warning == 1
    assert m.goto == 1
    assert m.undefined_type == 2
    assert m.field_access == 0


def test_clean_code_scores_better() -> None:
    noisy, clean = measure(SAMPLE_NOISY), measure(SAMPLE_CLEAN)
    assert clean.noise_score == 0
    assert clean.field_access == 1
    assert noisy.noise_score > clean.noise_score


def test_total_sums() -> None:
    t = total([SAMPLE_NOISY, SAMPLE_NOISY])
    assert t.unnamed_call == 4
    assert t.noise_score == 2 * measure(SAMPLE_NOISY).noise_score
